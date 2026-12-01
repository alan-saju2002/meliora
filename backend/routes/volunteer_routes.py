from typing import Any, Dict, List, Optional
from aiohttp import web

from ..auth import (
    create_session,
    delete_session,
    extract_token_from_request,
    require_volunteer,
    verify_password,
)
from ..database import get_db_connection, log_audit
from .admin_routes import _admit_participant, admit_by_qr_token

volunteer_routes = web.RouteTableDef()


@volunteer_routes.post("/api/volunteer/login")
async def volunteer_login(request: web.Request):
    """Authenticates a Stage Volunteer or Master account for the Volunteer Desk."""
    data = await request.json()
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""

    if not username or not password:
        return web.json_response({"error": "Username and password are required."}, status=400)

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM admin_users WHERE username = ?;", (username,))
        user = cursor.fetchone()
        session_user_type = "admin"
        portal_user_type = "volunteer"

        if user:
            if user["role"] != "volunteer":
                return web.json_response(
                    {"error": "College Portal accounts cannot access the Volunteer Desk. Use a Volunteer or Master account."},
                    status=403,
                )
        else:
            cursor.execute("SELECT * FROM master_users WHERE username = ?;", (username,))
            user = cursor.fetchone()
            session_user_type = "master"
            portal_user_type = "master"

        if not user or not verify_password(user["password_hash"], password):
            return web.json_response({"error": "Invalid username or password."}, status=401)

        if not user["is_active"]:
            return web.json_response({"error": "Account is disabled. Please contact Master Administrator."}, status=403)

        session_token = create_session(session_user_type, user["id"], user["username"])
        log_audit(
            conn,
            user_type=session_user_type,
            user_id=user["id"],
            user_name=user["full_name"],
            action="VOLUNTEER_LOGIN",
            target_entity="admin_users" if session_user_type == "admin" else "master_users",
            target_id=user["username"],
            details=f"Volunteer Desk login ({portal_user_type}) from {request.remote or 'local'}",
            ip_address=request.remote or "",
        )

        return web.json_response({
            "success": True,
            "session_token": session_token,
            "user": {
                "id": user["id"],
                "username": user["username"],
                "full_name": user["full_name"],
                "role": user["role"],
                "user_type": portal_user_type,
            },
            "message": f"Welcome to Volunteer Desk, {user['full_name']}!",
        })
    finally:
        conn.close()


@volunteer_routes.post("/api/volunteer/logout")
async def volunteer_logout(request: web.Request):
    token = extract_token_from_request(request)
    if token:
        delete_session(token)
    return web.json_response({"success": True, "message": "Logged out successfully."})


@volunteer_routes.get("/api/volunteer/me")
async def volunteer_me(request: web.Request):
    volunteer = await require_volunteer(request)
    return web.json_response({"success": True, "user": volunteer})


@volunteer_routes.get("/api/volunteer/events")
async def volunteer_events(request: web.Request):
    """Returns all festival events with registration and admission counts for volunteer check-in."""
    await require_volunteer(request)
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT e.*,
                (SELECT COUNT(*) FROM individual_registrations ir WHERE ir.event_id = e.id AND ir.status = 'confirmed') as ind_count,
                (SELECT COUNT(*) FROM group_registrations gr WHERE gr.event_id = e.id AND gr.status = 'confirmed') as grp_count,
                (SELECT COUNT(*) FROM admission_records ar WHERE ar.event_id = e.id) as admitted_count
            FROM events e
            ORDER BY e.fest_category DESC, e.item_type ASC, e.name ASC;
        """)
        events = [dict(r) for r in cursor.fetchall()]
        return web.json_response({"success": True, "events": events})
    finally:
        conn.close()


@volunteer_routes.get("/api/volunteer/participants")
async def volunteer_participants(request: web.Request):
    """
    Lists confirmed individual and group registrations for manual admission.
    Supports optional filters: event_id, q (search), and status (all|pending|admitted).
    """
    await require_volunteer(request)
    event_id_raw = (request.query.get("event_id") or "").strip()
    q = (request.query.get("q") or "").strip().lower()
    status_filter = (request.query.get("status") or "all").strip().lower()

    event_id: Optional[int] = int(event_id_raw) if event_id_raw else None

    if not event_id and not q:
        return web.json_response({
            "success": True,
            "participants": [],
            "hint": "Select an event or search by Student ID, Name, Team, or College.",
        })

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        rows: List[Dict[str, Any]] = []

        # Individual registrations
        ind_query = """
            SELECT
                'individual' as registration_type,
                ir.id as registration_id,
                ir.registration_code,
                ir.event_id,
                e.event_code,
                e.name as event_name,
                e.fest_category,
                e.item_type,
                s.reg_no as identifier,
                s.name as attendee_name,
                s.phone as contact_phone,
                c.name as college_name,
                c.code as college_code,
                p.payment_status,
                qr.qr_token,
                ar.id as admission_id,
                ar.admission_time,
                ar.admitted_by_name,
                ar.admission_mode
            FROM individual_registrations ir
            JOIN events e ON ir.event_id = e.id
            JOIN students s ON ir.student_id = s.id
            JOIN colleges c ON ir.college_id = c.id
            LEFT JOIN payment_records p ON ir.payment_record_id = p.id
            LEFT JOIN qr_codes qr ON ir.qr_code_id = qr.id
            LEFT JOIN admission_records ar ON ar.registration_type = 'individual' AND ar.registration_id = ir.id AND ar.event_id = ir.event_id
            WHERE ir.status = 'confirmed'
        """
        ind_params: List[Any] = []
        if event_id is not None:
            ind_query += " AND ir.event_id = ?"
            ind_params.append(event_id)
        if q:
            like = f"%{q}%"
            ind_query += """
                AND (
                    LOWER(s.reg_no) LIKE ?
                    OR LOWER(s.name) LIKE ?
                    OR LOWER(ir.registration_code) LIKE ?
                    OR LOWER(c.name) LIKE ?
                    OR LOWER(c.code) LIKE ?
                    OR LOWER(COALESCE(qr.qr_token, '')) LIKE ?
                    OR LOWER(e.name) LIKE ?
                )
            """
            ind_params.extend([like] * 7)
        ind_query += " ORDER BY e.event_code ASC, s.reg_no ASC LIMIT 200;"
        cursor.execute(ind_query, ind_params)
        for r in cursor.fetchall():
            item = dict(r)
            item["members"] = []
            rows.append(item)

        # Group registrations
        grp_query = """
            SELECT
                'group' as registration_type,
                gr.id as registration_id,
                gr.registration_code,
                gr.event_id,
                e.event_code,
                e.name as event_name,
                e.fest_category,
                e.item_type,
                gr.registration_code as identifier,
                gr.team_name as attendee_name,
                s_lead.phone as contact_phone,
                s_lead.name as leader_name,
                s_lead.reg_no as leader_reg_no,
                c.name as college_name,
                c.code as college_code,
                p.payment_status,
                qr.qr_token,
                ar.id as admission_id,
                ar.admission_time,
                ar.admitted_by_name,
                ar.admission_mode
            FROM group_registrations gr
            JOIN events e ON gr.event_id = e.id
            JOIN colleges c ON gr.college_id = c.id
            JOIN students s_lead ON gr.leader_student_id = s_lead.id
            LEFT JOIN payment_records p ON gr.payment_record_id = p.id
            LEFT JOIN qr_codes qr ON gr.qr_code_id = qr.id
            LEFT JOIN admission_records ar ON ar.registration_type = 'group' AND ar.registration_id = gr.id AND ar.event_id = gr.event_id
            WHERE gr.status = 'confirmed'
        """
        grp_params: List[Any] = []
        if event_id is not None:
            grp_query += " AND gr.event_id = ?"
            grp_params.append(event_id)
        if q:
            like = f"%{q}%"
            grp_query += """
                AND (
                    LOWER(gr.team_name) LIKE ?
                    OR LOWER(gr.registration_code) LIKE ?
                    OR LOWER(s_lead.reg_no) LIKE ?
                    OR LOWER(s_lead.name) LIKE ?
                    OR LOWER(c.name) LIKE ?
                    OR LOWER(c.code) LIKE ?
                    OR LOWER(COALESCE(qr.qr_token, '')) LIKE ?
                    OR LOWER(e.name) LIKE ?
                    OR EXISTS (
                        SELECT 1 FROM group_members gm2
                        JOIN students sm2 ON gm2.student_id = sm2.id
                        WHERE gm2.group_registration_id = gr.id
                          AND (LOWER(sm2.reg_no) LIKE ? OR LOWER(sm2.name) LIKE ?)
                    )
                )
            """
            grp_params.extend([like] * 10)
        grp_query += " ORDER BY e.event_code ASC, gr.team_name ASC LIMIT 200;"
        cursor.execute(grp_query, grp_params)
        for r in cursor.fetchall():
            item = dict(r)
            cursor.execute("""
                SELECT s.reg_no, s.name, gm.role
                FROM group_members gm
                JOIN students s ON gm.student_id = s.id
                WHERE gm.group_registration_id = ?
                ORDER BY gm.role DESC, s.name ASC;
            """, (item["registration_id"],))
            item["members"] = [dict(m) for m in cursor.fetchall()]
            rows.append(item)

        if status_filter == "pending":
            rows = [r for r in rows if not r.get("admission_id")]
        elif status_filter == "admitted":
            rows = [r for r in rows if r.get("admission_id")]

        return web.json_response({"success": True, "participants": rows})
    finally:
        conn.close()


@volunteer_routes.post("/api/volunteer/admit/scan-qr")
async def volunteer_admit_scan_qr(request: web.Request):
    """Validates scanned QR token and admits the student/team, preventing duplicate admission."""
    volunteer = await require_volunteer(request)
    data = await request.json()
    token = (data.get("qr_token") or "").strip()
    target_event_id = data.get("event_id")
    remarks = (data.get("remarks") or "QR scan admission at Volunteer Desk").strip()

    if not token:
        return web.json_response({"error": "QR token is required."}, status=400)

    conn = get_db_connection()
    try:
        with conn:
            try:
                res = admit_by_qr_token(
                    conn,
                    token=token,
                    target_event_id=int(target_event_id) if target_event_id else None,
                    actor=volunteer,
                    remarks=remarks,
                )
                return web.json_response({"success": True, "admission": res})
            except LookupError as le:
                return web.json_response({"error": str(le)}, status=404)
            except ValueError as ve:
                return web.json_response({"error": str(ve)}, status=400)
    finally:
        conn.close()


@volunteer_routes.post("/api/volunteer/admit/manual")
async def volunteer_admit_manual(request: web.Request):
    """Manually admits a confirmed student or group team using the central admission engine."""
    volunteer = await require_volunteer(request)
    data = await request.json()
    registration_type = data.get("registration_type")
    registration_id = data.get("registration_id")
    event_id = data.get("event_id")
    remarks = (data.get("remarks") or "Manual admission at Volunteer Desk").strip()

    if registration_type not in ("individual", "group") or not registration_id or not event_id:
        return web.json_response(
            {"error": "Valid registration_type, registration_id, and event_id are required."},
            status=400,
        )

    conn = get_db_connection()
    try:
        with conn:
            try:
                res = _admit_participant(
                    conn,
                    registration_type=registration_type,
                    registration_id=int(registration_id),
                    event_id=int(event_id),
                    admin_id=volunteer["id"],
                    admin_name=volunteer["full_name"],
                    mode="manual",
                    remarks=remarks,
                    actor_type=volunteer.get("user_type", "volunteer"),
                )
                return web.json_response({"success": True, "admission": res})
            except ValueError as ve:
                return web.json_response({"error": str(ve)}, status=400)
    finally:
        conn.close()


@volunteer_routes.get("/api/volunteer/admissions/history")
async def volunteer_admissions_history(request: web.Request):
    """Returns recent admission records and mode counts for the Volunteer Desk."""
    await require_volunteer(request)
    event_id_raw = (request.query.get("event_id") or "").strip()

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
        params: List[Any] = []
        if event_id_raw:
            query += " WHERE ar.event_id = ?"
            params.append(int(event_id_raw))
        query += " ORDER BY ar.admission_time DESC LIMIT 100;"

        cursor.execute(query, params)
        history = [dict(r) for r in cursor.fetchall()]

        count_where = " WHERE event_id = ?" if event_id_raw else ""
        count_params = [int(event_id_raw)] if event_id_raw else []
        cursor.execute(f"""
            SELECT
                COUNT(*) as total,
                SUM(CASE WHEN admission_mode = 'qr_scan' THEN 1 ELSE 0 END) as qr_scan,
                SUM(CASE WHEN admission_mode = 'manual' THEN 1 ELSE 0 END) as manual
            FROM admission_records{count_where};
        """, count_params)
        counts_row = cursor.fetchone()
        counts = {
            "total": counts_row["total"] or 0,
            "qr_scan": counts_row["qr_scan"] or 0,
            "manual": counts_row["manual"] or 0,
        }
        return web.json_response({"success": True, "history": history, "counts": counts})
    finally:
        conn.close()
