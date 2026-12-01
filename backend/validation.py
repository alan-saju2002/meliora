import io
import sqlite3
from typing import Dict, Any, List, Optional, Tuple
from .config import LIMITS
from .database import get_db_connection

try:
    from PIL import Image as _PILImage
except (ImportError, OSError):
    _PILImage = None


def detect_image_format(image_bytes: bytes) -> str:
    """Detect uploaded image format ('png', 'jpeg', 'webp') using Pillow or header magic bytes."""
    if _PILImage is not None:
        img = _PILImage.open(io.BytesIO(image_bytes))
        return (img.format or "").lower()
    if image_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if image_bytes.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if len(image_bytes) >= 12 and image_bytes[:4] == b"RIFF" and image_bytes[8:12] == b"WEBP":
        return "webp"
    raise ValueError("Unrecognized or corrupted image header")

class ValidationError(Exception):
    """Custom exception raised when registration rules or limits are violated."""
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


def ensure_global_registration_open(conn: sqlite3.Connection) -> None:
    """Raises ValidationError if global festival registration has been closed by Master."""
    row = conn.execute(
        "SELECT registration_open, registration_closed_message FROM festival_settings WHERE id = 1;"
    ).fetchone()
    if row is not None and row["registration_open"] == 0:
        msg = (row["registration_closed_message"] or "").strip() or (
            "Registrations are currently closed by the festival administration."
        )
        raise ValidationError(msg)

def validate_individual_registration(
    conn: sqlite3.Connection,
    student_id: int,
    event_id: int
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Validates all rules for an individual event registration inside the provided connection/transaction.
    Returns (student_dict, event_dict) if valid, or raises ValidationError.
    """
    cursor = conn.cursor()
    ensure_global_registration_open(conn)

    # 1. Verify student exists and is active
    cursor.execute("""
        SELECT s.*, c.name as college_name 
        FROM students s
        JOIN colleges c ON s.college_id = c.id
        WHERE s.id = ? AND s.status = 'active';
    """, (student_id,))
    student = cursor.fetchone()
    if not student:
        raise ValidationError("Student not found or account is not active.")
    student_dict = dict(student)

    # 2. Verify event exists and is an individual event
    cursor.execute("""
        SELECT * FROM events WHERE id = ?;
    """, (event_id,))
    event = cursor.fetchone()
    if not event:
        raise ValidationError("Event not found.")
    event_dict = dict(event)

    if event_dict["item_type"] != "individual":
        raise ValidationError(f"Event '{event_dict['name']}' is a group event, not an individual event.")

    # 3. Verify event registration status
    if event_dict["registration_status"] != "open":
        raise ValidationError(
            f"Registration for '{event_dict['name']}' is currently {event_dict['registration_status'].upper()}."
        )

    # 4. Check existing registration for this student and event
    cursor.execute("""
        SELECT id, status FROM individual_registrations 
        WHERE event_id = ? AND student_id = ? AND status != 'cancelled';
    """, (event_id, student_id))
    existing = cursor.fetchone()
    if existing:
        if existing["status"] == "reversed":
            raise ValidationError(
                f"You previously had a registration for '{event_dict['name']}' which was reversed by administration. Please contact helpdesk."
            )
        raise ValidationError(f"Student {student_dict['reg_no']} is already registered for '{event_dict['name']}'.")

    # 5. Check student's independent participation limit
    fest_category = event_dict["fest_category"]
    if fest_category == "literary":
        max_allowed = LIMITS["literary_individual_per_student"]
        limit_desc = "Literary Fest (Day 1) individual events"
        cursor.execute("""
            SELECT COUNT(*) FROM individual_registrations ir
            JOIN events e ON ir.event_id = e.id
            WHERE ir.student_id = ? AND e.fest_category = 'literary' AND ir.status = 'confirmed';
        """, (student_id,))
    elif fest_category == "arts":
        max_allowed = LIMITS["arts_individual_per_student"]
        limit_desc = "Arts Fest (Day 2) individual events"
        cursor.execute("""
            SELECT COUNT(*) FROM individual_registrations ir
            JOIN events e ON ir.event_id = e.id
            WHERE ir.student_id = ? AND e.fest_category = 'arts' AND e.item_type = 'individual' AND ir.status = 'confirmed';
        """, (student_id,))
    else:
        max_allowed = 2
        limit_desc = "individual events"
        cursor.execute("""
            SELECT COUNT(*) FROM individual_registrations 
            WHERE student_id = ? AND status = 'confirmed';
        """, (student_id,))

    current_student_count = cursor.fetchone()[0]
    if current_student_count >= max_allowed:
        raise ValidationError(
            f"Student participation limit reached: You can register for at most {max_allowed} {limit_desc}. (Currently registered: {current_student_count})"
        )

    # 6. Check college participation limits for this individual event
    cursor.execute("""
        SELECT COUNT(*) FROM individual_registrations 
        WHERE event_id = ? AND college_id = ? AND status = 'confirmed';
    """, (event_id, student_dict["college_id"]))
    college_registered_count = cursor.fetchone()[0]

    max_college_limit = (
        LIMITS["literary_per_college_per_event"] 
        if fest_category == "literary" 
        else LIMITS["arts_individual_per_college_per_event"]
    )
    if college_registered_count >= max_college_limit:
        raise ValidationError(
            f"College quota exhausted: Maximum {max_college_limit} participants per college are permitted for '{event_dict['name']}'. ({student_dict['college_name']} already has {college_registered_count} confirmed registrations)"
        )

    return student_dict, event_dict

def validate_group_registration(
    conn: sqlite3.Connection,
    leader_student_id: int,
    event_id: int,
    team_name: str,
    member_reg_numbers: List[str]
) -> Tuple[Dict[str, Any], Dict[str, Any], List[Dict[str, Any]]]:
    """
    Validates all rules for a group event registration.
    Returns (leader_dict, event_dict, all_members_list) or raises ValidationError.
    """
    cursor = conn.cursor()
    ensure_global_registration_open(conn)

    if not team_name or not team_name.strip():
        raise ValidationError("Team name is required.")
    team_name = team_name.strip()

    # 1. Verify leader exists and is active
    cursor.execute("""
        SELECT s.*, c.name as college_name 
        FROM students s
        JOIN colleges c ON s.college_id = c.id
        WHERE s.id = ? AND s.status = 'active';
    """, (leader_student_id,))
    leader = cursor.fetchone()
    if not leader:
        raise ValidationError("Team leader not found or account is not active.")
    leader_dict = dict(leader)
    college_id = leader_dict["college_id"]
    college_name = leader_dict["college_name"]

    # 2. Verify event exists and is a group event
    cursor.execute("SELECT * FROM events WHERE id = ?;", (event_id,))
    event = cursor.fetchone()
    if not event:
        raise ValidationError("Event not found.")
    event_dict = dict(event)

    if event_dict["item_type"] != "group":
        raise ValidationError(f"Event '{event_dict['name']}' is an individual event, not a group event.")

    # 3. Verify event registration status
    if event_dict["registration_status"] != "open":
        raise ValidationError(
            f"Registration for '{event_dict['name']}' is currently {event_dict['registration_status'].upper()}."
        )

    # 4. Check College Participation Limit (Arts Fest Group: Exactly ONE team per college per group event)
    cursor.execute("""
        SELECT id, team_name FROM group_registrations 
        WHERE event_id = ? AND college_id = ? AND status = 'confirmed';
    """, (event_id, college_id))
    existing_team = cursor.fetchone()
    if existing_team:
        raise ValidationError(
            f"College quota reached: Only {LIMITS['arts_group_teams_per_college_per_event']} team per college is permitted for '{event_dict['name']}'. Team '{existing_team['team_name']}' is already confirmed for {college_name}."
        )

    # 5. Clean & deduplicate member registration numbers list (leader + provided members)
    all_reg_numbers = [leader_dict["reg_no"].strip().upper()]
    for r in member_reg_numbers:
        r_clean = r.strip().upper()
        if not r_clean:
            continue
        if r_clean in all_reg_numbers:
            raise ValidationError(f"Duplicate team member specified: Registration Number {r_clean} was entered more than once.")
        all_reg_numbers.append(r_clean)

    # 6. Check team size limit
    total_team_size = len(all_reg_numbers)
    max_team_size = event_dict.get("max_team_size", 10) or 10
    if total_team_size > max_team_size:
        raise ValidationError(
            f"Team size exceeds event limit: '{event_dict['name']}' allows at most {max_team_size} members. (Submitted team has {total_team_size} members)"
        )
    if total_team_size < 2:
        raise ValidationError(
            f"A group event requires at least 2 participants (leader + at least 1 member). Provided: {total_team_size} participant."
        )

    # 7. Validate each team member against the database
    validated_members = []
    max_group_per_student = LIMITS["arts_group_per_student"]

    for reg_no in all_reg_numbers:
        cursor.execute("""
            SELECT s.*, c.name as college_name 
            FROM students s
            JOIN colleges c ON s.college_id = c.id
            WHERE UPPER(s.reg_no) = ? AND s.status = 'active';
        """, (reg_no,))
        member = cursor.fetchone()
        if not member:
            raise ValidationError(
                f"Invalid team member: Registration Number '{reg_no}' is not a registered or active student."
            )
        member_dict = dict(member)

        # Enforce same college rule
        if member_dict["college_id"] != college_id:
            raise ValidationError(
                f"College mismatch: Member {member_dict['name']} ({member_dict['reg_no']}) belongs to '{member_dict['college_name']}', whereas the team represents '{college_name}'. All members of a group team must belong to the same college."
            )

        # Check if member is already in another team for this same event
        cursor.execute("""
            SELECT gr.team_name 
            FROM group_members gm
            JOIN group_registrations gr ON gm.group_registration_id = gr.id
            WHERE gm.student_id = ? AND gr.event_id = ? AND gr.status = 'confirmed';
        """, (member_dict["id"], event_id))
        already_in_event = cursor.fetchone()
        if already_in_event:
            raise ValidationError(
                f"Student {member_dict['name']} ({member_dict['reg_no']}) is already registered for this event under team '{already_in_event['team_name']}'."
            )

        # Check student group event participation limit (max 2 group events per student)
        cursor.execute("""
            SELECT COUNT(*) 
            FROM group_members gm
            JOIN group_registrations gr ON gm.group_registration_id = gr.id
            WHERE gm.student_id = ? AND gr.status = 'confirmed';
        """, (member_dict["id"],))
        group_events_count = cursor.fetchone()[0]
        if group_events_count >= max_group_per_student:
            raise ValidationError(
                f"Participation limit exceeded: Student {member_dict['name']} ({member_dict['reg_no']}) has already joined {group_events_count} group events. The maximum is {max_group_per_student}."
            )

        validated_members.append(member_dict)

    return leader_dict, event_dict, validated_members

