import os

import pytest
from conftest import write

from lazycat.core import actions
from lazycat.core.actions import ActionError, Decision, carry_out, undo


@pytest.fixture
def file(folders):
    return write(folders[0] / "a.txt", "content")


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def record(store, path, outcome):
    return store.entry(store.record(outcome.status, path, outcome.destination, folder_was=outcome.folder_was))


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
    outcome = carry_out(file, Decision("move", str(target), "a.txt"), store)
    assert outcome.status == "moved"
    assert store.own_folders() == {os.path.normcase(target), os.path.normcase(target.parent)}
    undo(record(store, file, outcome), store)
    assert os.listdir(folders[1]) == [] and store.own_folders() == set()


def test_undo_keeps_a_folder_that_is_in_use(file, folders, store):
    target = folders[1] / "Finance" / "Invoices"
    outcome = carry_out(file, Decision("move", str(target), "a.txt"), store)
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
        outcome = carry_out(file, Decision("move", str(folders[1] / "A" / "B"), "a.txt"), store)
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
    assert missing.status == "failed" and "no drive" in missing.error
    assert os.path.exists(file)


def test_skip_and_missing_file(file, folders, store):
    assert carry_out(file, Decision("skip"), store).status == "skipped"
    os.remove(file)
    assert "any more" in carry_out(file, Decision("move", str(folders[1]), "a.txt"), store).error


def test_duplicates_are_only_deleted_while_a_copy_remains(file, folders, store, recycle_bin):
    copy = write(folders[1] / "a.txt", "content")
    write(copy, "changed")
    outcome = carry_out(file, Decision("delete"), store, duplicate_of=copy)
    assert outcome.status == "failed" and "was kept" in outcome.error and os.path.exists(file)
    os.remove(copy)
    assert carry_out(file, Decision("delete"), store, duplicate_of=copy).status == "failed"
    write(copy, "content")
    assert carry_out(file, Decision("delete"), store, duplicate_of=copy).status == "deleted"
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
