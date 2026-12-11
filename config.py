import os
import json
import tempfile
from pathlib import Path
from typing import Any, List
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent


def _clean_env(key: str, default: str = "") -> str:
    raw = os.getenv(key, default)
    if " #" in raw:
        raw = raw.split(" #", 1)[0]
    return raw.strip()


# --- AI Brain Settings ---
GEMINI_API_KEY = _clean_env("GEMINI_API_KEY")
GEMINI_MODEL = _clean_env("GEMINI_MODEL", "gemini-3.5-flash-lite")
AGENT_NAME = _clean_env("AGENT_NAME", "Altron")
OWNER_NAME = _clean_env("OWNER_NAME", "Admin")
TIMEZONE = _clean_env("TIMEZONE", "Asia/Kolkata")

# --- Niche & Content Focus ---
NICHE_TOPICS = [
    "Daily AI Updates & Breaking AI News",
    "Digital Marketing Strategies & Growth Hacks",
    "Lead Generation & Business Funnels",
    "Top AI Tools for Productivity & Marketers",
    "Social Media Marketing & Automation",
]

# --- Target Platforms ---
PLATFORMS = {
    "youtube": {
        "formats": ["shorts", "long_form"],
        "api_key": _clean_env("YOUTUBE_API_KEY"),
        "client_secret_file": _clean_env("YOUTUBE_CLIENT_SECRET_FILE", "client_secret.json"),
    },
    "instagram": {
        "formats": ["reels", "carousels", "single_posts"],
        "account_id": _clean_env("INSTAGRAM_ACCOUNT_ID"),
        "access_token": _clean_env("META_ACCESS_TOKEN"),
    },
    "facebook": {
        "formats": ["video_posts", "text_posts"],
        "page_id": _clean_env("FACEBOOK_PAGE_ID"),
        "access_token": _clean_env("META_ACCESS_TOKEN"),
    },
}

# --- Operational Settings ---
AUTO_POST_MODE = _clean_env("AUTO_POST_MODE", "false").lower() in ("true", "1", "yes")
try:
    CHECK_INTERVAL_MINUTES = max(5, int(_clean_env("CHECK_INTERVAL_MINUTES", "30")))
except ValueError:
    CHECK_INTERVAL_MINUTES = 30

OUTPUT_DIR = BASE_DIR / "generated_content"


def ensure_output_dir() -> Path:
    OUTPUT_DIR.mkdir(exist_ok=True)
    return OUTPUT_DIR


def atomic_read_json(file_path: Path, default: Any = None) -> Any:
    if default is None:
        default = []
    if not file_path.exists():
        return default
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def atomic_write_json(file_path: Path, data: Any) -> None:
    file_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(file_path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmp_file:
            json.dump(data, tmp_file, indent=2, ensure_ascii=False)
        os.replace(tmp_name, file_path)
    except Exception:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)
        raise


def atomic_append_json(file_path: Path, item: Any, prepend: bool = False) -> List[Any]:
    records = atomic_read_json(file_path, default=[])
    if not isinstance(records, list):
        records = []
    if prepend:
        records.insert(0, item)
    else:
        records.append(item)
    atomic_write_json(file_path, records)
    return records
