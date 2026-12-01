import sqlite3
from datetime import datetime
from typing import Dict, Any, List, Optional
from aiohttp import web

from ..config import LIMITS
from ..database import get_db_connection, log_audit
from ..auth import verify_password, create_session, delete_session, require_admin
from ..export_service import generate_event_participants_csv
from ..pdf_service import generate_event_participants_pdf
from ..scoring import get_college_leaderboard, get_student_leaderboard

admin_routes = web.RouteTableDef()

@admin_routes.post("/api/admin/login")
async def admin_login(request: web.Request):
    data = await request.json()
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""

    if not username or not password:
        return web.json_response({"error": "Username and password are required."}, status=400)

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        # Check admin_users
        cursor.execute("""
            SELECT a.*, c.name as college_name, c.code as college_code, c.city as college_city
            FROM admin_users a
            LEFT JOIN colleges c ON a.college_id = c.id
            WHERE a.username = ?;
        """, (username,))
        user = cursor.fetchone()
        user_type = "admin"

        # Check master_users if not found in admin_users
        if not user:
            cursor.execute("SELECT * FROM master_users WHERE username = ?;", (username,))
            user = cursor.fetchone()
            user_type = "master"

        if not user or not verify_password(user["password_hash"], password):
            return web.json_response({"error": "Invalid username or password."}, status=401)

        if not user["is_active"]:
            return web.json_response({"error": "Account is disabled. Please contact Master Administrator."}, status=403)

        if user_type == "admin":
            if user["role"] == "volunteer":
                user_type = "volunteer"
            elif not user["college_id"]:
                return web.json_response(
                    {"error": "No college has been assigned to this College Portal account. Contact Master Administrator."},
                    status=403,
                )

        session_token = create_session("admin" if user_type == "volunteer" else user_type, user["id"], user["username"])
        log_audit(
            conn, user_type="admin" if user_type == "volunteer" else user_type, user_id=user["id"], user_name=user["full_name"],
            action="ADMIN_LOGIN", target_entity="admin_users", target_id=user["username"],
            details=f"Portal user ({user_type}) logged in from {request.remote or 'local'}",
            ip_address=request.remote or ""
        )

        user_payload = {
            "id": user["id"],
            "username": user["username"],
            "full_name": user["full_name"],
            "role": user["role"],
            "user_type": user_type,
        }
        if user_type == "admin":
            user_payload.update({
                "college_id": user["college_id"],
                "college_name": user["college_name"],
                "college_code": user["college_code"],
                "college_city": user["college_city"],
            })

        response = web.json_response({
            "success": True,
            "message": f"Welcome, {user['full_name']}!",
            "user": user_payload,
            "session_token": session_token
        })
        response.set_cookie("meliora_session", session_token, max_age=86400 * 7, httponly=False)
        return response
    finally:
        conn.close()

@admin_routes.post("/api/admin/logout")
async def admin_logout(request: web.Request):
    token = request.headers.get("Authorization", "").replace("Bearer ", "").strip()
    if not token:
        token = request.cookies.get("meliora_session", "")
    if token:
        delete_session(token)
    response = web.json_response({"success": True, "message": "Admin logged out."})
    response.del_cookie("meliora_session")
    return response

@admin_routes.get("/api/admin/dashboard-stats")
async def admin_dashboard_stats(request: web.Request):
    admin = await require_admin(request)
    scoped_cid = admin.get("college_id") if admin.get("user_type") == "admin" else None
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM events;")
        total_events = cursor.fetchone()[0]

        if scoped_cid is not None:
            cursor.execute("SELECT COUNT(*) FROM students WHERE status = 'active' AND college_id = ?;", (scoped_cid,))
            total_students = cursor.fetchone()[0]
            cursor.execute("SELECT COUNT(*) FROM individual_registrations WHERE status = 'confirmed' AND college_id = ?;", (scoped_cid,))
            total_ind_regs = cursor.fetchone()[0]
            cursor.execute("SELECT COUNT(*) FROM group_registrations WHERE status = 'confirmed' AND college_id = ?;", (scoped_cid,))
            total_grp_regs = cursor.fetchone()[0]

            cursor.execute("""
                SELECT * FROM (
                    SELECT e.event_code, e.name as event_name, e.fest_category, 'Individual' as item_type,
                           s.name as participant_name, s.reg_no as participant_id,
                           ir.registration_code, ir.created_at as created_at, c.name as college_name, c.code as college_code
                    FROM individual_registrations ir
                    JOIN students s ON ir.student_id = s.id
                    JOIN events e ON ir.event_id = e.id
                    JOIN colleges c ON ir.college_id = c.id
                    WHERE ir.status = 'confirmed' AND ir.college_id = ?
                    UNION ALL
                    SELECT e.event_code, e.name as event_name, e.fest_category, 'Group' as item_type,
                           gr.team_name as participant_name, s_lead.reg_no as participant_id,
                           gr.registration_code, gr.created_at as created_at, c.name as college_name, c.code as college_code
                    FROM group_registrations gr
                    JOIN students s_lead ON gr.leader_student_id = s_lead.id
                    JOIN events e ON gr.event_id = e.id
                    JOIN colleges c ON gr.college_id = c.id
                    WHERE gr.status = 'confirmed' AND gr.college_id = ?
                )
                ORDER BY created_at DESC;
            """, (scoped_cid, scoped_cid))
            college_registrations = [dict(r) for r in cursor.fetchall()]
        else:
            cursor.execute("SELECT COUNT(*) FROM students WHERE status = 'active';")
            total_students = cursor.fetchone()[0]
            cursor.execute("SELECT COUNT(*) FROM individual_registrations WHERE status = 'confirmed';")
            total_ind_regs = cursor.fetchone()[0]
            cursor.execute("SELECT COUNT(*) FROM group_registrations WHERE status = 'confirmed';")
            total_grp_regs = cursor.fetchone()[0]
            cursor.execute("""
                SELECT * FROM (
                    SELECT e.event_code, e.name as event_name, e.fest_category, 'Individual' as item_type,
                           s.name as participant_name, s.reg_no as participant_id,
                           ir.registration_code, ir.created_at as created_at, c.name as college_name, c.code as college_code
                    FROM individual_registrations ir
                    JOIN students s ON ir.student_id = s.id
                    JOIN events e ON ir.event_id = e.id
                    JOIN colleges c ON ir.college_id = c.id
                    WHERE ir.status = 'confirmed'
                    UNION ALL
                    SELECT e.event_code, e.name as event_name, e.fest_category, 'Group' as item_type,
                           gr.team_name as participant_name, s_lead.reg_no as participant_id,
                           gr.registration_code, gr.created_at as created_at, c.name as college_name, c.code as college_code
                    FROM group_registrations gr
                    JOIN students s_lead ON gr.leader_student_id = s_lead.id
                    JOIN events e ON gr.event_id = e.id
                    JOIN colleges c ON gr.college_id = c.id
                    WHERE gr.status = 'confirmed'
                )
                ORDER BY created_at DESC
                LIMIT 50;
            """)
            college_registrations = [dict(r) for r in cursor.fetchall()]

        college_info = None
        if scoped_cid is not None:
            college_info = {
                "id": scoped_cid,
                "name": admin.get("college_name"),
                "code": admin.get("college_code"),
                "city": admin.get("college_city"),
            }

        return web.json_response({
            "success": True,
            "college": college_info,
            "admin": {
                "id": admin["id"],
                "username": admin["username"],
                "full_name": admin["full_name"],
                "user_type": admin["user_type"],
                "college_id": scoped_cid,
                "college_name": admin.get("college_name"),
                "college_code": admin.get("college_code"),
            },
            "stats": {
                "total_events": total_events,
                "total_students": total_students,
                "total_registrations": total_ind_regs + total_grp_regs,
                "individual_registrations": total_ind_regs,
                "group_registrations": total_grp_regs,
            },
            "college_registrations": college_registrations
        })
    finally:
        conn.close()


@admin_routes.get("/api/admin/students")
async def admin_get_college_students(request: web.Request):
    """Returns registered students and their registered events, strictly scoped to the College Portal's college."""
    admin = await require_admin(request)
    scoped_cid = admin.get("college_id") if admin.get("user_type") == "admin" else None
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        if scoped_cid is not None:
            cursor.execute("""
                SELECT s.id, s.reg_no, s.name, s.gender, s.phone, s.status, s.created_at,
                       c.name as college_name, c.code as college_code
                FROM students s
                JOIN colleges c ON s.college_id = c.id
                WHERE s.status != 'deleted' AND s.college_id = ?
                ORDER BY s.reg_no ASC;
            """, (scoped_cid,))
        else:
            cursor.execute("""
                SELECT s.id, s.reg_no, s.name, s.gender, s.phone, s.status, s.created_at,
                       c.name as college_name, c.code as college_code
                FROM students s
                JOIN colleges c ON s.college_id = c.id
                WHERE s.status != 'deleted'
                ORDER BY c.name ASC, s.reg_no ASC;
            """)
        students = [dict(r) for r in cursor.fetchall()]

        for st in students:
            ind_rows = cursor.execute("""
                SELECT e.event_code, e.name as event_name, ir.registration_code
                FROM individual_registrations ir
                JOIN events e ON ir.event_id = e.id
                WHERE ir.student_id = ? AND ir.status = 'confirmed'
                ORDER BY e.event_code ASC;
            """, (st["id"],)).fetchall()
            grp_rows = cursor.execute("""
                SELECT e.event_code, e.name as event_name, gr.team_name, gm.role
                FROM group_members gm
                JOIN group_registrations gr ON gm.group_registration_id = gr.id
                JOIN events e ON gr.event_id = e.id
                WHERE gm.student_id = ? AND gr.status = 'confirmed'
                ORDER BY e.event_code ASC;
            """, (st["id"],)).fetchall()
            st["individual_events"] = [dict(r) for r in ind_rows]
            st["group_events"] = [dict(r) for r in grp_rows]

        return web.json_response({"success": True, "students": students})
    finally:
        conn.close()


@admin_routes.get("/api/admin/events")
async def admin_get_events(request: web.Request):
    admin = await require_admin(request)
    scoped_cid = admin.get("college_id") if admin.get("user_type") == "admin" else None
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        if scoped_cid is not None:
            cursor.execute("""
                SELECT e.*,
                    (SELECT COUNT(*) FROM individual_registrations ir WHERE ir.event_id = e.id AND ir.status = 'confirmed' AND ir.college_id = ?) as ind_count,
                    (SELECT COUNT(*) FROM group_registrations gr WHERE gr.event_id = e.id AND gr.status = 'confirmed' AND gr.college_id = ?) as grp_count
                FROM events e
                ORDER BY e.fest_category DESC, e.item_type ASC, e.name ASC;
            """, (scoped_cid, scoped_cid))
        else:
            cursor.execute("""
                SELECT e.*,
                    (SELECT COUNT(*) FROM individual_registrations ir WHERE ir.event_id = e.id AND ir.status = 'confirmed') as ind_count,
                    (SELECT COUNT(*) FROM group_registrations gr WHERE gr.event_id = e.id AND gr.status = 'confirmed') as grp_count
                FROM events e
                ORDER BY e.fest_category DESC, e.item_type ASC, e.name ASC;
            """)
        events = [dict(r) for r in cursor.fetchall()]
        return web.json_response({"success": True, "events": events})
    finally:
        conn.close()

@admin_routes.get("/api/admin/events/{event_id}/participants")
async def admin_get_event_participants(request: web.Request):
    """
    Returns participants for an event grouped by college.
    Includes registration details and admission status.
    """
    admin = await require_admin(request)
    scoped_cid = admin.get("college_id") if admin.get("user_type") == "admin" else None
    event_id = int(request.match_info["event_id"])

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM events WHERE id = ?;", (event_id,))
        event = cursor.fetchone()
        if not event:
            return web.json_response({"error": "Event not found."}, status=404)

        event_dict = dict(event)
        is_individual = (event_dict["item_type"] == "individual")

        if is_individual:
            ind_query = """
                SELECT 
                    c.id as college_id,
                    c.name as college_name,
                    c.code as college_code,
                    c.city as college_city,
                    s.id as student_id,
                    s.reg_no,
                    s.name as student_name,
                    s.gender,
                    s.phone,
                    s.email,
                    ir.id as registration_id,
                    ir.registration_code,
                    ir.status as registration_status,
                    p.payment_status,
                    p.screenshot_path,
                    qr.qr_token,
                    ar.id as admission_id,
                    ar.admission_time,
                    ar.admitted_by_name
                FROM individual_registrations ir
                JOIN students s ON ir.student_id = s.id
                JOIN colleges c ON ir.college_id = c.id
                LEFT JOIN payment_records p ON ir.payment_record_id = p.id
                LEFT JOIN qr_codes qr ON ir.qr_code_id = qr.id
                LEFT JOIN admission_records ar ON ar.registration_type = 'individual' AND ar.registration_id = ir.id
                WHERE ir.event_id = ? AND ir.status = 'confirmed'
            """
            ind_params: List[Any] = [event_id]
            if scoped_cid is not None:
                ind_query += " AND ir.college_id = ?"
                ind_params.append(scoped_cid)
            ind_query += " ORDER BY c.name ASC, s.name ASC;"
            cursor.execute(ind_query, ind_params)
            participants = [dict(r) for r in cursor.fetchall()]
        else:
            grp_query = """
                SELECT 
                    c.id as college_id,
                    c.name as college_name,
                    c.code as college_code,
                    c.city as college_city,
                    gr.id as registration_id,
                    gr.registration_code,
                    gr.team_name,
                    gr.status as registration_status,
                    s_lead.reg_no as leader_reg_no,
                    s_lead.name as leader_name,
                    s_lead.phone as leader_phone,
                    p.payment_status,
                    p.screenshot_path,
                    qr.qr_token,
                    ar.id as admission_id,
                    ar.admission_time,
                    ar.admitted_by_name
                FROM group_registrations gr
                JOIN colleges c ON gr.college_id = c.id
                JOIN students s_lead ON gr.leader_student_id = s_lead.id
                LEFT JOIN payment_records p ON gr.payment_record_id = p.id
                LEFT JOIN qr_codes qr ON gr.qr_code_id = qr.id
                LEFT JOIN admission_records ar ON ar.registration_type = 'group' AND ar.registration_id = gr.id
                WHERE gr.event_id = ? AND gr.status = 'confirmed'
            """
            grp_params: List[Any] = [event_id]
            if scoped_cid is not None:
                grp_query += " AND gr.college_id = ?"
                grp_params.append(scoped_cid)
            grp_query += " ORDER BY c.name ASC, gr.team_name ASC;"
            cursor.execute(grp_query, grp_params)
            participants = [dict(r) for r in cursor.fetchall()]

            # Fetch members for each team
            for team in participants:
                cursor.execute("""
                    SELECT s.reg_no, s.name, s.gender, s.phone, gm.role
                    FROM group_members gm
                    JOIN students s ON gm.student_id = s.id
                    WHERE gm.group_registration_id = ?
                    ORDER BY gm.role DESC, s.name ASC;
                """, (team["registration_id"],))
                team["members"] = [dict(m) for m in cursor.fetchall()]

        # Group by college
        colleges_dict = {}
        for p in participants:
            cid = p["college_id"]
            if cid not in colleges_dict:
                colleges_dict[cid] = {
                    "college_id": cid,
                    "college_name": p["college_name"],
                    "college_code": p["college_code"],
                    "college_city": p["college_city"],
                    "items": []
                }
            colleges_dict[cid]["items"].append(p)

        # Build college list (strictly 1 college when logged into College Portal, all colleges for Master)
        if scoped_cid is not None:
            cursor.execute("SELECT id, code, name, city FROM colleges WHERE id = ? ORDER BY name ASC;", (scoped_cid,))
        else:
            cursor.execute("SELECT id, code, name, city FROM colleges ORDER BY name ASC;")
        all_colleges = []
        for col in cursor.fetchall():
            cid = col["id"]
            existing = colleges_dict.get(cid)
            all_colleges.append({
                "college_id": cid,
                "college_code": col["code"],
                "college_name": col["name"],
                "college_city": col["city"],
                "items": existing["items"] if existing else []
            })

        if is_individual:
            max_per_college = (
                LIMITS["literary_per_college_per_event"]
                if event_dict["fest_category"] == "literary"
                else LIMITS["arts_individual_per_college_per_event"]
            )
        else:
            max_per_college = LIMITS["arts_group_teams_per_college_per_event"]

        return web.json_response({
            "success": True,
            "event": event_dict,
            "max_per_college": max_per_college,
            "colleges_grouped": list(colleges_dict.values()),
            "all_colleges": all_colleges,
            "total_participants": len(participants)
        })
    finally:
        conn.close()

def _admit_participant(conn: sqlite3.Connection, registration_type: str, registration_id: int, 
                       event_id: int, admin_id: Optional[int], admin_name: str, 
                       mode: str, remarks: str, qr_code_id: Optional[int] = None,
                       actor_type: str = "admin") -> Dict[str, Any]:
    """
    Central admission service used by BOTH QR scanner and manual admission.
    Enforces identical validation, payment verification, and duplicate check.
    """
    cursor = conn.cursor()

    # 1. Verify Event
    cursor.execute("SELECT * FROM events WHERE id = ?;", (event_id,))
    event = cursor.fetchone()
    if not event:
        raise ValueError("Invalid Event specified.")

    members: List[Dict[str, Any]] = []

    # 2. Verify Registration & Payment
    if registration_type == "individual":
        cursor.execute("""
            SELECT ir.*, s.name as attendee_name, s.reg_no, c.name as college_name, p.payment_status
            FROM individual_registrations ir
            JOIN students s ON ir.student_id = s.id
            JOIN colleges c ON ir.college_id = c.id
            LEFT JOIN payment_records p ON ir.payment_record_id = p.id
            WHERE ir.id = ?;
        """, (registration_id,))
        reg = cursor.fetchone()
        if not reg:
            raise ValueError("Individual registration record not found.")
        if reg["status"] != "confirmed":
            raise ValueError(f"Registration is not valid (Current status: {reg['status'].upper()}).")
        if reg["payment_status"] != "confirmed":
            raise ValueError("Payment confirmation is missing or reversed.")
        attendee_title = f"{reg['attendee_name']} ({reg['reg_no']})"
        college_name = reg["college_name"]
        registration_code = reg["registration_code"]
    else:
        cursor.execute("""
            SELECT gr.*, c.name as college_name, p.payment_status
            FROM group_registrations gr
            JOIN colleges c ON gr.college_id = c.id
            LEFT JOIN payment_records p ON gr.payment_record_id = p.id
            WHERE gr.id = ?;
        """, (registration_id,))
        reg = cursor.fetchone()
        if not reg:
            raise ValueError("Group registration record not found.")
        if reg["status"] != "confirmed":
            raise ValueError(f"Team registration is not valid (Current status: {reg['status'].upper()}).")
        if reg["payment_status"] != "confirmed":
            raise ValueError("Team payment confirmation is missing or reversed.")
        attendee_title = f"Team '{reg['team_name']}'"
        college_name = reg["college_name"]
        registration_code = reg["registration_code"]
        cursor.execute("""
            SELECT s.reg_no, s.name, gm.role
            FROM group_members gm
            JOIN students s ON gm.student_id = s.id
            WHERE gm.group_registration_id = ?
            ORDER BY gm.role DESC, s.name ASC;
        """, (registration_id,))
        members = [dict(m) for m in cursor.fetchall()]

    # 3. Check for Duplicate Admission
    cursor.execute("""
        SELECT * FROM admission_records 
        WHERE registration_type = ? AND registration_id = ? AND event_id = ?;
    """, (registration_type, registration_id, event_id))
    existing_admission = cursor.fetchone()
    if existing_admission:
        adm_time = existing_admission["admission_time"]
        admitted_by = existing_admission["admitted_by_name"] or "Administration"
        raise ValueError(
            f"DUPLICATE ADMISSION ATTEMPT: {attendee_title} was ALREADY ADMITTED on {adm_time} by {admitted_by}."
        )

    # 4. Record Admission (admitted_by_admin_id FK points to admin_users; keep NULL when Master admits)
    fk_admin_id = None if actor_type == "master" else admin_id
    cursor.execute("""
        INSERT INTO admission_records 
        (qr_code_id, registration_type, registration_id, event_id, admitted_by_admin_id, admitted_by_name, admission_mode, remarks)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?);
    """, (qr_code_id, registration_type, registration_id, event_id, fk_admin_id, admin_name, mode, remarks))
    adm_id = cursor.lastrowid

    # 5. Log audit
    audit_user_type = "master" if actor_type == "master" else "admin"
    log_audit(
        conn, user_type=audit_user_type, user_id=admin_id, user_name=admin_name,
        action="ADMISSION_RECORDED", target_entity="admission_records", target_id=str(adm_id),
        details=f"Admitted {attendee_title} from {college_name} for event '{event['name']}' via {mode}."
    )

    return {
        "admission_id": adm_id,
        "registration_type": registration_type,
        "registration_code": registration_code,
        "attendee": attendee_title,
        "college": college_name,
        "event_code": event["event_code"],
        "event_name": event["name"],
        "members": members,
        "mode": mode,
        "admitted_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "admitted_by": admin_name
    }

def admit_by_qr_token(conn: sqlite3.Connection, token: str, target_event_id: Optional[int],
                      actor: Dict[str, Any], remarks: str = "") -> Dict[str, Any]:
    """Looks up an active QR token, validates optional stage event filter, and admits participant."""
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM qr_codes WHERE qr_token = ? AND is_active = 1;", (token,))
    qr = cursor.fetchone()
    if not qr:
        raise LookupError("INVALID QR CODE: This QR code was not found or has been deactivated by administration.")

    reg_type = qr["registration_type"]
    reg_id = qr["registration_id"]
    if reg_type == "individual":
        cursor.execute("SELECT event_id FROM individual_registrations WHERE id = ?;", (reg_id,))
    else:
        cursor.execute("SELECT event_id FROM group_registrations WHERE id = ?;", (reg_id,))
    reg_row = cursor.fetchone()
    if not reg_row:
        raise LookupError("Registration record associated with this QR was deleted.")
    event_id = reg_row["event_id"]

    if target_event_id and int(target_event_id) != event_id:
        cursor.execute("SELECT name FROM events WHERE id = ?;", (event_id,))
        actual_event = cursor.fetchone()
        raise ValueError(
            f"WRONG EVENT: This pass is for '{actual_event['name']}', not the currently selected event."
        )

    return _admit_participant(
        conn, registration_type=reg_type, registration_id=reg_id,
        event_id=event_id, admin_id=actor["id"], admin_name=actor["full_name"],
        mode="qr_scan", remarks=remarks, qr_code_id=qr["id"],
        actor_type=actor.get("user_type", "admin"),
    )

@admin_routes.post("/api/admin/admit/scan-qr")
async def admin_admit_scan_qr(request: web.Request):
    """
    Validates QR token and admits participant. Prevents duplicate admission.
    """
    admin = await require_admin(request)
    data = await request.json()
    token = (data.get("qr_token") or "").strip()
    target_event_id = data.get("event_id")  # optional filter to ensure token is for the active stage event

    if not token:
        return web.json_response({"error": "QR token is required."}, status=400)

    conn = get_db_connection()
    try:
        with conn:
            try:
                res = admit_by_qr_token(
                    conn, token=token, target_event_id=target_event_id,
                    actor=admin, remarks=data.get("remarks", "")
                )
                return web.json_response({"success": True, "admission": res})
            except LookupError as le:
                return web.json_response({"error": str(le)}, status=404)
            except ValueError as ve:
                return web.json_response({"error": str(ve)}, status=400)
    finally:
        conn.close()

@admin_routes.post("/api/admin/admit/manual")
async def admin_admit_manual(request: web.Request):
    """
    Manual admission endpoint using the EXACT same validation engine as QR scanner.
    """
    admin = await require_admin(request)
    data = await request.json()
    registration_type = data.get("registration_type")
    registration_id = data.get("registration_id")
    event_id = data.get("event_id")
    remarks = (data.get("remarks") or "Manual admission by admin desk").strip()

    if not registration_type or not registration_id or not event_id:
        return web.json_response({"error": "Registration type, registration ID and event ID are required."}, status=400)

    conn = get_db_connection()
    try:
        with conn:
            try:
                res = _admit_participant(
                    conn, registration_type=registration_type, registration_id=int(registration_id),
                    event_id=int(event_id), admin_id=admin["id"], admin_name=admin["full_name"],
                    mode="manual", remarks=remarks, actor_type=admin.get("user_type", "admin")
                )
                return web.json_response({"success": True, "admission": res})
            except ValueError as ve:
                return web.json_response({"error": str(ve)}, status=400)
    finally:
        conn.close()

@admin_routes.get("/api/admin/admissions/history")
async def admin_admissions_history(request: web.Request):
    admin = await require_admin(request)
    event_id = request.query.get("event_id")

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        query = """
            SELECT ar.*, e.name as event_name, e.event_code, e.fest_category,
                   CASE 
                     WHEN ar.registration_type = 'individual' THEN s.name 
                     ELSE gr.team_name 
                   END as attendee_name,
                   CASE 
                     WHEN ar.registration_type = 'individual' THEN s.reg_no 
                     ELSE gr.registration_code 
                   END as attendee_identifier,
                   CASE 
                     WHEN ar.registration_type = 'individual' THEN c_ind.name 
                     ELSE c_grp.name 
                   END as college_name
            FROM admission_records ar
            JOIN events e ON ar.event_id = e.id
            LEFT JOIN individual_registrations ir ON ar.registration_type = 'individual' AND ar.registration_id = ir.id
            LEFT JOIN students s ON ir.student_id = s.id
            LEFT JOIN colleges c_ind ON ir.college_id = c_ind.id
            LEFT JOIN group_registrations gr ON ar.registration_type = 'group' AND ar.registration_id = gr.id
            LEFT JOIN colleges c_grp ON gr.college_id = c_grp.id
        """
        params = []
        if event_id:
            query += " WHERE ar.event_id = ?"
            params.append(int(event_id))
        query += " ORDER BY ar.admission_time DESC LIMIT 100;"

        cursor.execute(query, params)
        history = [dict(r) for r in cursor.fetchall()]
        return web.json_response({"success": True, "history": history})
    finally:
        conn.close()

@admin_routes.get("/api/admin/events/{event_id}/export")
async def export_event_participants(request: web.Request):
    """
    Downloads event participants grouped by college as CSV/Excel compatible report.
    Scoped strictly to the assigned college when called from a College Portal user.
    """
    admin = await require_admin(request)
    scoped_cid = admin.get("college_id") if admin.get("user_type") == "admin" else None
    event_id = int(request.match_info["event_id"])

    conn = get_db_connection()
    try:
        csv_data = generate_event_participants_csv(conn, event_id, college_id=scoped_cid)
        cursor = conn.cursor()
        cursor.execute("SELECT event_code FROM events WHERE id = ?;", (event_id,))
        ev = cursor.fetchone()
        code = ev["event_code"] if ev else f"E{event_id}"

        headers = {
            "Content-Disposition": f'attachment; filename="Meliora_{code}_Participants.csv"',
            "Content-Type": "text/csv; charset=utf-8"
        }
        return web.Response(text=csv_data, headers=headers)
    finally:
        conn.close()


@admin_routes.get("/api/admin/events/{event_id}/participants/pdf")
async def export_event_participants_pdf(request: web.Request):
    """Downloads college-grouped registered students for an event as PDF (College-scoped for Admin, full for Master)."""
    admin = await require_admin(request)
    scoped_cid = admin.get("college_id") if admin.get("user_type") == "admin" else None
    event_id = int(request.match_info["event_id"])

    conn = get_db_connection()
    try:
        ev = conn.execute("SELECT event_code FROM events WHERE id = ?;", (event_id,)).fetchone()
        if not ev:
            return web.json_response({"error": "Event not found."}, status=404)
        pdf_bytes = generate_event_participants_pdf(conn, event_id, college_id=scoped_cid)
        return web.Response(
            body=pdf_bytes,
            content_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="Meliora_{ev["event_code"]}_Registered_Students.pdf"'},
        )
    finally:
        conn.close()
