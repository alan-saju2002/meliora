import os
import shutil
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = BASE_DIR / "backend"
STATIC_DIR = BASE_DIR / "static"
TEMPLATES_DIR = BASE_DIR / "templates"

# Optional persistent data directory (DATA_DIR or Railway's RAILWAY_VOLUME_MOUNT_PATH)
_data_dir_env = (
    os.environ.get("DATA_DIR")
    or os.environ.get("RAILWAY_VOLUME_MOUNT_PATH")
    or ""
).strip()
DATA_DIR = Path(_data_dir_env) if _data_dir_env else BASE_DIR
UPLOADS_DIR = Path(os.environ.get("UPLOADS_DIR", DATA_DIR / "uploads"))
PAYMENT_UPLOADS_DIR = UPLOADS_DIR / "payments"
PAYMENT_QR_UPLOADS_DIR = UPLOADS_DIR / "payment_qrs"
GALLERY_UPLOADS_DIR = UPLOADS_DIR / "gallery"
DB_PATH = Path(os.environ.get("DB_PATH", DATA_DIR / "meliora.db"))
IS_PERSISTENT_STORAGE = DB_PATH.resolve() != (BASE_DIR / "meliora.db").resolve()

# Ensure upload and database directories exist
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
PAYMENT_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
PAYMENT_QR_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
GALLERY_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

# Bootstrap persistent volume on first run from repository defaults if empty
_repo_db = BASE_DIR / "meliora.db"
if DB_PATH != _repo_db and not DB_PATH.exists() and _repo_db.exists():
    shutil.copy2(_repo_db, DB_PATH)

_repo_uploads = BASE_DIR / "uploads"
if UPLOADS_DIR != _repo_uploads and _repo_uploads.exists():
    for _sub in ("payments", "payment_qrs", "gallery"):
        _src_dir = _repo_uploads / _sub
        _dst_dir = UPLOADS_DIR / _sub
        if _src_dir.exists():
            for _item in _src_dir.iterdir():
                if _item.is_file() and not (_dst_dir / _item.name).exists():
                    shutil.copy2(_item, _dst_dir / _item.name)

# Application Config
APP_PORT = int(os.environ.get("PORT", 8080))
APP_HOST = os.environ.get("HOST", "0.0.0.0" if "PORT" in os.environ else "127.0.0.1")
SECRET_KEY = os.environ.get("SECRET_KEY", "meliora-csm-arts-fest-secret-key-2026-secure")
FESTIVAL_NAME = "MELIORA"
FESTIVAL_SUBTITLE = "CSM Inter-Eparchial Arts Fest"

# Security & Sequence
STUDENT_REG_PREFIX = "A"
STUDENT_REG_START = 101
GROUP_TEAM_PREFIX = "G"
GROUP_TEAM_START = 1

# File uploads
ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB

# Default scoring settings
DEFAULT_SCORING = {
    "first_prize_points": 10,
    "second_prize_points": 6,
    "third_prize_points": 4,
    "group_first_prize_points": 15,
    "group_second_prize_points": 10,
    "group_third_prize_points": 5,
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

