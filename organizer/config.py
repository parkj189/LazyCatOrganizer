import os
from dotenv import load_dotenv

from organizer.logging_setup import get_logger

load_dotenv()

logger = get_logger(__name__)

ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-5")
if ANTHROPIC_API_KEY.strip() in ("", "sk-ant-..."):
    logger.warning(
        "ANTHROPIC_API_KEY is not set (or is still the .env.example "
        "placeholder) - every classification will fail until this is set."
    )

WATCH_FOLDER = os.environ.get("WATCH_FOLDER", os.path.expanduser("~/Downloads"))
if not os.path.isdir(WATCH_FOLDER):
    logger.warning(f"WATCH_FOLDER does not exist or is not accessible: {WATCH_FOLDER}")

# Folders the AI is allowed to look inside for an existing destination
# (comma-separated in .env). Each entry is scanned recursively (bounded
# depth, see organizer/scanner.py) - it is NOT limited to one folder.
ROOT_FOLDERS = [
    p.strip() for p in os.environ.get("ROOT_FOLDERS", "").split(",") if p.strip()
]
if not ROOT_FOLDERS:
    logger.warning(
        "ROOT_FOLDERS is not set in .env - the AI will have no existing "
        "folders to suggest, only new ones."
    )

LOG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "organizer_log")
LOG_FILE = os.path.join(LOG_DIR, "actions.jsonl")

PREVIEW_CHAR_LIMIT = 2000
TEXT_EXTENSIONS = {
    ".txt", ".md", ".csv", ".json", ".xml", ".yaml", ".yml",
    ".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".c", ".cpp", ".h",
    ".log", ".ini", ".cfg", ".html", ".css",
    ".rtf", ".toml", ".env", ".sql", ".sh", ".ps1", ".bat",
    ".go", ".rs", ".php", ".rb", ".kt", ".swift", ".r", ".lua",
    ".vue", ".svelte",
}

# Image files get a downscaled preview sent to Claude's vision, instead of a
# text preview - see organizer/extractor.py::_read_image_preview(). Capped
# to a modest long-edge size: plenty of signal for a filing decision without
# paying for full-resolution fidelity nobody needs for that judgment.
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"}
IMAGE_MAX_DIMENSION = 1024
