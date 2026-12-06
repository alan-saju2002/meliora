import sqlite3
from typing import Dict, Any, List, Optional
from .database import get_db_connection

def get_active_scoring_config(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Retrieves current active scoring configuration from database."""
    from .config import DEFAULT_SCORING
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM scoring_configurations 
        ORDER BY id DESC LIMIT 1;
    """)
    row = cursor.fetchone()
    if not row:
        return dict(DEFAULT_SCORING)
    cfg = dict(row)
    for k, default_v in DEFAULT_SCORING.items():
        if cfg.get(k) is None:
            cfg[k] = default_v
    return cfg

def compute_points_for_result(
    grade: str,
    position: str,
    config: Dict[str, Any],
    registration_type: str = "individual",
) -> float:
    """
    Computes total points for a result based on separate single-item, group-item, and grade scoring configuration.
    If cumulative_grade_points is False:
       points = prize points (if prize awarded) OR grade points (if no prize awarded).
    If cumulative_grade_points is True:
       points = prize points + grade points.
    """
    is_group = (registration_type or "").lower() == "group"
    if is_group:
        first_pts = float(config.get("group_first_prize_points", config.get("first_prize_points", 15)))
        second_pts = float(config.get("group_second_prize_points", config.get("second_prize_points", 10)))
        third_pts = float(config.get("group_third_prize_points", config.get("third_prize_points", 5)))
    else:
        first_pts = float(config.get("first_prize_points", 10))
        second_pts = float(config.get("second_prize_points", 6))
        third_pts = float(config.get("third_prize_points", 4))

    grade_a_pts = float(config.get("grade_a_points", 5))
    grade_b_pts = float(config.get("grade_b_points", 3))
    grade_c_pts = float(config.get("grade_c_points", 1))
    grade_d_pts = float(config.get("grade_d_points", 0))
    cumulative = bool(config.get("cumulative_grade_points", False))

    prize_map = {"First": first_pts, "Second": second_pts, "Third": third_pts}
    grade_map = {"A": grade_a_pts, "B": grade_b_pts, "C": grade_c_pts, "D": grade_d_pts}
    prize_points = prize_map.get(position, 0.0)
    grade_points = grade_map.get(grade, 0.0)

    if cumulative:
        return prize_points + grade_points
    return prize_points if prize_points > 0 else grade_points

def recalculate_all_result_points(conn: sqlite3.Connection):
    """
    Recalculates points stored on all published and draft results whenever scoring configuration changes.
    """
    config = get_active_scoring_config(conn)
    cursor = conn.cursor()
    cursor.execute("SELECT id, grade, position, registration_type FROM results;")
    results = cursor.fetchall()

    for r in results:
        pts = compute_points_for_result(
            r["grade"],
            r["position"],
            config,
            registration_type=r["registration_type"] or "individual",
        )
        cursor.execute("UPDATE results SET points = ? WHERE id = ?;", (pts, r["id"]))

def get_college_leaderboard(conn: Optional[sqlite3.Connection] = None) -> List[Dict[str, Any]]:
    """
    Calculates overall college leaderboard based strictly on published results.
    Deterministic tie-breaking:
    1. Total Points (descending)
    2. First Prizes count (descending)
    3. Second Prizes count (descending)
    4. Third Prizes count (descending)
    5. College Name (ascending)
    """
    should_close = False
    if conn is None:
        conn = get_db_connection()
        should_close = True

    cursor = conn.cursor()
    # Fetch all colleges
    cursor.execute("SELECT id, code, name, city FROM colleges ORDER BY name ASC;")
    colleges = [dict(r) for r in cursor.fetchall()]

    # Fetch published results
    cursor.execute("""
        SELECT r.college_id, r.points, r.position, r.grade, r.registration_type
        FROM results r
        WHERE r.status = 'published';
    """)
    results = cursor.fetchall()

    college_stats = {}
    for c in colleges:
        college_stats[c["id"]] = {
            "college_id": c["id"],
            "college_code": c["code"],
            "college_name": c["name"],
            "college_city": c["city"],
            "total_points": 0.0,
            "first_prizes": 0,
            "second_prizes": 0,
            "third_prizes": 0,
            "single_first": 0,
            "single_second": 0,
            "single_third": 0,
            "group_first": 0,
            "group_second": 0,
            "group_third": 0,
            "grade_a_count": 0,
            "grade_b_count": 0,
            "grade_c_count": 0,
            "total_events_won": 0
        }

    for res in results:
        cid = res["college_id"]
        if cid in college_stats:
            stats = college_stats[cid]
            stats["total_points"] += float(res["points"] or 0)
            pos = res["position"]
            reg_type = res["registration_type"]
            if pos == "First":
                stats["first_prizes"] += 1
                stats["total_events_won"] += 1
                if reg_type == "individual":
                    stats["single_first"] += 1
                elif reg_type == "group":
                    stats["group_first"] += 1
            elif pos == "Second":
                stats["second_prizes"] += 1
                stats["total_events_won"] += 1
                if reg_type == "individual":
                    stats["single_second"] += 1
                elif reg_type == "group":
                    stats["group_second"] += 1
            elif pos == "Third":
                stats["third_prizes"] += 1
                stats["total_events_won"] += 1
                if reg_type == "individual":
                    stats["single_third"] += 1
                elif reg_type == "group":
                    stats["group_third"] += 1

            grade = res["grade"]
            if grade == "A":
                stats["grade_a_count"] += 1
            elif grade == "B":
                stats["grade_b_count"] += 1
            elif grade == "C":
                stats["grade_c_count"] += 1

    leaderboard = list(college_stats.values())

    # Deterministic sorting
    leaderboard.sort(key=lambda x: (
        -x["total_points"],
        -x["first_prizes"],
        -x["second_prizes"],
        -x["third_prizes"],
        x["college_name"].lower()
    ))

    # Assign ranks with proper tie handling
    current_rank = 1
    for i, entry in enumerate(leaderboard):
        if i > 0:
            prev = leaderboard[i - 1]
            if (entry["total_points"] == prev["total_points"] and
                entry["first_prizes"] == prev["first_prizes"] and
                entry["second_prizes"] == prev["second_prizes"] and
                entry["third_prizes"] == prev["third_prizes"]):
                entry["rank"] = prev["rank"]
                entry["is_tie"] = True
                prev["is_tie"] = True
            else:
                entry["rank"] = i + 1
                entry["is_tie"] = False
        else:
            entry["rank"] = 1
            entry["is_tie"] = False

    if should_close:
        conn.close()

    return leaderboard

def get_student_leaderboard(gender_filter: Optional[str] = None, conn: Optional[sqlite3.Connection] = None) -> List[Dict[str, Any]]:
    """
    Calculates individual student leaderboard for Male or Female students.
    Includes points from both individual events and member points in group events.
    """
    should_close = False
    if conn is None:
        conn = get_db_connection()
        should_close = True

    cursor = conn.cursor()

    # Query all active students (optionally filtered by gender)
    query = """
        SELECT s.id, s.reg_no, s.name, s.gender, s.college_id, c.name as college_name, c.code as college_code
        FROM students s
        JOIN colleges c ON s.college_id = c.id
        WHERE s.status = 'active'
    """
    params = []
    if gender_filter:
        query += " AND s.gender = ?"
        params.append(gender_filter)
    query += " ORDER BY s.name ASC;"

    cursor.execute(query, params)
    students = [dict(r) for r in cursor.fetchall()]

    student_stats = {}
    for s in students:
        student_stats[s["id"]] = {
            "student_id": s["id"],
            "reg_no": s["reg_no"],
            "name": s["name"],
            "gender": s["gender"],
            "college_id": s["college_id"],
            "college_name": s["college_name"],
            "college_code": s["college_code"],
            "total_points": 0.0,
            "first_prizes": 0,
            "second_prizes": 0,
            "third_prizes": 0,
            "grade_a_count": 0,
            "grade_b_count": 0,
            "grade_c_count": 0,
            "prizes_breakdown": []
        }

    # 1. Published individual results
    cursor.execute("""
        SELECT r.student_id, r.points, r.position, r.grade, e.name as event_name, e.fest_category
        FROM results r
        JOIN events e ON r.event_id = e.id
        WHERE r.status = 'published' AND r.registration_type = 'individual' AND r.student_id IS NOT NULL;
    """)
    for r in cursor.fetchall():
        sid = r["student_id"]
        if sid in student_stats:
            stats = student_stats[sid]
            pts = float(r["points"] or 0)
            stats["total_points"] += pts
            pos = r["position"]
            if pos == "First":
                stats["first_prizes"] += 1
            elif pos == "Second":
                stats["second_prizes"] += 1
            elif pos == "Third":
                stats["third_prizes"] += 1

            grade = r["grade"]
            if grade == "A":
                stats["grade_a_count"] += 1
            elif grade == "B":
                stats["grade_b_count"] += 1
            elif grade == "C":
                stats["grade_c_count"] += 1

            if pos != "None" or r["grade"] != "None":
                stats["prizes_breakdown"].append({
                    "event_name": r["event_name"],
                    "position": pos,
                    "grade": r["grade"],
                    "points": pts,
                    "type": "Individual"
                })

    # 2. Published group results: every member gets the group points and prize recorded
    cursor.execute("""
        SELECT r.registration_id as group_reg_id, r.points, r.position, r.grade, e.name as event_name, gr.team_name
        FROM results r
        JOIN group_registrations gr ON r.registration_id = gr.id
        JOIN events e ON r.event_id = e.id
        WHERE r.status = 'published' AND r.registration_type = 'group';
    """)
    group_results = cursor.fetchall()
    for gr in group_results:
        # Find all members for this group registration
        cursor.execute("""
            SELECT student_id FROM group_members WHERE group_registration_id = ?;
        """, (gr["group_reg_id"],))
        members = cursor.fetchall()
        pts = float(gr["points"] or 0)
        pos = gr["position"]

        for m in members:
            sid = m["student_id"]
            if sid in student_stats:
                stats = student_stats[sid]
                stats["total_points"] += pts
                if pos == "First":
                    stats["first_prizes"] += 1
                elif pos == "Second":
                    stats["second_prizes"] += 1
                elif pos == "Third":
                    stats["third_prizes"] += 1

                grade = gr["grade"]
                if grade == "A":
                    stats["grade_a_count"] += 1
                elif grade == "B":
                    stats["grade_b_count"] += 1
                elif grade == "C":
                    stats["grade_c_count"] += 1

                if pos != "None" or gr["grade"] != "None":
                    stats["prizes_breakdown"].append({
                        "event_name": f"{gr['event_name']} ({gr['team_name']})",
                        "position": pos,
                        "grade": gr["grade"],
                        "points": pts,
                        "type": "Group"
                    })

    leaderboard = list(student_stats.values())

    # Deterministic sorting: points desc, first prizes desc, second desc, third desc, name asc
    leaderboard.sort(key=lambda x: (
        -x["total_points"],
        -x["first_prizes"],
        -x["second_prizes"],
        -x["third_prizes"],
        x["name"].lower()
    ))

    for i, entry in enumerate(leaderboard):
        if i > 0:
            prev = leaderboard[i - 1]
            if (entry["total_points"] == prev["total_points"] and
                entry["first_prizes"] == prev["first_prizes"] and
                entry["second_prizes"] == prev["second_prizes"] and
                entry["third_prizes"] == prev["third_prizes"]):
                entry["rank"] = prev["rank"]
                entry["is_tie"] = True
                prev["is_tie"] = True
            else:
                entry["rank"] = i + 1
                entry["is_tie"] = False
        else:
            entry["rank"] = 1
            entry["is_tie"] = False

    if should_close:
        conn.close()

    return leaderboard

