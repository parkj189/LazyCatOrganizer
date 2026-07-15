import os

from organizer.logging_setup import get_logger

logger = get_logger(__name__)

MAX_DEPTH = 3
MAX_FOLDERS = 500
JUNK_DIR_NAMES = {
    ".git", "node_modules", "__pycache__", "$RECYCLE.BIN",
    "System Volume Information", ".venv", "venv",
}


def _walk(current_path, depth, out):
    if depth >= MAX_DEPTH:
        return
    try:
        entries = os.scandir(current_path)
    except OSError:
        return
    with entries:
        for entry in entries:
            if len(out) >= MAX_FOLDERS:
                return
            try:
                if not entry.is_dir(follow_symlinks=False):
                    continue
            except OSError:
                continue
            if entry.name.startswith(".") or entry.name in JUNK_DIR_NAMES:
                continue
            out.append(entry.path)
            _walk(entry.path, depth + 1, out)


def scan_candidate_folders(root_folders):
    """Recursively collect candidate destination folders under each
    configured root (bounded depth/count so this stays fast even for large
    trees). Returns a flat list of absolute paths, including the roots
    themselves."""
    candidates = []
    for root in root_folders:
        if not os.path.isdir(root):
            logger.warning(f"ROOT_FOLDERS entry not found, skipping: {root}")
            continue
        if root not in candidates:
            candidates.append(root)
        _walk(root, 0, candidates)

    if len(candidates) > MAX_FOLDERS:
        logger.info(
            f"{len(candidates)} folders found, only using the first "
            f"{MAX_FOLDERS} (increase organizer/scanner.py MAX_FOLDERS if needed)"
        )
        candidates = candidates[:MAX_FOLDERS]

    return candidates
