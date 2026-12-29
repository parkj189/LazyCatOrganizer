"""Moving, deleting and undoing. Nothing here runs until the user has said yes.

Two promises: an existing file is never overwritten, and a failed action leaves
the original where it was, with no stray second copy.
"""

import contextlib
import itertools
import os
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass

from lazycat.core.library import identical
from lazycat.core.log import log
from lazycat.core.names import MAX_PATH, name_problem

_NOT_SAME_DRIVE = 17
_IN_USE = (32, 33)


@dataclass(frozen=True)
class Decision:
    action: str  # move, delete or skip
    folder: str = ""
    filename: str = ""
    rename_folder_to: str = ""


@dataclass(frozen=True)
class Outcome:
    status: str  # moved, deleted, skipped or failed
    destination: str | None = None
    error: str = ""
    folder_was: str | None = None


class ActionError(Exception):
    """A problem worth showing to the user as it is."""


def explain(problem):
    if isinstance(problem, ActionError):
        return str(problem)
    code = getattr(problem, "winerror", None)
    if code in _IN_USE:
        return "It's open in another program. Close it there and try again."
    if isinstance(problem, FileNotFoundError):
        return "It isn't there any more."
    if isinstance(problem, PermissionError):
        return "Windows didn't allow it. Check that you can edit that folder."
    if code in (39, 112):
        return "The disk is full."
    return getattr(problem, "strerror", None) or str(problem) or type(problem).__name__


# -- moving -----------------------------------------------------------------


def _patiently(operation):
    """Virus scanners and thumbnailers hold new files for a moment. Give them
    two seconds before calling it a failure."""
    deadline = time.monotonic() + 2
    while True:
        try:
            return operation()
        except PermissionError as problem:
            if getattr(problem, "winerror", None) not in _IN_USE or time.monotonic() > deadline:
                raise
            time.sleep(0.15)


def _move_exactly(source, target):
    """Move without ever replacing `target`; raises FileExistsError instead."""
    try:
        _patiently(lambda: os.rename(source, target))
    except OSError as problem:
        if getattr(problem, "winerror", None) != _NOT_SAME_DRIVE:
            raise
        if os.path.exists(target):
            raise FileExistsError(target) from None
        partial = f"{target}.{uuid.uuid4().hex[:8]}.part"
        try:
            shutil.copy2(source, partial)
            os.rename(partial, target)
        except BaseException:
            with contextlib.suppress(OSError):
                os.remove(partial)
            raise
        try:
            _patiently(lambda: os.remove(source))
        except OSError:
            os.remove(target)
            raise


def place(source, folder, filename):
    """Move `source` into `folder`, adding (1), (2), ... if the name is taken."""
    stem, ext = os.path.splitext(filename)
    for number in itertools.count():
        target = os.path.join(folder, f"{stem} ({number}){ext}" if number else filename)
        if len(target) > MAX_PATH:
            raise ActionError(f"The full path would be {len(target)} characters long, and Windows stops at "
                              f"{MAX_PATH}. Pick a shorter file or folder name.")
        try:
            _move_exactly(source, target)
            return target
        except FileExistsError:
            continue


def _make_folder(folder, store):
    """Create a folder and any missing parents, noting that they are ours."""
    missing = []
    current = folder
    while not os.path.isdir(current):
        missing.append(current)
        parent = os.path.dirname(current)
        if parent == current:
            raise ActionError(f"There is no drive {current}")
        current = parent
    for wanted in reversed(missing):
        os.mkdir(wanted)
        store.add_own_folder(wanted)


def _rename_folder(folder, new_name, store):
    target = os.path.join(os.path.dirname(folder), new_name)
    if os.path.normcase(target) != os.path.normcase(folder) and os.path.exists(target):
        raise ActionError(f'There is already a folder called "{new_name}" there.')
    _patiently(lambda: os.rename(folder, target))
    store.folder_renamed(folder, target)
    return target


# -- the Recycle Bin --------------------------------------------------------


def recycle(path):
    """Move a file to the Recycle Bin and return where it ended up, which is
    what makes undo possible. Fails rather than deleting for good when a drive
    has no Recycle Bin."""
    from PySide6.QtCore import QFile

    file = QFile(path)
    if not file.moveToTrash():
        if not os.path.exists(path):
            raise FileNotFoundError(path)
        raise ActionError("It couldn't be moved to the Recycle Bin. It may be open in another program.")
    return os.path.normpath(file.fileName())


def _unrecycle(binned, folder, filename):
    if not os.path.exists(binned):
        raise ActionError("It's no longer in the Recycle Bin.")
    restored = place(binned, folder, filename)
    # Windows keeps the original name next to each binned file; without this
    # the Recycle Bin would go on listing a file that isn't in it.
    name = os.path.basename(binned)
    if name.startswith("$R"):
        with contextlib.suppress(OSError):
            os.remove(os.path.join(os.path.dirname(binned), "$I" + name[2:]))
    return restored


# -- decisions --------------------------------------------------------------


def carry_out(path, decision, store, duplicate_of=None):
    """Do what the user approved. Expected failures come back as an Outcome
    with status "failed", so there is always something to record."""
    if decision.action == "skip":
        return Outcome("skipped")
    try:
        if not os.path.isfile(path):
            raise ActionError("The file isn't in your downloads folder any more.")
        if decision.action == "delete":
            if duplicate_of:
                make_sure_copy_remains(path, [duplicate_of])
            return Outcome("deleted", recycle(path))
        problem = name_problem(decision.filename)
        if problem:
            raise ActionError(f"File name {problem}.")
        folder, folder_was = decision.folder, None
        # Only ever rename folders this app made. The ones the user set up by
        # hand are theirs to name.
        if decision.rename_folder_to and os.path.normcase(folder) in store.own_folders():
            problem = name_problem(decision.rename_folder_to)
            if problem:
                raise ActionError(f"Folder name {problem}.")
            folder_was = os.path.basename(folder)
            folder = _rename_folder(folder, decision.rename_folder_to, store)
        try:
            _make_folder(folder, store)
            return Outcome("moved", place(path, folder, decision.filename), folder_was=folder_was)
        except (OSError, ActionError):
            _put_folder_back(folder, folder_was, store)
            raise
    except (OSError, ActionError) as problem:
        log.warning("Couldn't %s %s: %s", decision.action, path, problem)
        return Outcome("failed", error=explain(problem))


def make_sure_copy_remains(path, others):
    """Raise unless one of `others` really is an identical, separate file.
    Checked right before deleting, because a scan's result can be stale."""
    for other in others:
        with contextlib.suppress(OSError):
            if identical(path, other):
                return
    raise ActionError("The other copy has changed or is gone, so this one was kept.")


def undo(entry, store):
    """Reverse a history entry. Returns where the file is now."""
    folder, filename = os.path.split(entry["source"])
    if entry["action"] == "deleted" and entry["destination"]:
        os.makedirs(folder, exist_ok=True)
        return _unrecycle(entry["destination"], folder, filename)
    if entry["action"] != "moved":
        raise ActionError("There's nothing to undo here.")
    if not os.path.exists(entry["destination"]):
        raise ActionError("It's no longer where it was filed.")
    os.makedirs(folder, exist_ok=True)
    restored = place(entry["destination"], folder, filename)
    _put_folder_back(os.path.dirname(entry["destination"]), entry["folder_was"], store)
    return restored


def _put_folder_back(folder, old_name, store):
    """Undo what filing did to the folder: give it its old name, and remove it
    if this app made it and nothing is in it."""
    if old_name:
        with contextlib.suppress(OSError, ActionError):
            folder = _rename_folder(folder, old_name, store)
    ours = store.own_folders()
    while os.path.normcase(folder) in ours:
        try:
            os.rmdir(folder)  # refuses if anything is in it
        except OSError:
            return
        store.drop_own_folder(folder)
        folder = os.path.dirname(folder)


def reveal(path):
    """Open Explorer with the file selected, or its folder if the file is gone."""
    path = os.path.normpath(path)
    if os.path.exists(path):
        subprocess.Popen(f'explorer /select,"{path}"')
    elif os.path.isdir(os.path.dirname(path)):
        os.startfile(os.path.dirname(path))
