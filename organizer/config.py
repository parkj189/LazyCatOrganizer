import os
from dotenv import load_dotenv

load_dotenv()

ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-5")

WATCH_FOLDER = os.environ.get("WATCH_FOLDER", os.path.expanduser("~/Downloads"))

# Folders the AI is allowed to look inside for an existing destination
# (comma-separated in .env). Each entry is scanned recursively (bounded
# depth, see organizer/scanner.py) - it is NOT limited to one folder.
ROOT_FOLDERS = [
    p.strip() for p in os.environ.get("ROOT_FOLDERS", "").split(",") if p.strip()
]
if not ROOT_FOLDERS:
    print(
        "[LazyOrganizer] Warning: ROOT_FOLDERS is not set in .env - the AI "
        "will have no existing folders to suggest, only new ones."
    )

LOG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "organizer_log")
LOG_FILE = os.path.join(LOG_DIR, "actions.jsonl")

PREVIEW_CHAR_LIMIT = 2000
TEXT_EXTENSIONS = {
    ".txt", ".md", ".csv", ".json", ".xml", ".yaml", ".yml",
    ".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".c", ".cpp", ".h",
    ".log", ".ini", ".cfg", ".html", ".css",
}
