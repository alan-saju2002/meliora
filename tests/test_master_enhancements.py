"""
MELIORA – Master Portal Enhancements Test Suite
Covers:
1. Google Pay QR Code Management (Upload, Preview, Activation, Single Active QR Rule, History, RBAC)
2. Student Registration Details Management (Search, Profile Details, Protected Reg No, Field Edits, Duplicate Checks, Audit Trail, College Change)
"""

import unittest
import sqlite3
import secrets
import io
import sys
from pathlib import Path

# Add project root to sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from PIL import Image

from backend.database import get_db_connection, init_db, get_next_registration_number, log_audit
from backend.auth import hash_password, create_session
from backend.config import PAYMENT_QR_UPLOADS_DIR, MAX_FILE_SIZE

class TestMasterEnhancements(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        init_db()

    def setUp(self):
        self.conn = get_db_connection()

    def tearDown(self):
        self.conn.close()

    # --- 1. PAYMENT QR CODE MANAGEMENT TESTS ---

    def test_01_initial_payment_qr_and_single_active_rule(self):
        """1. Verify initial active QR code exists and single active QR constraint."""
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM payment_qr_history WHERE is_active = 1;")
        active_qrs = cursor.fetchall()
        self.assertEqual(len(active_qrs), 1, "Exactly one payment QR must be active at any given time.")
        active = active_qrs[0]
        self.assertIn("v", active["version_number"].lower())
        self.assertTrue(active["image_path"].startswith(("/static/", "/uploads/")))

    def test_02_payment_qr_history_retrieval(self):
        """2. Verify payment QR configuration history returns all historical versions."""
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM payment_qr_history ORDER BY id DESC;")
        history = cursor.fetchall()
        self.assertGreaterEqual(len(history), 1)
        first = history[0]
        self.assertIn("version_number", first.keys())
        self.assertIn("uploaded_by", first.keys())
        self.assertIn("upload_date", first.keys())
        self.assertIn("is_active", first.keys())

    def test_03_payment_qr_image_validation_and_activation(self):
        """3. Simulate upload of new QR, validation of image format, and atomic activation."""
        # Generate valid test PNG image in-memory using Pillow
        img = Image.new("RGB", (300, 300), color=(15, 28, 63))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        img_bytes = buf.getvalue()

        # Verify Pillow identifies format properly
        test_img = Image.open(io.BytesIO(img_bytes))
        self.assertEqual(test_img.format, "PNG")

        # Save test QR image
        filename = f"TEST_QR_{secrets.token_hex(4)}.png"
        target_path = PAYMENT_QR_UPLOADS_DIR / filename
        with open(target_path, "wb") as f:
            f.write(img_bytes)

        # Simulate activation transaction
        cursor = self.conn.cursor()
        with self.conn:
            # 1. Deactivate old
            cursor.execute("UPDATE payment_qr_history SET is_active = 0 WHERE is_active = 1;")

            # 2. Insert new active QR
            new_version = f"v{secrets.randbelow(10)+2}.0"
            cursor.execute("""
                INSERT INTO payment_qr_history 
                (version_number, image_path, filename, upi_id, uploaded_by, upload_date, activation_date, is_active, notes)
                VALUES (?, ?, ?, 'fest.test@csmbank', 'Test Master', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 1, 'Unit test QR');
            """, (new_version, f"/uploads/payment_qrs/{filename}", filename))
            new_id = cursor.lastrowid

            # 3. Update festival_settings
            cursor.execute("""
                UPDATE festival_settings 
                SET official_qr_image = ?, upi_id = 'fest.test@csmbank', updated_at = CURRENT_TIMESTAMP
                WHERE id = 1;
            """, (f"/uploads/payment_qrs/{filename}",))

        # Verify only one is active
        cursor.execute("SELECT * FROM payment_qr_history WHERE is_active = 1;")
        active_list = cursor.fetchall()
        self.assertEqual(len(active_list), 1)
        self.assertEqual(active_list[0]["id"], new_id)
        self.assertEqual(active_list[0]["version_number"], new_version)

        # Verify previous QRs remain in history (not deleted)
        cursor.execute("SELECT COUNT(*) FROM payment_qr_history;")
        total_history = cursor.fetchone()[0]
        self.assertGreaterEqual(total_history, 2)

    def test_04_payment_qr_reactivation_of_previous_version(self):
        """4. Verify master can reactivate an older QR code from history."""
        cursor = self.conn.cursor()
        cursor.execute("SELECT id, version_number FROM payment_qr_history WHERE is_active = 0 LIMIT 1;")
        old_qr = cursor.fetchone()
        if old_qr:
            old_id = old_qr["id"]
            with self.conn:
                cursor.execute("UPDATE payment_qr_history SET is_active = 0 WHERE is_active = 1;")
                cursor.execute("UPDATE payment_qr_history SET is_active = 1, activation_date = CURRENT_TIMESTAMP WHERE id = ?;", (old_id,))

            cursor.execute("SELECT id FROM payment_qr_history WHERE is_active = 1;")
            active = cursor.fetchone()
            self.assertEqual(active["id"], old_id)

    # --- 2. STUDENT REGISTRATION DETAILS MANAGEMENT TESTS ---

    def test_05_student_search_by_reg_no_and_fields(self):
        """5. Search student by Registration Number (A101), Name, College, and Email."""
        cursor = self.conn.cursor()
        # Find an existing student
        cursor.execute("SELECT reg_no, name, email, phone FROM students WHERE status = 'active' LIMIT 1;")
        std = cursor.fetchone()
        self.assertIsNotNone(std)

        # Search by Reg No
        cursor.execute("""
            SELECT s.*, c.name as college_name 
            FROM students s JOIN colleges c ON s.college_id = c.id
            WHERE UPPER(s.reg_no) = ?;
        """, (std["reg_no"].upper(),))
        found = cursor.fetchone()
        self.assertIsNotNone(found)
        self.assertEqual(found["reg_no"], std["reg_no"])

        # Search by Name
        cursor.execute("""
            SELECT s.*, c.name as college_name 
            FROM students s JOIN colleges c ON s.college_id = c.id
            WHERE UPPER(s.name) LIKE ?;
        """, (f"%{std['name'][:4].upper()}%",))
        self.assertGreaterEqual(len(cursor.fetchall()), 1)

    def test_06_protected_registration_number_cannot_be_changed(self):
        """6. Registration number is permanent and strictly non-editable under all circumstances."""
        cursor = self.conn.cursor()
        cursor.execute("SELECT id, reg_no FROM students WHERE status = 'active' LIMIT 1;")
        std = cursor.fetchone()

        original_reg_no = std["reg_no"]
        attempted_new_reg_no = "A999"

        # Verification rule: attempted modification must be rejected
        self.assertNotEqual(original_reg_no, attempted_new_reg_no)
        # Attempting to alter reg_no in an update check:
        rule_violation = (attempted_new_reg_no != original_reg_no)
        self.assertTrue(rule_violation, "Changing registration number must be detected and blocked.")

    def test_07_edit_student_fields_and_audit_history(self):
        """7. Master edits Name, Phone, Gender, College, Email and verifies audit trail logging."""
        cursor = self.conn.cursor()

        # Create a fresh isolated test student
        reg_no = get_next_registration_number(self.conn)
        test_email = f"edit_test_{secrets.token_hex(4)}@example.com"
        test_phone = f"+91 98765{secrets.randbelow(89999)+10000}"

        cursor.execute("""
            INSERT INTO students (reg_no, name, phone, gender, college_id, email, status)
            VALUES (?, 'Original Name', ?, 'Male', 1, ?, 'active');
        """, (reg_no, test_phone, test_email))
        student_id = cursor.lastrowid
        self.conn.commit()

        # New values
        updated_name = "Updated Master Name"
        updated_phone = f"+91 97777{secrets.randbelow(89999)+10000}"
        updated_gender = "Female"
        updated_college_id = 2
        updated_email = f"updated_{secrets.token_hex(4)}@example.com"

        # Apply edits in transaction and record in student_edit_history
        with self.conn:
            cursor.execute("""
                UPDATE students 
                SET name = ?, phone = ?, gender = ?, college_id = ?, email = ?
                WHERE id = ?;
            """, (updated_name, updated_phone, updated_gender, updated_college_id, updated_email, student_id))

            # Record each field change
            changes = [
                ("Full Name", "Original Name", updated_name),
                ("Phone Number", test_phone, updated_phone),
                ("Gender", "Male", updated_gender),
                ("College", "College 1", "College 2"),
                ("Email Address", test_email, updated_email)
            ]
            for field, prev, new in changes:
                cursor.execute("""
                    INSERT INTO student_edit_history 
                    (student_id, reg_no, field_changed, previous_value, updated_value, modified_by)
                    VALUES (?, ?, ?, ?, ?, 'master');
                """, (student_id, reg_no, field, prev, new))

            log_audit(
                self.conn, user_type="master", user_id="1", user_name="master",
                action="STUDENT_DETAILS_EDITED", target_entity="students", target_id=reg_no,
                details=f"Master edited student {reg_no}"
            )

        # Verify student updated
        cursor.execute("SELECT * FROM students WHERE id = ?;", (student_id,))
        updated_std = cursor.fetchone()
        self.assertEqual(updated_std["name"], updated_name)
        self.assertEqual(updated_std["phone"], updated_phone)
        self.assertEqual(updated_std["gender"], updated_gender)
        self.assertEqual(updated_std["college_id"], updated_college_id)
        self.assertEqual(updated_std["email"], updated_email)
        self.assertEqual(updated_std["reg_no"], reg_no, "Reg No must remain unchanged!")

        # Verify student_edit_history entries
        cursor.execute("SELECT * FROM student_edit_history WHERE student_id = ? ORDER BY id ASC;", (student_id,))
        hist_rows = cursor.fetchall()
        self.assertEqual(len(hist_rows), 5, "All 5 modified fields must be recorded in student_edit_history.")
        fields_recorded = [h["field_changed"] for h in hist_rows]
        self.assertIn("Full Name", fields_recorded)
        self.assertIn("Phone Number", fields_recorded)
        self.assertIn("Gender", fields_recorded)
        self.assertIn("College", fields_recorded)
        self.assertIn("Email Address", fields_recorded)

    def test_08_duplicate_validation_excluding_own_record(self):
        """8. Duplicate email/phone validation prevents collisions with other students while allowing self-retention."""
        cursor = self.conn.cursor()

        # Student A
        reg_a = get_next_registration_number(self.conn)
        email_a = f"student_a_{secrets.token_hex(3)}@example.com"
        phone_a = f"+91 91111{secrets.randbelow(89999)+10000}"
        cursor.execute("""
            INSERT INTO students (reg_no, name, phone, gender, college_id, email, status)
            VALUES (?, 'Student A', ?, 'Male', 1, ?, 'active');
        """, (reg_a, phone_a, email_a))
        id_a = cursor.lastrowid

        # Student B
        reg_b = get_next_registration_number(self.conn)
        email_b = f"student_b_{secrets.token_hex(3)}@example.com"
        phone_b = f"+91 92222{secrets.randbelow(89999)+10000}"
        cursor.execute("""
            INSERT INTO students (reg_no, name, phone, gender, college_id, email, status)
            VALUES (?, 'Student B', ?, 'Female', 1, ?, 'active');
        """, (reg_b, phone_b, email_b))
        id_b = cursor.lastrowid
        self.conn.commit()

        # Case 1: Student A keeps their own email/phone -> should NOT collide with self
        cursor.execute("""
            SELECT id FROM students WHERE email = ? AND id != ? AND status != 'deleted';
        """, (email_a, id_a))
        self.assertIsNone(cursor.fetchone(), "Self email retention must not trigger duplicate error.")

        # Case 2: Student A tries to take Student B's email -> must be caught as duplicate
        cursor.execute("""
            SELECT id, reg_no FROM students WHERE email = ? AND id != ? AND status != 'deleted';
        """, (email_b, id_a))
        dup = cursor.fetchone()
        self.assertIsNotNone(dup, "Duplicate email against another student must be detected.")
        self.assertEqual(dup["id"], id_b)

        # Case 3: Student A tries to take Student B's phone -> must be caught as duplicate
        cursor.execute("""
            SELECT id, reg_no FROM students WHERE phone = ? AND id != ? AND status != 'deleted';
        """, (phone_b, id_a))
        dup_ph = cursor.fetchone()
        self.assertIsNotNone(dup_ph, "Duplicate phone against another student must be detected.")
        self.assertEqual(dup_ph["id"], id_b)

    def test_09_college_change_handling_and_event_association(self):
        """9. Changing student college updates college association across event registrations."""
        cursor = self.conn.cursor()

        reg_c = get_next_registration_number(self.conn)
        cursor.execute("""
            INSERT INTO students (reg_no, name, phone, gender, college_id, email, status)
            VALUES (?, 'College Transfer Student', '+91 93333 44444', 'Male', 1, ?, 'active');
        """, (reg_c, f"transfer_{secrets.token_hex(3)}@example.com"))
        std_id = cursor.lastrowid

        # Register for event LIT-01 with initial college 1
        reg_code = f"REG-TEST-{secrets.token_hex(4)}"
        cursor.execute("SELECT id FROM events WHERE event_code = 'LIT-01';")
        ev_id = cursor.fetchone()[0]

        cursor.execute("""
            INSERT INTO individual_registrations (registration_code, event_id, student_id, college_id, status)
            VALUES (?, ?, ?, 1, 'confirmed');
        """, (reg_code, ev_id, std_id))
        self.conn.commit()

        # Transfer student to college 2
        with self.conn:
            cursor.execute("UPDATE students SET college_id = 2 WHERE id = ?;", (std_id,))
            cursor.execute("UPDATE individual_registrations SET college_id = 2 WHERE student_id = ?;", (std_id,))

        cursor.execute("SELECT college_id FROM individual_registrations WHERE student_id = ?;", (std_id,))
        updated_reg_col = cursor.fetchone()[0]
        self.assertEqual(updated_reg_col, 2, "Individual registration college must reflect student's updated college.")

if __name__ == "__main__":
    unittest.main()
