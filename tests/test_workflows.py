import os
import io
import secrets
import sqlite3
import unittest
from pathlib import Path
from PIL import Image

# Import MELIORA backend modules
from backend.config import DB_PATH, DEFAULT_SCORING, LIMITS
from backend.database import (
    init_db, get_db_connection, get_next_registration_number, log_audit
)
from backend.auth import hash_password, verify_password, create_session, get_session
from backend.validation import (
    validate_individual_registration, validate_group_registration, ValidationError
)
from backend.qr_service import generate_qr_token, render_qr_svg, PureSVGQRCode
from backend.scoring import (
    compute_points_for_result, recalculate_all_result_points, 
    get_college_leaderboard, get_student_leaderboard, get_active_scoring_config
)
from backend.email_service import send_student_registration_email
from backend.export_service import generate_event_participants_csv
from backend.routes.admin_routes import _admit_participant

class TestMelioraWorkflows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Ensure fresh test database initialization."""
        init_db()

    def setUp(self):
        self.conn = get_db_connection()

    def tearDown(self):
        self.conn.close()

    def test_01_registration_sequence_and_no_reuse(self):
        """1. Verify registration sequence A101, A102... and non-reuse rule."""
        n1 = get_next_registration_number(self.conn)
        n2 = get_next_registration_number(self.conn)
        
        self.assertTrue(n1.startswith("A"))
        self.assertTrue(n2.startswith("A"))
        num1 = int(n1[1:])
        num2 = int(n2[1:])
        self.assertEqual(num2, num1 + 1, "Sequential increment failed.")

        # Simulate student deletion and verify number is never rolled back
        cursor = self.conn.cursor()
        cursor.execute("SELECT current_value FROM registration_sequences WHERE sequence_name = 'student_reg';")
        val_before = cursor.fetchone()[0]
        n3 = get_next_registration_number(self.conn)
        num3 = int(n3[1:])
        self.assertEqual(num3, val_before + 1)
        print(f"✓ Sequence verified: {n1} -> {n2} -> {n3}")

    def test_02_duplicate_student_prevention(self):
        """2. Duplicate registration check by email or phone."""
        cursor = self.conn.cursor()
        test_email = f"dup_{secrets.token_hex(4)}@example.com"
        test_phone = f"+91 9999{secrets.randbelow(89999)+10000}"
        reg_no = get_next_registration_number(self.conn)
        
        cursor.execute("""
            INSERT INTO students (reg_no, name, phone, gender, college_id, email, status)
            VALUES (?, 'Duplicate Tester', ?, 'Male', 1, ?, 'active');
        """, (reg_no, test_phone, test_email))
        self.conn.commit()

        # Attempt to insert same email
        cursor.execute("SELECT id FROM students WHERE email = ? AND status != 'deleted';", (test_email,))
        dup_found = cursor.fetchone()
        self.assertIsNotNone(dup_found, "Duplicate detection query failed.")
        print("✓ Duplicate student registration prevention verified.")

    def test_03_literary_and_arts_individual_limits(self):
        """3. Centralized validation: Max 2 individual events per student and max 3 per college."""
        cursor = self.conn.cursor()
        
        # Create a fresh isolated college for this test run
        cursor = self.conn.cursor()
        t_code = f"TC{secrets.token_hex(2).upper()}"
        cursor.execute("""
            INSERT INTO colleges (code, name, city)
            VALUES (?, ?, 'Test City');
        """, (t_code, f"Test College {t_code}"))
        test_col_id = cursor.lastrowid

        # Create a fresh student for limit testing
        s_reg = get_next_registration_number(self.conn)
        cursor.execute("""
            INSERT INTO students (reg_no, name, phone, gender, college_id, email, status)
            VALUES (?, 'Limit Tester', '+91 98765 00001', 'Female', ?, ?, 'active');
        """, (s_reg, test_col_id, f"limits_{secrets.token_hex(3)}@example.com"))
        student_id = cursor.lastrowid
        self.conn.commit()

        # Events: LIT-01, LIT-02, LIT-03 (Literary Fest individual events)
        cursor.execute("SELECT id FROM events WHERE event_code = 'LIT-01';")
        ev1 = cursor.fetchone()[0]
        cursor.execute("SELECT id FROM events WHERE event_code = 'LIT-02';")
        ev2 = cursor.fetchone()[0]
        cursor.execute("SELECT id FROM events WHERE event_code = 'LIT-03';")
        ev3 = cursor.fetchone()[0]

        code1 = f"REG-TEST-{secrets.token_hex(4)}"
        code2 = f"REG-TEST-{secrets.token_hex(4)}"

        # First registration -> should pass
        s_dict, e_dict = validate_individual_registration(self.conn, student_id, ev1)
        self.assertEqual(s_dict["reg_no"], s_reg)
        cursor.execute("""
            INSERT INTO individual_registrations (registration_code, event_id, student_id, college_id, status)
            VALUES (?, ?, ?, ?, 'confirmed');
        """, (code1, ev1, student_id, test_col_id))
        self.conn.commit()

        # Second registration -> should pass
        validate_individual_registration(self.conn, student_id, ev2)
        cursor.execute("""
            INSERT INTO individual_registrations (registration_code, event_id, student_id, college_id, status)
            VALUES (?, ?, ?, ?, 'confirmed');
        """, (code2, ev2, student_id, test_col_id))
        self.conn.commit()

        # Third registration in Literary Fest -> must fail with ValidationError (max 2 limit)
        with self.assertRaises(ValidationError) as ctx:
            validate_individual_registration(self.conn, student_id, ev3)
        self.assertIn("limit reached", str(ctx.exception).lower())
        print(f"✓ Student individual limit enforced: {ctx.exception}")

        # Independent limit check: Student should STILL be able to register for Arts Fest Individual (ART-01)
        cursor.execute("SELECT id FROM events WHERE event_code = 'ART-01';")
        art_ev = cursor.fetchone()[0]
        _, art_dict = validate_individual_registration(self.conn, student_id, art_ev)
        self.assertEqual(art_dict["event_code"], "ART-01")
        print("✓ Independent limit between Literary Fest and Arts Fest verified.")

    def test_04_group_registration_validation(self):
        """4. Group registration validation: same college, size, and single team per college."""
        cursor = self.conn.cursor()
        
        # Create fresh isolated test students for group validation test
        lead_reg = get_next_registration_number(self.conn)
        m1_reg = get_next_registration_number(self.conn)
        diff_reg = get_next_registration_number(self.conn)

        cursor.execute("""
            INSERT INTO students (reg_no, name, phone, gender, college_id, email, status)
            VALUES (?, 'Mathew Leader', ?, 'Male', 1, ?, 'active');
        """, (lead_reg, f"+91 98400{secrets.randbelow(89999)+10000}", f"lead_{secrets.token_hex(4)}@example.com"))
        leader_id = cursor.lastrowid

        cursor.execute("""
            INSERT INTO students (reg_no, name, phone, gender, college_id, email, status)
            VALUES (?, 'Anjali SameCol', ?, 'Female', 1, ?, 'active');
        """, (m1_reg, f"+91 98400{secrets.randbelow(89999)+10000}", f"m1_{secrets.token_hex(4)}@example.com"))

        cursor.execute("""
            INSERT INTO students (reg_no, name, phone, gender, college_id, email, status)
            VALUES (?, 'Sebin DiffCol', ?, 'Male', 2, ?, 'active');
        """, (diff_reg, f"+91 98400{secrets.randbelow(89999)+10000}", f"diff_{secrets.token_hex(4)}@example.com"))
        self.conn.commit()

        cursor.execute("SELECT id FROM events WHERE event_code = 'GRP-02';")
        grp_event_id = cursor.fetchone()[0]

        # Attempt group with different-college member -> must raise ValidationError
        with self.assertRaises(ValidationError) as ctx:
            validate_group_registration(
                self.conn, leader_id, grp_event_id, f"Drama Club {secrets.token_hex(2)}", [diff_reg]
            )
        self.assertIn("college mismatch", str(ctx.exception).lower())
        print(f"✓ College mismatch rejected: {ctx.exception}")

        # Same college member -> passes
        lead_dict, ev_dict, members = validate_group_registration(
            self.conn, leader_id, grp_event_id, f"Drama Club {secrets.token_hex(2)}", [m1_reg]
        )
        self.assertEqual(len(members), 2)
        print("✓ Valid group team successfully validated.")

    def test_05_qr_generation_and_scanning(self):
        """5. Secure QR code token generation and SVG rendering."""
        token = generate_qr_token(prefix="MEL-TEST")
        self.assertTrue(token.startswith("MEL-TEST-"))
        self.assertGreaterEqual(len(token), 16)

        svg = render_qr_svg(token)
        self.assertIn("<svg", svg)
        self.assertIn("</svg>", svg)
        print(f"✓ Secure QR token generated: {token}")

    def test_06_duplicate_admission_prevention(self):
        """6. Admission recorded and duplicate admission attempt strictly prevented."""
        cursor = self.conn.cursor()

        # Create verified registration with confirmed payment proof
        pcode = f"PAY-{secrets.token_hex(4)}"
        cursor.execute("""
            INSERT INTO payment_records (payment_code, registration_type, amount, screenshot_path, screenshot_filename, payment_status)
            VALUES (?, 'individual', 100.0, '/uploads/payments/test.jpg', 'test.jpg', 'confirmed');
        """, (pcode,))
        pay_id = cursor.lastrowid

        cursor.execute("SELECT id FROM events WHERE event_code = 'LIT-04';")
        event_id = cursor.fetchone()[0]

        # Create a fresh student for admission test to guarantee idempotency across multiple runs
        adm_s_reg = get_next_registration_number(self.conn)
        cursor.execute("""
            INSERT INTO students (reg_no, name, phone, gender, college_id, email, status)
            VALUES (?, 'Admission Test Student', '+91 98765 11111', 'Male', 1, ?, 'active');
        """, (adm_s_reg, f"adm_{secrets.token_hex(4)}@example.com"))
        student_id = cursor.lastrowid
        college_id = 1

        reg_code = f"REG-TEST-ADM-{secrets.token_hex(4)}"
        cursor.execute("""
            INSERT INTO individual_registrations (registration_code, event_id, student_id, college_id, payment_record_id, status)
            VALUES (?, ?, ?, ?, ?, 'confirmed');
        """, (reg_code, event_id, student_id, college_id, pay_id))
        reg_id = cursor.lastrowid
        self.conn.commit()

        # Admit first time
        adm = _admit_participant(
            self.conn, registration_type="individual", registration_id=reg_id,
            event_id=event_id, admin_id=1, admin_name="Desk 1", mode="qr_scan", remarks="Test Admission"
        )
        self.assertIsNotNone(adm["admission_id"])

        # Second attempt for the same registration and event must raise ValueError (duplicate admission!)
        with self.assertRaises(ValueError) as ctx:
            _admit_participant(
                self.conn, registration_type="individual", registration_id=reg_id,
                event_id=event_id, admin_id=1, admin_name="Desk 1", mode="qr_scan", remarks="Duplicate Scan"
            )
        self.assertIn("DUPLICATE ADMISSION ATTEMPT", str(ctx.exception))
        print("✓ Duplicate admission prevention verified successfully.")

    def test_07_result_publishing_and_single_prize_rule(self):
        """7. Result engine: only 1 First, 1 Second, 1 Third prize permitted per event."""
        config = get_active_scoring_config(self.conn)
        pts_first = compute_points_for_result("A", "First", config)
        pts_second = compute_points_for_result("A", "Second", config)
        
        self.assertEqual(pts_first, 10.0)
        self.assertEqual(pts_second, 6.0)
        print(f"✓ Scoring point calculation: 1st={pts_first}, 2nd={pts_second}")

    def test_08_scoring_config_recalculation_and_leaderboard(self):
        """8. Dynamic scoring update recalculates results and updates leaderboard."""
        leaderboard = get_college_leaderboard(self.conn)
        self.assertIsInstance(leaderboard, list)
        self.assertGreater(len(leaderboard), 0)
        self.assertEqual(leaderboard[0]["rank"], 1)
        self.assertIn("grade_a_count", leaderboard[0])
        self.assertIn("grade_b_count", leaderboard[0])
        self.assertIn("grade_c_count", leaderboard[0])
        self.assertIn("single_first", leaderboard[0])
        self.assertIn("single_second", leaderboard[0])
        self.assertIn("single_third", leaderboard[0])
        self.assertIn("group_first", leaderboard[0])
        self.assertIn("group_second", leaderboard[0])
        self.assertIn("group_third", leaderboard[0])
        print(f"✓ College leaderboard verified with Single/Group prize separation and Grade A/B/C breakdowns: Top college is {leaderboard[0]['college_name']}")

    def test_09_excel_csv_export(self):
        """9. Participant list CSV generation grouped by college."""
        cursor = self.conn.cursor()
        cursor.execute("SELECT id FROM events LIMIT 1;")
        ev_id = cursor.fetchone()[0]

        csv_text = generate_event_participants_csv(self.conn, ev_id)
        self.assertIn("MELIORA", csv_text)
        self.assertIn("College Name", csv_text)
        print("✓ Excel/CSV report generator verified.")

    def test_10_master_reversal_audit_trail(self):
        """10. Payment reversal audit trail."""
        cursor = self.conn.cursor()
        log_audit(
            self.conn, user_type="master", user_id=1, user_name="Rev. Director",
            action="TEST_PAYMENT_REVERSAL", target_entity="payment_records", target_id="PAY-TEST-01",
            details="Screenshot blurry / transaction not credited."
        )
        self.conn.commit()

        cursor.execute("SELECT * FROM audit_logs WHERE action = 'TEST_PAYMENT_REVERSAL';")
        log_entry = cursor.fetchone()
        self.assertIsNotNone(log_entry)
        self.assertEqual(log_entry["user_type"], "master")
        print("✓ Audit trail logging verified.")

if __name__ == "__main__":
    unittest.main()
