
import sqlite3
import secrets
import io
import re
import tempfile
from pathlib import Path
from datetime import datetime
from aiohttp import web

from ..config import (
    ALLOWED_EXTENSIONS, MAX_FILE_SIZE, PAYMENT_QR_UPLOADS_DIR, GALLERY_UPLOADS_DIR, LIMITS,
    DB_PATH, IS_PERSISTENT_STORAGE
)
from ..database import get_db_connection, log_audit, reset_all_registrations_and_results
from ..auth import hash_password, require_master
from ..validation import detect_image_format
from ..scoring import (
    get_active_scoring_config, recalculate_all_result_points, 
    compute_points_for_result, get_college_leaderboard, get_student_leaderboard
)
from ..pdf_service import (
    generate_overall_results_pdf,
    generate_leaderboard_pdf,
    generate_college_student_sheets_pdf,
    generate_group_team_sheets_pdf,
    generate_event_sheet_pdf,
    parse_pdf_layout_params,
    get_pdf_preview_data,
)

master_routes = web.RouteTableDef()

# --- 1. DASHBOARD OVERVIEW ---
@master_routes.get("/api/master/dashboard")
async def master_dashboard(request: web.Request):
    master = await require_master(request)
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM colleges;")
        colleges_count = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM students WHERE status = 'active';")
        students_count = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM events;")
        events_count = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM admin_users;")
        admins_count = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM individual_registrations WHERE status = 'confirmed';")
        ind_regs = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM group_registrations WHERE status = 'confirmed';")
        grp_regs = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM payment_records WHERE payment_status = 'confirmed';")
        confirmed_payments = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM payment_records WHERE payment_status = 'reversed';")
        reversed_payments = cursor.fetchone()[0]

        cursor.execute("SELECT COALESCE(SUM(amount), 0) FROM payment_records WHERE payment_status = 'confirmed';")
        total_revenue = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM admission_records;")
        total_admissions = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM results WHERE status = 'published';")
        published_results = cursor.fetchone()[0]

        cursor.execute("SELECT registration_open FROM festival_settings WHERE id = 1;")
        fs_row = cursor.fetchone()
        registration_open = bool(fs_row["registration_open"]) if fs_row and fs_row["registration_open"] is not None else True

        # Recent Audit logs
        cursor.execute("""
            SELECT * FROM audit_logs 
            ORDER BY created_at DESC LIMIT 10;
        """)
        recent_audits = [dict(r) for r in cursor.fetchall()]

        return web.json_response({
            "success": True,
            "stats": {
                "colleges_count": colleges_count,
                "students_count": students_count,
                "events_count": events_count,
                "admins_count": admins_count,
                "total_registrations": ind_regs + grp_regs,
                "individual_registrations": ind_regs,
                "group_registrations": grp_regs,
                "confirmed_payments": confirmed_payments,
                "reversed_payments": reversed_payments,
                "total_revenue": total_revenue,
                "total_admissions": total_admissions,
                "published_results": published_results,
                "registration_open": registration_open
            },
            "storage": {
                "db_path": str(DB_PATH),
                "persistent": IS_PERSISTENT_STORAGE
            },
            "recent_audits": recent_audits
        })
    finally:
        conn.close()


@master_routes.get("/api/master/database/backup")
async def master_download_db_backup(request: web.Request):
    """Creates a consistent SQLite snapshot (including WAL frames) for Master download."""
    await require_master(request)
    tmp_path = None
    src_conn = None
    dst_conn = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tf:
            tmp_path = Path(tf.name)
        src_conn = get_db_connection()
        dst_conn = sqlite3.connect(tmp_path)
        src_conn.backup(dst_conn)
        dst_conn.close()
        dst_conn = None
        src_conn.close()
        src_conn = None

        db_bytes = tmp_path.read_bytes()
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return web.Response(
            body=db_bytes,
            content_type="application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="meliora_backup_{stamp}.db"'},
        )
    finally:
        if dst_conn is not None:
            dst_conn.close()
        if src_conn is not None:
            src_conn.close()
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


@master_routes.post("/api/master/database/restore")
async def master_restore_db_backup(request: web.Request):
    """Restores a previously downloaded SQLite .db backup file (Master-only)."""
    master = await require_master(request)
    reader = await request.multipart()
    field = await reader.next()
    while field and field.name != "database":
        field = await reader.next()
    if not field:
        return web.json_response({"error": "No database file provided."}, status=400)

    raw_bytes = await field.read(decode=False)
    if not raw_bytes or not raw_bytes.startswith(b"SQLite format 3\x00"):
        return web.json_response({"error": "Invalid SQLite database file."}, status=400)

    tmp_path = None
    src_conn = None
    dst_conn = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tf:
            tf.write(raw_bytes)
            tmp_path = Path(tf.name)

        src_conn = sqlite3.connect(tmp_path)
        tables = {r[0] for r in src_conn.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()}
        required_tables = {"colleges", "events", "students", "master_users"}
        if not required_tables.issubset(tables):
            return web.json_response(
                {"error": "Uploaded file is missing required Meliora database tables."},
                status=400,
            )

        dst_conn = get_db_connection()
        src_conn.backup(dst_conn)
        dst_conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        log_audit(
            dst_conn,
            user_type="master",
            user_id=master["id"],
            user_name=master["full_name"],
            action="DATABASE_RESTORED",
            target_entity="database",
            target_id=str(DB_PATH),
            details=f"Restored SQLite database backup ({len(raw_bytes)} bytes).",
            ip_address=request.remote or "",
        )
        dst_conn.commit()
        return web.json_response({"success": True, "message": "Database restored successfully."})
    finally:
        if dst_conn is not None:
            dst_conn.close()
        if src_conn is not None:
            src_conn.close()
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)

# --- 2. COLLEGE MANAGEMENT ---
@master_routes.get("/api/master/colleges")
async def master_list_colleges(request: web.Request):
    master = await require_master(request)
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT c.*,
                   (SELECT COUNT(*) FROM students s WHERE s.college_id = c.id AND s.status = 'active') as active_students_count,
                   (SELECT COUNT(*) FROM individual_registrations ir WHERE ir.college_id = c.id AND ir.status = 'confirmed') as ind_registrations_count,
                   (SELECT COUNT(*) FROM group_registrations gr WHERE gr.college_id = c.id AND gr.status = 'confirmed') as grp_registrations_count
            FROM colleges c
            ORDER BY c.name ASC;
        """)
        return web.json_response({"success": True, "colleges": [dict(r) for r in cursor.fetchall()]})
    finally:
        conn.close()

@master_routes.post("/api/master/colleges")
async def master_create_college(request: web.Request):
    master = await require_master(request)
    data = await request.json()
    code = (data.get("code") or "").strip().upper()
    name = (data.get("name") or "").strip()
    city = (data.get("city") or "").strip()
    contact_email = (data.get("contact_email") or "").strip()
    contact_phone = (data.get("contact_phone") or "").strip()

    if not code or not name or not city:
        return web.json_response({"error": "Code, Name, and City/Eparchy are required."}, status=400)

    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM colleges WHERE code = ? OR name = ?;", (code, name))
            if cursor.fetchone():
                return web.json_response({"error": "A college with this code or name already exists."}, status=409)

            cursor.execute("""
                INSERT INTO colleges (code, name, city, contact_email, contact_phone)
                VALUES (?, ?, ?, ?, ?);
            """, (code, name, city, contact_email, contact_phone))
            new_id = cursor.lastrowid

            log_audit(
                conn, user_type="master", user_id=master["id"], user_name=master["full_name"],
                action="COLLEGE_CREATED", target_entity="colleges", target_id=str(new_id),
                details=f"Added college {name} ({code})", ip_address=request.remote or ""
            )

        return web.json_response({"success": True, "message": f"College '{name}' created successfully.", "id": new_id})
    finally:
        conn.close()

@master_routes.put("/api/master/colleges/{id}")
async def master_update_college(request: web.Request):
    master = await require_master(request)
    college_id = int(request.match_info["id"])
    data = await request.json()
    code = (data.get("code") or "").strip().upper()
    name = (data.get("name") or "").strip()
    city = (data.get("city") or "").strip()
    contact_email = (data.get("contact_email") or "").strip()
    contact_phone = (data.get("contact_phone") or "").strip()

    if not code or not name or not city:
        return web.json_response({"error": "Code, Name, and City/Eparchy are required."}, status=400)

    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM colleges WHERE id = ?;", (college_id,))
            if not cursor.fetchone():
                return web.json_response({"error": "College not found."}, status=404)

            cursor.execute("SELECT id FROM colleges WHERE (code = ? OR name = ?) AND id != ?;", (code, name, college_id))
            if cursor.fetchone():
                return web.json_response({"error": "Another college with this code or name already exists."}, status=409)

            cursor.execute("""
                UPDATE colleges 
                SET code = ?, name = ?, city = ?, contact_email = ?, contact_phone = ?
                WHERE id = ?;
            """, (code, name, city, contact_email, contact_phone, college_id))

            log_audit(
                conn, user_type="master", user_id=master["id"], user_name=master["full_name"],
                action="COLLEGE_UPDATED", target_entity="colleges", target_id=str(college_id),
                details=f"Updated college details for {name} ({code})", ip_address=request.remote or ""
            )
        return web.json_response({"success": True, "message": f"College '{name}' updated successfully."})
    finally:
        conn.close()

@master_routes.delete("/api/master/colleges/{id}")
async def master_delete_college(request: web.Request):
    master = await require_master(request)
    college_id = int(request.match_info["id"])

    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM students WHERE college_id = ?;", (college_id,))
            student_count = cursor.fetchone()[0]
            if student_count > 0:
                return web.json_response({
                    "error": f"Cannot delete college: {student_count} registered students are linked to this college. Remove or reassign students first."
                }, status=400)

            cursor.execute("DELETE FROM colleges WHERE id = ?;", (college_id,))
            log_audit(
                conn, user_type="master", user_id=master["id"], user_name=master["full_name"],
                action="COLLEGE_DELETED", target_entity="colleges", target_id=str(college_id),
                details=f"Deleted college ID {college_id}"
            )
        return web.json_response({"success": True, "message": "College deleted."})
    finally:
        conn.close()

# --- 3. STUDENT MANAGEMENT ---
@master_routes.get("/api/master/students")
async def master_list_students(request: web.Request):
    master = await require_master(request)
    search = request.query.get("search", "").strip()
    college_id = request.query.get("college_id")

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        query = """
            SELECT s.*, c.name as college_name, c.code as college_code,
                   (SELECT COUNT(*) FROM individual_registrations ir WHERE ir.student_id = s.id AND ir.status = 'confirmed') as ind_count,
                   (SELECT COUNT(*) FROM group_members gm JOIN group_registrations gr ON gm.group_registration_id = gr.id WHERE gm.student_id = s.id AND gr.status = 'confirmed') as grp_count,
                   (SELECT GROUP_CONCAT(gr.registration_code, ', ') FROM group_members gm JOIN group_registrations gr ON gm.group_registration_id = gr.id WHERE gm.student_id = s.id AND gr.status = 'confirmed') as group_team_codes
            FROM students s
            JOIN colleges c ON s.college_id = c.id
            WHERE s.status != 'deleted'
        """
        params = []
        if search:
            query += """ AND (
                UPPER(s.reg_no) LIKE ? OR
                UPPER(s.name) LIKE ? OR
                UPPER(s.email) LIKE ? OR
                s.phone LIKE ? OR
                EXISTS (
                    SELECT 1 FROM group_members gm
                    JOIN group_registrations gr ON gm.group_registration_id = gr.id
                    WHERE gm.student_id = s.id AND UPPER(gr.registration_code) LIKE ?
                )
            )"""
            pat = f"%{search.upper()}%"
            params.extend([pat, pat, pat, f"%{search}%", pat])
        if college_id:
            query += " AND s.college_id = ?"
            params.append(int(college_id))

        query += " ORDER BY s.id DESC LIMIT 200;"
        cursor.execute(query, params)
        students = [dict(r) for r in cursor.fetchall()]
        return web.json_response({"success": True, "students": students})
    finally:
        conn.close()

@master_routes.delete("/api/master/students/{id}")
async def master_delete_student(request: web.Request):
    """
    Deletes a student record (soft/hard deletion with audit log).
    Requirement: Never reuse registration numbers even after deletion!
    """
    master = await require_master(request)
    student_id = int(request.match_info["id"])

    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM students WHERE id = ?;", (student_id,))
            student = cursor.fetchone()
            if not student:
                return web.json_response({"error": "Student not found."}, status=404)

            # Mark student as deleted to preserve registration number sequence uniqueness permanently
            cursor.execute("UPDATE students SET status = 'deleted' WHERE id = ?;", (student_id,))

            # Invalidate any associated sessions
            cursor.execute("DELETE FROM user_sessions WHERE user_type = 'student' AND user_id = ?;", (student_id,))

            # Cancel registrations and update counts
            cursor.execute("UPDATE individual_registrations SET status = 'cancelled' WHERE student_id = ?;", (student_id,))

            log_audit(
                conn, user_type="master", user_id=master["id"], user_name=master["full_name"],
                action="STUDENT_DELETED", target_entity="students", target_id=student["reg_no"],
                details=f"Deleted student {student['name']} ({student['reg_no']}). Reg number will not be reused."
            )
        return web.json_response({"success": True, "message": f"Student {student['reg_no']} deleted successfully."})
    finally:
        conn.close()

@master_routes.get("/api/master/students/search")
async def master_search_students(request: web.Request):
    """
    Search students using Registration Number, Name, College Name, Phone Number, or Email.
    """
    master = await require_master(request)
    q = (request.query.get("q") or "").strip()
    reg_no = (request.query.get("reg_no") or "").strip()
    name = (request.query.get("name") or "").strip()
    college = (request.query.get("college") or "").strip()
    phone = (request.query.get("phone") or "").strip()
    email = (request.query.get("email") or "").strip()

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        query = """
            SELECT s.id, s.reg_no, s.name, s.phone, s.gender, s.college_id, s.email, s.status, s.created_at,
                   c.name as college_name, c.code as college_code, c.city as college_city,
                   (SELECT COUNT(*) FROM individual_registrations ir WHERE ir.student_id = s.id AND ir.status = 'confirmed') as ind_count,
                   (SELECT COUNT(*) FROM group_members gm JOIN group_registrations gr ON gm.group_registration_id = gr.id WHERE gm.student_id = s.id AND gr.status = 'confirmed') as grp_count,
                   (SELECT GROUP_CONCAT(gr.registration_code, ', ') FROM group_members gm JOIN group_registrations gr ON gm.group_registration_id = gr.id WHERE gm.student_id = s.id AND gr.status = 'confirmed') as group_team_codes
            FROM students s
            JOIN colleges c ON s.college_id = c.id
            WHERE s.status != 'deleted'
        """
        params = []

        if q:
            # Unified search query
            query += """ AND (
                UPPER(s.reg_no) LIKE ? OR
                UPPER(s.name) LIKE ? OR
                UPPER(c.name) LIKE ? OR
                UPPER(c.code) LIKE ? OR
                s.phone LIKE ? OR
                UPPER(s.email) LIKE ? OR
                EXISTS (
                    SELECT 1 FROM group_members gm
                    JOIN group_registrations gr ON gm.group_registration_id = gr.id
                    WHERE gm.student_id = s.id AND UPPER(gr.registration_code) LIKE ?
                )
            )"""
            pat = f"%{q.upper()}%"
            params.extend([pat, pat, pat, pat, f"%{q}%", pat, pat])
        else:
            # Field-specific searches
            if reg_no:
                query += " AND UPPER(s.reg_no) LIKE ?"
                params.append(f"%{reg_no.upper()}%")
            if name:
                query += " AND UPPER(s.name) LIKE ?"
                params.append(f"%{name.upper()}%")
            if college:
                query += " AND (UPPER(c.name) LIKE ? OR UPPER(c.code) LIKE ?)"
                params.extend([f"%{college.upper()}%", f"%{college.upper()}%"])
            if phone:
                query += " AND s.phone LIKE ?"
                params.append(f"%{phone}%")
            if email:
                query += " AND UPPER(s.email) LIKE ?"
                params.append(f"%{email.upper()}%")

        query += " ORDER BY s.id DESC LIMIT 100;"
        cursor.execute(query, params)
        students = [dict(r) for r in cursor.fetchall()]
        return web.json_response({"success": True, "students": students, "count": len(students)})
    finally:
        conn.close()

@master_routes.get("/api/master/students/{id}/details")
async def master_get_student_details(request: web.Request):
    """
    Returns complete student information: profile, registrations, and edit history.
    """
    master = await require_master(request)
    student_id = int(request.match_info["id"])

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT s.*, c.name as college_name, c.code as college_code, c.city as college_city
            FROM students s
            JOIN colleges c ON s.college_id = c.id
            WHERE s.id = ?;
        """, (student_id,))
        student = cursor.fetchone()
        if not student:
            return web.json_response({"error": "Student not found."}, status=404)

        # Individual registrations
        cursor.execute("""
            SELECT ir.id, ir.registration_code, ir.status, ir.created_at,
                   e.event_code, e.name as event_name, e.fest_category, e.event_date, e.event_time, e.venue, e.fee,
                   p.payment_code, p.payment_status, p.amount as payment_amount, p.screenshot_path,
                   q.qr_token, q.is_active as qr_active
            FROM individual_registrations ir
            JOIN events e ON ir.event_id = e.id
            LEFT JOIN payment_records p ON ir.payment_record_id = p.id
            LEFT JOIN qr_codes q ON ir.qr_code_id = q.id
            WHERE ir.student_id = ?
            ORDER BY ir.created_at DESC;
        """, (student_id,))
        ind_regs = [dict(r) for r in cursor.fetchall()]

        # Group registrations
        cursor.execute("""
            SELECT gm.role, gr.id, gr.registration_code, gr.team_name, gr.status, gr.created_at,
                   e.event_code, e.name as event_name, e.fest_category, e.event_date, e.event_time, e.venue, e.fee,
                   p.payment_code, p.payment_status, p.amount as payment_amount, p.screenshot_path,
                   q.qr_token, q.is_active as qr_active
            FROM group_members gm
            JOIN group_registrations gr ON gm.group_registration_id = gr.id
            JOIN events e ON gr.event_id = e.id
            LEFT JOIN payment_records p ON gr.payment_record_id = p.id
            LEFT JOIN qr_codes q ON gr.qr_code_id = q.id
            WHERE gm.student_id = ?
            ORDER BY gr.created_at DESC;
        """, (student_id,))
        grp_regs = [dict(r) for r in cursor.fetchall()]
        for g in grp_regs:
            g["team_code"] = g["registration_code"]
            cursor.execute("""
                SELECT s.name, s.reg_no, gm.role
                FROM group_members gm
                JOIN students s ON gm.student_id = s.id
                WHERE gm.group_registration_id = ?
                ORDER BY gm.role DESC, s.reg_no ASC;
            """, (g["id"],))
            g["team_members"] = [dict(m) for m in cursor.fetchall()]

        # Edit history
        cursor.execute("""
            SELECT * FROM student_edit_history
            WHERE student_id = ?
            ORDER BY modified_at DESC;
        """, (student_id,))
        edit_history = [dict(r) for r in cursor.fetchall()]

        return web.json_response({
            "success": True,
            "student": dict(student),
            "individual_registrations": ind_regs,
            "group_registrations": grp_regs,
            "edit_history": edit_history
        })
    finally:
        conn.close()

@master_routes.put("/api/master/students/{id}/edit")
async def master_edit_student_details(request: web.Request):
    """
    Master edits student registration details.
    Allows editing: Full Name, Phone Number, Gender, College Name (Dropdown), Email Address.
    Registration Number is strictly non-editable and permanent.
    Validates duplicates, handles college change repercussions, and logs audit trail.
    """
    master = await require_master(request)
    student_id = int(request.match_info["id"])
    data = await request.json()

    new_name = (data.get("name") or "").strip()
    new_phone = (data.get("phone") or "").strip()
    new_gender = (data.get("gender") or "").strip()
    new_college_id = data.get("college_id")
    new_email = (data.get("email") or "").strip().lower()

    # Protected field check: Registration Number must remain strictly non-editable
    req_reg_no = (data.get("reg_no") or "").strip().upper()

    # 1. Validation
    if not new_name or len(new_name) < 2:
        return web.json_response({"error": "Student Name is required (minimum 2 characters)."}, status=400)

    clean_phone = new_phone.replace(" ", "").replace("-", "")
    if not new_phone or not re.match(r"^\+?[0-9]{10,14}$", clean_phone):
        return web.json_response({"error": "A valid phone number (10 to 14 digits) is required."}, status=400)

    if new_gender not in ("Male", "Female", "Other"):
        return web.json_response({"error": "Gender must be Male, Female, or Other."}, status=400)

    if not new_college_id:
        return web.json_response({"error": "Please select a participating college."}, status=400)
    try:
        new_college_id = int(new_college_id)
    except (ValueError, TypeError):
        return web.json_response({"error": "Invalid college ID format."}, status=400)

    if new_email and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", new_email):
        return web.json_response({"error": "Please enter a valid email address."}, status=400)

    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            # Fetch existing student
            cursor.execute("""
                SELECT s.*, c.name as college_name 
                FROM students s 
                JOIN colleges c ON s.college_id = c.id 
                WHERE s.id = ?;
            """, (student_id,))
            student = cursor.fetchone()
            if not student:
                return web.json_response({"error": "Student not found."}, status=404)

            reg_no = student["reg_no"]

            # Strictly enforce non-editable registration number
            if req_reg_no and req_reg_no != reg_no:
                return web.json_response({
                    "error": f"Registration Number '{reg_no}' is permanent and strictly non-editable under all circumstances."
                }, status=400)

            # Check new college exists
            cursor.execute("SELECT id, name, code FROM colleges WHERE id = ?;", (new_college_id,))
            new_col = cursor.fetchone()
            if not new_col:
                return web.json_response({"error": "Selected college does not exist in the database."}, status=400)

            # Check duplicate email against OTHER active students (only if email is provided)
            if new_email:
                cursor.execute("""
                    SELECT id, reg_no, name FROM students 
                    WHERE email = ? AND id != ? AND status != 'deleted';
                """, (new_email, student_id))
                dup_email = cursor.fetchone()
                if dup_email:
                    return web.json_response({
                        "error": f"Email '{new_email}' is already registered to student {dup_email['name']} ({dup_email['reg_no']}). Duplicate email addresses are not permitted."
                    }, status=409)

            # Check duplicate phone against OTHER active students
            cursor.execute("""
                SELECT id, reg_no, name FROM students 
                WHERE phone = ? AND id != ? AND status != 'deleted';
            """, (new_phone, student_id))
            dup_phone = cursor.fetchone()
            if dup_phone:
                return web.json_response({
                    "error": f"Phone number '{new_phone}' is already registered to student {dup_phone['name']} ({dup_phone['reg_no']}). Duplicate phone numbers are not permitted."
                }, status=409)

            # Detect changed fields
            field_changes = []
            if student["name"] != new_name:
                field_changes.append(("Full Name", student["name"], new_name))
            if student["phone"] != new_phone:
                field_changes.append(("Phone Number", student["phone"], new_phone))
            if student["gender"] != new_gender:
                field_changes.append(("Gender", student["gender"], new_gender))
            if student["college_id"] != new_college_id:
                field_changes.append(("College", student["college_name"], new_col["name"]))
            if student["email"] != new_email:
                field_changes.append(("Email Address", student["email"], new_email))

            if not field_changes:
                return web.json_response({
                    "success": True,
                    "message": f"No modifications detected for student {reg_no}.",
                    "changes_count": 0
                })

            # College change handling
            college_warnings = []
            if student["college_id"] != new_college_id:
                # 1. Update individual event registrations college
                cursor.execute("""
                    UPDATE individual_registrations 
                    SET college_id = ? 
                    WHERE student_id = ?;
                """, (new_college_id, student_id))

                # 2. Check college event quota impacts for new college
                cursor.execute("""
                    SELECT e.name, e.event_code, COUNT(ir.id) as count_for_new_college
                    FROM individual_registrations ir
                    JOIN events e ON ir.event_id = e.id
                    WHERE ir.student_id = ? AND ir.status = 'confirmed'
                    GROUP BY e.id;
                """, (student_id,))
                transferred_events = cursor.fetchall()

                for tev in transferred_events:
                    cursor.execute("""
                        SELECT COUNT(*) FROM individual_registrations 
                        WHERE event_id = (SELECT id FROM events WHERE event_code = ?) 
                          AND college_id = ? AND status = 'confirmed';
                    """, (tev["event_code"], new_college_id))
                    tot_count = cursor.fetchone()[0]
                    max_limit = LIMITS.get("literary_per_college_per_event", 3)
                    if tot_count > max_limit:
                        college_warnings.append(
                            f"College event quota alert: {new_col['name']} now has {tot_count} participants for '{tev['name']}' (Limit: {max_limit})."
                        )

                # 3. Check group registration memberships
                cursor.execute("""
                    SELECT gr.team_name, e.name as event_name, c.name as team_college
                    FROM group_members gm
                    JOIN group_registrations gr ON gm.group_registration_id = gr.id
                    JOIN events e ON gr.event_id = e.id
                    JOIN colleges c ON gr.college_id = c.id
                    WHERE gm.student_id = ? AND gr.status = 'confirmed';
                """, (student_id,))
                grp_memberships = cursor.fetchall()
                for gm in grp_memberships:
                    college_warnings.append(
                        f"Group team note: Student is a registered member of team '{gm['team_name']}' ({gm['event_name']}) representing college '{gm['team_college']}'."
                    )

            # Update student record
            cursor.execute("""
                UPDATE students 
                SET name = ?, phone = ?, gender = ?, college_id = ?, email = ?
                WHERE id = ?;
            """, (new_name, new_phone, new_gender, new_college_id, new_email, student_id))

            # Record each changed field in student_edit_history
            master_user = master.get("username", "master")
            for field_name, prev_val, new_val in field_changes:
                cursor.execute("""
                    INSERT INTO student_edit_history 
                    (student_id, reg_no, field_changed, previous_value, updated_value, modified_by)
                    VALUES (?, ?, ?, ?, ?, ?);
                """, (student_id, reg_no, field_name, str(prev_val), str(new_val), master_user))

            # Log master audit entry
            changes_summary = "; ".join([f"{f}: '{p}' -> '{n}'" for f, p, n in field_changes])
            log_audit(
                conn, user_type="master", user_id=master["id"], user_name=master["full_name"],
                action="STUDENT_DETAILS_EDITED", target_entity="students", target_id=reg_no,
                details=f"Master updated student {reg_no}: {changes_summary}", ip_address=request.remote or ""
            )

        success_msg = f"STUDENT DETAILS UPDATED SUCCESSFULLY! Registration Number: {reg_no}"
        return web.json_response({
            "success": True,
            "message": success_msg,
            "reg_no": reg_no,
            "student_id": student_id,
            "changes": [
                {"field": f, "previous": p, "updated": n} for f, p, n in field_changes
            ],
            "college_warnings": college_warnings
        })
    finally:
        conn.close()

@master_routes.get("/api/master/students/{id}/edit-history")
async def master_get_single_student_edit_history(request: web.Request):
    """
    Returns field change history for a specific student.
    """
    master = await require_master(request)
    student_id = int(request.match_info["id"])

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM student_edit_history 
            WHERE student_id = ? 
            ORDER BY modified_at DESC;
        """, (student_id,))
        records = [dict(r) for r in cursor.fetchall()]
        return web.json_response({"success": True, "history": records})
    finally:
        conn.close()

@master_routes.get("/api/master/students/edit-history")
async def master_get_all_student_edit_history(request: web.Request):
    """
    Returns global audit history of student edits across all students.
    """
    master = await require_master(request)
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT seh.*, s.name as current_student_name
            FROM student_edit_history seh
            LEFT JOIN students s ON seh.student_id = s.id
            ORDER BY seh.modified_at DESC
            LIMIT 200;
        """)
        records = [dict(r) for r in cursor.fetchall()]
        return web.json_response({"success": True, "history": records})
    finally:
        conn.close()

# --- 4. ADMIN ACCOUNT MANAGEMENT ---
@master_routes.get("/api/master/admins")
async def master_list_admins(request: web.Request):
    master = await require_master(request)
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT a.id, a.username, a.full_name, a.role, a.is_active, a.college_id,
                   c.name as college_name, c.code as college_code, a.created_at
            FROM admin_users a
            LEFT JOIN colleges c ON a.college_id = c.id
            ORDER BY a.id ASC;
        """)
        admins = [dict(r) for r in cursor.fetchall()]
        return web.json_response({"success": True, "admins": admins})
    finally:
        conn.close()

@master_routes.post("/api/master/admins")
async def master_create_admin(request: web.Request):
    master = await require_master(request)
    data = await request.json()
    username = (data.get("username") or "").strip().lower()
    full_name = (data.get("full_name") or "").strip()
    password = data.get("password") or ""
    college_id_raw = data.get("college_id")

    if not username or not full_name or not password or not college_id_raw:
        return web.json_response({"error": "Username, Full Name, College, and Password are required."}, status=400)

    college_id = int(college_id_raw)
    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            col = cursor.execute("SELECT id, name, code FROM colleges WHERE id = ?;", (college_id,)).fetchone()
            if not col:
                return web.json_response({"error": "Selected college not found."}, status=404)

            cursor.execute("SELECT id FROM admin_users WHERE username = ?;", (username,))
            if cursor.fetchone():
                return web.json_response({"error": "Username already taken."}, status=409)

            pw_hash = hash_password(password)
            cursor.execute("""
                INSERT INTO admin_users (username, password_hash, full_name, role, college_id, is_active)
                VALUES (?, ?, ?, 'admin', ?, 1);
            """, (username, pw_hash, full_name, college_id))

            log_audit(
                conn, user_type="master", user_id=master["id"], user_name=master["full_name"],
                action="ADMIN_CREATED", target_entity="admin_users", target_id=username,
                details=f"Created College Portal admin '{full_name}' ({username}) for {col['name']} ({col['code']})"
            )
        return web.json_response({"success": True, "message": f"College Portal account '{username}' created for {col['code']}."})
    finally:
        conn.close()

@master_routes.put("/api/master/admins/{id}")
async def master_update_admin(request: web.Request):
    master = await require_master(request)
    admin_id = int(request.match_info["id"])
    data = await request.json()
    new_username = (data.get("username") or "").strip().lower()
    full_name = (data.get("full_name") or "").strip()
    password = data.get("password") or ""
    college_id_raw = data.get("college_id")

    if not full_name or not college_id_raw:
        return web.json_response({"error": "Full Name and Assigned College are required."}, status=400)

    college_id = int(college_id_raw)
    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id, username FROM admin_users WHERE id = ?;", (admin_id,))
            admin = cursor.fetchone()
            if not admin:
                return web.json_response({"error": "Admin user not found."}, status=404)

            col = cursor.execute("SELECT id, name, code FROM colleges WHERE id = ?;", (college_id,)).fetchone()
            if not col:
                return web.json_response({"error": "Selected college not found."}, status=404)

            final_username = new_username or admin["username"]
            if final_username != admin["username"]:
                dup = cursor.execute(
                    "SELECT id FROM admin_users WHERE username = ? AND id != ?;",
                    (final_username, admin_id)
                ).fetchone()
                if dup:
                    return web.json_response({"error": f"Username '{final_username}' is already taken."}, status=409)

            if password:
                cursor.execute(
                    "UPDATE admin_users SET username = ?, full_name = ?, college_id = ?, password_hash = ? WHERE id = ?;",
                    (final_username, full_name, college_id, hash_password(password), admin_id)
                )
            else:
                cursor.execute(
                    "UPDATE admin_users SET username = ?, full_name = ?, college_id = ? WHERE id = ?;",
                    (final_username, full_name, college_id, admin_id)
                )

            log_audit(
                conn, user_type="master", user_id=master["id"], user_name=master["full_name"],
                action="ADMIN_UPDATED", target_entity="admin_users", target_id=final_username,
                details=f"Updated College Portal admin {final_username} -> {full_name}, college={col['name']} ({col['code']})"
            )
        return web.json_response({"success": True, "message": "College Portal account updated."})
    finally:
        conn.close()


@master_routes.put("/api/master/admins/{id}/toggle")
async def master_toggle_admin_status(request: web.Request):
    master = await require_master(request)
    admin_id = int(request.match_info["id"])
    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("SELECT is_active, username FROM admin_users WHERE id = ?;", (admin_id,))
            user = cursor.fetchone()
            if not user:
                return web.json_response({"error": "Admin user not found."}, status=404)

            new_status = 0 if user["is_active"] else 1
            cursor.execute("UPDATE admin_users SET is_active = ? WHERE id = ?;", (new_status, admin_id))
            status_text = "activated" if new_status else "deactivated"

            log_audit(
                conn, user_type="master", user_id=master["id"], user_name=master["full_name"],
                action="ADMIN_STATUS_TOGGLED", target_entity="admin_users", target_id=user["username"],
                details=f"Admin account {user['username']} {status_text}"
            )
        return web.json_response({"success": True, "is_active": bool(new_status), "message": f"Admin account {status_text}."})
    finally:
        conn.close()

# --- 5. EVENT MANAGEMENT ---
@master_routes.post("/api/master/events")
async def master_create_event(request: web.Request):
    master = await require_master(request)
    data = await request.json()
    code = (data.get("event_code") or "").strip().upper()
    name = (data.get("name") or "").strip()
    fest_category = (data.get("fest_category") or "").strip()
    item_type = (data.get("item_type") or "").strip()
    description = (data.get("description") or "").strip()
    rules = (data.get("rules") or "").strip()
    instructions = (data.get("instructions") or "").strip()
    event_date = data.get("event_date") or "2026-11-20"
    event_time = data.get("event_time") or "10:00 AM"
    venue = (data.get("venue") or "").strip()
    fee = float(data.get("fee") or 0.0)
    max_team_size = int(data.get("max_team_size") or (1 if item_type == "individual" else 8))
    registration_status = data.get("registration_status") or "open"

    if not code or not name or not venue:
        return web.json_response({"error": "Event code, name, and venue are required."}, status=400)
    if fest_category not in ("literary", "arts"):
        return web.json_response({"error": "Fest category must be 'literary' or 'arts'."}, status=400)
    if item_type not in ("individual", "group"):
        return web.json_response({"error": "Item type must be 'individual' or 'group'."}, status=400)

    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM events WHERE event_code = ?;", (code,))
            if cursor.fetchone():
                return web.json_response({"error": f"Event with code '{code}' already exists."}, status=409)

            cursor.execute("""
                INSERT INTO events 
                (event_code, name, fest_category, item_type, description, rules, instructions, 
                 event_date, event_time, venue, fee, max_team_size, registration_status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """, (code, name, fest_category, item_type, description, rules, instructions,
                  event_date, event_time, venue, fee, max_team_size, registration_status))
            event_id = cursor.lastrowid

            log_audit(
                conn, user_type="master", user_id=master["id"], user_name=master["full_name"],
                action="EVENT_CREATED", target_entity="events", target_id=code,
                details=f"Created event '{name}' ({code})"
            )
        return web.json_response({"success": True, "message": f"Event '{name}' created.", "event_id": event_id})
    finally:
        conn.close()

@master_routes.put("/api/master/events/{id}")
async def master_update_event(request: web.Request):
    master = await require_master(request)
    event_id = int(request.match_info["id"])
    data = await request.json()

    code = (data.get("event_code") or "").strip().upper()
    name = (data.get("name") or "").strip()
    fest_category = (data.get("fest_category") or "").strip()
    item_type = (data.get("item_type") or "").strip()
    event_date = (data.get("event_date") or "").strip()
    event_time = (data.get("event_time") or "").strip()
    venue = (data.get("venue") or "").strip()
    registration_status = (data.get("registration_status") or "open").strip().lower()

    if not name or not venue or not event_date or not event_time:
        return web.json_response({"error": "Event name, date, time, and venue are required."}, status=400)
    if fest_category and fest_category not in ("literary", "arts"):
        return web.json_response({"error": "Fest category must be 'literary' or 'arts'."}, status=400)
    if item_type and item_type not in ("individual", "group"):
        return web.json_response({"error": "Item type must be 'individual' or 'group'."}, status=400)
    if registration_status not in ("open", "closed", "upcoming"):
        return web.json_response({"error": "Registration status must be 'open', 'closed', or 'upcoming'."}, status=400)

    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM events WHERE id = ?;", (event_id,))
            existing = cursor.fetchone()
            if not existing:
                return web.json_response({"error": "Event not found."}, status=404)

            final_code = code or existing["event_code"]
            if final_code != existing["event_code"]:
                cursor.execute("SELECT id FROM events WHERE event_code = ? AND id != ?;", (final_code, event_id))
                if cursor.fetchone():
                    return web.json_response({"error": f"Another event with code '{final_code}' already exists."}, status=409)

            cursor.execute("""
                UPDATE events 
                SET event_code = ?, name = ?, fest_category = ?, item_type = ?,
                    description = ?, rules = ?, instructions = ?,
                    event_date = ?, event_time = ?, venue = ?, fee = ?, 
                    max_team_size = ?, registration_status = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?;
            """, (
                final_code,
                name,
                fest_category or existing["fest_category"],
                item_type or existing["item_type"],
                (data.get("description") or "").strip(),
                (data.get("rules") or "").strip(),
                (data.get("instructions") or "").strip(),
                event_date,
                event_time,
                venue,
                float(data.get("fee") or 0.0),
                int(data.get("max_team_size") or 1),
                registration_status,
                event_id
            ))
            log_audit(
                conn, user_type="master", user_id=master["id"], user_name=master["full_name"],
                action="EVENT_UPDATED", target_entity="events", target_id=final_code,
                details=f"Updated event '{name}' ({final_code}) - venue: {venue}, date: {event_date}, status: {registration_status}",
                ip_address=request.remote or ""
            )
        return web.json_response({"success": True, "message": f"Event '{name}' updated successfully."})
    finally:
        conn.close()


@master_routes.put("/api/master/events/{id}/status")
async def master_toggle_event_status(request: web.Request):
    master = await require_master(request)
    event_id = int(request.match_info["id"])
    data = await request.json()
    desired = (data.get("registration_status") or "").strip().lower()

    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id, name, event_code, registration_status FROM events WHERE id = ?;", (event_id,))
            ev = cursor.fetchone()
            if not ev:
                return web.json_response({"error": "Event not found."}, status=404)

            if desired not in ("open", "closed", "upcoming"):
                desired = "closed" if ev["registration_status"] == "open" else "open"

            cursor.execute(
                "UPDATE events SET registration_status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?;",
                (desired, event_id)
            )
            log_audit(
                conn, user_type="master", user_id=master["id"], user_name=master["full_name"],
                action="EVENT_REGISTRATION_STATUS_CHANGED", target_entity="events", target_id=ev["event_code"],
                details=f"Changed registration status of '{ev['name']}' from {ev['registration_status']} to {desired}",
                ip_address=request.remote or ""
            )
        return web.json_response({
            "success": True,
            "registration_status": desired,
            "message": f"Event '{ev['name']}' registration is now {desired.upper()}."
        })
    finally:
        conn.close()


@master_routes.post("/api/master/events/bulk-status")
async def master_bulk_event_status(request: web.Request):
    master = await require_master(request)
    data = await request.json()
    desired = (data.get("registration_status") or "").strip().lower()
    if desired not in ("open", "closed", "upcoming"):
        return web.json_response({"error": "Status must be 'open', 'closed', or 'upcoming'."}, status=400)

    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE events SET registration_status = ?, updated_at = CURRENT_TIMESTAMP;",
                (desired,)
            )
            count = cursor.rowcount
            log_audit(
                conn, user_type="master", user_id=master["id"], user_name=master["full_name"],
                action="ALL_EVENTS_REGISTRATION_STATUS_CHANGED", target_entity="events", target_id="ALL",
                details=f"Set registration status for all {count} events to {desired.upper()}",
                ip_address=request.remote or ""
            )
        return web.json_response({
            "success": True,
            "message": f"All {count} events set to {desired.upper()}."
        })
    finally:
        conn.close()

@master_routes.delete("/api/master/events/{id}")
async def master_delete_event(request: web.Request):
    master = await require_master(request)
    event_id = int(request.match_info["id"])

    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("SELECT name, event_code FROM events WHERE id = ?;", (event_id,))
            ev = cursor.fetchone()
            if not ev:
                return web.json_response({"error": "Event not found."}, status=404)

            # Check if any results or registrations exist
            cursor.execute("SELECT COUNT(*) FROM individual_registrations WHERE event_id = ?;", (event_id,))
            ind_count = cursor.fetchone()[0]
            cursor.execute("SELECT COUNT(*) FROM group_registrations WHERE event_id = ?;", (event_id,))
            grp_count = cursor.fetchone()[0]

            if ind_count > 0 or grp_count > 0:
                return web.json_response({
                    "error": f"Cannot delete event: {ind_count + grp_count} active registrations exist. Please cancel/reverse registrations first or close registration."
                }, status=400)

            cursor.execute("DELETE FROM events WHERE id = ?;", (event_id,))
            log_audit(
                conn, user_type="master", user_id=master["id"], user_name=master["full_name"],
                action="EVENT_DELETED", target_entity="events", target_id=ev["event_code"],
                details=f"Deleted event '{ev['name']}' ({ev['event_code']})"
            )
        return web.json_response({"success": True, "message": "Event deleted successfully."})
    finally:
        conn.close()

# --- 6. PAYMENT CONFIGURATION & QR MANAGEMENT ---
@master_routes.get("/api/master/payment-qr/active")
async def master_get_active_payment_qr(request: web.Request):
    """
    Returns the currently active GPay / UPI payment QR code details.
    """
    master = await require_master(request)
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM payment_qr_history 
            WHERE is_active = 1 
            ORDER BY id DESC LIMIT 1;
        """)
        row = cursor.fetchone()
        if not row:
            # Fallback to festival settings
            cursor.execute("SELECT * FROM festival_settings WHERE id = 1;")
            fest = cursor.fetchone()
            active_qr = {
                "id": 0,
                "version_number": "v1.0",
                "image_path": fest["official_qr_image"] if fest else "/static/images/default_qr.svg",
                "filename": "default_qr.svg",
                "upi_id": fest["upi_id"] if fest else "meliora.artsfest@csmbank",
                "uploaded_by": "System Master",
                "upload_date": fest["updated_at"] if fest else "2026-11-01 00:00:00",
                "activation_date": fest["updated_at"] if fest else "2026-11-01 00:00:00",
                "is_active": 1,
                "notes": "Default System QR"
            }
        else:
            active_qr = dict(row)

        return web.json_response({"success": True, "active_qr": active_qr})
    finally:
        conn.close()

@master_routes.get("/api/master/payment-qr/history")
async def master_get_payment_qr_history(request: web.Request):
    """
    Returns the full history of uploaded payment QR codes.
    """
    master = await require_master(request)
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM payment_qr_history ORDER BY id DESC;")
        records = [dict(r) for r in cursor.fetchall()]
        return web.json_response({"success": True, "history": records})
    finally:
        conn.close()

@master_routes.post("/api/master/payment-qr/upload")
async def master_upload_payment_qr(request: web.Request):
    """
    Handles payment QR upload by the master.
    Validates format (PNG, JPG, JPEG, WEBP) and file size (<= 5MB).
    Saves file and returns a draft preview before activation.
    """
    master = await require_master(request)

    reader = await request.multipart()
    qr_bytes = None
    original_filename = None
    upi_id = ""
    notes = ""

    while True:
        part = await reader.next()
        if part is None:
            break
        if part.name == "qr_image":
            original_filename = part.filename or "uploaded_qr.png"
            qr_bytes = await part.read()
        elif part.name == "upi_id":
            upi_id = (await part.text()).strip()
        elif part.name == "notes":
            notes = (await part.text()).strip()

    if not qr_bytes or len(qr_bytes) == 0:
        return web.json_response({"error": "No QR image file was uploaded."}, status=400)

    if len(qr_bytes) > MAX_FILE_SIZE:
        return web.json_response({
            "error": f"File size exceeds the 5MB limit ({round(len(qr_bytes)/(1024*1024), 2)} MB uploaded)."
        }, status=400)

    # Validate image format and integrity
    try:
        img_format = detect_image_format(qr_bytes)
        if img_format not in ("png", "jpeg", "jpg", "webp"):
            return web.json_response({
                "error": f"Unsupported file format '{img_format.upper()}'. Supported image formats are PNG, JPG, JPEG, and WEBP."
            }, status=400)
    except Exception as e:
        return web.json_response({"error": f"Corrupted or invalid image file: {str(e)}"}, status=400)

    # Determine next version number
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT version_number FROM payment_qr_history ORDER BY id DESC LIMIT 1;")
        last_row = cursor.fetchone()
        suggested_version = "v1.1"
        if last_row and last_row["version_number"]:
            v_str = last_row["version_number"].lstrip("vV")
            parts = v_str.split(".")
            try:
                major = int(parts[0])
                minor = int(parts[1]) if len(parts) > 1 else 0
                suggested_version = f"v{major}.{minor + 1}"
            except ValueError:
                suggested_version = f"v{len(cursor.fetchall()) + 1}.0"

        # If upi_id not provided, get default from settings
        if not upi_id:
            cursor.execute("SELECT upi_id FROM festival_settings WHERE id = 1;")
            fest = cursor.fetchone()
            upi_id = fest["upi_id"] if fest else "meliora.artsfest@csmbank"

        # Save draft image securely
        ext = f".{img_format}" if img_format != "jpeg" else ".jpg"
        unique_token = secrets.token_hex(4)
        saved_filename = f"PAY_QR_{suggested_version}_{unique_token}{ext}"
        target_path = PAYMENT_QR_UPLOADS_DIR / saved_filename
        with open(target_path, "wb") as f:
            f.write(qr_bytes)

        preview_url = f"/uploads/payment_qrs/{saved_filename}"

        return web.json_response({
            "success": True,
            "message": "QR Image successfully uploaded and verified. Review preview before activating.",
            "preview": {
                "preview_url": preview_url,
                "temp_filename": saved_filename,
                "original_filename": original_filename,
                "suggested_version": suggested_version,
                "upi_id": upi_id,
                "notes": notes,
                "file_size_kb": round(len(qr_bytes) / 1024, 1),
                "format": img_format.upper()
            }
        })
    finally:
        conn.close()

@master_routes.post("/api/master/payment-qr/activate")
async def master_activate_payment_qr(request: web.Request):
    """
    Activates a newly uploaded or existing payment QR code.
    Ensures only ONE payment QR is active at any time.
    Immediately updates festival settings and logs immutable audit trail.
    """
    master = await require_master(request)
    data = await request.json()

    qr_id = data.get("qr_id")
    temp_filename = data.get("temp_filename")
    version_number = (data.get("version_number") or "").strip()
    upi_id = (data.get("upi_id") or "").strip()
    notes = (data.get("notes") or "").strip()

    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()

            # 1. Deactivate currently active QR code(s)
            cursor.execute("UPDATE payment_qr_history SET is_active = 0 WHERE is_active = 1;")

            activated_image_path = ""
            activated_version = ""
            activated_upi = ""

            if qr_id:
                # Activating from existing history record
                cursor.execute("SELECT * FROM payment_qr_history WHERE id = ?;", (int(qr_id),))
                existing = cursor.fetchone()
                if not existing:
                    return web.json_response({"error": "Payment QR record not found in history."}, status=404)

                cursor.execute("""
                    UPDATE payment_qr_history 
                    SET is_active = 1, activation_date = CURRENT_TIMESTAMP 
                    WHERE id = ?;
                """, (int(qr_id),))

                activated_image_path = existing["image_path"]
                activated_version = existing["version_number"]
                activated_upi = existing["upi_id"] or "meliora.artsfest@csmbank"
                record_id = existing["id"]

            else:
                # Activating freshly uploaded QR
                if not temp_filename:
                    return web.json_response({"error": "Missing uploaded QR image reference."}, status=400)

                if not version_number:
                    version_number = "v2.0"
                if not upi_id:
                    cursor.execute("SELECT upi_id FROM festival_settings WHERE id = 1;")
                    fest = cursor.fetchone()
                    upi_id = fest["upi_id"] if fest else "meliora.artsfest@csmbank"

                image_path = f"/uploads/payment_qrs/{temp_filename}"
                cursor.execute("""
                    INSERT INTO payment_qr_history 
                    (version_number, image_path, filename, upi_id, uploaded_by, upload_date, activation_date, is_active, notes)
                    VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 1, ?);
                """, (version_number, image_path, temp_filename, upi_id, master["full_name"], notes or "Newly activated official payment QR"))
                record_id = cursor.lastrowid

                activated_image_path = image_path
                activated_version = version_number
                activated_upi = upi_id

            # 2. Update official festival settings with active QR
            cursor.execute("""
                UPDATE festival_settings 
                SET official_qr_image = ?, upi_id = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = 1;
            """, (activated_image_path, activated_upi))

            # 3. Log master audit trail
            log_audit(
                conn, user_type="master", user_id=master["id"], user_name=master["full_name"],
                action="PAYMENT_QR_ACTIVATED", target_entity="payment_qr_history", target_id=str(record_id),
                details=f"Master activated Payment QR {activated_version} ({activated_image_path}, UPI: {activated_upi})",
                ip_address=request.remote or ""
            )

        return web.json_response({
            "success": True,
            "message": f"Payment QR Code '{activated_version}' activated successfully! All student payment pages now display this QR.",
            "active_qr": {
                "id": record_id,
                "version_number": activated_version,
                "image_path": activated_image_path,
                "upi_id": activated_upi,
                "activation_date": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }
        })
    finally:
        conn.close()

@master_routes.get("/api/payment/active-qr")
async def get_public_active_payment_qr(request: web.Request):
    """
    Public / Student endpoint: Retrieves the currently active payment QR and version.
    Used by student payment modal to ensure students see the latest QR and detect version changes.
    """
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM payment_qr_history 
            WHERE is_active = 1 
            ORDER BY id DESC LIMIT 1;
        """)
        row = cursor.fetchone()
        if not row:
            cursor.execute("SELECT * FROM festival_settings WHERE id = 1;")
            fest = cursor.fetchone()
            return web.json_response({
                "success": True,
                "version_number": "v1.0",
                "image_path": fest["official_qr_image"] if fest else "/static/images/default_qr.svg",
                "upi_id": fest["upi_id"] if fest else "meliora.artsfest@csmbank",
                "activation_date": fest["updated_at"] if fest else ""
            })

        return web.json_response({
            "success": True,
            "version_number": row["version_number"],
            "image_path": row["image_path"],
            "upi_id": row["upi_id"],
            "activation_date": row["activation_date"]
        })
    finally:
        conn.close()

# --- 6. PAYMENT CONFIGURATION ---
@master_routes.get("/api/master/payment-config")
async def master_get_payment_config(request: web.Request):
    master = await require_master(request)
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM festival_settings WHERE id = 1;")
        settings = dict(cursor.fetchone() or {})
        return web.json_response({"success": True, "settings": settings})
    finally:
        conn.close()

@master_routes.post("/api/master/payment-config")
async def master_update_payment_config(request: web.Request):
    master = await require_master(request)
    data = await request.json()
    upi_id = data.get("upi_id", "").strip()
    account_name = data.get("account_name", "").strip()
    bank_name = data.get("bank_name", "").strip()
    account_number = data.get("account_number", "").strip()
    ifsc_code = data.get("ifsc_code", "").strip()
    payment_instructions = data.get("payment_instructions", "").strip()
    official_qr_image = data.get("official_qr_image", "/static/images/default_qr.svg").strip()

    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE festival_settings 
                SET upi_id = ?, account_name = ?, bank_name = ?, account_number = ?, 
                    ifsc_code = ?, payment_instructions = ?, official_qr_image = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = 1;
            """, (upi_id, account_name, bank_name, account_number, ifsc_code, payment_instructions, official_qr_image))

            log_audit(
                conn, user_type="master", user_id=master["id"], user_name=master["full_name"],
                action="PAYMENT_CONFIG_UPDATED", target_entity="festival_settings", target_id="1",
                details=f"Updated UPI ({upi_id}) and payment instructions."
            )
        return web.json_response({"success": True, "message": "Payment configuration updated."})
    finally:
        conn.close()

# --- 7. PAYMENT SCREENSHOT INSPECTION & REVERSALS ---
@master_routes.get("/api/master/payments")
async def master_list_payments(request: web.Request):
    """
    Lists all payment records with screenshot paths, student/team info, and reversal actions.
    """
    master = await require_master(request)
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT 
                p.*,
                CASE 
                    WHEN p.registration_type = 'individual' THEN s.name 
                    ELSE gr.team_name 
                END as participant_name,
                CASE 
                    WHEN p.registration_type = 'individual' THEN s.reg_no 
                    ELSE gr.registration_code 
                END as reg_no,
                gr.registration_code as team_code,
                CASE 
                    WHEN p.registration_type = 'individual' THEN c_ind.name 
                    ELSE c_grp.name 
                END as college_name,
                e.name as event_name,
                e.event_code
            FROM payment_records p
            LEFT JOIN individual_registrations ir ON p.registration_type = 'individual' AND p.registration_id = ir.id
            LEFT JOIN students s ON ir.student_id = s.id
            LEFT JOIN colleges c_ind ON ir.college_id = c_ind.id
            LEFT JOIN group_registrations gr ON p.registration_type = 'group' AND p.registration_id = gr.id
            LEFT JOIN students s_lead ON gr.leader_student_id = s_lead.id
            LEFT JOIN colleges c_grp ON gr.college_id = c_grp.id
            LEFT JOIN events e ON (ir.event_id = e.id OR gr.event_id = e.id)
            ORDER BY p.payment_date DESC;
        """)
        payments = [dict(r) for r in cursor.fetchall()]
        for pay in payments:
            if pay.get("registration_type") == "group" and pay.get("registration_id"):
                cursor.execute("""
                    SELECT s.reg_no, s.name, gm.role
                    FROM group_members gm
                    JOIN students s ON gm.student_id = s.id
                    WHERE gm.group_registration_id = ?
                    ORDER BY gm.role DESC, s.reg_no ASC;
                """, (pay["registration_id"],))
                members = [dict(m) for m in cursor.fetchall()]
                pay["member_reg_nos"] = ", ".join(m["reg_no"] for m in members)
        return web.json_response({"success": True, "payments": payments})
    finally:
        conn.close()

@master_routes.post("/api/master/payments/{id}/reverse")
async def master_reverse_payment(request: web.Request):
    """
    Master reverses a payment and its associated event registration with an audit log reason.
    Invalidates admission QR code and frees participation quotas.
    """
    master = await require_master(request)
    payment_id = int(request.match_info["id"])
    data = await request.json()
    reversal_reason = (data.get("reversal_reason") or "Payment screenshot deemed invalid or transaction not credited.").strip()

    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM payment_records WHERE id = ?;", (payment_id,))
            payment = cursor.fetchone()
            if not payment:
                return web.json_response({"error": "Payment record not found."}, status=404)

            reg_type = payment["registration_type"]
            reg_id = payment["registration_id"]

            # Update payment record status
            cursor.execute("""
                UPDATE payment_records 
                SET payment_status = 'reversed', reversal_reason = ?, reversed_by = ?, reversed_at = CURRENT_TIMESTAMP
                WHERE id = ?;
            """, (reversal_reason, master["full_name"], payment_id))

            # Update registration status and deactivate QR
            if reg_type == "individual":
                cursor.execute("UPDATE individual_registrations SET status = 'reversed' WHERE id = ?;", (reg_id,))
                cursor.execute("UPDATE qr_codes SET is_active = 0 WHERE registration_type = 'individual' AND registration_id = ?;", (reg_id,))
            else:
                cursor.execute("UPDATE group_registrations SET status = 'reversed' WHERE id = ?;", (reg_id,))
                cursor.execute("UPDATE qr_codes SET is_active = 0 WHERE registration_type = 'group' AND registration_id = ?;", (reg_id,))

            # Log audit
            log_audit(
                conn, user_type="master", user_id=master["id"], user_name=master["full_name"],
                action="PAYMENT_REGISTRATION_REVERSED", target_entity="payment_records", target_id=str(payment_id),
                details=f"Reversed {reg_type} registration ID {reg_id}. Reason: {reversal_reason}"
            )
        return web.json_response({
            "success": True,
            "message": f"Payment {payment['payment_code']} and registration reversed successfully."
        })
    finally:
        conn.close()

# --- 8. RESULT PUBLISHING ENGINE ---
@master_routes.get("/api/master/events/{event_id}/results-editor")
async def master_get_event_results_editor(request: web.Request):
    """
    Returns participants/teams grouped by college for the result publisher UI.
    Includes any existing saved draft or published results.
    """
    master = await require_master(request)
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
            cursor.execute("""
                SELECT 
                    ir.id as registration_id,
                    s.id as student_id,
                    s.name as participant_name,
                    s.reg_no,
                    s.gender,
                    c.id as college_id,
                    c.name as college_name,
                    c.code as college_code,
                    r.id as result_id,
                    COALESCE(r.grade, 'None') as grade,
                    COALESCE(r.position, 'None') as position,
                    COALESCE(r.points, 0) as points,
                    COALESCE(r.status, 'draft') as result_status
                FROM individual_registrations ir
                JOIN students s ON ir.student_id = s.id
                JOIN colleges c ON ir.college_id = c.id
                LEFT JOIN results r ON r.event_id = ? AND r.registration_type = 'individual' AND r.registration_id = ir.id
                WHERE ir.event_id = ? AND ir.status = 'confirmed'
                ORDER BY c.name ASC, s.name ASC;
            """, (event_id, event_id))
            entries = [dict(r) for r in cursor.fetchall()]
        else:
            cursor.execute("""
                SELECT 
                    gr.id as registration_id,
                    gr.team_name as participant_name,
                    gr.registration_code as reg_no,
                    c.id as college_id,
                    c.name as college_name,
                    c.code as college_code,
                    r.id as result_id,
                    COALESCE(r.grade, 'None') as grade,
                    COALESCE(r.position, 'None') as position,
                    COALESCE(r.points, 0) as points,
                    COALESCE(r.status, 'draft') as result_status
                FROM group_registrations gr
                JOIN colleges c ON gr.college_id = c.id
                LEFT JOIN results r ON r.event_id = ? AND r.registration_type = 'group' AND r.registration_id = gr.id
                WHERE gr.event_id = ? AND gr.status = 'confirmed'
                ORDER BY c.name ASC, gr.team_name ASC;
            """, (event_id, event_id))
            entries = [dict(r) for r in cursor.fetchall()]

            # Attach team members
            for t in entries:
                cursor.execute("""
                    SELECT s.name, s.reg_no, gm.role 
                    FROM group_members gm
                    JOIN students s ON gm.student_id = s.id
                    WHERE gm.group_registration_id = ?
                    ORDER BY gm.role DESC, s.name ASC;
                """, (t["registration_id"],))
                t["members"] = [dict(m) for m in cursor.fetchall()]

        # Check overall publish state for this event
        cursor.execute("SELECT COUNT(*) FROM results WHERE event_id = ? AND status = 'published';", (event_id,))
        published_count = cursor.fetchone()[0]

        return web.json_response({
            "success": True,
            "event": event_dict,
            "is_published": (published_count > 0),
            "entries": entries
        })
    finally:
        conn.close()

@master_routes.post("/api/master/events/{event_id}/save-results")
async def master_save_event_results(request: web.Request):
    """
    Saves draft or publishes results for an event.
    Enforces maximum of ONE First, ONE Second, and ONE Third Prize per event!
    Calculates points based on active scoring config and updates leaderboards immediately.
    """
    master = await require_master(request)
    event_id = int(request.match_info["event_id"])
    data = await request.json()
    action = data.get("action", "draft")  # 'draft', 'publish', 'unpublish'
    allocations = data.get("allocations", [])  # list of {registration_id, student_id, college_id, grade, position}

    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM events WHERE id = ?;", (event_id,))
            event = cursor.fetchone()
            if not event:
                return web.json_response({"error": "Event not found."}, status=404)

            reg_type = "individual" if event["item_type"] == "individual" else "group"
            scoring_config = get_active_scoring_config(conn)

            if action == "unpublish":
                cursor.execute("UPDATE results SET status = 'draft' WHERE event_id = ?;", (event_id,))
                recalculate_all_result_points(conn)
                log_audit(
                    conn, user_type="master", user_id=master["id"], user_name=master["full_name"],
                    action="RESULTS_UNPUBLISHED", target_entity="results", target_id=str(event_id),
                    details=f"Unpublished results for event '{event['name']}'"
                )
                return web.json_response({"success": True, "message": "Results unpublished and returned to draft status."})

            # Validate Prize Uniqueness: Max ONE First, ONE Second, ONE Third
            prizes_awarded = {"First": 0, "Second": 0, "Third": 0}
            for alloc in allocations:
                pos = alloc.get("position", "None")
                if pos in prizes_awarded:
                    prizes_awarded[pos] += 1
                    if prizes_awarded[pos] > 1:
                        return web.json_response({
                            "error": f"DUPLICATE PRIZE ALLOCATION: Only ONE {pos} Prize is allowed for '{event['name']}'."
                        }, status=400)

            # Upsert results
            new_status = "published" if action == "publish" else "draft"
            pub_time = datetime.now().isoformat() if action == "publish" else None

            for alloc in allocations:
                reg_id = int(alloc["registration_id"])
                cid = int(alloc["college_id"])
                sid = int(alloc["student_id"]) if alloc.get("student_id") else None
                grade = alloc.get("grade", "None")
                pos = alloc.get("position", "None")

                points = compute_points_for_result(grade, pos, scoring_config, registration_type=reg_type)

                # Check if existing result record
                cursor.execute("""
                    SELECT id FROM results 
                    WHERE event_id = ? AND registration_type = ? AND registration_id = ?;
                """, (event_id, reg_type, reg_id))
                existing = cursor.fetchone()

                if existing:
                    cursor.execute("""
                        UPDATE results 
                        SET grade = ?, position = ?, points = ?, status = ?, 
                            published_at = COALESCE(?, published_at), updated_at = CURRENT_TIMESTAMP
                        WHERE id = ?;
                    """, (grade, pos, points, new_status, pub_time, existing["id"]))
                else:
                    cursor.execute("""
                        INSERT INTO results 
                        (event_id, registration_type, registration_id, student_id, college_id, grade, position, points, status, published_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """, (event_id, reg_type, reg_id, sid, cid, grade, pos, points, new_status, pub_time))

            log_audit(
                conn, user_type="master", user_id=master["id"], user_name=master["full_name"],
                action=f"RESULTS_{action.upper()}ED", target_entity="results", target_id=str(event_id),
                details=f"{action.capitalize()}ed results for '{event['name']}'. Allocations: {len(allocations)}"
            )

        return web.json_response({
            "success": True,
            "message": f"Results for '{event['name']}' {new_status} successfully!"
        })
    finally:
        conn.close()

# --- 9. SCORING CONFIGURATION ---
@master_routes.get("/api/master/scoring")
async def master_get_scoring(request: web.Request):
    master = await require_master(request)
    conn = get_db_connection()
    try:
        config = get_active_scoring_config(conn)
        return web.json_response({"success": True, "config": config})
    finally:
        conn.close()

@master_routes.post("/api/master/scoring")
async def master_update_scoring(request: web.Request):
    """
    Updates scoring values and automatically recalculates all leaderboards and published result points.
    Never hardcoded!
    """
    master = await require_master(request)
    data = await request.json()

    first_pts = float(data.get("first_prize_points", 10))
    second_pts = float(data.get("second_prize_points", 6))
    third_pts = float(data.get("third_prize_points", 4))
    grp_first_pts = float(data.get("group_first_prize_points", first_pts))
    grp_second_pts = float(data.get("group_second_prize_points", second_pts))
    grp_third_pts = float(data.get("group_third_prize_points", third_pts))
    grade_a_pts = float(data.get("grade_a_points", 5))
    grade_b_pts = float(data.get("grade_b_points", 3))
    grade_c_pts = float(data.get("grade_c_points", 1))
    grade_d_pts = float(data.get("grade_d_points", 0))
    cumulative = 1 if data.get("cumulative_grade_points") else 0

    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE scoring_configurations 
                SET first_prize_points = ?, second_prize_points = ?, third_prize_points = ?,
                    group_first_prize_points = ?, group_second_prize_points = ?, group_third_prize_points = ?,
                    grade_a_points = ?, grade_b_points = ?, grade_c_points = ?, grade_d_points = ?,
                    cumulative_grade_points = ?, updated_by = ?, updated_at = CURRENT_TIMESTAMP
                WHERE config_key = 'default';
            """, (
                first_pts, second_pts, third_pts,
                grp_first_pts, grp_second_pts, grp_third_pts,
                grade_a_pts, grade_b_pts, grade_c_pts, grade_d_pts,
                cumulative, master["full_name"],
            ))

            # Recalculate stored points for all results
            recalculate_all_result_points(conn)

            log_audit(
                conn, user_type="master", user_id=master["id"], user_name=master["full_name"],
                action="SCORING_CONFIG_UPDATED", target_entity="scoring_configurations", target_id="default",
                details=(
                    f"Single(1st={first_pts}, 2nd={second_pts}, 3rd={third_pts}) | "
                    f"Group(1st={grp_first_pts}, 2nd={grp_second_pts}, 3rd={grp_third_pts}) | "
                    f"Grades(A={grade_a_pts}, B={grade_b_pts}, C={grade_c_pts}, D={grade_d_pts}) | "
                    f"Cumulative={bool(cumulative)}. All leaderboards recalculated."
                )
            )

        return web.json_response({
            "success": True,
            "message": "Scoring configuration updated. All leaderboards recalculated successfully."
        })
    finally:
        conn.close()

# --- 10. SUPPORT CONTACTS MANAGEMENT ---
@master_routes.get("/api/master/support-contacts")
async def master_list_support(request: web.Request):
    master = await require_master(request)
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM support_contacts ORDER BY display_order ASC;")
        return web.json_response({"success": True, "contacts": [dict(r) for r in cursor.fetchall()]})
    finally:
        conn.close()

@master_routes.post("/api/master/support-contacts")
async def master_create_support(request: web.Request):
    master = await require_master(request)
    data = await request.json()
    name = (data.get("name") or "").strip()
    role = (data.get("role") or "").strip()
    phone = (data.get("phone") or "").strip()
    email = (data.get("email") or "").strip()
    hours = (data.get("available_hours") or "").strip()
    display_order = int(data.get("display_order") or 1)

    if not name or not role or not phone:
        return web.json_response({"error": "Name, Role, and Phone are required."}, status=400)

    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO support_contacts (name, role, phone, email, available_hours, display_order)
                VALUES (?, ?, ?, ?, ?, ?);
            """, (name, role, phone, email, hours, display_order))
            new_id = cursor.lastrowid
            log_audit(conn, user_type="master", user_id=master["id"], user_name=master["full_name"],
                      action="SUPPORT_CONTACT_ADDED", target_entity="support_contacts", target_id=str(new_id),
                      details=f"Added support contact: {name} ({role})")
        return web.json_response({"success": True, "message": "Support contact created.", "id": new_id})
    finally:
        conn.close()


@master_routes.put("/api/master/support-contacts/{id}")
async def master_update_support(request: web.Request):
    master = await require_master(request)
    contact_id = int(request.match_info["id"])
    data = await request.json()
    name = (data.get("name") or "").strip()
    role = (data.get("role") or "").strip()
    phone = (data.get("phone") or "").strip()
    email = (data.get("email") or "").strip()
    hours = (data.get("available_hours") or "").strip()
    display_order = int(data.get("display_order") or 1)

    if not name or not role or not phone:
        return web.json_response({"error": "Name, Role, and Phone are required."}, status=400)

    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM support_contacts WHERE id = ?;", (contact_id,))
            if not cursor.fetchone():
                return web.json_response({"error": "Support contact not found."}, status=404)

            cursor.execute("""
                UPDATE support_contacts
                SET name = ?, role = ?, phone = ?, email = ?, available_hours = ?, display_order = ?
                WHERE id = ?;
            """, (name, role, phone, email, hours, display_order, contact_id))
            log_audit(
                conn, user_type="master", user_id=master["id"], user_name=master["full_name"],
                action="SUPPORT_CONTACT_UPDATED", target_entity="support_contacts", target_id=str(contact_id),
                details=f"Updated support contact: {name} ({role}, {phone})", ip_address=request.remote or ""
            )
        return web.json_response({"success": True, "message": "Support contact updated successfully."})
    finally:
        conn.close()


# --- 10B. FESTIVAL SETTINGS, DATES, LOCATIONS & REGISTRATION CONTROL ---
@master_routes.get("/api/master/festival-settings")
async def master_get_festival_settings(request: web.Request):
    master = await require_master(request)
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT festival_name, festival_subtitle, day1_date, day1_venue,
                   day2_date, day2_venue, registration_open, registration_closed_message,
                   whatsapp_group_link, updated_at
            FROM festival_settings WHERE id = 1;
        """)
        row = cursor.fetchone()
        settings = dict(row) if row else {}
        settings["registration_open"] = bool(settings.get("registration_open", 1))
        return web.json_response({"success": True, "settings": settings})
    finally:
        conn.close()


def _extract_iso_date(text: str) -> str:
    """Extract YYYY-MM-DD from strings like '16-01-2027 • 09:30 AM', '2027-01-16', or 'Jan 16, 2027'."""
    if not text:
        return ""
    m = re.search(r"\b(\d{2})-(\d{2})-(\d{4})\b", text)
    if m:
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    if m:
        return m.group(0)
    m = re.search(r"\b([A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4})\b", text)
    if m:
        raw = m.group(1).replace(",", "")
        for fmt in ("%b %d %Y", "%B %d %Y"):
            try:
                return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
            except ValueError:
                pass
    return ""


@master_routes.put("/api/master/festival-settings")
async def master_update_festival_settings(request: web.Request):
    master = await require_master(request)
    data = await request.json()
    festival_name = (data.get("festival_name") or "").strip()
    festival_subtitle = (data.get("festival_subtitle") or "").strip()
    day1_date = (data.get("day1_date") or "").strip()
    day1_venue = (data.get("day1_venue") or "").strip()
    day2_date = (data.get("day2_date") or "").strip()
    day2_venue = (data.get("day2_venue") or "").strip()
    reg_open = 1 if data.get("registration_open", True) else 0
    closed_msg = (data.get("registration_closed_message") or "").strip() or (
        "Registrations for MELIORA 2K27 are currently closed by the festival administration."
    )
    whatsapp_group_link = (data.get("whatsapp_group_link") or "").strip()

    if whatsapp_group_link and not (
        whatsapp_group_link.startswith("https://") or whatsapp_group_link.startswith("http://")
    ):
        return web.json_response(
            {"error": "WhatsApp Group Link must start with https:// or http:// (or leave blank to hide)."},
            status=400,
        )

    if not festival_name or not day1_date or not day1_venue or not day2_date or not day2_venue:
        return web.json_response(
            {"error": "Festival Name and Day 1 / Day 2 dates & locations are required."}, status=400
        )

    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE festival_settings
                SET festival_name = ?, festival_subtitle = ?,
                    day1_date = ?, day1_venue = ?,
                    day2_date = ?, day2_venue = ?,
                    registration_open = ?, registration_closed_message = ?,
                    whatsapp_group_link = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = 1;
            """, (
                festival_name, festival_subtitle,
                day1_date, day1_venue,
                day2_date, day2_venue,
                reg_open, closed_msg,
                whatsapp_group_link
            ))
            iso_day1 = _extract_iso_date(day1_date)
            iso_day2 = _extract_iso_date(day2_date)
            if iso_day1:
                cursor.execute("UPDATE events SET event_date = ? WHERE fest_category = 'literary';", (iso_day1,))
            if iso_day2:
                cursor.execute("UPDATE events SET event_date = ? WHERE fest_category = 'arts';", (iso_day2,))
            log_audit(
                conn, user_type="master", user_id=master["id"], user_name=master["full_name"],
                action="FESTIVAL_SETTINGS_UPDATED", target_entity="festival_settings", target_id="1",
                details=f"Updated fest settings: {festival_name}, Day1={day1_date}@{day1_venue}, Day2={day2_date}@{day2_venue}, RegOpen={bool(reg_open)}, WhatsApp={whatsapp_group_link or '(hidden)'}",
                ip_address=request.remote or ""
            )
        return web.json_response({"success": True, "message": "Festival settings, dates & locations updated."})
    finally:
        conn.close()


@master_routes.get("/api/master/events/{id}/results/pdf")
async def master_export_event_results_pdf(request: web.Request):
    """Downloads a specific event's results table (draft or published) as PDF for Master."""
    master = await require_master(request)
    event_id = int(request.match_info["id"])
    layout = parse_pdf_layout_params(request.query)
    conn = get_db_connection()
    try:
        ev = conn.execute("SELECT event_code FROM events WHERE id = ?;", (event_id,)).fetchone()
        if not ev:
            return web.json_response({"error": "Event not found."}, status=404)
        pdf_bytes = generate_overall_results_pdf(
            conn,
            event_id=event_id,
            include_drafts=True,
            landscape_mode=layout["landscape_mode"],
            rows_per_page=layout["rows_per_page"],
            row_height_mm=layout["row_height_mm"],
            col_widths=layout["col_widths"],
        )
        filename = f"meliora_results_{ev['event_code']}.pdf"
        return web.Response(
            body=pdf_bytes,
            content_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    finally:
        conn.close()


@master_routes.get("/api/master/leaderboard/individual/pdf")
async def master_individual_results_pdf(request: web.Request):
    """Downloads the Individual Student Results & Standings PDF (Master-only)."""
    await require_master(request)
    layout = parse_pdf_layout_params(request.query)
    conn = get_db_connection()
    try:
        pdf_bytes = generate_leaderboard_pdf(
            conn,
            lb_type="individual",
            landscape_mode=layout["landscape_mode"],
            rows_per_page=layout["rows_per_page"],
            row_height_mm=layout["row_height_mm"],
            col_widths=layout["col_widths"],
        )
        return web.Response(
            body=pdf_bytes,
            content_type="application/pdf",
            headers={"Content-Disposition": 'attachment; filename="meliora_individual_results.pdf"'},
        )
    finally:
        conn.close()


@master_routes.post("/api/master/registration/toggle")
async def master_toggle_global_registration(request: web.Request):
    master = await require_master(request)
    try:
        data = await request.json()
    except Exception:
        data = {}

    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("SELECT registration_open FROM festival_settings WHERE id = 1;")
            row = cursor.fetchone()
            current_open = bool(row["registration_open"]) if row and row["registration_open"] is not None else True
            if "registration_open" in data:
                new_open = bool(data["registration_open"])
            else:
                new_open = not current_open

            cursor.execute(
                "UPDATE festival_settings SET registration_open = ?, updated_at = CURRENT_TIMESTAMP WHERE id = 1;",
                (1 if new_open else 0,)
            )
            state_label = "OPENED" if new_open else "CLOSED"
            log_audit(
                conn, user_type="master", user_id=master["id"], user_name=master["full_name"],
                action=f"GLOBAL_REGISTRATION_{state_label}", target_entity="festival_settings", target_id="1",
                details=f"Master {state_label.lower()} global festival registration",
                ip_address=request.remote or ""
            )
        return web.json_response({
            "success": True,
            "registration_open": new_open,
            "message": f"Festival registrations are now {state_label}."
        })
    finally:
        conn.close()

@master_routes.delete("/api/master/support-contacts/{id}")
async def master_delete_support(request: web.Request):
    master = await require_master(request)
    contact_id = int(request.match_info["id"])
    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM support_contacts WHERE id = ?;", (contact_id,))
        return web.json_response({"success": True, "message": "Contact deleted."})
    finally:
        conn.close()

# --- 11. AUDIT LOGS ---
@master_routes.get("/api/master/audit-logs")
async def master_list_audit_logs(request: web.Request):
    master = await require_master(request)
    search = request.query.get("search", "").strip()
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        query = "SELECT * FROM audit_logs"
        params = []
        if search:
            query += " WHERE UPPER(action) LIKE ? OR UPPER(details) LIKE ? OR UPPER(user_name) LIKE ?"
            pat = f"%{search.upper()}%"
            params.extend([pat, pat, pat])
        query += " ORDER BY created_at DESC LIMIT 200;"
        cursor.execute(query, params)
        logs = [dict(r) for r in cursor.fetchall()]
        return web.json_response({"success": True, "logs": logs})
    finally:
        conn.close()


# --- 12. PRINTABLE 8-PER-SHEET PDF & GROUP EVENT MANAGEMENT ---
def _attach_group_team_members(cursor: sqlite3.Cursor, teams: list):
    """Attaches ordered team members and comma-joined register numbers to group team dicts."""
    for t in teams:
        cursor.execute("""
            SELECT s.id, s.reg_no, s.name, s.gender, s.phone, gm.role
            FROM group_members gm
            JOIN students s ON gm.student_id = s.id
            WHERE gm.group_registration_id = ?
            ORDER BY gm.role DESC, s.reg_no ASC;
        """, (t["id"],))
        members = [dict(m) for m in cursor.fetchall()]
        t["members"] = members
        t["member_reg_nos"] = ", ".join(m["reg_no"] for m in members)


@master_routes.get("/api/master/students/college-sheets/pdf")
async def master_college_student_sheets_pdf(request: web.Request):
    """Downloads a customizable N-students-per-sheet PDF of registered students for a college (or all colleges)."""
    await require_master(request)
    college_id_raw = (request.query.get("college_id") or "").strip()
    search = (request.query.get("search") or "").strip()
    layout = parse_pdf_layout_params(request.query)
    per_page = max(1, min(50, int(layout["rows_per_page"] or 8)))
    college_id = int(college_id_raw) if college_id_raw else None

    conn = get_db_connection()
    try:
        filename = "meliora_all_colleges_student_sheets.pdf"
        if college_id is not None:
            col = conn.execute("SELECT code FROM colleges WHERE id = ?;", (college_id,)).fetchone()
            if not col:
                return web.json_response({"error": "College not found."}, status=404)
            filename = f"meliora_{col['code']}_student_sheets.pdf"

        pdf_bytes = generate_college_student_sheets_pdf(
            conn,
            college_id=college_id,
            search=search,
            per_page=per_page,
            landscape_mode=layout["landscape_mode"],
            row_height_mm=layout["row_height_mm"],
            col_widths=layout["col_widths"],
        )
        return web.Response(
            body=pdf_bytes,
            content_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    finally:
        conn.close()


@master_routes.get("/api/master/groups")
async def master_list_groups(request: web.Request):
    """Lists registered group event teams with permanent Team No (G01...) and all linked member reg nos."""
    await require_master(request)
    search = (request.query.get("search") or "").strip()
    college_id = (request.query.get("college_id") or "").strip()
    event_id = (request.query.get("event_id") or "").strip()
    status_filter = (request.query.get("status") or "confirmed").strip().lower()

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        query = """
            SELECT gr.id, gr.registration_code, gr.team_name, gr.status, gr.created_at,
                   gr.event_id, gr.college_id, gr.payment_record_id,
                   c.name as college_name, c.code as college_code, c.city as college_city,
                   e.name as event_name, e.event_code, e.event_date, e.event_time, e.venue, e.fee,
                   s_lead.reg_no as leader_reg_no, s_lead.name as leader_name, s_lead.phone as leader_phone,
                   p.payment_code, p.payment_status, p.screenshot_path,
                   ar.admission_time, ar.admitted_by_name
            FROM group_registrations gr
            JOIN colleges c ON gr.college_id = c.id
            JOIN events e ON gr.event_id = e.id
            JOIN students s_lead ON gr.leader_student_id = s_lead.id
            LEFT JOIN payment_records p ON gr.payment_record_id = p.id
            LEFT JOIN admission_records ar ON ar.registration_type = 'group' AND ar.registration_id = gr.id
            WHERE 1=1
        """
        params = []
        if status_filter != "all":
            query += " AND gr.status = ?"
            params.append(status_filter)
        if college_id:
            query += " AND gr.college_id = ?"
            params.append(int(college_id))
        if event_id:
            query += " AND gr.event_id = ?"
            params.append(int(event_id))
        if search:
            pat = f"%{search.upper()}%"
            query += """ AND (
                UPPER(gr.registration_code) LIKE ? OR
                UPPER(gr.team_name) LIKE ? OR
                UPPER(c.name) LIKE ? OR
                UPPER(c.code) LIKE ? OR
                UPPER(e.name) LIKE ? OR
                UPPER(e.event_code) LIKE ? OR
                EXISTS (
                    SELECT 1 FROM group_members gm2
                    JOIN students s2 ON gm2.student_id = s2.id
                    WHERE gm2.group_registration_id = gr.id
                      AND (UPPER(s2.reg_no) LIKE ? OR UPPER(s2.name) LIKE ?)
                )
            )"""
            params.extend([pat, pat, pat, pat, pat, pat, pat, pat])

        query += " ORDER BY gr.registration_code ASC, gr.id DESC LIMIT 200;"
        cursor.execute(query, params)
        teams = [dict(r) for r in cursor.fetchall()]
        _attach_group_team_members(cursor, teams)
        return web.json_response({"success": True, "groups": teams})
    finally:
        conn.close()


@master_routes.get("/api/master/groups/search")
async def master_search_groups(request: web.Request):
    """Field-level search for group teams by Team No, Team Name, Member Reg No, College, or Event."""
    await require_master(request)
    team_code = (request.query.get("team_code") or "").strip()
    team_name = (request.query.get("team_name") or "").strip()
    member_reg_no = (request.query.get("member_reg_no") or "").strip()
    college = (request.query.get("college") or "").strip()
    event = (request.query.get("event") or "").strip()

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        query = """
            SELECT gr.id, gr.registration_code, gr.team_name, gr.status, gr.created_at,
                   gr.event_id, gr.college_id, gr.payment_record_id,
                   c.name as college_name, c.code as college_code, c.city as college_city,
                   e.name as event_name, e.event_code, e.event_date, e.event_time, e.venue,
                   s_lead.reg_no as leader_reg_no, s_lead.name as leader_name,
                   p.payment_status, ar.admission_time
            FROM group_registrations gr
            JOIN colleges c ON gr.college_id = c.id
            JOIN events e ON gr.event_id = e.id
            JOIN students s_lead ON gr.leader_student_id = s_lead.id
            LEFT JOIN payment_records p ON gr.payment_record_id = p.id
            LEFT JOIN admission_records ar ON ar.registration_type = 'group' AND ar.registration_id = gr.id
            WHERE 1=1
        """
        params = []
        if team_code:
            query += " AND UPPER(gr.registration_code) LIKE ?"
            params.append(f"%{team_code.upper()}%")
        if team_name:
            query += " AND UPPER(gr.team_name) LIKE ?"
            params.append(f"%{team_name.upper()}%")
        if member_reg_no:
            pat = f"%{member_reg_no.upper()}%"
            query += """ AND EXISTS (
                SELECT 1 FROM group_members gm2
                JOIN students s2 ON gm2.student_id = s2.id
                WHERE gm2.group_registration_id = gr.id AND UPPER(s2.reg_no) LIKE ?
            )"""
            params.append(pat)
        if college:
            pat = f"%{college.upper()}%"
            query += " AND (UPPER(c.name) LIKE ? OR UPPER(c.code) LIKE ?)"
            params.extend([pat, pat])
        if event:
            pat = f"%{event.upper()}%"
            query += " AND (UPPER(e.name) LIKE ? OR UPPER(e.event_code) LIKE ?)"
            params.extend([pat, pat])

        query += " ORDER BY gr.registration_code ASC LIMIT 100;"
        cursor.execute(query, params)
        teams = [dict(r) for r in cursor.fetchall()]
        _attach_group_team_members(cursor, teams)
        return web.json_response({"success": True, "groups": teams, "count": len(teams)})
    finally:
        conn.close()


@master_routes.get("/api/master/groups/sheets/pdf")
async def master_group_team_sheets_pdf(request: web.Request):
    """Downloads a customizable N-teams-per-sheet PDF of registered group teams."""
    await require_master(request)
    college_id_raw = (request.query.get("college_id") or "").strip()
    event_id_raw = (request.query.get("event_id") or "").strip()
    search = (request.query.get("search") or "").strip()
    layout = parse_pdf_layout_params(request.query)
    per_page = max(1, min(50, int(layout["rows_per_page"] or 8)))

    college_id = int(college_id_raw) if college_id_raw else None
    event_id = int(event_id_raw) if event_id_raw else None

    conn = get_db_connection()
    try:
        filename = "meliora_group_team_sheets.pdf"
        if college_id is not None:
            col = conn.execute("SELECT code FROM colleges WHERE id = ?;", (college_id,)).fetchone()
            if col:
                filename = f"meliora_{col['code']}_group_sheets.pdf"

        pdf_bytes = generate_group_team_sheets_pdf(
            conn,
            college_id=college_id,
            event_id=event_id,
            search=search,
            per_page=per_page,
            landscape_mode=layout["landscape_mode"],
            row_height_mm=layout["row_height_mm"],
            col_widths=layout["col_widths"],
        )
        return web.Response(
            body=pdf_bytes,
            content_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    finally:
        conn.close()


@master_routes.get("/api/master/groups/{id}/details")
async def master_get_group_details(request: web.Request):
    """Returns full group team record, all linked member details, payment proof, and admission status."""
    await require_master(request)
    group_id = int(request.match_info["id"])
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT gr.*, c.name as college_name, c.code as college_code, c.city as college_city,
                   e.name as event_name, e.event_code, e.event_date, e.event_time, e.venue, e.fee,
                   s_lead.reg_no as leader_reg_no, s_lead.name as leader_name, s_lead.phone as leader_phone,
                   p.payment_code, p.payment_status, p.amount as payment_amount, p.screenshot_path, p.reversal_reason,
                   q.qr_token, ar.admission_time, ar.admitted_by_name
            FROM group_registrations gr
            JOIN colleges c ON gr.college_id = c.id
            JOIN events e ON gr.event_id = e.id
            JOIN students s_lead ON gr.leader_student_id = s_lead.id
            LEFT JOIN payment_records p ON gr.payment_record_id = p.id
            LEFT JOIN qr_codes q ON gr.qr_code_id = q.id
            LEFT JOIN admission_records ar ON ar.registration_type = 'group' AND ar.registration_id = gr.id
            WHERE gr.id = ?;
        """, (group_id,))
        row = cursor.fetchone()
        if not row:
            return web.json_response({"error": "Group team not found."}, status=404)
        team = dict(row)
        _attach_group_team_members(cursor, [team])
        return web.json_response({"success": True, "group": team})
    finally:
        conn.close()


@master_routes.put("/api/master/groups/{id}/edit")
async def master_edit_group_details(request: web.Request):
    """Allows Master to update a group team's display name while preserving permanent Team No (G01...)."""
    master = await require_master(request)
    group_id = int(request.match_info["id"])
    data = await request.json()
    new_team_name = (data.get("team_name") or "").strip()
    if len(new_team_name) < 2:
        return web.json_response({"error": "Team name must be at least 2 characters."}, status=400)

    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM group_registrations WHERE id = ?;", (group_id,))
            team = cursor.fetchone()
            if not team:
                return web.json_response({"error": "Group team not found."}, status=404)

            old_name = team["team_name"]
            cursor.execute("UPDATE group_registrations SET team_name = ? WHERE id = ?;", (new_team_name, group_id))
            log_audit(
                conn,
                user_type="master",
                user_id=master["id"],
                user_name=master["full_name"],
                action="GROUP_TEAM_EDITED",
                target_entity="group_registrations",
                target_id=team["registration_code"],
                details=f"Updated Team {team['registration_code']} name: '{old_name}' -> '{new_team_name}'",
                ip_address=request.remote or "",
            )
        return web.json_response({
            "success": True,
            "message": f"Team {team['registration_code']} updated successfully.",
        })
    finally:
        conn.close()


@master_routes.post("/api/master/reset-all-registrations")
async def master_reset_all_registrations(request: web.Request):
    """
    Single Master action to delete all registered students, individual/group event registrations,
    payments, passes, admissions, and published/draft results (resetting leaderboard points to 0),
    and reset counters so the next student starts at A101 and next group team starts at G01.
    """
    master = await require_master(request)
    conn = get_db_connection()
    try:
        with conn:
            counts = reset_all_registrations_and_results(conn)
            log_audit(
                conn,
                user_type="master",
                user_id=master["id"],
                user_name=master["full_name"],
                action="MASTER_FULL_REGISTRATION_RESET",
                target_entity="system",
                target_id="all_registrations_and_results",
                details=(
                    f"Deleted {counts.get('students', 0)} students, "
                    f"{counts.get('individual_registrations', 0)} individual regs, "
                    f"{counts.get('group_registrations', 0)} group teams, "
                    f"{counts.get('results', 0)} results. Point table reset to 0. Next student: A101, Next group: G01."
                ),
                ip_address=request.remote or "",
            )
        return web.json_response({
            "success": True,
            "message": "All students, group registrations, and results removed. Point table is back to 0 and next student starts from A101.",
            "deleted_counts": counts,
        })
    finally:
        conn.close()


@master_routes.get("/api/master/events/{id}/sheet/pdf")
async def master_export_event_sheet_pdf(request: web.Request):
    """
    Downloads a customizable Event Evaluation / Judge Sheet PDF for the selected event
    (Vertical by default, customizable orientation, rows per sheet, row height, criteria columns & column widths).
    """
    await require_master(request)
    event_id = int(request.match_info["id"])
    cols_raw = (request.query.get("cols") or "3").strip()
    try:
        num_columns = max(1, min(12, int(cols_raw)))
    except ValueError:
        num_columns = 3
    labels_raw = request.query.get("labels") or ""
    custom_labels = [x.strip() for x in labels_raw.split(",")] if labels_raw.strip() else None
    layout = parse_pdf_layout_params(request.query)
    per_page = max(1, min(50, int(layout["rows_per_page"] or 10)))

    conn = get_db_connection()
    try:
        ev = conn.execute("SELECT event_code FROM events WHERE id = ?;", (event_id,)).fetchone()
        if not ev:
            return web.json_response({"error": "Event not found."}, status=404)
        pdf_bytes = generate_event_sheet_pdf(
            conn,
            event_id=event_id,
            num_columns=num_columns,
            custom_labels=custom_labels,
            per_page=per_page,
            landscape_mode=layout["landscape_mode"],
            row_height_mm=layout["row_height_mm"],
            col_widths=layout["col_widths"],
        )
        filename = f"meliora_event_sheet_{ev['event_code']}.pdf"
        return web.Response(
            body=pdf_bytes,
            content_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    finally:
        conn.close()


@master_routes.get("/api/master/pdf-preview")
async def master_pdf_preview(request: web.Request):
    """Returns live paginated table preview metadata and rows matching the customized PDF layout."""
    await require_master(request)
    report_type = (request.query.get("type") or "").strip().lower()
    layout = parse_pdf_layout_params(request.query)

    event_id_raw = (request.query.get("event_id") or "").strip()
    college_id_raw = (request.query.get("college_id") or "").strip()
    try:
        event_id = int(event_id_raw) if event_id_raw else None
        college_id = int(college_id_raw) if college_id_raw else None
    except ValueError:
        return web.json_response({"error": "Invalid numeric ID filter."}, status=400)

    search = (request.query.get("search") or "").strip()
    lb_type = (request.query.get("lb_type") or "college").strip().lower()
    include_drafts = str(request.query.get("include_drafts") or "").strip().lower() in ("1", "true", "yes")
    cols_raw = (request.query.get("cols") or "3").strip()
    try:
        num_columns = max(1, min(12, int(cols_raw)))
    except ValueError:
        num_columns = 3
    labels_raw = request.query.get("labels") or ""
    custom_labels = [x.strip() for x in labels_raw.split(",")] if labels_raw.strip() else None

    conn = get_db_connection()
    try:
        preview = get_pdf_preview_data(
            conn,
            report_type=report_type,
            landscape_mode=layout["landscape_mode"],
            rows_per_page=layout["rows_per_page"],
            row_height_mm=layout["row_height_mm"],
            col_widths=layout["col_widths"],
            event_id=event_id,
            college_id=college_id,
            search=search,
            lb_type=lb_type,
            include_drafts=include_drafts,
            num_columns=num_columns,
            custom_labels=custom_labels,
        )
        return web.json_response({"success": True, **preview})
    except ValueError as ve:
        return web.json_response({"error": str(ve)}, status=400)
    finally:
        conn.close()


# --- HOME PAGE PHOTO GALLERY MANAGEMENT ---
@master_routes.get("/api/master/gallery")
async def master_list_gallery(request: web.Request):
    await require_master(request)
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, image_path, filename, caption, display_order, uploaded_by, created_at
            FROM gallery_photos
            ORDER BY display_order ASC, id DESC;
        """)
        photos = [dict(r) for r in cursor.fetchall()]
        return web.json_response({"success": True, "photos": photos})
    finally:
        conn.close()


@master_routes.post("/api/master/gallery")
async def master_upload_gallery_photo(request: web.Request):
    """Uploads one or more photos (PNG, JPG, JPEG, WEBP, <= 5MB each) to the home page gallery."""
    master = await require_master(request)
    reader = await request.multipart()

    uploaded_files = []
    caption = ""
    while True:
        part = await reader.next()
        if part is None:
            break
        if part.name in ("photo", "photos"):
            orig_name = part.filename or "gallery_photo.png"
            data = await part.read(decode=False)
            if data:
                uploaded_files.append((orig_name, data))
        elif part.name == "caption":
            caption = (await part.text()).strip()[:255]

    if not uploaded_files:
        return web.json_response({"error": "No image file was uploaded."}, status=400)

    # Validate all files before writing any to disk
    validated = []
    for orig_name, raw_bytes in uploaded_files:
        if len(raw_bytes) > MAX_FILE_SIZE:
            return web.json_response({
                "error": f"'{orig_name}' exceeds the 5MB limit ({round(len(raw_bytes) / (1024 * 1024), 2)} MB)."
            }, status=400)
        try:
            img_format = detect_image_format(raw_bytes)
        except Exception as e:
            return web.json_response({
                "error": f"'{orig_name}' is corrupted or not a valid image: {str(e)}"
            }, status=400)
        if img_format not in ("png", "jpeg", "jpg", "webp"):
            return web.json_response({
                "error": f"Unsupported format '{img_format.upper()}' for '{orig_name}'. Allowed: PNG, JPG, JPEG, WEBP."
            }, status=400)
        ext = ".jpg" if img_format == "jpeg" else f".{img_format}"
        validated.append((orig_name, raw_bytes, ext))

    GALLERY_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    saved_items = []
    saved_paths = []
    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            for orig_name, raw_bytes, ext in validated:
                unique_token = secrets.token_hex(6)
                saved_filename = f"GALLERY_{datetime.now().strftime('%Y%m%d%H%M%S')}_{unique_token}{ext}"
                target_path = GALLERY_UPLOADS_DIR / saved_filename
                with open(target_path, "wb") as f:
                    f.write(raw_bytes)
                saved_paths.append(target_path)

                image_path = f"/uploads/gallery/{saved_filename}"
                cursor.execute("""
                    INSERT INTO gallery_photos (image_path, filename, caption, display_order, uploaded_by)
                    VALUES (?, ?, ?, 0, ?);
                """, (image_path, saved_filename, caption, master["full_name"]))
                new_id = cursor.lastrowid
                saved_items.append({
                    "id": new_id,
                    "image_path": image_path,
                    "filename": saved_filename,
                    "caption": caption,
                    "uploaded_by": master["full_name"],
                })
                log_audit(
                    conn,
                    user_type="master",
                    user_id=master["id"],
                    user_name=master["full_name"],
                    action="GALLERY_PHOTO_ADDED",
                    target_entity="gallery_photos",
                    target_id=str(new_id),
                    details=f"Uploaded gallery photo '{orig_name}' as {saved_filename}" + (f" (caption: {caption})" if caption else ""),
                    ip_address=request.remote or "",
                )
        count = len(saved_items)
        msg = "Photo added to home page gallery." if count == 1 else f"{count} photos added to home page gallery."
        return web.json_response({"success": True, "message": msg, "photos": saved_items})
    except Exception:
        for p in saved_paths:
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass
        raise
    finally:
        conn.close()


@master_routes.delete("/api/master/gallery/{id}")
async def master_delete_gallery_photo(request: web.Request):
    """Deletes a gallery photo record and removes its image file from disk."""
    master = await require_master(request)
    try:
        photo_id = int(request.match_info["id"])
    except ValueError:
        return web.json_response({"error": "Invalid photo ID."}, status=400)

    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM gallery_photos WHERE id = ?;", (photo_id,))
            row = cursor.fetchone()
            if not row:
                return web.json_response({"error": "Gallery photo not found."}, status=404)

            filename = row["filename"]
            caption = row["caption"] or ""
            cursor.execute("DELETE FROM gallery_photos WHERE id = ?;", (photo_id,))
            log_audit(
                conn,
                user_type="master",
                user_id=master["id"],
                user_name=master["full_name"],
                action="GALLERY_PHOTO_DELETED",
                target_entity="gallery_photos",
                target_id=str(photo_id),
                details=f"Deleted gallery photo {filename}" + (f" (caption: {caption})" if caption else ""),
                ip_address=request.remote or "",
            )

        # Safely unlink only if resolved path resides inside GALLERY_UPLOADS_DIR
        gallery_root = GALLERY_UPLOADS_DIR.resolve()
        candidate = (GALLERY_UPLOADS_DIR / filename).resolve()
        if gallery_root in candidate.parents and candidate.is_file():
            try:
                candidate.unlink()
            except OSError:
                pass

        return web.json_response({"success": True, "message": "Photo removed from home page gallery."})
    finally:
        conn.close()


# --- 13. LIVE RUNNING UPDATE BOARD (HOME PAGE TICKER) ---
ALLOWED_LIVE_UPDATE_TAGS = {"UPDATE", "IMPORTANT", "SCHEDULE", "RESULT", "INFO"}


@master_routes.get("/api/master/live-updates")
async def master_get_live_updates(request: web.Request):
    """Lists all running update board messages (active and hidden) for Master."""
    await require_master(request)
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, message, tag, is_active, display_order, created_by, created_at, updated_at
            FROM live_updates
            ORDER BY display_order ASC, id DESC;
        """)
        updates = []
        for r in cursor.fetchall():
            item = dict(r)
            item["is_active"] = bool(item.get("is_active", 1))
            updates.append(item)
        return web.json_response({"success": True, "updates": updates})
    finally:
        conn.close()


@master_routes.post("/api/master/live-updates")
async def master_create_live_update(request: web.Request):
    """Creates a new message on the home page running update board."""
    master = await require_master(request)
    data = await request.json()
    message = (data.get("message") or "").strip()
    if not message:
        return web.json_response({"error": "Update message cannot be empty."}, status=400)
    if len(message) > 500:
        return web.json_response({"error": "Update message must be 500 characters or fewer."}, status=400)

    tag = (data.get("tag") or "UPDATE").strip().upper()
    if tag not in ALLOWED_LIVE_UPDATE_TAGS:
        tag = "UPDATE"

    is_active = 1 if data.get("is_active", True) else 0
    try:
        display_order = int(data.get("display_order", 0) or 0)
    except (TypeError, ValueError):
        display_order = 0

    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO live_updates (message, tag, is_active, display_order, created_by)
                VALUES (?, ?, ?, ?, ?);
            """, (message, tag, is_active, display_order, master["full_name"]))
            new_id = cursor.lastrowid
            log_audit(
                conn,
                user_type="master",
                user_id=master["id"],
                user_name=master["full_name"],
                action="LIVE_UPDATE_ADDED",
                target_entity="live_updates",
                target_id=str(new_id),
                details=f"Added [{tag}] live update (active={bool(is_active)}, order={display_order}): {message[:120]}",
                ip_address=request.remote or "",
            )
            cursor.execute("""
                SELECT id, message, tag, is_active, display_order, created_by, created_at, updated_at
                FROM live_updates WHERE id = ?;
            """, (new_id,))
            item = dict(cursor.fetchone())
            item["is_active"] = bool(item.get("is_active", 1))
        return web.json_response({"success": True, "message": "Live update added.", "update": item})
    finally:
        conn.close()


@master_routes.put("/api/master/live-updates/{id}")
async def master_update_live_update(request: web.Request):
    """Updates an existing running update board message."""
    master = await require_master(request)
    try:
        update_id = int(request.match_info["id"])
    except ValueError:
        return web.json_response({"error": "Invalid update ID."}, status=400)

    data = await request.json()
    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM live_updates WHERE id = ?;", (update_id,))
            existing = cursor.fetchone()
            if not existing:
                return web.json_response({"error": "Live update not found."}, status=404)

            message = (data["message"] if "message" in data else existing["message"] or "").strip()
            if not message:
                return web.json_response({"error": "Update message cannot be empty."}, status=400)
            if len(message) > 500:
                return web.json_response({"error": "Update message must be 500 characters or fewer."}, status=400)

            tag = (data["tag"] if "tag" in data else existing["tag"] or "UPDATE").strip().upper()
            if tag not in ALLOWED_LIVE_UPDATE_TAGS:
                tag = existing["tag"] if existing["tag"] in ALLOWED_LIVE_UPDATE_TAGS else "UPDATE"

            if "is_active" in data:
                is_active = 1 if data.get("is_active") else 0
            else:
                is_active = 1 if existing["is_active"] else 0

            if "display_order" in data:
                try:
                    display_order = int(data.get("display_order") or 0)
                except (TypeError, ValueError):
                    display_order = int(existing["display_order"] or 0)
            else:
                display_order = int(existing["display_order"] or 0)

            cursor.execute("""
                UPDATE live_updates
                SET message = ?, tag = ?, is_active = ?, display_order = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?;
            """, (message, tag, is_active, display_order, update_id))
            log_audit(
                conn,
                user_type="master",
                user_id=master["id"],
                user_name=master["full_name"],
                action="LIVE_UPDATE_UPDATED",
                target_entity="live_updates",
                target_id=str(update_id),
                details=f"Updated [{tag}] live update (active={bool(is_active)}, order={display_order}): {message[:120]}",
                ip_address=request.remote or "",
            )
            cursor.execute("""
                SELECT id, message, tag, is_active, display_order, created_by, created_at, updated_at
                FROM live_updates WHERE id = ?;
            """, (update_id,))
            item = dict(cursor.fetchone())
            item["is_active"] = bool(item.get("is_active", 1))
        return web.json_response({"success": True, "message": "Live update saved.", "update": item})
    finally:
        conn.close()


@master_routes.delete("/api/master/live-updates/{id}")
async def master_delete_live_update(request: web.Request):
    """Deletes a running update board message."""
    master = await require_master(request)
    try:
        update_id = int(request.match_info["id"])
    except ValueError:
        return web.json_response({"error": "Invalid update ID."}, status=400)

    conn = get_db_connection()
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM live_updates WHERE id = ?;", (update_id,))
            existing = cursor.fetchone()
            if not existing:
                return web.json_response({"error": "Live update not found."}, status=404)

            cursor.execute("DELETE FROM live_updates WHERE id = ?;", (update_id,))
            log_audit(
                conn,
                user_type="master",
                user_id=master["id"],
                user_name=master["full_name"],
                action="LIVE_UPDATE_DELETED",
                target_entity="live_updates",
                target_id=str(update_id),
                details=f"Deleted [{existing['tag']}] live update: {(existing['message'] or '')[:120]}",
                ip_address=request.remote or "",
            )
        return web.json_response({"success": True, "message": "Live update deleted."})
    finally:
        conn.close()


