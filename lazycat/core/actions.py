"""Moving, deleting and undoing. Nothing here runs until the user has said yes.

Two promises: an existing file is never overwritten, and a failed action leaves
the original where it was, with no stray second copy.
"""

import contextlib
import itertools
import os
import shutil
import sqlite3
import stat
import subprocess
import time
import uuid
from dataclasses import dataclass

from lazycat.core.library import identical
from lazycat.core.log import log
from lazycat.core.names import MAX_PATH, name_problem, path_length, same_path

_NOT_SAME_DRIVE = 17
_IN_USE = (32, 33)
_MAX_FOLDER = 247  # Windows wants room for at least a short file name in every folder
_HALF_COPY = "~$"  # what the names of copies under way begin with; the inbox and the library ignore those


@dataclass(frozen=True)
class Decision:
    action: str  # move, delete or skip
    folder: str = ""  # one that exists
    filename: str = ""
    rename_folder_to: str = ""
    new_subfolder: str = ""  # to be made inside `folder`

    @property
    def destination(self):
        return os.path.join(self.folder, self.new_subfolder) if self.new_subfolder else self.folder


@dataclass(frozen=True)
class Outcome:
    status: str  # moved, deleted, skipped or failed
    destination: str | None = None  # for deletes: the place in the Recycle Bin, if Windows says
    error: str = ""
    folder_was: str | None = None
    born: int | None = None  # the moved file's creation time, to know it again
    outdated: bool = False  # it failed because the suggestion doesn't hold any more


class ActionError(Exception):
    """A problem worth showing to the user as it is."""


class Outdated(ActionError):
    """Things have changed since the suggestion was made."""


EXPECTED = (OSError, ActionError, sqlite3.Error)


def explain(problem):
    if isinstance(problem, ActionError):
        return str(problem)
    if isinstance(problem, sqlite3.Error):
        return f"The app can't write to its history ({problem}), and without that nothing is moved."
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


def _remove(path):
    """Delete a file for good, even if it is marked as read-only."""
    try:
        os.remove(path)
    except PermissionError:
        if not os.stat(path).st_file_attributes & stat.FILE_ATTRIBUTE_READONLY:
            raise
        os.chmod(path, stat.S_IWRITE)
        try:
            os.remove(path)
        except OSError:
            os.chmod(path, stat.S_IREAD)
            raise


def _any_length(path):
    """The spelling that Windows takes beyond its usual limit as well."""
    if path_length(path) <= MAX_PATH:
        return path
    return "\\\\?\\UNC" + path[1:] if path.startswith("\\\\") else "\\\\?\\" + path


def _move_exactly(source, target, store):
    """Move without ever replacing `target`; raises FileExistsError instead."""
    try:
        _patiently(lambda: os.rename(source, target))
    except OSError as problem:
        if getattr(problem, "winerror", None) != _NOT_SAME_DRIVE:
            raise
        _move_to_other_drive(source, target, store)


def _move_to_other_drive(source, target, store):
    if os.path.lexists(target):
        raise FileExistsError(target)
    # Under a name of its own until it's complete, and noted down, so that the
    # next start can clean up if the app is closed halfway.
    partial = _any_length(os.path.join(os.path.dirname(target), _HALF_COPY + uuid.uuid4().hex[:8]))
    store.set("half_copy", partial)
    try:
        shutil.copy2(source, partial)
        _patiently(lambda: os.rename(partial, target))
    except BaseException:
        remove_half_copy(store)
        raise
    try:
        _patiently(lambda: _remove(source))
    except OSError:
        # If the original is gone all the same, this may be the only copy left.
        if os.path.lexists(source):
            _patiently(lambda: _remove(target))
            raise


def remove_half_copy(store):
    """What a move to another drive left behind when it was cut short. The
    original is still where it was."""
    partial = store.get("half_copy")
    if partial and os.path.basename(partial).startswith(_HALF_COPY):
        with contextlib.suppress(OSError):
            if os.path.lexists(partial):
                _patiently(lambda: _remove(partial))
            if os.path.isdir(os.path.dirname(partial)):  # otherwise the drive isn't there; try again next time
                store.set("half_copy", "")


def place(source, folder, filename, store):
    """Move `source` into `folder`, adding (1), (2), ... if the name is taken."""
    stem, ext = os.path.splitext(filename)
    for number in itertools.count():
        target = os.path.join(folder, f"{stem} ({number}){ext}" if number else filename)
        if path_length(target) > MAX_PATH:
            raise ActionError(f"The full path would be {path_length(target)} characters long, and Windows stops at "
                              f"{MAX_PATH}. Pick a shorter file or folder name.")
        try:
            _move_exactly(source, target, store)
            return target
        except FileExistsError:
            continue


def _make_folders(folder, subfolder, store):
    """Create `subfolder` in it, which can be several levels, noting that they are
    ours. Yields each new folder, so that a later problem can take it back."""
    length = path_length(os.path.join(folder, subfolder))
    if length > _MAX_FOLDER:
        raise ActionError(f"The folder's path would be {length} characters long, and Windows stops at {_MAX_FOLDER}. "
                          "Pick a shorter name.")
    for name in subfolder.split("\\"):
        folder = os.path.join(folder, name)
        if os.path.isdir(folder):
            continue
        if os.path.lexists(folder):
            raise ActionError(f'There is a file called "{name}" where the folder should go. Pick another name.')
        os.mkdir(folder)
        yield folder
        store.add_own_folder(folder)


def _rename_folder(folder, new_name, store):
    target = os.path.join(os.path.dirname(folder), new_name)
    if os.path.normcase(target) != os.path.normcase(folder) and os.path.exists(target):
        raise ActionError(f'There is already a folder called "{new_name}" there.')
    _patiently(lambda: os.rename(folder, target))
    try:
        store.folder_renamed(folder, target)
    except sqlite3.Error:
        os.rename(target, folder)
        raise
    return target


# -- the Recycle Bin --------------------------------------------------------


def recycle(path):
    """Move a file to the Recycle Bin and return where it ended up, which is
    what makes undo possible. Fails rather than deleting for good when a drive
    has no Recycle Bin."""
    from PySide6.QtCore import QFile

    _patiently(lambda: os.rename(path, path))  # changes nothing, but says what's in the way; Qt only says "no"
    file = QFile(path)
    if not file.moveToTrash():
        raise ActionError("It couldn't be moved to the Recycle Bin.")
    binned = file.fileName()
    return os.path.normpath(binned) if binned and not same_path(binned, path) else None


def _unrecycle(binned, folder, filename, store):
    if not os.path.exists(binned):
        raise ActionError("It's no longer in the Recycle Bin.")
    restored = place(binned, folder, filename, store)
    # Windows keeps the original name next to each binned file; without this
    # the Recycle Bin would go on listing a file that isn't in it.
    name = os.path.basename(binned)
    if name.startswith("$R"):
        with contextlib.suppress(OSError):
            os.remove(os.path.join(os.path.dirname(binned), "$I" + name[2:]))
    return restored


# -- decisions --------------------------------------------------------------


def carry_out(path, decision, store, twins=None):
    """Do what the user approved. Expected failures come back as an Outcome
    with status "failed", so there is always something to record.

    Pass `twins`, the files identical to this one, to have it deleted only
    while one of them is still there."""
    if decision.action == "skip":
        return Outcome("skipped")
    try:
        if not os.path.isfile(path):
            raise ActionError("The file isn't there any more." if os.path.isdir(os.path.dirname(path)) else
                              f'"{os.path.basename(os.path.dirname(path))}" can\'t be reached right now.')
        if decision.action == "delete":
            if twins is not None:
                make_sure_copy_remains(path, twins)
            return Outcome("deleted", recycle(path))
        problem = name_problem(decision.filename)
        if problem:
            raise ActionError(f"File name {problem}.")
        folder, folder_was, new_folders = decision.folder, None, []
        if not os.path.isdir(folder):
            raise Outdated(f'The folder "{os.path.basename(folder) or folder}" isn\'t there any more.')
        try:
            if decision.new_subfolder:
                for new in _make_folders(folder, decision.new_subfolder, store):
                    new_folders.append(new)
                folder = decision.destination
            # Only ever rename folders this app made. The ones the user set up
            # by hand are theirs to name.
            elif decision.rename_folder_to and os.path.normcase(folder) in store.own_folders():
                problem = name_problem(decision.rename_folder_to)
                if problem:
                    raise ActionError(f"Folder name {problem}.")
                folder, folder_was = _rename_folder(folder, decision.rename_folder_to, store), os.path.basename(folder)
            target = place(path, folder, decision.filename, store)
        except EXPECTED:
            _take_back(new_folders, folder, folder_was, store)
            raise
        return Outcome("moved", target, folder_was=folder_was, born=_birth(target))
    except EXPECTED as problem:
        log.warning("Couldn't %s %s: %s", decision.action, path, problem)
        return Outcome("failed", error=explain(problem), outdated=isinstance(problem, Outdated))


def make_sure_copy_remains(path, others):
    """Returns the first of `others` that really is an identical, separate file,
    and raises if there is none. Checked right before deleting, because a scan's
    result can be stale."""
    for other in others:
        with contextlib.suppress(OSError):
            if identical(path, other):
                return other
    raise Outdated("The other copy has changed or is gone, so this one was kept.")


def _take_back(new_folders, folder, folder_was, store):
    """Leave the folders as they were before an attempt that failed."""
    for new in reversed(new_folders):
        with contextlib.suppress(*EXPECTED):
            os.rmdir(new)
            store.drop_own_folder(new)
    if folder_was:
        with contextlib.suppress(*EXPECTED):
            _rename_folder(folder, folder_was, store)


def _birth(path):
    try:
        return os.stat(path).st_birthtime_ns
    except OSError:
        return 0


def undo(entry, store):
    """Reverse a history entry. Returns where the file is now."""
    folder, filename = os.path.split(entry["source"])
    filed = entry["destination"]
    if entry["action"] not in ("moved", "deleted") or not filed:
        raise ActionError("There's nothing to undo here.")
    if entry["action"] == "deleted":
        os.makedirs(folder, exist_ok=True)
        return _unrecycle(filed, folder, filename, store)
    # The name alone isn't enough: another file can have it by now. Cloud storage
    # doesn't always keep the creation time to the last digit.
    if not os.path.exists(filed) or store.filed_later(entry) or (
            entry["born"] and abs(_birth(filed) - entry["born"]) > 2_000_000_000):
        raise ActionError("It's no longer where it was filed.")
    os.makedirs(folder, exist_ok=True)
    restored = place(filed, folder, filename, store)
    with contextlib.suppress(*EXPECTED):
        _put_folder_back(os.path.dirname(filed), entry["folder_was"], store)
    return restored


def _put_folder_back(folder, old_name, store):
    """Undo what filing did to the folder: give it its old name, and remove it
    if this app made it and nothing is in it."""
    if old_name and os.path.normcase(folder) in store.own_folders():
        with contextlib.suppress(*EXPECTED):
            folder = _rename_folder(folder, old_name, store)
    ours = store.own_folders()
    while os.path.normcase(folder) in ours:
        os.rmdir(folder)  # refuses if anything is in it
        store.drop_own_folder(folder)
        folder = os.path.dirname(folder)


def reveal(path):
    """Open Explorer with the file selected, or its folder if the file is gone."""
    path = os.path.normpath(path)
    if os.path.exists(path):
        subprocess.Popen(f'explorer /select,"{path}"')
    elif os.path.isdir(os.path.dirname(path)):
        os.startfile(os.path.dirname(path))
