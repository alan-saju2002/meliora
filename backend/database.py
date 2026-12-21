import sqlite3
import logging
import re
from pathlib import Path
from typing import Optional, Dict, Any, List
from .config import (
    DB_PATH,
    DEFAULT_SCORING,
    STUDENT_REG_START,
    STUDENT_REG_PREFIX,
    GROUP_TEAM_START,
    GROUP_TEAM_PREFIX,
    PAYMENT_UPLOADS_DIR,
)

logger = logging.getLogger("meliora.database")

def get_db_connection() -> sqlite3.Connection:
    """Returns a SQLite connection with foreign keys enabled and row_factory set to sqlite3.Row."""
    conn = sqlite3.connect(DB_PATH, timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn

def init_db():
    """Initializes all 16 relational entities, sequences, and indexes."""
    conn = get_db_connection()
    with conn:
        cursor = conn.cursor()

        # 1. Colleges
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS colleges (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code VARCHAR(20) UNIQUE NOT NULL,
            name VARCHAR(255) UNIQUE NOT NULL,
            city VARCHAR(100) NOT NULL,
            contact_email VARCHAR(255),
            contact_phone VARCHAR(50),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """)

        # 2. Registration Sequence Counter / Registration Counters (Guarantees A101, A102... with transactional locking and no re-use)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS registration_sequences (
            sequence_name VARCHAR(50) PRIMARY KEY,
            current_value INTEGER NOT NULL
        );
        """)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS registration_counters (
            counter_name VARCHAR(50) PRIMARY KEY,
            current_value INTEGER NOT NULL
        );
        """)
        cursor.execute("""
        INSERT OR IGNORE INTO registration_sequences (sequence_name, current_value)
        VALUES ('student_reg', ?);
        """, (STUDENT_REG_START - 1,))
        cursor.execute("""
        INSERT OR IGNORE INTO registration_counters (counter_name, current_value)
        VALUES ('student_reg', ?);
        """, (STUDENT_REG_START - 1,))

        # Synchronize sequence and counter to ensure atomic consistency across runs
        cursor.execute("SELECT current_value FROM registration_sequences WHERE sequence_name = 'student_reg';")
        seq_row = cursor.fetchone()
        cursor.execute("SELECT current_value FROM registration_counters WHERE counter_name = 'student_reg';")
        cnt_row = cursor.fetchone()
        if seq_row and cnt_row:
            max_v = max(seq_row[0], cnt_row[0])
            cursor.execute("UPDATE registration_sequences SET current_value = ? WHERE sequence_name = 'student_reg';", (max_v,))
            cursor.execute("UPDATE registration_counters SET current_value = ? WHERE counter_name = 'student_reg';", (max_v,))

        # Initialize permanent sequential group team number counters (G01, G02, ...)
        cursor.execute("""
        INSERT OR IGNORE INTO registration_sequences (sequence_name, current_value)
        VALUES ('group_team', ?);
        """, (GROUP_TEAM_START - 1,))
        cursor.execute("""
        INSERT OR IGNORE INTO registration_counters (counter_name, current_value)
        VALUES ('group_team', ?);
        """, (GROUP_TEAM_START - 1,))

        cursor.execute("SELECT current_value FROM registration_sequences WHERE sequence_name = 'group_team';")
        grp_seq_row = cursor.fetchone()
        cursor.execute("SELECT current_value FROM registration_counters WHERE counter_name = 'group_team';")
        grp_cnt_row = cursor.fetchone()
        cursor.execute("SELECT registration_code FROM group_registrations;")
        max_existing_grp = GROUP_TEAM_START - 1
        team_pat = re.compile(rf"^{re.escape(GROUP_TEAM_PREFIX)}(\d+)$")
        for r in cursor.fetchall():
            m = team_pat.match((r[0] or "").strip().upper())
            if m:
                max_existing_grp = max(max_existing_grp, int(m.group(1)))
        if grp_seq_row and grp_cnt_row:
            max_grp_v = max(grp_seq_row[0], grp_cnt_row[0], max_existing_grp)
            cursor.execute("UPDATE registration_sequences SET current_value = ? WHERE sequence_name = 'group_team';", (max_grp_v,))
            cursor.execute("UPDATE registration_counters SET current_value = ? WHERE counter_name = 'group_team';", (max_grp_v,))

        # 3. Students
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            reg_no VARCHAR(20) UNIQUE NOT NULL,
            name VARCHAR(255) NOT NULL,
            phone VARCHAR(20) NOT NULL,
            gender VARCHAR(20) NOT NULL CHECK (gender IN ('Male', 'Female', 'Other')),
            college_id INTEGER NOT NULL,
            email VARCHAR(255) DEFAULT '',
            password_hash VARCHAR(255),
            status VARCHAR(20) DEFAULT 'active' CHECK (status IN ('active', 'suspended', 'deleted')),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE RESTRICT
        );
        """)
        # Ensure password_hash column exists on existing databases
        cursor.execute("PRAGMA table_info(students);")
        col_names = [r[1] for r in cursor.fetchall()]
        if "password_hash" not in col_names:
            cursor.execute("ALTER TABLE students ADD COLUMN password_hash VARCHAR(255);")

        cursor.execute("CREATE INDEX IF NOT EXISTS idx_students_reg_no ON students(reg_no);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_students_college ON students(college_id);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_students_email ON students(email);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_students_phone ON students(phone);")

        # 4. Admin Users (College Portal Accounts)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS admin_users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username VARCHAR(100) UNIQUE NOT NULL,
            password_hash VARCHAR(255) NOT NULL,
            full_name VARCHAR(255) NOT NULL,
            role VARCHAR(50) DEFAULT 'admin',
            college_id INTEGER,
            is_active BOOLEAN DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE SET NULL
        );
        """)
        cursor.execute("PRAGMA table_info(admin_users);")
        admin_cols = {r[1] for r in cursor.fetchall()}
        if "college_id" not in admin_cols:
            cursor.execute("ALTER TABLE admin_users ADD COLUMN college_id INTEGER REFERENCES colleges(id) ON DELETE SET NULL;")

        # 5. Master Users
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS master_users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username VARCHAR(100) UNIQUE NOT NULL,
            password_hash VARCHAR(255) NOT NULL,
            full_name VARCHAR(255) NOT NULL,
            role VARCHAR(50) DEFAULT 'master',
            is_active BOOLEAN DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """)

        # 6. Event Categories
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS event_categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code VARCHAR(50) UNIQUE NOT NULL,
            name VARCHAR(100) NOT NULL,
            day_number INTEGER NOT NULL,
            description TEXT
        );
        """)

        # 7. Events
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_code VARCHAR(30) UNIQUE NOT NULL,
            name VARCHAR(255) NOT NULL,
            fest_category VARCHAR(50) NOT NULL CHECK (fest_category IN ('literary', 'arts')),
            item_type VARCHAR(20) NOT NULL CHECK (item_type IN ('individual', 'group')),
            description TEXT,
            rules TEXT,
            instructions TEXT,
            event_date DATE NOT NULL,
            event_time VARCHAR(50) NOT NULL,
            venue VARCHAR(255) NOT NULL,
            fee REAL DEFAULT 0.0,
            max_team_size INTEGER DEFAULT 1,
            registration_status VARCHAR(20) DEFAULT 'open' CHECK (registration_status IN ('open', 'closed', 'upcoming')),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_events_category ON events(fest_category, item_type);")

        # 8. Payment Records
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS payment_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            payment_code VARCHAR(50) UNIQUE NOT NULL,
            registration_type VARCHAR(20) NOT NULL CHECK (registration_type IN ('individual', 'group')),
            registration_id INTEGER,
            amount REAL NOT NULL,
            screenshot_path VARCHAR(500) NOT NULL,
            screenshot_filename VARCHAR(255) NOT NULL,
            payment_status VARCHAR(20) DEFAULT 'confirmed' CHECK (payment_status IN ('confirmed', 'reversed')),
            payment_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            reversal_reason TEXT,
            reversed_by VARCHAR(100),
            reversed_at TIMESTAMP
        );
        """)

        # 9. QR Codes
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS qr_codes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            qr_token VARCHAR(100) UNIQUE NOT NULL,
            registration_type VARCHAR(20) NOT NULL CHECK (registration_type IN ('individual', 'group')),
            registration_id INTEGER NOT NULL,
            student_id INTEGER,
            is_active BOOLEAN DEFAULT 1,
            generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_qr_token ON qr_codes(qr_token);")

        # 10. Individual Event Registrations
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS individual_registrations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            registration_code VARCHAR(50) UNIQUE NOT NULL,
            event_id INTEGER NOT NULL,
            student_id INTEGER NOT NULL,
            college_id INTEGER NOT NULL,
            payment_record_id INTEGER,
            qr_code_id INTEGER,
            status VARCHAR(20) DEFAULT 'confirmed' CHECK (status IN ('confirmed', 'reversed', 'cancelled')),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (event_id) REFERENCES events(id) ON DELETE CASCADE,
            FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE RESTRICT,
            FOREIGN KEY (payment_record_id) REFERENCES payment_records(id) ON DELETE SET NULL,
            FOREIGN KEY (qr_code_id) REFERENCES qr_codes(id) ON DELETE SET NULL,
            UNIQUE(event_id, student_id)
        );
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_ind_reg_student ON individual_registrations(student_id);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_ind_reg_event ON individual_registrations(event_id);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_ind_reg_college ON individual_registrations(college_id);")

        # 11. Group Event Registrations
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS group_registrations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            registration_code VARCHAR(50) UNIQUE NOT NULL,
            event_id INTEGER NOT NULL,
            team_name VARCHAR(255) NOT NULL,
            college_id INTEGER NOT NULL,
            leader_student_id INTEGER NOT NULL,
            payment_record_id INTEGER,
            qr_code_id INTEGER,
            status VARCHAR(20) DEFAULT 'confirmed' CHECK (status IN ('confirmed', 'reversed', 'cancelled')),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (event_id) REFERENCES events(id) ON DELETE CASCADE,
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE RESTRICT,
            FOREIGN KEY (leader_student_id) REFERENCES students(id) ON DELETE RESTRICT,
            FOREIGN KEY (payment_record_id) REFERENCES payment_records(id) ON DELETE SET NULL,
            FOREIGN KEY (qr_code_id) REFERENCES qr_codes(id) ON DELETE SET NULL
        );
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_grp_reg_event ON group_registrations(event_id);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_grp_reg_college ON group_registrations(college_id);")

        # 12. Group Members
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS group_members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            group_registration_id INTEGER NOT NULL,
            student_id INTEGER NOT NULL,
            role VARCHAR(20) DEFAULT 'member' CHECK (role IN ('leader', 'member')),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (group_registration_id) REFERENCES group_registrations(id) ON DELETE CASCADE,
            FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
            UNIQUE(group_registration_id, student_id)
        );
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_grp_mem_student ON group_members(student_id);")

        # 13. Admission Records
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS admission_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            qr_code_id INTEGER,
            registration_type VARCHAR(20) NOT NULL CHECK (registration_type IN ('individual', 'group')),
            registration_id INTEGER NOT NULL,
            event_id INTEGER NOT NULL,
            admitted_by_admin_id INTEGER,
            admitted_by_name VARCHAR(100),
            admission_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            admission_mode VARCHAR(20) DEFAULT 'qr_scan' CHECK (admission_mode IN ('qr_scan', 'manual')),
            remarks TEXT,
            FOREIGN KEY (qr_code_id) REFERENCES qr_codes(id) ON DELETE SET NULL,
            FOREIGN KEY (event_id) REFERENCES events(id) ON DELETE CASCADE,
            FOREIGN KEY (admitted_by_admin_id) REFERENCES admin_users(id) ON DELETE SET NULL
        );
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_adm_reg ON admission_records(registration_type, registration_id);")

        # 14. Results
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id INTEGER NOT NULL,
            registration_type VARCHAR(20) NOT NULL CHECK (registration_type IN ('individual', 'group')),
            registration_id INTEGER NOT NULL,
            student_id INTEGER,
            college_id INTEGER NOT NULL,
            grade VARCHAR(10) DEFAULT 'None' CHECK (grade IN ('A', 'B', 'C', 'D', 'None')),
            position VARCHAR(20) DEFAULT 'None' CHECK (position IN ('First', 'Second', 'Third', 'None')),
            points REAL DEFAULT 0.0,
            status VARCHAR(20) DEFAULT 'draft' CHECK (status IN ('draft', 'published')),
            published_at TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (event_id) REFERENCES events(id) ON DELETE CASCADE,
            FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE RESTRICT,
            FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE SET NULL
        );
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_results_event ON results(event_id);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_results_college ON results(college_id);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_results_student ON results(student_id);")

        # 15. Scoring Configurations
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS scoring_configurations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            config_key VARCHAR(50) UNIQUE NOT NULL,
            first_prize_points REAL NOT NULL,
            second_prize_points REAL NOT NULL,
            third_prize_points REAL NOT NULL,
            group_first_prize_points REAL NOT NULL DEFAULT 15,
            group_second_prize_points REAL NOT NULL DEFAULT 10,
            group_third_prize_points REAL NOT NULL DEFAULT 5,
            grade_a_points REAL NOT NULL,
            grade_b_points REAL NOT NULL,
            grade_c_points REAL NOT NULL,
            grade_d_points REAL NOT NULL,
            cumulative_grade_points BOOLEAN DEFAULT 0,
            updated_by VARCHAR(100),
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """)
        cursor.execute("PRAGMA table_info(scoring_configurations);")
        sc_cols = {r[1] for r in cursor.fetchall()}
        for col_name, src_col, default_val in [
            ("group_first_prize_points", "first_prize_points", DEFAULT_SCORING["group_first_prize_points"]),
            ("group_second_prize_points", "second_prize_points", DEFAULT_SCORING["group_second_prize_points"]),
            ("group_third_prize_points", "third_prize_points", DEFAULT_SCORING["group_third_prize_points"]),
        ]:
            if col_name not in sc_cols:
                cursor.execute(
                    f"ALTER TABLE scoring_configurations ADD COLUMN {col_name} REAL NOT NULL DEFAULT {float(default_val)};"
                )
                cursor.execute(
                    f"UPDATE scoring_configurations SET {col_name} = {src_col} WHERE {col_name} = {float(default_val)};"
                )

        # 16. Support Contacts
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS support_contacts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name VARCHAR(255) NOT NULL,
            role VARCHAR(100) NOT NULL,
            phone VARCHAR(50) NOT NULL,
            email VARCHAR(255),
            available_hours VARCHAR(100),
            display_order INTEGER DEFAULT 1
        );
        """)

        # 17. Audit Logs
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_type VARCHAR(20) NOT NULL CHECK (user_type IN ('student', 'admin', 'master', 'system')),
            user_id VARCHAR(100),
            user_name VARCHAR(100),
            action VARCHAR(100) NOT NULL,
            target_entity VARCHAR(100),
            target_id VARCHAR(100),
            details TEXT,
            ip_address VARCHAR(50),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs(created_at DESC);")

        # 18. Festival Settings (Official Payment QR, UPI, instructions, dates, venues, registration control)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS festival_settings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            festival_name VARCHAR(150) DEFAULT 'MELIORA 2K27',
            festival_subtitle VARCHAR(255) DEFAULT 'CSM Inter-Eparchial Arts & Literary Fest',
            day1_date VARCHAR(120) DEFAULT '10-01-2026 • 09:30 AM',
            day1_venue VARCHAR(255) DEFAULT 'Assumption College Changanassery Autonomous',
            day2_date VARCHAR(120) DEFAULT '17-01-2026 • 09:30 AM',
            day2_venue VARCHAR(255) DEFAULT 'St Thomas College Palai Autonomous',
            registration_open BOOLEAN DEFAULT 1,
            registration_closed_message TEXT DEFAULT 'Registrations for MELIORA 2K27 are currently closed by the festival administration.',
            whatsapp_group_link VARCHAR(500) DEFAULT 'https://chat.whatsapp.com/LvLonmTLJcM3lWwM79tdmX',
            upi_id VARCHAR(100) NOT NULL DEFAULT 'meliora.artsfest@csmbank',
            account_name VARCHAR(150) NOT NULL DEFAULT 'CSM Inter-Eparchial Arts Fest',
            bank_name VARCHAR(150) DEFAULT 'Federal Bank / State Bank of India',
            account_number VARCHAR(50) DEFAULT '987654321000',
            ifsc_code VARCHAR(20) DEFAULT 'FDRL0001234',
            official_qr_image VARCHAR(255) DEFAULT '/static/images/default_qr.svg',
            payment_instructions TEXT DEFAULT '1. Scan the festival UPI QR code or transfer to UPI ID.\n2. Pay the exact registration fee.\n3. Take a screenshot showing the transaction ID/reference.\n4. Upload the screenshot below to instantly confirm your registration.',
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """)
        # Migrate existing festival_settings rows safely
        cursor.execute("PRAGMA table_info(festival_settings);")
        fs_cols = {r[1] for r in cursor.fetchall()}
        fs_migrations = [
            ("festival_name", "VARCHAR(150) DEFAULT 'MELIORA 2K27'"),
            ("festival_subtitle", "VARCHAR(255) DEFAULT 'CSM Inter-Eparchial Arts & Literary Fest'"),
            ("day1_date", "VARCHAR(120) DEFAULT '10-01-2026 • 09:30 AM'"),
            ("day1_venue", "VARCHAR(255) DEFAULT 'Assumption College Changanassery Autonomous'"),
            ("day2_date", "VARCHAR(120) DEFAULT '17-01-2026 • 09:30 AM'"),
            ("day2_venue", "VARCHAR(255) DEFAULT 'St Thomas College Palai Autonomous'"),
            ("registration_open", "BOOLEAN DEFAULT 1"),
            ("registration_closed_message", "TEXT DEFAULT 'Registrations for MELIORA 2K27 are currently closed by the festival administration.'"),
            ("whatsapp_group_link", "VARCHAR(500) DEFAULT 'https://chat.whatsapp.com/LvLonmTLJcM3lWwM79tdmX'"),
        ]
        for col_name, col_def in fs_migrations:
            if col_name not in fs_cols:
                cursor.execute(f"ALTER TABLE festival_settings ADD COLUMN {col_name} {col_def};")

        # 19. User Sessions (Server-side authenticated tokens)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS user_sessions (
            token VARCHAR(100) PRIMARY KEY,
            user_type VARCHAR(20) NOT NULL CHECK (user_type IN ('student', 'admin', 'master')),
            user_id INTEGER NOT NULL,
            identifier VARCHAR(100) NOT NULL, -- reg_no for student, username for admin/master
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            expires_at TIMESTAMP NOT NULL
        );
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_sessions_token ON user_sessions(token);")

        # 20. Payment QR History (GPay / UPI Payment QR Code Management)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS payment_qr_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            version_number VARCHAR(50) NOT NULL,
            image_path VARCHAR(500) NOT NULL,
            filename VARCHAR(255) NOT NULL,
            upi_id VARCHAR(100),
            uploaded_by VARCHAR(100) NOT NULL,
            upload_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            activation_date TIMESTAMP,
            is_active BOOLEAN DEFAULT 0,
            notes TEXT
        );
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_payment_qr_active ON payment_qr_history(is_active);")

        # 21. Student Edit History (Audit trail of administrative field modifications)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS student_edit_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            reg_no VARCHAR(20) NOT NULL,
            field_changed VARCHAR(100) NOT NULL,
            previous_value TEXT,
            updated_value TEXT,
            modified_by VARCHAR(100) NOT NULL,
            modified_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
        );
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_student_edit_sid ON student_edit_history(student_id);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_student_edit_regno ON student_edit_history(reg_no);")

        # 22. Home Page Gallery Photos (Managed by Master)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS gallery_photos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            image_path VARCHAR(500) NOT NULL,
            filename VARCHAR(255) NOT NULL,
            caption VARCHAR(255) DEFAULT '',
            display_order INTEGER DEFAULT 0,
            uploaded_by VARCHAR(100) DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_gallery_order ON gallery_photos(display_order, id);")

        # 23. Home Page Running Update Board (Managed by Master)
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS live_updates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            message TEXT NOT NULL,
            tag VARCHAR(40) DEFAULT 'UPDATE',
            is_active BOOLEAN DEFAULT 1,
            display_order INTEGER DEFAULT 0,
            created_by VARCHAR(100) DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_live_updates_active_order ON live_updates(is_active, display_order, id);")

        # Ensure qr_version column exists in payment_records
        try:
            cursor.execute("ALTER TABLE payment_records ADD COLUMN qr_version VARCHAR(50) DEFAULT 'v1.0';")
        except sqlite3.OperationalError:
            pass  # column already present

        # Seed initial default QR history record if table is empty
        cursor.execute("SELECT COUNT(*) FROM payment_qr_history;")
        if cursor.fetchone()[0] == 0:
            cursor.execute("""
            INSERT INTO payment_qr_history 
            (version_number, image_path, filename, upi_id, uploaded_by, upload_date, activation_date, is_active, notes)
            VALUES ('v1.0', '/static/images/default_qr.svg', 'default_qr.svg', 'meliora.artsfest@csmbank', 'System Master', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 1, 'Initial default official festival UPI QR');
            """)

        # Seed default scoring configuration if not exists
        cursor.execute("""
        INSERT OR IGNORE INTO scoring_configurations 
        (config_key, first_prize_points, second_prize_points, third_prize_points, 
         group_first_prize_points, group_second_prize_points, group_third_prize_points,
         grade_a_points, grade_b_points, grade_c_points, grade_d_points, 
         cumulative_grade_points, updated_by)
        VALUES ('default', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'system');
        """, (
            DEFAULT_SCORING["first_prize_points"],
            DEFAULT_SCORING["second_prize_points"],
            DEFAULT_SCORING["third_prize_points"],
            DEFAULT_SCORING["group_first_prize_points"],
            DEFAULT_SCORING["group_second_prize_points"],
            DEFAULT_SCORING["group_third_prize_points"],
            DEFAULT_SCORING["grade_a_points"],
            DEFAULT_SCORING["grade_b_points"],
            DEFAULT_SCORING["grade_c_points"],
            DEFAULT_SCORING["grade_d_points"],
            1 if DEFAULT_SCORING["cumulative_grade_points"] else 0
        ))

        # Seed default festival settings if empty
        cursor.execute("SELECT COUNT(*) FROM festival_settings;")
        if cursor.fetchone()[0] == 0:
            cursor.execute("INSERT INTO festival_settings (id) VALUES (1);")

    conn.close()
    logger.info("Database initialized successfully.")

def _increment_sequence(conn: sqlite3.Connection, sequence_name: str, missing_error: str) -> int:
    """Atomically increments and returns the next integer value for a named registration counter."""
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE registration_counters 
        SET current_value = current_value + 1 
        WHERE counter_name = ?;
    """, (sequence_name,))
    cursor.execute("""
        UPDATE registration_sequences 
        SET current_value = current_value + 1 
        WHERE sequence_name = ?;
    """, (sequence_name,))
    cursor.execute("""
        SELECT current_value FROM registration_counters 
        WHERE counter_name = ?;
    """, (sequence_name,))
    row = cursor.fetchone()
    if not row:
        cursor.execute("SELECT current_value FROM registration_sequences WHERE sequence_name = ?;", (sequence_name,))
        row = cursor.fetchone()
        if not row:
            raise RuntimeError(missing_error)
    return int(row[0])

def get_next_registration_number(conn: sqlite3.Connection) -> str:
    """
    Atomically increments and returns the next registration number (A101, A102, A103...).
    Ensures no duplicate numbers and never re-uses numbers even if deleted.
    Must be called within an active transaction or with an open connection.
    """
    val = _increment_sequence(conn, "student_reg", "Registration counter 'student_reg' is missing.")
    return f"{STUDENT_REG_PREFIX}{val}"

def get_next_group_team_number(conn: sqlite3.Connection) -> str:
    """
    Atomically increments and returns the next permanent group team number (G01, G02, ...).
    Never re-uses numbers even if a group registration is reversed or cancelled.
    """
    val = _increment_sequence(conn, "group_team", "Registration counter 'group_team' is missing.")
    return f"{GROUP_TEAM_PREFIX}{val:02d}"

def log_audit(conn: sqlite3.Connection, user_type: str, user_id: Any, user_name: str, 
              action: str, target_entity: str = "", target_id: str = "", 
              details: str = "", ip_address: str = ""):
    """Records an immutable audit entry."""
    conn.execute("""
    INSERT INTO audit_logs (user_type, user_id, user_name, action, target_entity, target_id, details, ip_address)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?);
    """, (user_type, str(user_id) if user_id is not None else "", user_name, action, target_entity, str(target_id), details, ip_address))


def reset_all_registrations_and_results(conn: sqlite3.Connection) -> Dict[str, int]:
    """
    Removes all registered students, individual/group registrations, payments, QR passes,
    admissions, and published/draft results (returning the point table to 0).
    Resets counters so the next student starts at A101 and the next group team starts at G01.
    Must be called inside an active transaction (`with conn:`).
    """
    cursor = conn.cursor()
    counts = {}
    delete_order = [
        "admission_records",
        "results",
        "qr_codes",
        "group_members",
        "group_registrations",
        "individual_registrations",
        "payment_records",
        "student_edit_history",
        "students",
    ]
    for tbl in delete_order:
        cursor.execute(f"DELETE FROM {tbl};")
        counts[tbl] = cursor.rowcount if cursor.rowcount >= 0 else 0

    cursor.execute("DELETE FROM user_sessions WHERE user_type = 'student';")
    counts["student_sessions"] = cursor.rowcount if cursor.rowcount >= 0 else 0

    cursor.execute("""
        DELETE FROM audit_logs WHERE action IN (
            'INDIVIDUAL_EVENT_REGISTRATION',
            'GROUP_EVENT_REGISTRATION',
            'RESULTS_PUBLISHED',
            'STUDENT_DELETED',
            'STUDENT_DETAILS_EDITED',
            'STUDENT_LOGIN',
            'STUDENT_REGISTRATION',
            'TEST_PAYMENT_REVERSAL',
            'ADMISSION_RECORDED',
            'PAYMENT_REVERSED'
        );
    """)
    counts["cleared_audit_logs"] = cursor.rowcount if cursor.rowcount >= 0 else 0

    student_reset_val = STUDENT_REG_START - 1
    group_reset_val = GROUP_TEAM_START - 1
    cursor.execute(
        "UPDATE registration_sequences SET current_value = ? WHERE sequence_name = 'student_reg';",
        (student_reset_val,),
    )
    cursor.execute(
        "UPDATE registration_counters SET current_value = ? WHERE counter_name = 'student_reg';",
        (student_reset_val,),
    )
    cursor.execute(
        "UPDATE registration_sequences SET current_value = ? WHERE sequence_name = 'group_team';",
        (group_reset_val,),
    )
    cursor.execute(
        "UPDATE registration_counters SET current_value = ? WHERE counter_name = 'group_team';",
        (group_reset_val,),
    )

    if PAYMENT_UPLOADS_DIR.exists():
        for fpath in PAYMENT_UPLOADS_DIR.iterdir():
            if fpath.is_file():
                try:
                    fpath.unlink()
                except OSError:
                    pass

    return counts

