import os
import sqlite3
import stat

import pytest
from conftest import write

from lazycat.core import actions
from lazycat.core.actions import ActionError, Decision, carry_out, undo
from lazycat.core.names import MAX_PATH, path_length


@pytest.fixture
def file(folders):
    return write(folders[0] / "a.txt", "content")


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def record(store, path, outcome):
    entry_id = store.begin(path)
    store.complete(entry_id, outcome.status, outcome.destination, outcome.error, outcome.folder_was, outcome.born)
    return store.entry(entry_id)


def test_move_and_undo(file, folders, store):
    outcome = carry_out(file, Decision("move", str(folders[1]), "b.txt"), store)
    assert outcome.status == "moved" and outcome.destination == str(folders[1] / "b.txt")
    assert not os.path.exists(file) and read(outcome.destination) == "content"
    assert undo(record(store, file, outcome), store) == file
    assert read(file) == "content" and not os.path.exists(outcome.destination)
    assert folders[1].is_dir()  # not ours, so it stays


def test_never_overwrites(file, folders, store):
    write(folders[1] / "a.txt", "precious")
    write(folders[1] / "a (1).txt", "also precious")
    outcome = carry_out(file, Decision("move", str(folders[1]), "a.txt"), store)
    assert os.path.basename(outcome.destination) == "a (2).txt"
    assert read(folders[1] / "a.txt") == "precious" and read(folders[1] / "a (1).txt") == "also precious"


def test_undo_does_not_overwrite_either(file, folders, store):
    outcome = carry_out(file, Decision("move", str(folders[1]), "a.txt"), store)
    write(file, "newer download with the same name")
    restored = undo(record(store, file, outcome), store)
    assert os.path.basename(restored) == "a (1).txt" and read(restored) == "content"


def test_new_nested_folder_is_ours_and_undo_removes_it(file, folders, store):
    target = folders[1] / "Finance" / "Invoices"
    outcome = carry_out(file, Decision("move", str(folders[1]), "a.txt", new_subfolder="Finance\\Invoices"), store)
    assert outcome.status == "moved" and outcome.destination == str(target / "a.txt")
    assert store.own_folders() == {os.path.normcase(target), os.path.normcase(target.parent)}
    undo(record(store, file, outcome), store)
    assert os.listdir(folders[1]) == [] and store.own_folders() == set()


def test_undo_keeps_a_folder_that_is_in_use(file, folders, store):
    target = folders[1] / "Finance" / "Invoices"
    outcome = carry_out(file, Decision("move", str(folders[1]), "a.txt", new_subfolder="Finance\\Invoices"), store)
    write(target.parent / "other.txt")
    undo(record(store, file, outcome), store)
    assert os.listdir(folders[1]) == ["Finance"] and os.listdir(target.parent) == ["other.txt"]


def test_renames_only_folders_it_made(file, folders, store):
    mine, theirs = folders[1] / "New", folders[1] / "Theirs"
    mine.mkdir(), theirs.mkdir()
    store.add_own_folder(str(mine))
    outcome = carry_out(file, Decision("move", str(mine), "a.txt", "Invoices"), store)
    assert outcome.destination == str(folders[1] / "Invoices" / "a.txt") and outcome.folder_was == "New"
    other = write(folders[0] / "b.txt")
    outcome2 = carry_out(other, Decision("move", str(theirs), "b.txt", "Changed"), store)
    assert outcome2.destination == str(theirs / "b.txt") and outcome2.folder_was is None
    write(folders[1] / "Invoices" / "later.txt")
    undo(record(store, file, outcome), store)
    assert (folders[1] / "New" / "later.txt").exists()


def test_a_failed_move_changes_nothing(file, folders, store, monkeypatch):
    mine = folders[1] / "New"
    mine.mkdir()
    store.add_own_folder(str(mine))
    write(mine / "in use.txt")
    with open(file, "rb"):  # opened without sharing delete access, as most programs do
        monkeypatch.setattr(actions.time, "monotonic", iter(range(0, 1000, 5)).__next__)
        outcome = carry_out(file, Decision("move", str(folders[1]), "a.txt", new_subfolder="A\\B"), store)
        assert outcome.status == "failed" and "open in another program" in outcome.error
        renamed = carry_out(file, Decision("move", str(mine), "a.txt", "Better"), store)
        assert renamed.status == "failed"
    assert os.listdir(folders[1]) == ["New"] and read(file) == "content"
    assert store.own_folders() == {os.path.normcase(mine)}


def test_waits_for_a_virus_scanner(file, folders, store):
    import threading
    handle = open(file, "rb")
    threading.Timer(0.5, handle.close).start()
    assert carry_out(file, Decision("move", str(folders[1]), "a.txt"), store).status == "moved"


def test_other_drive(file, folders, store, monkeypatch):
    rename = os.rename

    def refuse_across(source, target):
        if os.path.dirname(source) != os.path.dirname(target):
            raise OSError(18, "not same device", source, 17)
        rename(source, target)

    monkeypatch.setattr(actions.os, "rename", refuse_across)
    write(folders[1] / "a.txt", "precious")
    before = os.stat(file).st_mtime_ns
    outcome = carry_out(file, Decision("move", str(folders[1]), "a.txt"), store)
    assert os.path.basename(outcome.destination) == "a (1).txt"
    assert os.stat(outcome.destination).st_mtime_ns == before
    assert os.listdir(folders[0]) == [] and sorted(os.listdir(folders[1])) == ["a (1).txt", "a.txt"]

    # If the original can't be removed, the copy goes, so there's never a second one.
    locked = write(folders[0] / "locked.txt", "content")
    with open(locked, "rb"):
        assert carry_out(locked, Decision("move", str(folders[1]), "locked.txt"), store).status == "failed"
    assert os.path.exists(locked) and "locked.txt" not in os.listdir(folders[1])

    # A full disk leaves nothing behind either.
    def disk_full(source, target):
        write(target, "half")
        raise OSError(28, "No space left", target, 112)
    monkeypatch.setattr(actions.shutil, "copy2", disk_full)
    outcome = carry_out(locked, Decision("move", str(folders[1]), "locked.txt"), store)
    assert outcome.error == "The disk is full."
    assert sorted(os.listdir(folders[1])) == ["a (1).txt", "a.txt"]


def test_bad_names_and_long_paths_are_refused(file, folders, store):
    assert carry_out(file, Decision("move", str(folders[1]), "a?.txt"), store).error.startswith("File name can't")
    assert carry_out(file, Decision("move", str(folders[1]), "../a.txt"), store).status == "failed"
    long = carry_out(file, Decision("move", str(folders[1]), "n" * 250 + ".txt"), store)
    assert "characters long" in long.error
    missing = carry_out(file, Decision("move", "Q:\\nowhere", "a.txt"), store)
    assert missing.status == "failed" and missing.outdated and "nowhere" in missing.error
    assert os.path.exists(file)


def test_skip_and_missing_file(file, folders, store):
    assert carry_out(file, Decision("skip"), store).status == "skipped"
    os.remove(file)
    assert "any more" in carry_out(file, Decision("move", str(folders[1]), "a.txt"), store).error


def test_duplicates_are_only_deleted_while_a_copy_remains(file, folders, store, recycle_bin):
    copy = write(folders[1] / "a.txt", "content")
    write(copy, "changed")
    outcome = carry_out(file, Decision("delete"), store, [copy])
    assert outcome.status == "failed" and "was kept" in outcome.error and os.path.exists(file)
    os.remove(copy)
    assert carry_out(file, Decision("delete"), store, [copy]).status == "failed"
    write(copy, "content")
    assert carry_out(file, Decision("delete"), store, [str(folders[1] / "gone.txt"), copy]).status == "deleted"
    with pytest.raises(ActionError):
        actions.make_sure_copy_remains(copy, [copy])


def test_the_real_recycle_bin(file, store):
    outcome = carry_out(file, Decision("delete"), store)
    assert outcome.status == "deleted" and not os.path.exists(file)
    assert "$recycle.bin" in outcome.destination.lower()
    assert undo(record(store, file, outcome), store) == file
    assert read(file) == "content"
    note = os.path.join(os.path.dirname(outcome.destination), "$I" + os.path.basename(outcome.destination)[2:])
    assert not os.path.exists(outcome.destination) and not os.path.exists(note)


def test_undo_says_why_it_cannot(file, folders, store):
    outcome = carry_out(file, Decision("move", str(folders[1]), "a.txt"), store)
    entry = record(store, file, outcome)
    os.remove(outcome.destination)
    with pytest.raises(ActionError, match="no longer where"):
        undo(entry, store)


def test_the_folder_has_to_be_there(file, folders, store):
    """Someone renamed it in Explorer. Making it anew would only cause a mess."""
    outcome = carry_out(file, Decision("move", str(folders[1] / "Renamed since"), "a.txt"), store)
    assert outcome.outdated and "Renamed since" in outcome.error
    assert os.listdir(folders[1]) == [] and os.path.exists(file)


def test_a_file_where_the_new_folder_should_go(file, folders, store):
    write(folders[1] / "Finance", "a file without an ending")
    outcome = carry_out(file, Decision("move", str(folders[1]), "a.txt", new_subfolder="Finance\\Bills"), store)
    assert outcome.status == "failed" and 'file called "Finance"' in outcome.error


def test_folder_paths_can_be_too_long_as_well(file, folders, store):
    outcome = carry_out(file, Decision("move", str(folders[1]), "a.txt", new_subfolder="n" * 240), store)
    assert "characters long" in outcome.error and os.listdir(folders[1]) == []


def test_a_failed_attempt_keeps_folders_that_were_there_before(file, folders, store):
    mine = folders[1] / "Mine"
    mine.mkdir()
    store.add_own_folder(str(mine))
    assert carry_out(file, Decision("move", str(mine), "?.txt"), store).status == "failed"
    assert carry_out(file, Decision("move", str(mine), "n" * 250 + ".txt"), store).status == "failed"
    assert mine.is_dir() and store.own_folders() == {os.path.normcase(mine)}


def test_a_folder_keeps_its_name_if_that_cannot_be_noted(file, folders, store, monkeypatch):
    mine = folders[1] / "New"
    mine.mkdir()
    store.add_own_folder(str(mine))

    def full(*_):
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(store, "folder_renamed", full)
    outcome = carry_out(file, Decision("move", str(mine), "a.txt", "Better"), store)
    assert "write to its history" in outcome.error and os.listdir(folders[1]) == ["New"] and os.path.exists(file)


def test_undo_takes_back_only_what_it_filed(file, folders, store):
    first = record(store, file, carry_out(file, Decision("move", str(folders[1]), "a.txt"), store))
    os.remove(first["destination"])
    write(file, "another one")
    second = record(store, file, carry_out(file, Decision("move", str(folders[1]), "a.txt"), store))
    assert second["destination"] == first["destination"]
    with pytest.raises(ActionError, match="no longer where"):
        undo(first, store)
    assert undo(second, store) == file and read(file) == "another one"

    # The same with a file the app has nothing to do with.
    outcome = carry_out(file, Decision("move", str(folders[1]), "a.txt"), store)
    with pytest.raises(ActionError, match="no longer where"):
        undo({**record(store, file, outcome), "born": outcome.born - 60_000_000_000}, store)


@pytest.fixture
def other_drive(monkeypatch, folders):
    """Makes the documents behave as if they were on another drive."""
    rename = os.rename

    def refuse_across(source, target):
        if os.path.dirname(source).removeprefix("\\\\?\\") != os.path.dirname(target).removeprefix("\\\\?\\"):
            raise OSError(18, "not same device", source, 17)
        rename(source, target)

    monkeypatch.setattr(actions.os, "rename", refuse_across)
    return folders[1]


def test_read_only_files_go_to_another_drive(file, folders, store, other_drive):
    os.chmod(file, stat.S_IREAD)
    outcome = carry_out(file, Decision("move", str(other_drive), "a.txt"), store)
    assert outcome.status == "moved" and os.listdir(folders[0]) == [] and os.listdir(other_drive) == ["a.txt"]
    assert not os.access(outcome.destination, os.W_OK)  # still read-only
    os.chmod(outcome.destination, stat.S_IWRITE)


def test_the_only_copy_is_never_deleted(file, folders, store, other_drive, monkeypatch):
    """The original vanishes, by some other program, just after it was copied."""
    remove = os.remove

    def already_gone(path):
        if path == file:
            remove(path)
        remove(path)

    monkeypatch.setattr(actions.os, "remove", already_gone)
    outcome = carry_out(file, Decision("move", str(other_drive), "a.txt"), store)
    assert outcome.status == "moved" and read(outcome.destination) == "content"


def test_other_drive_with_a_virus_scanner(file, folders, store, other_drive, monkeypatch):
    rename, busy = actions.os.rename, [1, 1]

    def scanned(source, target):
        if os.path.basename(source).startswith("~$") and busy:
            busy.pop()
            raise PermissionError(13, "being used", source, 32)
        rename(source, target)

    monkeypatch.setattr(actions.os, "rename", scanned)
    name = "n" * (MAX_PATH - path_length(str(other_drive)) - 7) + "😀.txt"  # as long as it gets
    outcome = carry_out(file, Decision("move", str(other_drive), name), store)
    assert outcome.status == "moved" and os.listdir(other_drive) == [name] and busy == []


def test_a_copy_cut_short_is_cleaned_up_at_the_next_start(file, folders, store, other_drive, monkeypatch):
    class Killed(BaseException):
        pass

    def killed(source, target):
        write(target, "half")
        monkeypatch.setattr(actions.os, "remove", None)  # nothing more can be done
        raise Killed

    with monkeypatch.context() as patch:
        patch.setattr(actions.shutil, "copy2", killed)
        with pytest.raises((Killed, TypeError)):
            carry_out(file, Decision("move", str(other_drive), "a.txt"), store)
    monkeypatch.undo()
    assert len(os.listdir(other_drive)) == 1 and os.path.exists(file)
    actions.remove_half_copy(store)
    assert os.listdir(other_drive) == [] and store.get("half_copy") == ""
    store.set("half_copy", file)  # whatever this is, it isn't one of ours
    actions.remove_half_copy(store)
    assert os.path.exists(file)
