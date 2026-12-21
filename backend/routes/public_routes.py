import sqlite3
from aiohttp import web
from ..database import get_db_connection
from ..scoring import get_college_leaderboard, get_student_leaderboard
from ..pdf_service import generate_leaderboard_pdf, generate_overall_results_pdf, parse_pdf_layout_params

public_routes = web.RouteTableDef()

@public_routes.get("/api/public/festival-settings")
async def public_festival_settings(request: web.Request):
    """Returns public festival details: title, dates, venues, and registration open/closed status."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT festival_name, festival_subtitle, day1_date, day1_venue,
                   day2_date, day2_venue, registration_open, registration_closed_message,
                   whatsapp_group_link
            FROM festival_settings WHERE id = 1;
        """)
        row = cursor.fetchone()
        settings = dict(row) if row else {
            "festival_name": "MELIORA 2K27",
            "festival_subtitle": "CSM Inter-Eparchial Arts & Literary Fest",
            "day1_date": "Jan 10, 2026 • 09:30 AM",
            "day1_venue": "Assumption College Changanassery Autonomous",
            "day2_date": "Jan 17, 2026 • 09:30 AM",
            "day2_venue": "St Thomas College Palai Autonomous",
            "registration_open": 1,
            "registration_closed_message": "Registrations for MELIORA 2K27 are currently closed by the festival administration.",
            "whatsapp_group_link": "https://chat.whatsapp.com/LvLonmTLJcM3lWwM79tdmX"
        }
        settings["registration_open"] = bool(settings.get("registration_open", 1))
        return web.json_response({"success": True, "settings": settings})
    finally:
        conn.close()

@public_routes.get("/api/public/colleges")
async def public_get_colleges(request: web.Request):
    """Returns list of colleges for registration dropdown."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id, code, name, city FROM colleges ORDER BY name ASC;")
        colleges = [dict(r) for r in cursor.fetchall()]
        return web.json_response({"success": True, "colleges": colleges})
    finally:
        conn.close()

@public_routes.get("/api/public/events")
async def public_get_events(request: web.Request):
    """Returns all festival events categorized into Day 1 Literary and Day 2 Arts."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, event_code, name, fest_category, item_type, description, 
                   rules, instructions, event_date, event_time, venue, fee, max_team_size, registration_status
            FROM events
            ORDER BY fest_category DESC, item_type ASC, name ASC;
        """)
        events = [dict(r) for r in cursor.fetchall()]
        return web.json_response({"success": True, "events": events})
    finally:
        conn.close()

@public_routes.get("/api/public/leaderboard/colleges")
async def public_college_leaderboard(request: web.Request):
    """Overall college leaderboard with deterministic tie-breaking."""
    leaderboard = get_college_leaderboard()
    return web.json_response({"success": True, "leaderboard": leaderboard})

@public_routes.get("/api/public/leaderboard/male")
async def public_male_leaderboard(request: web.Request):
    """Male student leaderboard."""
    leaderboard = get_student_leaderboard(gender_filter="Male")
    return web.json_response({"success": True, "leaderboard": leaderboard})

@public_routes.get("/api/public/leaderboard/female")
async def public_female_leaderboard(request: web.Request):
    """Female student leaderboard."""
    leaderboard = get_student_leaderboard(gender_filter="Female")
    return web.json_response({"success": True, "leaderboard": leaderboard})

@public_routes.get("/api/public/support-contacts")
async def public_support_contacts(request: web.Request):
    """Public support & helpdesk contacts."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT name, role, phone, email, available_hours FROM support_contacts ORDER BY display_order ASC;")
        contacts = [dict(r) for r in cursor.fetchall()]
        return web.json_response({"success": True, "contacts": contacts})
    finally:
        conn.close()

@public_routes.get("/api/public/overall-results")
async def public_overall_results(request: web.Request):
    """Returns all published results grouped by event."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT e.id as event_id, e.name as event_name, e.event_code, e.fest_category, e.item_type,
                   r.id as result_id, r.grade, r.position, r.points, r.registration_type, r.published_at,
                   c.id as college_id, c.name as college_name, c.code as college_code,
                   CASE 
                     WHEN r.registration_type = 'individual' THEN s.name 
                     ELSE gr.team_name 
                   END as participant_name,
                   CASE 
                     WHEN r.registration_type = 'individual' THEN s.reg_no 
                     ELSE gr.registration_code 
                   END as participant_reg_no
            FROM results r
            JOIN events e ON r.event_id = e.id
            JOIN colleges c ON r.college_id = c.id
            LEFT JOIN students s ON r.student_id = s.id
            LEFT JOIN group_registrations gr ON r.registration_type = 'group' AND r.registration_id = gr.id
            WHERE r.status = 'published'
            ORDER BY e.fest_category DESC, e.name ASC, 
                     CASE r.position WHEN 'First' THEN 1 WHEN 'Second' THEN 2 WHEN 'Third' THEN 3 ELSE 4 END ASC,
                     r.points DESC;
        """)
        results = [dict(r) for r in cursor.fetchall()]

        # Group by event
        events_map = {}
        for r in results:
            eid = r["event_id"]
            if eid not in events_map:
                events_map[eid] = {
                    "event_id": eid,
                    "event_name": r["event_name"],
                    "event_code": r["event_code"],
                    "fest_category": r["fest_category"],
                    "item_type": r["item_type"],
                    "prizes": []
                }
            events_map[eid]["prizes"].append(r)

        return web.json_response({"success": True, "events": list(events_map.values())})
    finally:
        conn.close()


@public_routes.get("/api/public/results/pdf")
async def public_overall_results_pdf(request: web.Request):
    """Downloads published competition results as a PDF (Vertical by default, customizable layout)."""
    event_id_raw = (request.query.get("event_id") or "").strip()
    event_id = int(event_id_raw) if event_id_raw else None
    layout = parse_pdf_layout_params(request.query)
    conn = get_db_connection()
    try:
        pdf_bytes = generate_overall_results_pdf(
            conn,
            event_id=event_id,
            landscape_mode=layout["landscape_mode"],
            rows_per_page=layout["rows_per_page"],
            row_height_mm=layout["row_height_mm"],
            col_widths=layout["col_widths"],
        )
        filename = f"meliora_event_{event_id}_results.pdf" if event_id is not None else "meliora_overall_results.pdf"
        return web.Response(
            body=pdf_bytes,
            content_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    finally:
        conn.close()


@public_routes.get("/api/public/leaderboard/pdf")
async def public_leaderboard_pdf(request: web.Request):
    """Downloads College, Male, or Female leaderboard standings as a PDF table (Vertical by default)."""
    lb_type = (request.query.get("type") or "college").strip().lower()
    if lb_type not in ("college", "male", "female"):
        return web.json_response({"error": "Invalid leaderboard type."}, status=400)
    layout = parse_pdf_layout_params(request.query)
    conn = get_db_connection()
    try:
        pdf_bytes = generate_leaderboard_pdf(
            conn,
            lb_type=lb_type,
            landscape_mode=layout["landscape_mode"],
            rows_per_page=layout["rows_per_page"],
            row_height_mm=layout["row_height_mm"],
            col_widths=layout["col_widths"],
        )
        return web.Response(
            body=pdf_bytes,
            content_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="meliora_leaderboard_{lb_type}.pdf"'},
        )
    finally:
        conn.close()


@public_routes.get("/api/public/gallery")
async def public_get_gallery(request: web.Request):
    """Returns home page photo gallery images ordered for display."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, image_path, caption, display_order, created_at
            FROM gallery_photos
            ORDER BY display_order ASC, id DESC;
        """)
        photos = [dict(r) for r in cursor.fetchall()]
        return web.json_response({"success": True, "photos": photos})
    finally:
        conn.close()


@public_routes.get("/api/public/live-updates")
async def public_get_live_updates(request: web.Request):
    """Returns active running update board messages for the home page ticker."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, message, tag, display_order, updated_at
            FROM live_updates
            WHERE is_active = 1
            ORDER BY display_order ASC, id DESC;
        """)
        updates = [dict(r) for r in cursor.fetchall()]
        return web.json_response({"success": True, "updates": updates})
    finally:
        conn.close()


