import csv
import io
import sqlite3
from typing import Dict, Any, List, Optional

from .pdf_service import format_date_ddmmyyyy


def generate_event_participants_csv(
    conn: sqlite3.Connection,
    event_id: int,
    college_id: Optional[int] = None,
) -> str:
    """
    Generates a CSV string of all participants for an event grouped by college,
    including admission and payment confirmation status.
    Opens directly in Microsoft Excel and spreadsheet tools.
    """
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM events WHERE id = ?;", (event_id,))
    event = cursor.fetchone()
    if not event:
        raise ValueError(f"Event ID {event_id} not found.")

    output = io.StringIO()
    writer = csv.writer(output)

    # Title Banner
    writer.writerow(["MELIORA - CSM INTER-EPARCHIAL ARTS FEST"])
    writer.writerow(["EVENT PARTICIPANTS & ADMISSION REPORT"])
    writer.writerow(["Event Code", event["event_code"]])
    writer.writerow(["Event Name", event["name"]])
    writer.writerow(["Category", event["fest_category"].upper(), event["item_type"].upper()])
    writer.writerow(["Date & Time", format_date_ddmmyyyy(event["event_date"]), event["event_time"]])
    writer.writerow(["Venue", event["venue"]])
    if college_id is not None:
        col_row = cursor.execute("SELECT name, code FROM colleges WHERE id = ?;", (college_id,)).fetchone()
        if col_row:
            writer.writerow(["College", f"{col_row['name']} ({col_row['code']})"])
    writer.writerow([])  # Blank row

    if event["item_type"] == "individual":
        # Individual event participants grouped by college
        writer.writerow([
            "College Code", "College Name", "Reg No", "Participant Name", 
            "Gender", "Phone", "Registration Code", "Payment Status", 
            "Admission Status", "Admission Time", "Admitted By"
        ])

        ind_query = """
            SELECT 
                c.code as college_code,
                c.name as college_name,
                s.reg_no,
                s.name as student_name,
                s.gender,
                s.phone,
                ir.registration_code,
                ir.status as reg_status,
                p.payment_status,
                ar.admission_time,
                ar.admitted_by_name
            FROM individual_registrations ir
            JOIN students s ON ir.student_id = s.id
            JOIN colleges c ON ir.college_id = c.id
            LEFT JOIN payment_records p ON ir.payment_record_id = p.id
            LEFT JOIN admission_records ar ON ar.registration_type = 'individual' AND ar.registration_id = ir.id
            WHERE ir.event_id = ? AND ir.status = 'confirmed'
        """
        ind_params: List[Any] = [event_id]
        if college_id is not None:
            ind_query += " AND ir.college_id = ?"
            ind_params.append(college_id)
        ind_query += " ORDER BY c.name ASC, s.name ASC;"
        cursor.execute(ind_query, ind_params)
        rows = cursor.fetchall()

        for r in rows:
            adm_status = "Admitted" if r["admission_time"] else "Pending"
            writer.writerow([
                r["college_code"],
                r["college_name"],
                r["reg_no"],
                r["student_name"],
                r["gender"],
                r["phone"],
                r["registration_code"],
                r["payment_status"] or "confirmed",
                adm_status,
                format_date_ddmmyyyy(r["admission_time"], include_time=True) if r["admission_time"] else "-",
                r["admitted_by_name"] or "-"
            ])

    else:
        # Group event participants grouped by college and team
        writer.writerow([
            "College Code", "College Name", "Team Name", "Role", "Reg No", 
            "Participant Name", "Gender", "Phone", "Registration Code", 
            "Payment Status", "Team Admission Status", "Admission Time", "Admitted By"
        ])

        grp_query = """
            SELECT 
                c.code as college_code,
                c.name as college_name,
                gr.id as group_id,
                gr.team_name,
                gr.registration_code,
                gr.status as reg_status,
                p.payment_status,
                ar.admission_time,
                ar.admitted_by_name,
                gm.role,
                s.reg_no,
                s.name as student_name,
                s.gender,
                s.phone
            FROM group_registrations gr
            JOIN colleges c ON gr.college_id = c.id
            JOIN group_members gm ON gm.group_registration_id = gr.id
            JOIN students s ON gm.student_id = s.id
            LEFT JOIN payment_records p ON gr.payment_record_id = p.id
            LEFT JOIN admission_records ar ON ar.registration_type = 'group' AND ar.registration_id = gr.id
            WHERE gr.event_id = ? AND gr.status = 'confirmed'
        """
        grp_params: List[Any] = [event_id]
        if college_id is not None:
            grp_query += " AND gr.college_id = ?"
            grp_params.append(college_id)
        grp_query += " ORDER BY c.name ASC, gr.team_name ASC, gm.role DESC, s.name ASC;"
        cursor.execute(grp_query, grp_params)
        rows = cursor.fetchall()

        for r in rows:
            adm_status = "Admitted" if r["admission_time"] else "Pending"
            writer.writerow([
                r["college_code"],
                r["college_name"],
                r["team_name"],
                r["role"].upper(),
                r["reg_no"],
                r["student_name"],
                r["gender"],
                r["phone"],
                r["registration_code"],
                r["payment_status"] or "confirmed",
                adm_status,
                format_date_ddmmyyyy(r["admission_time"], include_time=True) if r["admission_time"] else "-",
                r["admitted_by_name"] or "-"
            ])

    return output.getvalue()

