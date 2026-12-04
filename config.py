import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env file
load_dotenv()

BASE_DIR = Path(__file__).resolve().parent

# --- AI Brain Settings ---
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
AGENT_NAME = os.getenv("AGENT_NAME", "Ultron")
OWNER_NAME = os.getenv("OWNER_NAME", "Sir")

# --- Niche & Content Focus ---
NICHE_TOPICS = [
    "Daily AI Updates & Breaking AI News",
    "Digital Marketing Strategies & Growth Hacks",
    "Lead Generation & Business Funnels",
    "Top AI Tools for Productivity & Marketers",
    "Social Media Marketing & Automation"
]

# --- Target Platforms ---
PLATFORMS = {
    "youtube": {
        "formats": ["shorts", "long_form"],
        "api_key": os.getenv("YOUTUBE_API_KEY", ""),
        "client_secret_file": os.getenv("YOUTUBE_CLIENT_SECRET_FILE", "client_secret.json")
    },
    "instagram": {
        "formats": ["reels", "carousels", "single_posts"],
        "account_id": os.getenv("INSTAGRAM_ACCOUNT_ID", ""),
        "access_token": os.getenv("META_ACCESS_TOKEN", "")
    },
    "facebook": {
        "formats": ["video_posts", "text_posts"],
        "page_id": os.getenv("FACEBOOK_PAGE_ID", ""),
        "access_token": os.getenv("META_ACCESS_TOKEN", "")
    }
}

# --- Operational Settings ---
AUTO_POST_MODE = os.getenv("AUTO_POST_MODE", "false").lower() == "true"
OUTPUT_DIR = BASE_DIR / "generated_content"
OUTPUT_DIR.mkdir(exist_ok=True)
