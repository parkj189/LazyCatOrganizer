import os
import shutil
import subprocess

from send2trash import send2trash

from organizer import index_db
from organizer.logging_setup import get_logger

logger = get_logger(__name__)


def trash(path):
    send2trash(path)


def reveal_in_explorer(path):
    """Open Windows Explorer with `path` pre-selected, so the user can jump
    straight to a file a suggestion points at (e.g. a duplicate's original)."""
    try:
        subprocess.run(["explorer", "/select,", os.path.normpath(path)])
    except OSError:
        pass


def _resolve_conflict(path):
    """Append (1), (2), ... to a path until it no longer collides."""
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    counter = 1
    while True:
        candidate = f"{base} ({counter}){ext}"
        if not os.path.exists(candidate):
            return candidate
        counter += 1


def _resolve_dir_conflict(path):
    """Same as _resolve_conflict but for directories (no extension)."""
    if not os.path.exists(path):
        return path
    counter = 1
    while True:
        candidate = f"{path} ({counter})"
        if not os.path.exists(candidate):
            return candidate
        counter += 1


def rename_folder(folder_path, new_name):
    """Rename an existing destination folder in place (its contents move
    with it). Returns the new absolute path."""
    new_path = _resolve_dir_conflict(os.path.join(os.path.dirname(folder_path), new_name))
    os.rename(folder_path, new_path)
    return new_path


def execute(original_path, action, target_folder=None, filename=None, rename_target_to=None):
    """Carry out a user-approved decision. Only ever called after the user
    has confirmed it in the UI - nothing here runs autonomously.
    `target_folder` is an absolute path (existing or to be created).
    `rename_target_to`, if given, renames target_folder (must already exist)
    to this new name before the file is moved into it.

    Never raises for expected filesystem failures (locked file, illegal
    name, missing folder, ...) - returns {"status": "failed", "error": ...}
    instead, so the caller can always log/record what happened rather than
    losing the attempt entirely to an uncaught exception."""
    if action == "skip":
        return {"status": "skipped", "destination": None}

    try:
        if action == "delete":
            trash(original_path)
            return {"status": "deleted", "destination": None}

        if action == "move":
            if rename_target_to and os.path.isdir(target_folder):
                # Only ever rename a folder LazyOrganizer itself created
                # earlier (tracked in index_db) - never one the user already
                # had, even if the AI suggested it.
                if index_db.is_app_created_folder(target_folder):
                    target_folder = rename_folder(target_folder, rename_target_to)
                else:
                    logger.info(
                        f"Ignoring folder rename suggestion for {target_folder} "
                        f"- it wasn't created by LazyOrganizer."
                    )
            newly_created = not os.path.isdir(target_folder)
            os.makedirs(target_folder, exist_ok=True)
            if newly_created:
                index_db.mark_folder_created(target_folder)
            dest_path = _resolve_conflict(os.path.join(target_folder, filename))
            shutil.move(original_path, dest_path)
            return {"status": "moved", "destination": dest_path}

        raise ValueError(f"Unknown action: {action}")
    except Exception as exc:
        logger.error(f"Failed to {action} {original_path}: {exc}")
        return {"status": "failed", "error": str(exc), "destination": None}


def undo_move(original_path, destination_path):
    """Move a previously-moved file back to where it came from."""
    os.makedirs(os.path.dirname(original_path), exist_ok=True)
    restored_path = _resolve_conflict(original_path)
    shutil.move(destination_path, restored_path)
    return restored_path
