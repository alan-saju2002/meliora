-- MELIORA CSM Inter-Eparchial Arts Fest
-- Migration 001: Initial Core Schema

PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

-- 1. Colleges Table
CREATE TABLE IF NOT EXISTS colleges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code VARCHAR(20) UNIQUE NOT NULL,
    name VARCHAR(255) UNIQUE NOT NULL,
    city VARCHAR(100) NOT NULL,
    contact_email VARCHAR(255),
    contact_phone VARCHAR(50),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 2. Registration Counters (Atomic Sequence starting at A101)
CREATE TABLE IF NOT EXISTS registration_counters (
    counter_name VARCHAR(50) PRIMARY KEY,
    current_value INTEGER NOT NULL
);

INSERT OR IGNORE INTO registration_counters (counter_name, current_value)
VALUES ('student_reg', 100);

-- Backward compatibility sequence table
CREATE TABLE IF NOT EXISTS registration_sequences (
    sequence_name VARCHAR(50) PRIMARY KEY,
    current_value INTEGER NOT NULL
);

INSERT OR IGNORE INTO registration_sequences (sequence_name, current_value)
VALUES ('student_reg', 100);

-- 3. Students Table
CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reg_no VARCHAR(20) UNIQUE NOT NULL,
    name VARCHAR(255) NOT NULL,
    phone VARCHAR(20) NOT NULL,
    gender VARCHAR(20) NOT NULL CHECK (gender IN ('Male', 'Female', 'Other')),
    college_id INTEGER NOT NULL,
    email VARCHAR(255) NOT NULL,
    status VARCHAR(20) DEFAULT 'active' CHECK (status IN ('active', 'suspended', 'deleted')),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (college_id) REFERENCES colleges(id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_students_reg_no ON students(reg_no);
CREATE INDEX IF NOT EXISTS idx_students_college ON students(college_id);
CREATE INDEX IF NOT EXISTS idx_students_email ON students(email);
CREATE INDEX IF NOT EXISTS idx_students_phone ON students(phone);

-- 4. Admin Users Table
CREATE TABLE IF NOT EXISTS admin_users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username VARCHAR(100) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    full_name VARCHAR(255) NOT NULL,
    role VARCHAR(50) DEFAULT 'admin',
    is_active BOOLEAN DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 5. Master Users Table
CREATE TABLE IF NOT EXISTS master_users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username VARCHAR(100) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    full_name VARCHAR(255) NOT NULL,
    role VARCHAR(50) DEFAULT 'master',
    is_active BOOLEAN DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 6. Audit Logs Table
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

CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs(created_at DESC);

-- 7. Scoring Configurations Table (Default Grade Scoring A=5, B=3, C=1, D=0)
CREATE TABLE IF NOT EXISTS scoring_configurations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    config_key VARCHAR(50) UNIQUE NOT NULL,
    first_prize_points REAL NOT NULL DEFAULT 10.0,
    second_prize_points REAL NOT NULL DEFAULT 6.0,
    third_prize_points REAL NOT NULL DEFAULT 4.0,
    grade_a_points REAL NOT NULL DEFAULT 5.0,
    grade_b_points REAL NOT NULL DEFAULT 3.0,
    grade_c_points REAL NOT NULL DEFAULT 1.0,
    grade_d_points REAL NOT NULL DEFAULT 0.0,
    cumulative_grade_points BOOLEAN DEFAULT 0,
    updated_by VARCHAR(100),
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 8. User Sessions Table (Stateful protected sessions)
CREATE TABLE IF NOT EXISTS user_sessions (
    token VARCHAR(100) PRIMARY KEY,
    user_type VARCHAR(20) NOT NULL CHECK (user_type IN ('student', 'admin', 'master')),
    user_id INTEGER NOT NULL,
    identifier VARCHAR(100) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMP NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sessions_token ON user_sessions(token);

-- 20. Payment QR Code Version History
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
CREATE INDEX IF NOT EXISTS idx_payment_qr_active ON payment_qr_history(is_active);

-- 21. Student Edit History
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
CREATE INDEX IF NOT EXISTS idx_student_edit_sid ON student_edit_history(student_id);
CREATE INDEX IF NOT EXISTS idx_student_edit_regno ON student_edit_history(reg_no);
