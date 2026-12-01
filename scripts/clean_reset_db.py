import sqlite3
from pathlib import Path
import sys

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from backend.config import DB_PATH, STUDENT_REG_START

def reset_all_registrations_and_points():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("PRAGMA foreign_keys = OFF;")

    tables_to_clear = [
        "results",
        "admission_records",
        "group_members",
        "group_registrations",
        "individual_registrations",
        "qr_codes",
        "payment_records",
        "student_edit_history",
        "user_sessions",
        "students"
    ]

    for table in tables_to_clear:
        cursor.execute(f"DELETE FROM {table};")
        cursor.execute("DELETE FROM sqlite_sequence WHERE name = ?;", (table,))

    # Keep only the exact 24 official CSM colleges
    cursor.execute("DELETE FROM colleges WHERE id > 24;")

    # Reset registration sequence to 100 so the next registered student is A101
    start_val = STUDENT_REG_START - 1
    cursor.execute(
        "UPDATE registration_sequences SET current_value = ? WHERE sequence_name = 'student_reg';",
        (start_val,)
    )
    cursor.execute(
        "UPDATE registration_counters SET current_value = ? WHERE counter_name = 'student_reg';",
        (start_val,)
    )

    cursor.execute("PRAGMA foreign_keys = ON;")
    conn.commit()
    cursor.execute("VACUUM;")

    print("==================================================")
    print("MELIORA DATABASE - FULL ZERO RESET COMPLETE")
    print("==================================================")
    for table in tables_to_clear:
        cursor.execute(f"SELECT COUNT(*) FROM {table};")
        print(f"✓ {table}: {cursor.fetchone()[0]}")

    cursor.execute("SELECT COUNT(*) FROM colleges;")
    print(f"✓ colleges (official CSM): {cursor.fetchone()[0]}")

    cursor.execute("SELECT current_value FROM registration_sequences WHERE sequence_name = 'student_reg';")
    print(f"✓ Next sequence start: {cursor.fetchone()[0]} (Next student -> A101)")

    # Verify all college points are zero
    cursor.execute("""
        SELECT COALESCE(SUM(points), 0.0) FROM results;
    """)
    print(f"✓ Total festival points in DB: {cursor.fetchone()[0]}")
    print("==================================================")

    conn.close()

if __name__ == "__main__":
    reset_all_registrations_and_points()
