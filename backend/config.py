import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = BASE_DIR / "backend"
STATIC_DIR = BASE_DIR / "static"
TEMPLATES_DIR = BASE_DIR / "templates"
UPLOADS_DIR = BASE_DIR / "uploads"
PAYMENT_UPLOADS_DIR = UPLOADS_DIR / "payments"
PAYMENT_QR_UPLOADS_DIR = UPLOADS_DIR / "payment_qrs"
DB_PATH = BASE_DIR / "meliora.db"

# Ensure upload directories exist
PAYMENT_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
PAYMENT_QR_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

# Application Config
APP_PORT = int(os.environ.get("PORT", 8080))
APP_HOST = os.environ.get("HOST", "127.0.0.1")
SECRET_KEY = os.environ.get("SECRET_KEY", "meliora-csm-arts-fest-secret-key-2026-secure")
FESTIVAL_NAME = "MELIORA"
FESTIVAL_SUBTITLE = "CSM Inter-Eparchial Arts Fest"

# Security & Sequence
STUDENT_REG_PREFIX = "A"
STUDENT_REG_START = 101

# File uploads
ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB

# Default scoring settings
DEFAULT_SCORING = {
    "first_prize_points": 10,
    "second_prize_points": 6,
    "third_prize_points": 4,
    "grade_a_points": 5,
    "grade_b_points": 3,
    "grade_c_points": 1,
    "grade_d_points": 0,
    "cumulative_grade_points": False,  # Default to prize points for college ranking unless master enables additional grade points
}

# Event Participation Limits
LIMITS = {
    "literary_individual_per_student": 2,
    "literary_per_college_per_event": 3,
    "arts_individual_per_student": 2,
    "arts_individual_per_college_per_event": 3,
    "arts_group_per_student": 2,
    "arts_group_teams_per_college_per_event": 1,
}

