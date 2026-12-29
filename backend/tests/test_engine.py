import os
import sqlite3
import threading
import time

import pytest
from conftest import wait_for, write

from lazycat.core import classify, secrets
from lazycat.core import engine as engine_module
from lazycat.core import library as library_module
from lazycat.core.actions import Decision
from lazycat.core.claude import ClaudeError
from lazycat.core.engine import Engine, suggested_decision
from lazycat.core.library import Library, Snapshot
from lazycat.core.settings import Settings


class FakeClaude:
    """Files everything under the first folder whose name occurs in the file name.
    Set `fail` to a kind of problem to have every request fail with it, unless
    the key is "good-key"."""

    asked, fail, delay = [], None, 0.0

    def __init__(self, key, model, sign_in=True):
        self.key, self.state = key, ""

    def warm_up(self):
        pass

    def close(self):
        pass

    def try_again(self):
        pass

    def check(self):
        self.state = "ok" if self.key == "good-key" else FakeClaude.fail or "ok"

    def ask(self, request):
        time.sleep(FakeClaude.delay)
        name = request["messages"][0]["content"][-1]["text"].splitlines()[0].removeprefix("File name: ")
        FakeClaude.asked.append(name)
        self.check()
        if self.state != "ok":
            raise ClaudeError(self.state)
        folders = request["system"][0]["text"].partition("Folders:\n")[2].splitlines()
        number = next((n for n, line in enumerate(folders, 1) if line.rpartition("\\")[2].strip(" *") in name), 0)
        return {"action": classify.MOVE if number else classify.NEW_FOLDER, "folder": number or 1,
                "new_subfolder": "" if number else "Misc", "filename": name, "reason": "Because.",
                "rename_folder_to": ""}


class Run:
    def __init__(self, folders, store):
        self.downloads, self.documents = folders
        (self.documents / "Trips").mkdir(exist_ok=True)
        self.store, self.events, self.engine = store, [], None

    def start(self):
        self.events.clear()
        settings = Settings(watch_folder=str(self.downloads), library_folders=[str(self.documents)])
        self.engine = Engine(settings, self.store, lambda *event: self.events.append(event))
        self.engine.start()
        wait_for(lambda: self.store.get("inbox_folder"))
        time.sleep(0.15)
        return self

    def of(self, kind):
        return [event[1:] for event in list(self.events) if event[0] == kind]

    def ready(self, name):
        return wait_for(lambda: next((e[0] for e in reversed(self.of("ready")) if e[0].name == name), None))

    def finished(self, count):
        wait_for(lambda: len(self.of("finished")) >= count)
        return self.of("finished")[count - 1]


@pytest.fixture
def run(folders, store, monkeypatch, recycle_bin, impatient):
    monkeypatch.setattr(engine_module, "Claude", FakeClaude)
    FakeClaude.asked, FakeClaude.fail, FakeClaude.delay = [], None, 0.0
    run = Run(folders, store)
    yield run
    if run.engine:
        run.engine.stop()


def test_from_download_to_folder_and_back(run):
    run.start()
    path = write(run.downloads / "Trips to Rome.txt", "ciao")
    item = run.ready("Trips to Rome.txt")
    assert run.of("added")[0][0] is item and item.kind == "text"
    assert suggested_decision(item) == Decision("move", str(run.documents / "Trips"), "Trips to Rome.txt")
    run.engine.answer(item.id, suggested_decision(item))
    _, outcome, entry = run.finished(1)
    assert outcome.destination == str(run.documents / "Trips" / "Trips to Rome.txt")
    assert run.store.entry(entry)["reason"] == "Because."
    time.sleep(0.5)
    assert run.of("removed") == []  # it left because of us

    run.engine.undo(entry, ask_again=True)
    wait_for(lambda: len(run.of("ready")) == 2)
    again = run.of("ready")[1][0]
    assert os.path.exists(path) and again.path == path and again.suggestion == item.suggestion
    time.sleep(1.2)
    assert len(run.of("added")) == 2 and len(FakeClaude.asked) == 1  # not mistaken for a new download
    run.engine.undo(entry)
    run.engine.answer(again.id, Decision("skip"))
    run.finished(2)
    assert os.path.exists(path)


def test_choosing_something_else_is_noted(run):
    run.start()
    write(run.downloads / "Trips.txt", "x")
    item = run.ready("Trips.txt")
    run.engine.answer(item.id, Decision("move", str(run.documents), "Trips.txt"))
    entry = run.finished(1)[2]
    assert run.store.entry(entry)["reason"] == "Your choice. The suggestion was Documents › Trips: Because."


def test_new_folder_then_learned(run):
    run.start()
    write(run.downloads / "Payslip January.txt", "1")
    item = run.ready("Payslip January.txt")
    run.engine.answer(item.id, suggested_decision(item))
    assert run.finished(1)[1].destination == str(run.documents / "Misc" / "Payslip January.txt")
    wait_for(lambda: any(str(run.documents / "Misc") in folders for folders, _ in run.of("folders")))
    write(run.downloads / "Payslip February.txt", "2")
    item = run.ready("Payslip February.txt")
    assert item.suggestion.source == "learned" and item.suggestion.folder == str(run.documents / "Misc")
    assert FakeClaude.asked == ["Payslip January.txt"]


def test_duplicate(run, recycle_bin):
    original = write(run.documents / "a" / "original.txt", "the same")
    run.start()
    path = write(run.downloads / "copy.txt", "the same")
    item = run.ready("copy.txt")
    assert item.original == original and item.suggestion.source == "duplicate" and FakeClaude.asked == []
    run.engine.answer(item.id, suggested_decision(item))
    _, outcome, entry = run.finished(1)
    assert outcome.status == "deleted" and not os.path.exists(path) and os.path.exists(original)
    run.engine.undo(entry)
    wait_for(lambda: os.path.exists(path))


def test_failure_puts_the_file_back_in_line(run):
    run.start()
    path = write(run.downloads / "Trips.txt", "x")
    item = run.ready("Trips.txt")
    with open(path, "rb"):
        run.engine.answer(item.id, suggested_decision(item))
        assert run.finished(1)[1].status == "failed"
    assert item.state == "ready" and "open in another program" in item.error
    run.engine.answer(item.id, suggested_decision(item))
    assert run.finished(2)[1].status == "moved"


def test_approving_everything_skips_the_unsure_ones(run):
    run.start()
    write(run.downloads / "Trips one.txt", "1")
    write(run.downloads / "Trips two.txt", "2")
    one, two = run.ready("Trips one.txt"), run.ready("Trips two.txt")
    FakeClaude.fail = "network"
    write(run.downloads / "Trips three.txt", "3")
    three = run.ready("Trips three.txt")
    assert three.suggestion.source == "offline" and three.suggestion.folder == str(run.documents / "Trips")
    run.engine.answer_as_suggested([one.id, two.id, three.id])
    run.finished(2)
    time.sleep(0.3)
    assert os.listdir(run.downloads) == ["Trips three.txt"] and three.state == "ready"


def test_renaming_a_folder_updates_suggestions_still_waiting(run, monkeypatch):
    own = run.documents / "New"
    own.mkdir()
    run.store.add_own_folder(str(own))
    original = FakeClaude.ask

    def ask_and_rename(self, request):
        return original(self, request) | {"rename_folder_to": "Invoices"}

    monkeypatch.setattr(FakeClaude, "ask", ask_and_rename)
    run.start()
    write(run.downloads / "New one.txt", "1")
    write(run.downloads / "New two.txt", "2")
    one, two = run.ready("New one.txt"), run.ready("New two.txt")
    assert one.suggestion.rename_folder_to == two.suggestion.rename_folder_to == "Invoices"
    run.engine.answer_as_suggested([one.id, two.id])
    entry = run.finished(1)[2]
    run.finished(2)
    assert sorted(os.listdir(run.documents)) == ["Invoices", "Trips"]
    assert sorted(os.listdir(run.documents / "Invoices")) == ["New one.txt", "New two.txt"]
    run.engine.undo(entry, ask_again=True)
    wait_for(lambda: len(run.of("ready")) == 3)
    again = run.of("ready")[2][0]
    assert os.path.isdir(again.suggestion.folder) and os.listdir(run.documents / "New") == ["New two.txt"]


def test_user_removes_the_file(run):
    run.start()
    path = write(run.downloads / "Trips.txt", "x")
    item = run.ready("Trips.txt")
    os.remove(path)
    wait_for(lambda: run.of("removed") == [(item,)])
    run.engine.answer(item.id, suggested_decision(item))
    time.sleep(0.3)
    assert run.of("finished") == []


def test_restart_remembers_suggestions_and_skips(run):
    run.start()
    write(run.downloads / "Trips.txt", "x")
    write(run.downloads / "Skipped.txt", "y")
    run.ready("Trips.txt")
    run.engine.answer(run.ready("Skipped.txt").id, Decision("skip"))
    run.finished(1)
    run.engine.stop()
    asked = len(FakeClaude.asked)
    write(run.downloads / "Trips meanwhile.txt", "z")
    run.start()
    assert run.ready("Trips.txt").suggestion.folder == str(run.documents / "Trips")
    run.ready("Trips meanwhile.txt")
    time.sleep(0.5)
    assert sorted(item.name for item, in run.of("ready")) == ["Trips meanwhile.txt", "Trips.txt"]
    assert FakeClaude.asked[asked:] == ["Trips meanwhile.txt"]


def test_new_key_gives_offline_guesses_another_chance(run):
    write(run.documents / "twin.bin", b"twin" * 9)
    FakeClaude.fail = "key"
    run.start()
    write(run.downloads / "copy.bin", b"twin" * 9)
    write(run.downloads / "Trips.txt", "x")
    copy, item = run.ready("copy.bin"), run.ready("Trips.txt")
    assert copy.suggestion.source == "duplicate" and item.suggestion.source == "offline"
    assert run.engine.claude_state == "key"
    secrets.write_api_key("good-key")
    run.events.clear()
    run.engine.use(run.engine.settings)
    wait_for(lambda: run.of("ready"))
    assert item.suggestion.source == "claude" and run.engine.claude_state == "ok"
    time.sleep(0.5)
    assert run.of("added") == run.of("ready") == [(item,)]  # and nothing else is announced again
    assert [event[0] for event in run.events if event[0] in ("added", "ready", "switched")][0] == "added"
    assert len(run.of("switched")) == 1


def test_watching_another_folder(run, tmp_path):
    run.start()
    write(run.downloads / "Trips.txt", "x")
    item = run.ready("Trips.txt")
    settings = Settings(watch_folder=str(tmp_path / "Inbox"), library_folders=[str(run.documents)])
    os.mkdir(settings.watch_folder)
    run.engine.use(settings)
    wait_for(lambda: run.of("switched"))
    assert run.of("removed") == [(item,)] and os.path.exists(item.path)
    wait_for(lambda: run.store.get("inbox_folder") == os.path.normcase(settings.watch_folder))
    write(tmp_path / "Inbox" / "Trips again.txt", "y")
    assert run.ready("Trips again.txt").path.startswith(settings.watch_folder)


def test_changing_folders_while_a_file_is_being_read(run, tmp_path):
    FakeClaude.delay = 0.8
    run.start()
    write(run.downloads / "Music.txt", "x")
    wait_for(lambda: run.of("added"))
    time.sleep(0.3)
    other = tmp_path / "Other"
    (other / "Music").mkdir(parents=True)
    settings = Settings(watch_folder=str(run.downloads), library_folders=[str(other)])
    run.engine.use(settings)
    assert run.ready("Music.txt").suggestion.folder == str(other / "Music")


def test_changing_the_key_cuts_a_request_short(run, monkeypatch):
    """The file must not end up with a guess because of that."""
    asking, closed = threading.Event(), threading.Event()
    answer = FakeClaude.ask

    def ask(self, request):
        if self.key == "good-key":
            return answer(self, request)
        asking.set()
        closed.wait(5)
        raise ClaudeError("answer")

    monkeypatch.setattr(FakeClaude, "ask", ask)
    monkeypatch.setattr(FakeClaude, "close", lambda self: (closed.set(), time.sleep(0.2)))
    run.start()
    write(run.downloads / "Trips.txt", "x")
    asking.wait(5)
    secrets.write_api_key("good-key")
    run.engine.use(run.engine.settings)
    assert run.ready("Trips.txt").suggestion.source == "claude" and len(run.of("ready")) == 1


def test_works_only_a_little_ahead(run, monkeypatch):
    monkeypatch.setattr(engine_module, "AHEAD", 4)
    run.start()
    for number in range(12):
        write(run.downloads / f"Trips {number}.txt", str(number))
    wait_for(lambda: len(run.of("added")) == 12)
    time.sleep(0.6)
    ready = [item for item, in run.of("ready")]
    assert 4 <= len(ready) <= 6
    run.engine.answer_as_suggested([item.id for item in ready])
    wait_for(lambda: len(run.of("ready")) >= 2 * len(ready) - 2)


def test_scan_and_remove_copies(run, recycle_bin):
    keep = write(run.documents / "a.bin", b"same" * 9999)
    time.sleep(0.05)
    copy = write(run.documents / "Trips" / "b.bin", b"same" * 9999)
    run.start()
    run.engine.scan()
    wait_for(lambda: run.of("scan_finished"))
    groups, files, online_only = run.of("scan_finished")[0]
    assert groups[0].files == (keep, copy) and files == 2 and online_only == 0
    gone = str(run.documents / "gone.bin")
    run.engine.remove_copies([([copy], [gone, keep]), ([keep], [copy])])
    wait_for(lambda: run.of("copies_removed"))
    removed, errors = run.of("copies_removed")[0]
    assert removed == [copy] and list(errors) == [keep] and os.path.exists(keep)
    assert run.store.history()[0]["reason"] == "Same as Documents › a.bin"  # the one that is really there
    run.engine.undo(run.store.history()[0]["id"])
    wait_for(lambda: os.path.exists(copy))


def test_stopping_a_scan(run, monkeypatch):
    run.start()
    started = threading.Event()

    def endless(self, progress, cancelled):
        started.set()
        wait_for(cancelled)
        return [], Snapshot(files=5)

    monkeypatch.setattr(Library, "duplicates", endless)
    run.engine.scan()
    started.wait(5)
    run.engine.cancel_scan()
    wait_for(lambda: run.of("scan_stopped") == [("",)])
    monkeypatch.setattr(Library, "duplicates", lambda *_: 1 / 0)
    run.engine.scan()
    wait_for(lambda: len(run.of("scan_stopped")) == 2)
    assert "log" in run.of("scan_stopped")[1][0] and run.of("scan_finished") == []


def test_no_library_folders_means_nothing_happens(run):
    run.engine = Engine(Settings(watch_folder=str(run.downloads)), run.store, lambda *e: run.events.append(e))
    run.engine.start()
    write(run.downloads / "a.txt", "x")
    time.sleep(1.2)
    assert run.events == []
    run.engine.use(Settings(watch_folder=str(run.downloads), library_folders=[str(run.documents)]))
    wait_for(lambda: run.of("folders"))


def test_stopping_in_the_middle_of_things(run):
    """Settings change, scan, check and quit all at once. Closing a handle twice
    here once took the whole process down, sometimes only a little later."""
    for _ in range(12):
        run.start()
        for _ in range(3):
            run.engine.use(Settings(watch_folder=str(run.downloads), library_folders=[str(run.documents)]))
            run.engine.check_claude()
        run.engine.scan()
        run.engine.stop()
        assert not [t for t in (*run.engine._threads, *run.engine._errands, run.engine._inbox) if t.is_alive()]
        count = len(run.events)
        time.sleep(0.05)
        assert len(run.events) == count  # and nothing is reported afterwards
        run.engine.stop()  # a second time does no harm


def test_stopping_before_starting(run):
    Engine(Settings(), run.store, run.events.append).stop()


def full_disk(*_):
    raise sqlite3.OperationalError("database or disk is full")


full_disk.__name__ = "full_disk"


def test_nothing_is_moved_that_cannot_be_noted(run, monkeypatch):
    run.start()
    path = write(run.downloads / "Trips.txt", "x")
    item = run.ready("Trips.txt")
    with monkeypatch.context() as patch:
        patch.setattr(run.store, "begin", full_disk)
        run.engine.answer(item.id, suggested_decision(item))
        _, outcome, entry = run.finished(1)
        assert outcome.status == "failed" and "history" in outcome.error and entry is None
        assert item.state == "ready" and os.path.exists(path)
    run.engine.answer(item.id, suggested_decision(item))
    entry = run.finished(2)[2]
    monkeypatch.setattr(run.store, "mark_undone", full_disk)
    run.engine.undo(entry)
    wait_for(lambda: run.of("undone"))
    assert "history" in run.of("undone")[0][1] and not os.path.exists(path)


def test_a_full_disk_does_not_stop_the_readers(run, monkeypatch):
    run.start()
    monkeypatch.setattr(run.store, "save_proposal", full_disk)
    for number in range(5):  # more than there are readers
        write(run.downloads / f"Trips {number}.txt", str(number))
        run.ready(f"Trips {number}.txt")


def test_a_surprise_does_not_block_the_card(run, monkeypatch):
    run.start()
    write(run.downloads / "Trips.txt", "x")
    item = run.ready("Trips.txt")
    monkeypatch.setattr(engine_module.actions, "carry_out", lambda *_: 1 / 0)
    run.engine.answer(item.id, suggested_decision(item))
    assert "log" in run.finished(1)[1].error and item.state == "ready"


def test_the_first_of_two_identical_downloads_is_filed(run, recycle_bin):
    run.start()
    write(run.downloads / "Trips.txt", "the same")
    first = run.ready("Trips.txt")
    copy = write(run.downloads / "Trips (1).txt", "the same")
    second = run.ready("Trips (1).txt")
    assert second.original == first.path
    run.engine.answer(first.id, suggested_decision(first))
    filed = run.finished(1)[1].destination
    assert second.original == filed and second.suggestion.folder == os.path.dirname(filed)
    moved_on = run.documents / "Somewhere else.txt"  # and the user moves it once more
    os.rename(filed, moved_on)
    run.engine.answer(second.id, suggested_decision(second))
    assert run.finished(2)[1].status == "deleted" and not os.path.exists(copy)
    assert os.listdir(run.downloads) == []


def test_a_copy_that_is_none_any_more(run):
    original = write(run.documents / "a.txt", "the same")
    run.start()
    path = write(run.downloads / "Trips.txt", "the same")
    item = run.ready("Trips.txt")
    os.remove(original)
    run.engine.answer(item.id, suggested_decision(item))
    assert run.finished(1)[1].outdated and os.path.exists(path)
    wait_for(lambda: len(run.of("ready")) == 2)
    assert item.suggestion.folder == str(run.documents / "Trips") and "was kept" in item.error


def test_a_folder_renamed_in_explorer(run):
    run.start()
    write(run.downloads / "Trips.txt", "x")
    item = run.ready("Trips.txt")
    os.rename(run.documents / "Trips", run.documents / "Journeys")
    run.engine.answer(item.id, suggested_decision(item))
    assert run.finished(1)[1].outdated
    wait_for(lambda: len(run.of("ready")) == 2)
    assert os.listdir(run.documents) == ["Journeys"] and item.suggestion.new_subfolder == "Misc"


def test_a_drive_that_comes_later(run, monkeypatch):
    """The library is on a stick that is plugged in only after the app has started."""
    monkeypatch.setattr(engine_module, "CHECK_MISSING", 0.2)
    away = run.documents.with_name("Away")
    os.rename(run.documents, away)
    run.start()
    write(run.downloads / "Trips.txt", "x")
    wait_for(lambda: run.of("added") and run.of("missing"))
    time.sleep(0.6)
    assert run.of("missing") == [([str(run.documents)],)] and run.of("ready") == [] and FakeClaude.asked == []
    os.rename(away, run.documents)
    item = run.ready("Trips.txt")
    assert run.of("missing")[1:] == [([],)] and item.suggestion.folder == str(run.documents / "Trips")


def test_the_downloads_folder_is_away_for_a_moment(run):
    run.start()
    path = write(run.downloads / "Trips.txt", "x")
    item = run.ready("Trips.txt")
    run.engine._inbox.stop()  # or Windows wouldn't let go of the folder
    away = run.downloads.with_name("Away")
    os.rename(run.downloads, away)
    run.engine.answer(item.id, suggested_decision(item))
    assert "can't be reached" in run.finished(1)[1].error and item.state == "ready"
    os.rename(away, run.downloads)
    run.engine.answer(item.id, suggested_decision(item))
    assert run.finished(2)[1].status == "moved" and not os.path.exists(path)


def test_guesses_are_replaced_once_claude_is_back(run, monkeypatch):
    monkeypatch.setattr(engine_module, "RETRY_FIRST", 0.4)
    FakeClaude.fail = "network"
    run.start()
    for name in ("Trips one.txt", "Trips two.txt"):
        write(run.downloads / name, name)
    one, two = run.ready("Trips one.txt"), run.ready("Trips two.txt")
    run.engine.shown = one.id
    assert one.trouble == two.trouble == "network"
    time.sleep(1)
    assert len(run.of("ready")) == 2
    FakeClaude.fail = None
    wait_for(lambda: two.suggestion.source == "claude")
    time.sleep(1)
    assert one.suggestion.source == "offline" and len(run.of("ready")) == 3  # nobody pulls it from under the user
    run.engine.look_again(one.id)
    wait_for(lambda: one.suggestion.source == "claude")
    assert one.trouble == "" and one.state == "ready"


def test_a_folder_is_taken_out_of_the_library(run, tmp_path):
    run.start()
    write(run.downloads / "Payslip January.txt", "1")
    item = run.ready("Payslip January.txt")
    run.engine.answer(item.id, Decision("move", str(run.documents / "Trips"), item.name))
    run.finished(1)
    write(run.downloads / "Payslip February.txt", "2")
    waiting = run.ready("Payslip February.txt")
    assert waiting.suggestion.source == "learned"
    other = tmp_path / "Other"
    other.mkdir()
    run.engine.use(Settings(watch_folder=str(run.downloads), library_folders=[str(other)]))
    wait_for(lambda: waiting.suggestion.source == "claude")
    assert waiting.suggestion.folder == str(other)


def test_approving_many_files_walks_the_library_only_now_and_then(run, monkeypatch):
    run.start()
    for number in range(15):
        write(run.downloads / f"Trips {number}.txt", str(number))
    wait_for(lambda: len(run.of("ready")) == 15)
    walks = []
    original = library_module.take_snapshot
    monkeypatch.setattr(library_module, "take_snapshot", lambda *a: (walks.append(1), original(*a))[1])
    run.engine.answer_as_suggested([item.id for item, in run.of("ready")])
    run.finished(15)
    time.sleep(0.6)
    assert len(walks) <= 3


def test_a_folder_that_was_still_to_be_made_gets_a_new_name(run):
    run.start()
    for name in ("Payslip.txt", "Certificate.txt"):
        write(run.downloads / name, name)
    one, two = run.ready("Payslip.txt"), run.ready("Certificate.txt")
    assert one.suggestion.new_subfolder == two.suggestion.new_subfolder == "Misc"
    run.engine.answer(one.id, suggested_decision(one))
    run.finished(1)
    own = str(run.documents / "Misc")
    write(run.downloads / "Trips.txt", "x")
    three = run.ready("Trips.txt")
    run.engine.answer(three.id, Decision("move", own, "Trips.txt", "Papers"))
    run.finished(2)
    run.engine.answer(two.id, suggested_decision(two))
    assert run.finished(3)[1].destination == str(run.documents / "Papers" / "Certificate.txt")
    assert sorted(os.listdir(run.documents)) == ["Papers", "Trips"]


def test_a_scan_right_after_a_change_of_folders(run, tmp_path):
    for place in (run.documents / "a.bin", run.documents / "b.bin", tmp_path / "Other" / "c.bin", tmp_path / "Other" / "d.bin"):
        write(place, place.parent.name * 50)
    run.start()
    run.engine._jobs.put(lambda: time.sleep(0.3))  # something that takes a moment is still in line
    run.engine.use(Settings(watch_folder=str(run.downloads), library_folders=[str(tmp_path / "Other")]))
    run.engine.scan()
    groups, files, _ = wait_for(lambda: run.of("scan_finished"))[0]
    assert files == 2 and [{os.path.basename(path) for path in group.files} for group in groups] == [{"c.bin", "d.bin"}]
