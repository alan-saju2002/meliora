# MELIORA – CSM Inter-Eparchial Arts Fest Management System
## Implementation Prompt 02: Full-Stack Architecture, Database, Authentication & Registration Engine

MELIORA is a web-based festival management architecture developed for the **Catholic Students’ Movement (CSM) Inter-Eparchial Arts Fest**. The system is built with high concurrency, transactional integrity, permanent student identification, dynamic scoring, and distinct access-controlled portals.

---

## Architecture & Technology Stack

- **Backend Runtime:** Python 3.12+ (Asyncio, `aiohttp.web`, `sqlite3` in WAL mode)
- **Database Engine:** Relational SQLite with strict foreign keys (`PRAGMA foreign_keys = ON;`), row locking, transactional sequence counters, and B-Tree indexes.
- **Frontend Architecture:** Modern ES6+, semantic HTML5, pure CSS variables & design tokens, reactive SVG QR generators.
- **Image Verification:** Pillow (PIL) for image type validation, MIME-type inspection, and dimension checks.
- **Security & Sessions:** Cryptographically secure PBKDF2-HMAC-SHA256 password hashing (100,000 rounds with random salt), server-side session tokens, secure random URL-safe tokens for admission passes.

---

## 1. Complete Source Code Structure

```
meliora/
├── backend/
│   ├── app.py                  # Aiohttp HTTP server & routing initialization
│   ├── config.py               # Paths, limits, defaults, security configurations
│   ├── database.py             # Relational SQLite schema (16 entities + sequences), transactions, audit logs
│   ├── seed.py                 # Initial data seeder (Colleges, Categories, Events, Master, Admin, Demo Students)
│   ├── auth.py                 # PBKDF2 hashing, session management & token verification for all 3 portals
│   ├── validation.py           # Centralized backend Registration Validation Engine
│   ├── qr_service.py           # Secure random token generator & pure-Python SVG QR matrix renderer
│   ├── scoring.py              # Dynamic scoring engine & real-time leaderboard recalculations
│   ├── email_service.py        # Registration confirmation email dispatcher & notification logging
│   ├── export_service.py       # Excel & CSV participant list generator grouped by college
│   └── routes/
│       ├── student_routes.py   # Student registration, login (Reg No only), My Items, QR passes, results
│       ├── admin_routes.py     # Admin auth, dashboard stats, QR scanner, manual admission, CSV export
│       ├── master_routes.py    # Master control, college/event/student CRUD, results publishing, reversals, scoring
│       └── public_routes.py    # Public stats, leaderboards, college dropdowns, support contacts
├── static/
│   ├── css/
│   │   └── meliora.css         # Festival theme: Midnight Navy, Imperial Gold, Crimson, Cards, Modals, Tables
│   ├── js/
│   │   ├── api.js              # Universal fetch wrapper with token injection, toasts, and modals
│   │   ├── student.js          # Student Portal reactive UI, registration, payment proof upload, group rosters
│   │   ├── admin.js            # Admin Desk UI, QR verification, duplicate admission prevention, history
│   │   └── master.js           # Master UI, results editor, scoring config, payment screenshot inspection & reversals
│   └── images/
│       ├── logo.svg            # MELIORA emblem / festival logo
│       └── default_qr.svg      # Official festival UPI payment QR asset
├── templates/
│   ├── index.html              # Festival Landing Page & Portal Access Switcher
│   ├── student_register.html   # Student Registration Form with atomic sequence generator
│   ├── student_portal.html     # Student Portal (all 9 required tabs)
│   ├── admin_portal.html       # Admin Portal (QR scanner, stage admission, college rosters)
│   └── master_portal.html      # Master Portal (full administration, results publishing, scoring config)
├── uploads/
│   └── payments/               # Secure directory for uploaded payment screenshot proofs
├── tests/
│   ├── test_workflows.py       # Automated unit test suite covering all 10 critical workflows
│   └── run_tests.py            # Test suite runner
├── .env.example                # Sample environment variables
├── run.py                      # One-command server startup script
└── README.md                   # Complete implementation documentation
```

---

## 2. Database Schema & Entities

The relational database implements all required entities with foreign keys, indexes, and permanent identifiers:

1. **`colleges`**: Permanent ID, unique code (e.g. `SAC`), college name, city/eparchy, contact info.
2. **`registration_sequences`**: Atomic sequence counter for students (`student_reg`) ensuring sequence `A101` -> `A102` -> `A103`... Never decrements or reuses numbers even after student deletion.
3. **`students`**: Permanent ID, unique public `reg_no` (`A101`...), full name, phone, gender (`Male`, `Female`, `Other`), college ID foreign key, email, status.
4. **`admin_users`**: Admin credentials created by master, password hash, desk role, active flag.
5. **`master_users`**: Master director account, password hash, role (`master`), active flag.
6. **`event_categories`**: Code (`literary`, `arts_individual`, `arts_group`), day number, description.
7. **`events`**: Code, name, category, item type (`individual`, `group`), description, rules, date, time, venue, fee, max team size, registration status (`open`, `closed`, `upcoming`).
8. **`payment_records`**: Unique payment code, amount, screenshot file path, payment status (`confirmed`, `reversed`), payment timestamp, reversal reason, reversed by master, reversed timestamp.
9. **`qr_codes`**: Unique random token (`MEL-...`), registration type, registration ID, student ID, active flag.
10. **`individual_registrations`**: Unique registration code (`REG-IND-...`), event ID, student ID, college ID, payment ID, QR ID, status (`confirmed`, `reversed`, `cancelled`).
11. **`group_registrations`**: Unique registration code (`REG-GRP-...`), event ID, team name, college ID, leader student ID, payment ID, QR ID, status.
12. **`group_members`**: Group registration ID, student ID, role (`leader`, `member`).
13. **`admission_records`**: Event admission log, QR code ID, registration type & ID, admitted by admin ID, admission time, mode (`qr_scan`, `manual`), remarks.
14. **`results`**: Event ID, registration type & ID, student ID, college ID, grade (`A`, `B`, `C`, `D`, `None`), position (`First`, `Second`, `Third`, `None`), computed points, publish status (`draft`, `published`).
15. **`scoring_configurations`**: Configurable points for 1st, 2nd, 3rd, Grade A, B, C, D, and cumulative toggle.
16. **`support_contacts`**: Helpdesk contacts displayed across student and public portals.
17. **`audit_logs`**: Immutable audit trail of all master/admin operations (reversals, deletions, result publishing, score adjustments).
18. **`festival_settings`**: Official festival UPI ID, account name, payment instructions, and QR image.
19. **`user_sessions`**: Authenticated server-side session tokens mapped to user ID and role with expiration.

---

## 3. Environment Configuration Example

Create a `.env` file in the project root:

```ini
# Server Settings
PORT=8080
HOST=127.0.0.1
SECRET_KEY=meliora-csm-arts-fest-secret-key-2026-production

# Optional SMTP Email Configuration
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=meliora.csmartsfest@gmail.com
SMTP_PASS=your-app-password
SMTP_FROM=meliora@csmartsfest.org
```

---

## 4. Installation Instructions

### Prerequisites
- Python 3.10+ (tested on Python 3.12.1)
- Standard Python libraries: `sqlite3`, `hashlib`, `secrets`, `asyncio`, `csv`
- Python packages: `aiohttp`, `Pillow`

### Installation
Clone or navigate to the project directory:
```powershell
cd C:\Users\alan\.gemini\antigravity\scratch\meliora
```

Ensure `aiohttp` and `Pillow` are installed:
```powershell
pip install aiohttp pillow
```

---

## 5. Database Setup Instructions

The database initializes and applies migrations automatically upon startup. You can also run the seeder manually:

```powershell
python -m backend.seed
```

This creates `meliora.db` with WAL mode enabled, sets up all 19 relational tables, generates the sequence starting from `A101`, and seeds default colleges and festival events.

---

## 6. Admin and Master Account Initialization

The database seeder automatically initializes the default administrative accounts:

### Master Director Account:
- **Portal URL:** `http://127.0.0.1:8080/master`
- **Username:** `csm2027`
- **Password:** `@Csm2027`
- **Privileges:** Full administrative privileges (Event management, Result publishing, Scoring config, Reversals, Audit logs, Admin creation).

### Admin Control Desk Accounts:
- **Portal URL:** `http://127.0.0.1:8080/admin`
- **Username:** `admin1` | `admin2`
- **Password:** `Admin@Meliora2026`
- **Privileges:** QR pass scanning, manual stage admission, participant rosters, Excel/CSV exports, leaderboards.

### Student Participant Account:
- **Portal URL:** `http://127.0.0.1:8080/student`
- **Authentication:** Registration Number ONLY (e.g. `A101`, `A102`...).
- **Notice:** No password required. Session secured via token.

---

## 7. Email Configuration Instructions

MELIORA includes an email dispatch service (`backend/email_service.py`):
1. **Configured Mode:** When `SMTP_HOST`, `SMTP_USER`, and `SMTP_PASS` are provided in `.env`, confirmation emails with the student's registration number and instructions are transmitted over TLS.
2. **Logged Mode (Default):** When SMTP credentials are not set, the system safely records and logs the email dispatch details to system logs and database audit logs without blocking the registration workflow.

---

## 8. Local Development Instructions

Start the server using `run.py`:
```powershell
python run.py
```

The application will start on `http://127.0.0.1:8080`:
- **Landing Page & Portal Switcher:** `http://127.0.0.1:8080/`
- **Student Registration:** `http://127.0.0.1:8080/register`
- **Student Portal:** `http://127.0.0.1:8080/student`
- **Admin Portal:** `http://127.0.0.1:8080/admin`
- **Master Portal:** `http://127.0.0.1:8080/master`

---

## 9. Testing Instructions

Run the automated test suite verifying all 10 critical requirements:
```powershell
python tests\run_tests.py
```

### Verified Test Cases:
1. `test_01_registration_sequence_and_no_reuse`: Atomic sequence `A101` -> `A102` -> `A103`, permanent numbers, no rollback on deletion.
2. `test_02_duplicate_student_prevention`: Duplicate email and phone prevention.
3. `test_03_literary_and_arts_individual_limits`: Enforces max 2 individual events per student and max 3 students per college per event; verifies independent limits for Literary Fest and Arts Fest.
4. `test_04_group_registration_validation`: Verifies team members belong to the same college, validates team size limits, and enforces single team per college for group events.
5. `test_05_qr_generation_and_scanning`: Generates cryptographically secure random tokens and valid SVG passes without exposing sensitive PII.
6. `test_06_duplicate_admission_prevention`: Validates payment proof and prevents duplicate admissions at the stage/gate.
7. `test_07_result_publishing_and_single_prize_rule`: Strictly enforces max 1 First, 1 Second, and 1 Third prize per event.
8. `test_08_scoring_config_recalculation_and_leaderboard`: Recalculates all event results and college leaderboards immediately upon scoring changes.
9. `test_09_excel_csv_export`: Generates participant lists grouped by college in CSV format.
10. `test_10_master_reversal_audit_trail`: Verifies payment reversals, cancellation of QR passes, and audit trail logging.

---

## 10. Deployment Instructions

### Production Deployment via Systemd / Gunicorn / Docker

To run with multiple workers or systemd:
```bash
# Example with aiohttp gunicorn worker
gunicorn backend.app:create_app --bind 0.0.0.0:8080 --worker-class aiohttp.GunicornWebWorker --workers 4
```

### Nginx Reverse Proxy Configuration Example:
```nginx
server {
    listen 80;
    server_name meliora.csmartsfest.org;

    client_max_body_size 10M;

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location /uploads/ {
        alias /path/to/meliora/uploads/;
        expires 30d;
    }
}
```

---

## Mandatory System Decisions Followed

- **Student Authentication:** Students log in strictly with their permanent registration number (`A101`, `A102`...). No password requirement. Explicit security limitation banner displayed and modular session token design ready for future OTP upgrade.
- **Payment Workflow:** Students upload payment screenshots. The system automatically confirms the submitted proof and grants registration with a clear disclaimer: confirmation confirms submitted proof, not independent bank transaction verification. The Master retains the ability to inspect screenshots, reverse registrations, and log audit entries.
- **Dynamic Scoring:** Scoring values are fully configurable by the Master. Rankings and leaderboards recalculate dynamically. Deterministic tie-breaking rules are applied.

