import os
import re
import secrets
import io
from pathlib import Path
from datetime import datetime
from aiohttp import web

from ..config import ALLOWED_EXTENSIONS, MAX_FILE_SIZE, PAYMENT_UPLOADS_DIR, LIMITS
from ..database import get_db_connection, get_next_registration_number, get_next_group_team_number, log_audit
from ..auth import create_session, delete_session, require_student, hash_password, verify_password
from ..validation import (
    validate_individual_registration, validate_group_registration,
    ValidationError, detect_image_format, ensure_global_registration_open
)
from ..qr_service import generate_qr_token, render_qr_svg
from ..email_service import send_student_registration_email
from ..pdf_service import generate_student_results_pdf, parse_pdf_layout_params

student_routes = web.RouteTableDef()

@student_routes.post("/api/student/register")
async def register_student(request: web.Request):
    """
    Public student registration endpoint.
    Generates next sequential registration number (A101, A102...) inside a transaction.
    """
    data = await request.json()
    name = (data.get("name") or "").strip()
    phone = (data.get("phone") or "").strip()
    gender = (data.get("gender") or "").strip()
    college_id = data.get("college_id")
    email = (data.get("email") or "").strip().lower()
    password = (data.get("password") or "").strip()

    # 1. Validation
    if not name or len(name) < 2:
        return web.json_response({"error": "Full Name is required (minimum 2 characters)."}, status=400)
    if not phone or not re.match(r"^\+?[0-9]{10,14}$", phone.replace(" ", "").replace("-", "")):
        return web.json_response({"error": "A valid 10-digit phone number is required."}, status=400)
    if gender not in ("Male", "Female", "Other"):
        return web.json_response({"error": "Please select a valid gender option."}, status=400)
    if not college_id:
        return web.json_response({"error": "Please select your participating college."}, status=400)
    if email and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        return web.json_response({"error": "Please provide a valid email address."}, status=400)

    conn = get_db_connection()
    try:
        try:
            ensure_global_registration_open(conn)
        except ValidationError as ve:
            return web.json_response({"error": ve.message}, status=403)
        with conn:
            cursor = conn.cursor()
            # Verify college exists
            cursor.execute("SELECT id, name FROM colleges WHERE id = ?;", (college_id,))
            college = cursor.fetchone()
            if not college:
                return web.json_response({"error": "Selected college was not found in the database."}, status=400)
            college_name = college["name"]

            # Duplicate check by phone (and email if provided)
            if email:
                cursor.execute("""
                    SELECT reg_no, email, phone FROM students 
                    WHERE (email = ? OR phone = ?) AND status != 'deleted';
                """, (email, phone))
            else:
                cursor.execute("""
                    SELECT reg_no, email, phone FROM students 
                    WHERE phone = ? AND status != 'deleted';
                """, (phone,))
            duplicate = cursor.fetchone()
            if duplicate:
                dup_field = "email address" if (email and duplicate["email"] == email) else "phone number"
                return web.json_response({
                    "error": f"A student with this {dup_field} is already registered with Registration Number: {duplicate['reg_no']}. Please use your Name, College, and Registration Number to log in."
                }, status=409)

            # Generate next registration number atomically
            reg_no = get_next_registration_number(conn)
            pwd_hash = hash_password(password) if password else None

            # Insert student record
            cursor.execute("""
                INSERT INTO students (reg_no, name, phone, gender, college_id, email, password_hash, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'active');
            """, (reg_no, name, phone, gender, college_id, email, pwd_hash))
            student_id = cursor.lastrowid

            # Log audit
            log_audit(
                conn, user_type="student", user_id=student_id, user_name=name,
                action="STUDENT_REGISTRATION", target_entity="students", target_id=reg_no,
                details=f"Registered student {name} ({reg_no}) from {college_name}",
                ip_address=request.remote or ""
            )

        # Dispatch confirmation email only when email is provided
        if email:
            email_result = send_student_registration_email(
                student_name=name, email=email, reg_no=reg_no, college_name=college_name
            )
        else:
            email_result = {"status": "Not Required", "details": "Email not collected during registration."}

        # Automatically create session token so user can optionally transition to dashboard
        session_token = create_session("student", student_id, reg_no)

        return web.json_response({
            "success": True,
            "message": "Student registration successful!",
            "student": {
                "id": student_id,
                "reg_no": reg_no,
                "name": name,
                "college_name": college_name,
                "email": email,
                "gender": gender,
                "phone": phone
            },
            "email_status": email_result["status"],
            "email_details": email_result["details"],
            "session_token": session_token
        })
    finally:
        conn.close()

@student_routes.post("/api/student/resend-confirmation")
async def resend_student_confirmation(request: web.Request):
    """
    Re-dispatches registration confirmation email for an existing student without creating duplicate records.
    Can be looked up by registration number (e.g. A101) or registered email address.
    """
    data = await request.json()
    identifier = (data.get("identifier") or "").strip()

    if not identifier:
        return web.json_response({"error": "Please provide your Registration Number or Registered Email Address."}, status=400)

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT s.*, c.name as college_name 
            FROM students s
            JOIN colleges c ON s.college_id = c.id
            WHERE (UPPER(s.reg_no) = ? OR LOWER(s.email) = ?) AND s.status != 'deleted';
        """, (identifier.upper(), identifier.lower()))
        student = cursor.fetchone()

        if not student:
            return web.json_response({
                "error": f"No student registration found matching '{identifier}'."
            }, status=404)

        email_result = send_student_registration_email(
            student_name=student["name"],
            email=student["email"],
            reg_no=student["reg_no"],
            college_name=student["college_name"]
        )

        log_audit(
            conn, user_type="student", user_id=student["id"], user_name=student["name"],
            action="CONFIRMATION_EMAIL_RESENT", target_entity="students", target_id=student["reg_no"],
            details=f"Confirmation email re-dispatched to {student['email']} for {student['reg_no']}",
            ip_address=request.remote or ""
        )

        return web.json_response({
            "success": True,
            "message": f"Confirmation email successfully re-dispatched to {student['email']}.",
            "reg_no": student["reg_no"],
            "email_status": email_result["status"],
            "email_details": email_result["details"]
        })
    finally:
        conn.close()

@student_routes.post("/api/student/login")
async def student_login(request: web.Request):
    """
    Student login using Student Name, College, and Registration Number.
    """
    data = await request.json()
    name = (data.get("name") or "").strip()
    college_id_raw = data.get("college_id")
    reg_no = (data.get("reg_no") or "").strip().upper()

    if not name:
        return web.json_response({"error": "Please enter your Student Name."}, status=400)
    if not college_id_raw:
        return web.json_response({"error": "Please select your College."}, status=400)
    try:
        college_id = int(college_id_raw)
    except (ValueError, TypeError):
        return web.json_response({"error": "Invalid College selection."}, status=400)
    if not reg_no:
        return web.json_response({"error": "Please enter your Registration Number (e.g. A101)."}, status=400)

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT s.*, c.name as college_name, c.code as college_code, c.city as college_city
            FROM students s
            JOIN colleges c ON s.college_id = c.id
            WHERE UPPER(s.reg_no) = ? AND s.status != 'deleted';
        """, (reg_no,))
        student = cursor.fetchone()

        if not student:
            return web.json_response({
                "error": f"Registration Number '{reg_no}' was not found. Please verify your number or register as a new participant."
            }, status=404)

        if student["status"] == "suspended":
            return web.json_response({
                "error": "This registration has been suspended by the festival administrator. Please visit Help & Support."
            }, status=403)

        norm_input_name = " ".join(name.lower().split())
        norm_db_name = " ".join((student["name"] or "").lower().split())
        if norm_input_name != norm_db_name:
            return web.json_response({
                "error": "Student Name does not match this Registration Number. Please check your registered name and try again."
            }, status=401)

        if int(student["college_id"]) != college_id:
            return web.json_response({
                "error": "Selected College does not match this Registration Number. Please select your registered college."
            }, status=401)

        student_dict = dict(student)
        session_token = create_session("student", student_dict["id"], student_dict["reg_no"])
        with conn:
            log_audit(
                conn, user_type="student", user_id=student_dict["id"], user_name=student_dict["name"],
                action="STUDENT_LOGIN", target_entity="students", target_id=student_dict["reg_no"],
                details=f"Student {student_dict['name']} ({student_dict['reg_no']}) logged in from {student_dict['college_name']}",
                ip_address=request.remote or ""
            )

        response = web.json_response({
            "success": True,
            "message": f"Welcome, {student_dict['name']}!",
            "student": {
                "id": student_dict["id"],
                "reg_no": student_dict["reg_no"],
                "name": student_dict["name"],
                "gender": student_dict["gender"],
                "college_name": student_dict["college_name"],
                "college_code": student_dict["college_code"],
                "college_city": student_dict["college_city"],
                "email": student_dict["email"],
                "phone": student_dict["phone"]
            },
            "session_token": session_token,
            "security_notice": "Logged in with Student Name, College, and Registration Number. Session is secured by an authenticated session token."
        })
        response.set_cookie("meliora_session", session_token, max_age=86400 * 7, httponly=False)
        return response
    finally:
        conn.close()

@student_routes.post("/api/student/logout")
async def student_logout(request: web.Request):
    token = request.headers.get("Authorization", "").replace("Bearer ", "").strip()
    if not token:
        token = request.cookies.get("meliora_session", "")
    if token:
        delete_session(token)
    response = web.json_response({"success": True, "message": "Logged out successfully."})
    response.del_cookie("meliora_session")
    return response

@student_routes.get("/api/student/profile")
async def get_student_profile(request: web.Request):
    student = await require_student(request)
    return web.json_response({
        "success": True,
        "student": {
            "id": student["id"],
            "reg_no": student["reg_no"],
            "name": student["name"],
            "gender": student["gender"],
            "college_id": student["college_id"],
            "college_name": student["college_name"],
            "college_code": student["college_code"],
            "email": student["email"],
            "phone": student["phone"]
        }
    })

@student_routes.get("/api/student/events")
async def get_student_events(request: web.Request):
    """
    Returns events grouped into Literary Fest (Day 1) and Arts Fest (Day 2).
    Includes student's registration status for each event.
    """
    student = await require_student(request)
    student_id = student["id"]
    college_id = student["college_id"]

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM festival_settings WHERE id = 1;")
        fest_settings = dict(cursor.fetchone() or {})

        cursor.execute("""
            SELECT * FROM events 
            ORDER BY fest_category DESC, item_type ASC, name ASC;
        """)
        events = [dict(r) for r in cursor.fetchall()]

        cursor.execute("""
            SELECT event_id, status, registration_code, qr_code_id 
            FROM individual_registrations 
            WHERE student_id = ? AND status = 'confirmed';
        """, (student_id,))
        ind_regs = {r["event_id"]: dict(r) for r in cursor.fetchall()}

        cursor.execute("""
            SELECT gr.event_id, gr.id as group_id, gr.team_name, gr.status, gr.registration_code, gr.qr_code_id, gm.role
            FROM group_members gm
            JOIN group_registrations gr ON gm.group_registration_id = gr.id
            WHERE gm.student_id = ? AND gr.status = 'confirmed';
        """, (student_id,))
        grp_regs = {}
        for r in cursor.fetchall():
            item = dict(r)
            item["team_code"] = item["registration_code"]
            cursor.execute("""
                SELECT s.name, s.reg_no, gm.role
                FROM group_members gm
                JOIN students s ON gm.student_id = s.id
                WHERE gm.group_registration_id = ?
                ORDER BY gm.role DESC, s.reg_no ASC;
            """, (item["group_id"],))
            item["team_members"] = [dict(m) for m in cursor.fetchall()]
            grp_regs[item["event_id"]] = item

        lit_used = sum(1 for e in events if e["fest_category"] == "literary" and e["item_type"] == "individual" and e["id"] in ind_regs)
        arts_ind_used = sum(1 for e in events if e["fest_category"] == "arts" and e["item_type"] == "individual" and e["id"] in ind_regs)
        arts_grp_used = sum(1 for e in events if e["item_type"] == "group" and e["id"] in grp_regs)

        student_limits = {
            "literary_individual": {"used": lit_used, "max": LIMITS["literary_individual_per_student"]},
            "arts_individual": {"used": arts_ind_used, "max": LIMITS["arts_individual_per_student"]},
            "arts_group": {"used": arts_grp_used, "max": LIMITS["arts_group_per_student"]},
        }

        for ev in events:
            eid = ev["id"]
            ev["is_registered"] = False
            ev["my_registration"] = None

            if ev["item_type"] == "individual":
                if eid in ind_regs:
                    ev["is_registered"] = True
                    ev["my_registration"] = ind_regs[eid]
            else:
                if eid in grp_regs:
                    ev["is_registered"] = True
                    ev["my_registration"] = grp_regs[eid]

            if ev["item_type"] == "individual":
                cursor.execute("""
                    SELECT COUNT(*) FROM individual_registrations 
                    WHERE event_id = ? AND college_id = ? AND status = 'confirmed';
                """, (eid, college_id))
                ev["college_registered_count"] = cursor.fetchone()[0]
                ev["college_max_limit"] = (
                    LIMITS["literary_per_college_per_event"]
                    if ev["fest_category"] == "literary"
                    else LIMITS["arts_individual_per_college_per_event"]
                )
            else:
                cursor.execute("""
                    SELECT COUNT(*) FROM group_registrations 
                    WHERE event_id = ? AND college_id = ? AND status = 'confirmed';
                """, (eid, college_id))
                ev["college_registered_count"] = cursor.fetchone()[0]
                ev["college_max_limit"] = LIMITS["arts_group_teams_per_college_per_event"]

            ev["college_slot_full"] = ev["college_registered_count"] >= ev["college_max_limit"]

            if ev["item_type"] == "group":
                cat_lim = student_limits["arts_group"]
            elif ev["fest_category"] == "literary":
                cat_lim = student_limits["literary_individual"]
            else:
                cat_lim = student_limits["arts_individual"]
            ev["student_limit_reached"] = (not ev["is_registered"]) and (cat_lim["used"] >= cat_lim["max"])

        return web.json_response({
            "success": True,
            "events": events,
            "student_limits": student_limits,
            "festival_settings": {
                "upi_id": fest_settings.get("upi_id"),
                "account_name": fest_settings.get("account_name"),
                "bank_name": fest_settings.get("bank_name"),
                "account_number": fest_settings.get("account_number"),
                "ifsc_code": fest_settings.get("ifsc_code"),
                "official_qr_image": fest_settings.get("official_qr_image"),
                "payment_instructions": fest_settings.get("payment_instructions")
            }
        })
    finally:
        conn.close()

@student_routes.post("/api/student/register-individual")
async def register_individual_event(request: web.Request):
    student = await require_student(request)
    student_id = student["id"]
    college_id = student["college_id"]

    reader = await request.multipart()
    event_id = None
    screenshot_bytes = None
    filename = None
    client_qr_version = None

    while True:
        part = await reader.next()
        if part is None:
            break
        if part.name == "event_id":
            val = await part.text()
            event_id = int(val) if val.isdigit() else None
        elif part.name == "payment_screenshot":
            filename = part.filename
            screenshot_bytes = await part.read()
        elif part.name == "qr_version":
            client_qr_version = (await part.text()).strip()

    if not event_id:
        return web.json_response({"error": "Event ID is required."}, status=400)
    if not screenshot_bytes or len(screenshot_bytes) == 0:
        return web.json_response({"error": "Payment screenshot is required."}, status=400)

    if len(screenshot_bytes) > MAX_FILE_SIZE:
        return web.json_response({"error": f"Payment screenshot exceeds the 5MB size limit."}, status=400)

    try:
        img_format = detect_image_format(screenshot_bytes)
        if img_format not in ("png", "jpeg", "jpg", "webp"):
            return web.json_response({"error": "Unsupported image format. Please upload PNG, JPG or WebP."}, status=400)
    except Exception as e:
        return web.json_response({"error": f"Invalid or corrupted image file: {str(e)}"}, status=400)

    conn = get_db_connection()
    try:
        try:
            ensure_global_registration_open(conn)
        except ValidationError as ve:
            return web.json_response({"error": ve.message}, status=403)
        with conn:
            try:
                student_dict, event_dict = validate_individual_registration(conn, student_id, event_id)
            except ValidationError as ve:
                return web.json_response({"error": ve.message}, status=400)

            cursor = conn.cursor()

            ext = f".{img_format}" if img_format != "jpeg" else ".jpg"
            saved_filename = f"PAY_IND_S{student_id}_E{event_id}_{secrets.token_hex(6)}{ext}"
            file_path = PAYMENT_UPLOADS_DIR / saved_filename
            with open(file_path, "wb") as f:
                f.write(screenshot_bytes)

            cursor.execute("SELECT version_number FROM payment_qr_history WHERE is_active = 1 LIMIT 1;")
            active_qr_row = cursor.fetchone()
            active_qr_version = active_qr_row["version_number"] if active_qr_row else "v1.0"

            payment_code = f"PAY-{secrets.token_hex(4).upper()}"
            cursor.execute("""
                INSERT INTO payment_records 
                (payment_code, registration_type, amount, screenshot_path, screenshot_filename, payment_status, qr_version)
                VALUES (?, 'individual', ?, ?, ?, 'confirmed', ?);
            """, (payment_code, event_dict.get("fee", 0.0), f"/uploads/payments/{saved_filename}", saved_filename, active_qr_version))
            payment_id = cursor.lastrowid

            reg_code = f"REG-IND-{event_id}-{student_id}-{secrets.token_hex(3).upper()}"
            cursor.execute("""
                INSERT INTO individual_registrations 
                (registration_code, event_id, student_id, college_id, payment_record_id, status)
                VALUES (?, ?, ?, ?, ?, 'confirmed');
            """, (reg_code, event_id, student_id, college_id, payment_id))
            ind_reg_id = cursor.lastrowid

            cursor.execute("UPDATE payment_records SET registration_id = ? WHERE id = ?;", (ind_reg_id, payment_id))

            qr_token = generate_qr_token(prefix=f"MEL-IND-{event_dict['event_code']}")
            cursor.execute("""
                INSERT INTO qr_codes (qr_token, registration_type, registration_id, student_id, is_active)
                VALUES (?, 'individual', ?, ?, 1);
            """, (qr_token, ind_reg_id, student_id))
            qr_code_id = cursor.lastrowid

            cursor.execute("UPDATE individual_registrations SET qr_code_id = ? WHERE id = ?;", (qr_code_id, ind_reg_id))

            log_audit(
                conn, user_type="student", user_id=student_id, user_name=student["name"],
                action="INDIVIDUAL_EVENT_REGISTRATION", target_entity="individual_registrations", target_id=reg_code,
                details=f"Registered for {event_dict['name']} (Fee: {event_dict['fee']}). Payment proof submitted.",
                ip_address=request.remote or ""
            )

        resp_data = {
            "success": True,
            "message": f"Registration confirmed for '{event_dict['name']}'!",
            "disclaimer": "Automatic confirmation: Submitted payment proof has been verified and recorded. (Bank transaction verification is not claimed).",
            "registration": {
                "id": ind_reg_id,
                "registration_code": reg_code,
                "event_name": event_dict["name"],
                "event_code": event_dict["event_code"],
                "venue": event_dict["venue"],
                "date": event_dict["event_date"],
                "time": event_dict["event_time"],
                "qr_token": qr_token
            }
        }
        if client_qr_version and client_qr_version != active_qr_version:
            resp_data["qr_notice"] = f"Notice: The official festival payment QR was updated to {active_qr_version} while your session was active. Your payment was accepted."
        return web.json_response(resp_data)
    finally:
        conn.close()

@student_routes.post("/api/student/validate-members")
async def validate_group_members(request: web.Request):
    student = await require_student(request)
    data = await request.json()
    event_id = data.get("event_id")
    team_name = (data.get("team_name") or "").strip()
    members = data.get("members") or []

    if not event_id:
        return web.json_response({"error": "Event is required."}, status=400)

    conn = get_db_connection()
    try:
        leader_dict, event_dict, validated = validate_group_registration(
            conn, student["id"], int(event_id), team_name, members
        )
        return web.json_response({
            "success": True,
            "team_name": team_name,
            "event_name": event_dict["name"],
            "max_team_size": event_dict["max_team_size"],
            "validated_members": [
                {
                    "reg_no": m["reg_no"],
                    "name": m["name"],
                    "college": m["college_name"],
                    "gender": m["gender"],
                    "is_leader": (m["id"] == student["id"])
                }
                for m in validated
            ]
        })
    except ValidationError as ve:
        return web.json_response({"error": ve.message}, status=400)
    finally:
        conn.close()

@student_routes.post("/api/student/register-group")
async def register_group_event(request: web.Request):
    student = await require_student(request)
    leader_student_id = student["id"]
    college_id = student["college_id"]

    reader = await request.multipart()
    event_id = None
    team_name = None
    members_raw = ""
    screenshot_bytes = None
    filename = None
    client_qr_version = None

    while True:
        part = await reader.next()
        if part is None:
            break
        if part.name == "event_id":
            val = await part.text()
            event_id = int(val) if val.isdigit() else None
        elif part.name == "team_name":
            team_name = (await part.text()).strip()
        elif part.name == "members":
            members_raw = await part.text()
        elif part.name == "payment_screenshot":
            filename = part.filename
            screenshot_bytes = await part.read()
        elif part.name == "qr_version":
            client_qr_version = (await part.text()).strip()

    if not event_id:
        return web.json_response({"error": "Event ID is required."}, status=400)
    if not team_name:
        return web.json_response({"error": "Team name is required."}, status=400)
    if not screenshot_bytes or len(screenshot_bytes) == 0:
        return web.json_response({"error": "Payment screenshot is required."}, status=400)

    import json
    member_reg_numbers = []
    try:
        member_reg_numbers = json.loads(members_raw)
    except Exception:
        member_reg_numbers = [m.strip() for m in members_raw.split(",") if m.strip()]

    if len(screenshot_bytes) > MAX_FILE_SIZE:
        return web.json_response({"error": "Payment screenshot exceeds 5MB limit."}, status=400)

    try:
        img_format = detect_image_format(screenshot_bytes)
        if img_format not in ("png", "jpeg", "jpg", "webp"):
            return web.json_response({"error": "Unsupported image format. Please upload PNG, JPG or WebP."}, status=400)
    except Exception as e:
        return web.json_response({"error": f"Invalid or corrupted image: {str(e)}"}, status=400)

    conn = get_db_connection()
    try:
        try:
            ensure_global_registration_open(conn)
        except ValidationError as ve:
            return web.json_response({"error": ve.message}, status=403)
        with conn:
            try:
                leader_dict, event_dict, validated_members = validate_group_registration(
                    conn, leader_student_id, event_id, team_name, member_reg_numbers
                )
            except ValidationError as ve:
                return web.json_response({"error": ve.message}, status=400)

            cursor = conn.cursor()

            ext = f".{img_format}" if img_format != "jpeg" else ".jpg"
            saved_filename = f"PAY_GRP_L{leader_student_id}_E{event_id}_{secrets.token_hex(6)}{ext}"
            file_path = PAYMENT_UPLOADS_DIR / saved_filename
            with open(file_path, "wb") as f:
                f.write(screenshot_bytes)

            cursor.execute("SELECT version_number FROM payment_qr_history WHERE is_active = 1 LIMIT 1;")
            active_qr_row = cursor.fetchone()
            active_qr_version = active_qr_row["version_number"] if active_qr_row else "v1.0"

            payment_code = f"PAY-GRP-{secrets.token_hex(4).upper()}"
            cursor.execute("""
                INSERT INTO payment_records 
                (payment_code, registration_type, amount, screenshot_path, screenshot_filename, payment_status, qr_version)
                VALUES (?, 'group', ?, ?, ?, 'confirmed', ?);
            """, (payment_code, event_dict.get("fee", 0.0), f"/uploads/payments/{saved_filename}", saved_filename, active_qr_version))
            payment_id = cursor.lastrowid

            reg_code = get_next_group_team_number(conn)
            cursor.execute("""
                INSERT INTO group_registrations 
                (registration_code, event_id, team_name, college_id, leader_student_id, payment_record_id, status)
                VALUES (?, ?, ?, ?, ?, ?, 'confirmed');
            """, (reg_code, event_id, team_name, college_id, leader_student_id, payment_id))
            group_reg_id = cursor.lastrowid

            cursor.execute("UPDATE payment_records SET registration_id = ? WHERE id = ?;", (group_reg_id, payment_id))

            member_payload = []
            for m in validated_members:
                role = "leader" if m["id"] == leader_student_id else "member"
                cursor.execute("""
                    INSERT INTO group_members (group_registration_id, student_id, role)
                    VALUES (?, ?, ?);
                """, (group_reg_id, m["id"], role))
                member_payload.append({
                    "id": m["id"],
                    "reg_no": m["reg_no"],
                    "name": m["name"],
                    "role": role,
                })

            qr_token = generate_qr_token(prefix=f"MEL-GRP-{event_dict['event_code']}")
            cursor.execute("""
                INSERT INTO qr_codes (qr_token, registration_type, registration_id, student_id, is_active)
                VALUES (?, 'group', ?, ?, 1);
            """, (qr_token, group_reg_id, leader_student_id))
            qr_code_id = cursor.lastrowid

            cursor.execute("UPDATE group_registrations SET qr_code_id = ? WHERE id = ?;", (qr_code_id, group_reg_id))

            member_names = ", ".join([f"{m['name']} ({m['reg_no']})" for m in validated_members])
            log_audit(
                conn, user_type="student", user_id=leader_student_id, user_name=student["name"],
                action="GROUP_EVENT_REGISTRATION", target_entity="group_registrations", target_id=reg_code,
                details=f"Team '{team_name}' (Team No: {reg_code}) registered for {event_dict['name']}. Members: {member_names}",
                ip_address=request.remote or ""
            )

        return web.json_response({
            "success": True,
            "message": f"Team '{team_name}' registered successfully for '{event_dict['name']}'! Team Number: {reg_code}",
            "disclaimer": "Automatic confirmation: Submitted payment proof has been recorded. (Bank transaction verification is not claimed).",
            "registration": {
                "id": group_reg_id,
                "team_name": team_name,
                "team_code": reg_code,
                "registration_code": reg_code,
                "event_name": event_dict["name"],
                "event_code": event_dict["event_code"],
                "total_members": len(validated_members),
                "members": member_payload,
                "qr_token": qr_token
            }
        })
    finally:
        conn.close()

@student_routes.get("/api/student/my-items")
async def get_my_items(request: web.Request):
    student = await require_student(request)
    student_id = student["id"]

    conn = get_db_connection()
    try:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT 
                ir.id as registration_id,
                ir.registration_code,
                ir.status as registration_status,
                ir.created_at,
                e.id as event_id,
                e.event_code,
                e.name as event_name,
                e.fest_category,
                e.event_date,
                e.event_time,
                e.venue,
                e.fee,
                p.payment_status,
                p.screenshot_path,
                p.payment_code,
                qr.qr_token,
                ar.admission_time,
                ar.admitted_by_name
            FROM individual_registrations ir
            JOIN events e ON ir.event_id = e.id
            LEFT JOIN payment_records p ON ir.payment_record_id = p.id
            LEFT JOIN qr_codes qr ON ir.qr_code_id = qr.id
            LEFT JOIN admission_records ar ON ar.registration_type = 'individual' AND ar.registration_id = ir.id
            WHERE ir.student_id = ?
            ORDER BY ir.created_at DESC;
        """, (student_id,))
        individual_items = [dict(r) for r in cursor.fetchall()]

        cursor.execute("""
            SELECT 
                gr.id as registration_id,
                gr.registration_code,
                gr.team_name,
                gr.status as registration_status,
                gr.created_at,
                gm.role as member_role,
                e.id as event_id,
                e.event_code,
                e.name as event_name,
                e.fest_category,
                e.event_date,
                e.event_time,
                e.venue,
                e.fee,
                p.payment_status,
                p.screenshot_path,
                p.payment_code,
                qr.qr_token,
                ar.admission_time,
                ar.admitted_by_name
            FROM group_members gm
            JOIN group_registrations gr ON gm.group_registration_id = gr.id
            JOIN events e ON gr.event_id = e.id
            LEFT JOIN payment_records p ON gr.payment_record_id = p.id
            LEFT JOIN qr_codes qr ON gr.qr_code_id = qr.id
            LEFT JOIN admission_records ar ON ar.registration_type = 'group' AND ar.registration_id = gr.id
            WHERE gm.student_id = ?
            ORDER BY gr.created_at DESC;
        """, (student_id,))
        group_items = [dict(r) for r in cursor.fetchall()]

        for g in group_items:
            g["team_code"] = g["registration_code"]
            cursor.execute("""
                SELECT s.name, s.reg_no, gm.role 
                FROM group_members gm
                JOIN students s ON gm.student_id = s.id
                WHERE gm.group_registration_id = ?
                ORDER BY gm.role DESC, s.reg_no ASC;
            """, (g["registration_id"],))
            g["team_members"] = [dict(m) for m in cursor.fetchall()]

        return web.json_response({
            "success": True,
            "individual_items": individual_items,
            "group_items": group_items
        })
    finally:
        conn.close()

@student_routes.get("/api/student/my-results")
async def get_my_results(request: web.Request):
    student = await require_student(request)
    student_id = student["id"]

    conn = get_db_connection()
    try:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT 
                r.id, r.grade, r.position, r.points, r.published_at,
                e.name as event_name, e.event_code, e.fest_category, e.item_type
            FROM results r
            JOIN events e ON r.event_id = e.id
            WHERE r.student_id = ? AND r.registration_type = 'individual' AND r.status = 'published'
            ORDER BY r.published_at DESC;
        """, (student_id,))
        individual_results = [dict(r) for r in cursor.fetchall()]

        cursor.execute("""
            SELECT 
                r.id, r.grade, r.position, r.points, r.published_at,
                gr.team_name, gr.registration_code, e.name as event_name, e.event_code, e.fest_category, e.item_type
            FROM results r
            JOIN group_registrations gr ON r.registration_id = gr.id
            JOIN group_members gm ON gm.group_registration_id = gr.id
            JOIN events e ON r.event_id = e.id
            WHERE gm.student_id = ? AND r.registration_type = 'group' AND r.status = 'published'
            ORDER BY r.published_at DESC;
        """, (student_id,))
        group_results = [dict(r) for r in cursor.fetchall()]

        total_points = sum(r["points"] for r in individual_results) + sum(r["points"] for r in group_results)

        return web.json_response({
            "success": True,
            "total_points": total_points,
            "individual_results": individual_results,
            "group_results": group_results
        })
    finally:
        conn.close()


@student_routes.get("/api/student/my-results/pdf")
async def get_my_results_pdf(request: web.Request):
    """Downloads the authenticated student's published results as a PDF table (Vertical by default)."""
    student = await require_student(request)
    layout = parse_pdf_layout_params(request.query)
    conn = get_db_connection()
    try:
        pdf_bytes = generate_student_results_pdf(
            conn,
            student,
            landscape_mode=layout["landscape_mode"],
            rows_per_page=layout["rows_per_page"],
            row_height_mm=layout["row_height_mm"],
        )
        filename = f"meliora_my_results_{student['reg_no']}.pdf"
        return web.Response(
            body=pdf_bytes,
            content_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    finally:
        conn.close()

@student_routes.get("/api/student/qr/{token}")
async def get_qr_svg(request: web.Request):
    student = await require_student(request)
    token = request.match_info["token"]

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT qr.*, e.name as event_name, e.venue, e.event_date, e.event_time,
                   ir.registration_code as ind_code, gr.registration_code as grp_code, gr.team_name
            FROM qr_codes qr
            LEFT JOIN individual_registrations ir ON qr.registration_type = 'individual' AND qr.registration_id = ir.id
            LEFT JOIN group_registrations gr ON qr.registration_type = 'group' AND qr.registration_id = gr.id
            LEFT JOIN events e ON (ir.event_id = e.id OR gr.event_id = e.id)
            WHERE qr.qr_token = ?;
        """, (token,))
        qr = cursor.fetchone()

        if not qr:
            return web.json_response({"error": "QR code token not found."}, status=404)

        svg_content = render_qr_svg(token)
        return web.Response(text=svg_content, content_type="image/svg+xml")
    finally:
        conn.close()
