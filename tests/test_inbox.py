import os
import sqlite3
import time

import pytest
from conftest import wait_for, write

from lazycat.core.inbox import Inbox


class Recorder:
    def __init__(self, folder, store):
        self.folder, self.store = folder, store
        self.arrived, self.gone, self.incoming, self.reachable = [], [], [], []
        self.inbox = None

    def start(self):
        self.inbox = Inbox(
            str(self.folder), self.store, lambda path, saved: self.arrived.append((os.path.basename(path), saved)),
            lambda path: self.gone.append(os.path.basename(path)), lambda: self.incoming.append(1),
            self.reachable.append)
        self.inbox.start()
        wait_for(lambda: self.store.get("inbox_folder") or not self.folder.exists())
        time.sleep(0.15)
        return self

    def stop(self):
        self.inbox.stop()

    @property
    def names(self):
        return [name for name, _ in self.arrived]


@pytest.fixture
def watched(folders, store):
    downloads, _ = folders
    recorder = Recorder(downloads, store)
    yield recorder
    recorder.stop()


def test_existing_files_are_left_alone(watched):
    write(watched.folder / "old.pdf")
    watched.start()
    write(watched.folder / "new.pdf")
    wait_for(lambda: watched.arrived)
    time.sleep(0.5)
    assert watched.arrived == [("new.pdf", "")]


def test_browser_download(watched):
    watched.start()
    partial = write(watched.folder / "Unconfirmed 123.crdownload", b"x" * 1000)
    wait_for(lambda: watched.incoming)
    time.sleep(1.0)
    assert watched.arrived == []
    os.rename(partial, watched.folder / "movie.mp4")
    wait_for(lambda: watched.names == ["movie.mp4"])


def test_firefox_download(watched):
    watched.start()
    write(watched.folder / "report.pdf", b"")
    with open(watched.folder / "Xy12.pdf.part", "wb") as part:
        for _ in range(9):
            part.write(b"data")
            part.flush()
            time.sleep(0.4)
        assert watched.arrived == []
    os.replace(watched.folder / "Xy12.pdf.part", watched.folder / "report.pdf")
    wait_for(lambda: watched.names == ["report.pdf"])
    assert os.path.getsize(watched.folder / "report.pdf") == 36


def test_an_abandoned_partial_download_does_not_block_empty_files(watched):
    write(watched.folder / "abandoned.crdownload", b"x")
    watched.start()
    write(watched.folder / "empty.txt", b"")
    wait_for(lambda: watched.names == ["empty.txt"])


def test_a_stalled_download_is_not_finished(watched):
    watched.start()
    with open(watched.folder / "slow.iso", "wb") as file:
        file.write(b"first half")
        file.flush()
        time.sleep(1.5)
        assert watched.arrived == []
        file.write(b"second half")
    wait_for(lambda: watched.names == ["slow.iso"])


def test_editing_a_file_is_no_new_download(watched):
    path = write(watched.folder / "notes.txt", "one")
    watched.start()
    write(path, "one two three")
    time.sleep(1.2)
    # What Word does: write a new file, then swap it with the old one.
    write(watched.folder / "~WRD1.tmp", "four five")
    os.rename(path, watched.folder / "~WRL1.tmp")
    os.rename(watched.folder / "~WRD1.tmp", path)
    os.remove(watched.folder / "~WRL1.tmp")
    time.sleep(1.2)
    assert watched.arrived == []


def test_another_file_took_its_place_while_the_app_was_closed(watched):
    watched.start()
    write(watched.folder / "report.txt", "x")
    wait_for(lambda: watched.names == ["report.txt"])
    watched.stop()
    watched.store.db.execute("UPDATE inbox SET born=born-1")  # it was another one back then
    watched.start()
    wait_for(lambda: watched.names == ["report.txt"] * 3)  # the one remembered, and then the new one
    assert watched.gone == ["report.txt"]


def test_renaming_by_hand(watched):
    write(watched.folder / "old.pdf", "a")
    watched.start()
    os.rename(watched.folder / "old.pdf", watched.folder / "older.pdf")
    wait_for(lambda: watched.gone == ["old.pdf"])
    time.sleep(1.0)
    assert watched.arrived == []
    # A file still waiting for an answer comes back under its new name.
    write(watched.folder / "new.pdf", "bb")
    wait_for(lambda: watched.names == ["new.pdf"])
    os.rename(watched.folder / "new.pdf", watched.folder / "newer.pdf")
    wait_for(lambda: watched.names == ["new.pdf", "newer.pdf"])


def test_clutter_is_ignored(watched):
    watched.start()
    for name in (".hidden", "~$report.docx", "desktop.tmp"):
        write(watched.folder / name)
    write(watched.folder / "folder" / "inside.txt")
    write(watched.folder / "real.txt")
    wait_for(lambda: watched.arrived)
    time.sleep(0.8)
    assert watched.names == ["real.txt"]


def test_many_at_once(watched):
    watched.start()
    for number in range(60):
        write(watched.folder / f"{number}.txt", str(number))
    wait_for(lambda: len(watched.arrived) == 60)
    time.sleep(0.5)
    assert sorted(watched.names, key=lambda n: int(n[:-4])) == [f"{n}.txt" for n in range(60)]


def test_paused(watched):
    watched.start()
    watched.inbox.paused = True
    write(watched.folder / "a.txt")
    time.sleep(1.3)
    watched.inbox.paused = False
    write(watched.folder / "b.txt")
    wait_for(lambda: watched.arrived)
    time.sleep(0.5)
    assert watched.names == ["b.txt"]


def test_picks_up_what_arrived_while_the_app_was_closed(watched):
    write(watched.folder / "old.txt")
    watched.start()
    write(watched.folder / "unanswered.txt")
    write(watched.folder / "answered.txt")
    wait_for(lambda: len(watched.arrived) == 2)
    watched.store.db.execute("UPDATE inbox SET proposal='{\"x\": 1}' WHERE name='unanswered.txt'")
    watched.store.db.execute("UPDATE inbox SET proposal=NULL WHERE name='answered.txt'")
    watched.stop()
    write(watched.folder / "while closed.txt")
    watched.arrived.clear()
    watched.start()
    wait_for(lambda: len(watched.arrived) == 2)
    time.sleep(0.5)
    assert watched.arrived == [("unanswered.txt", '{"x": 1}'), ("while closed.txt", "")]


def test_another_folder_starts_fresh(watched, tmp_path):
    watched.start()
    watched.stop()
    watched.folder = tmp_path / "Other"
    write(watched.folder / "old.txt")
    watched.start()
    time.sleep(1.0)
    assert watched.arrived == []


def test_folder_disappears_and_comes_back(watched, tmp_path):
    watched.folder = tmp_path / "Stick"
    watched.start()
    wait_for(lambda: watched.reachable == [False])
    write(watched.folder / "was there.txt")
    wait_for(lambda: watched.reachable == [False, True])
    time.sleep(0.3)
    write(watched.folder / "new.txt")
    wait_for(lambda: watched.arrived)
    assert watched.names == ["new.txt"]


def test_accepted_files_are_not_reported(watched):
    watched.start()
    write(watched.folder / "restored.txt")
    watched.inbox.accept("restored.txt")
    time.sleep(1.2)
    assert watched.arrived == []


def test_waits_without_using_the_processor(watched):
    write(watched.folder / "a.txt")
    watched.start()
    looks = []
    original = watched.inbox._list
    watched.inbox._list = lambda: (looks.append(1), original())[1]
    time.sleep(1.5)
    assert looks == []


def test_editing_a_file_that_is_waiting(watched):
    """What was suggested for an empty file doesn't fit any more once it's full."""
    watched.start()
    path = write(watched.folder / "notes.txt", "one")
    wait_for(lambda: watched.names == ["notes.txt"])
    os.utime(path)
    time.sleep(1.0)
    assert watched.names == ["notes.txt"]
    write(path, "one two three")
    wait_for(lambda: watched.names == ["notes.txt"] * 2)
    assert watched.gone == ["notes.txt"]
    # The same while the app is closed.
    watched.stop()
    watched.store.db.execute("UPDATE inbox SET proposal='{}'")
    write(path, "one two three four")
    watched.start()
    wait_for(lambda: len(watched.arrived) == 3)
    time.sleep(0.5)
    assert watched.arrived[2:] == [("notes.txt", "")]


def test_names_from_other_systems_are_not_in_the_way(watched):
    watched.start()
    write(watched.folder / "half \ud83d.txt")
    write(watched.folder / "fine 😀.txt")
    wait_for(lambda: watched.names == ["fine 😀.txt"])


def test_a_file_is_announced_even_if_it_cannot_be_noted(watched, monkeypatch):
    watched.start()

    def full(*_):
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(watched.inbox, "_save", full)
    write(watched.folder / "a.txt")
    wait_for(lambda: watched.names == ["a.txt"])
    monkeypatch.undo()
    time.sleep(0.5)
    write(watched.folder / "b.txt")
    wait_for(lambda: watched.names == ["a.txt", "b.txt"])


def test_starting_over_loses_nothing(watched, monkeypatch):
    watched.start()
    finished, fail = watched.inbox._finished, [1]

    def hiccup(*args):
        if fail:
            fail.pop()
            raise RuntimeError("something nobody thought of")
        return finished(*args)

    monkeypatch.setattr(watched.inbox, "_finished", hiccup)
    write(watched.folder / "a.txt")
    wait_for(lambda: watched.names == ["a.txt"])
