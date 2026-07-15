import os

from organizer.index_db import find_by_hash, hash_file

MAX_DEPTH = 3
MAX_FILES_SCANNED = 5000

JUNK_DIR_NAMES = {
    ".git", "node_modules", "__pycache__", "$RECYCLE.BIN",
    "System Volume Information", ".venv", "venv",
}


def _iter_files(root_folders):
    scanned = 0
    for root in root_folders:
        if not os.path.isdir(root):
            continue
        stack = [(root, 0)]
        while stack:
            current, depth = stack.pop()
            if depth > MAX_DEPTH:
                continue
            try:
                entries = os.scandir(current)
            except OSError:
                continue
            with entries:
                for entry in entries:
                    if scanned >= MAX_FILES_SCANNED:
                        return
                    if entry.name.startswith(".") or entry.name in JUNK_DIR_NAMES:
                        continue
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append((entry.path, depth + 1))
                            continue
                        if entry.is_file(follow_symlinks=False):
                            scanned += 1
                            yield entry.path, entry.stat().st_size
                    except OSError:
                        continue


def find_duplicate(file_path, root_folders):
    """Look for a file already sitting under root_folders whose content is
    byte-for-byte identical to file_path - including files that were there
    long before this download (or before LazyOrganizer ever ran), since the
    persistent index in organizer.index_db isn't limited to what's been
    seen this session. Checks the index first (fast); if this particular
    file hasn't been indexed yet (e.g. the background scan hasn't reached
    it), falls back to a direct on-disk comparison so correctness never
    depends on indexing having finished. Returns the matching absolute
    path, or None."""
    file_hash = hash_file(file_path)
    if file_hash is None:
        return None

    indexed_match = find_by_hash(file_hash, exclude_path=file_path)
    if indexed_match:
        return indexed_match

    try:
        target_size = os.path.getsize(file_path)
    except OSError:
        return None

    abs_path = os.path.abspath(file_path)
    size_matches = [
        path for path, size in _iter_files(root_folders)
        if size == target_size and os.path.abspath(path) != abs_path
    ]
    for path in size_matches:
        if hash_file(path) == file_hash:
            return path

    return None
