import os
import subprocess
import time

import pytest
from conftest import write

from lazycat.core import library as library_module
from lazycat.core.library import Library, identical, take_snapshot


@pytest.fixture
def library(folders, store):
    downloads, documents = folders
    return Library([str(documents)], str(downloads), store)


def names(paths):
    return [os.path.basename(path) for path in paths]


def test_snapshot_lists_folders_and_skips_what_is_not_the_users(folders):
    downloads, documents = folders
    for path in ("Finance/a.txt", "Finance/2026/Deep/Deeper/b.txt", "node_modules/lib/c.txt", ".git/d.txt",
                 "~$lock.docx", "Work/e.txt"):
        write(documents / path)
    write(documents / "hidden.txt")
    subprocess.run(["attrib", "+h", str(documents / "hidden.txt")], check=True)
    shot = take_snapshot([str(documents)], str(downloads))
    assert names(shot.folders) == ["Documents", "Finance", "2026", "Deep", "Work"]  # three levels, no deeper
    assert sorted(names(shot.by_size[1])) == ["a.txt", "b.txt", "e.txt"]


def test_nested_and_repeated_library_folders_are_walked_once(folders):
    downloads, documents = folders
    write(documents / "Sub" / "a.txt")
    shot = take_snapshot([str(documents), str(documents / "Sub"), str(documents).upper()], str(downloads))
    assert shot.files == 1


def test_inbox_inside_a_library_folder_is_no_destination(tmp_path):
    write(tmp_path / "Downloads" / "Extracted" / "a.txt")
    write(tmp_path / "Documents" / "b.txt")
    shot = take_snapshot([str(tmp_path)], str(tmp_path / "Downloads"))
    assert "Documents" in names(shot.folders)
    assert not {"Downloads", "Extracted"} & set(names(shot.folders))
    assert shot.files == 1
    # Unless the user asks for it.
    shot = take_snapshot([str(tmp_path / "Downloads")], str(tmp_path / "Downloads"))
    assert names(shot.folders) == ["Downloads", "Extracted"] and shot.files == 1


def test_unpacked_folders_in_the_inbox_are_not_compared(library, folders):
    downloads, documents = folders
    write(downloads / "program" / "license.txt", "same")
    write(downloads / "other program" / "license.txt", "same")
    write(downloads / "license.txt", "same")
    groups, shot = library.duplicates()
    assert groups == [] and shot.files == 1


def test_links_are_not_followed(folders):
    downloads, documents = folders
    write(documents / "Real" / "a.txt")
    subprocess.run(["cmd", "/c", "mklink", "/J", str(documents / "Link"), str(documents / "Real")],
                   check=True, capture_output=True)
    shot = take_snapshot([str(documents)], str(downloads))
    assert shot.files == 1 and "Link" not in names(shot.folders)


def test_identical(tmp_path):
    big = os.urandom(3_000_000)
    a, b = write(tmp_path / "a", big), write(tmp_path / "b", big)
    c = write(tmp_path / "c", big[:-1] + b"!")
    d = write(tmp_path / "d", big[:-1])
    assert identical(a, b)
    assert not identical(a, c) and not identical(a, d)
    assert not identical(a, a)
    os.link(a, tmp_path / "hard link")
    assert not identical(a, tmp_path / "hard link")


def test_finds_the_original_in_the_library(library, folders):
    downloads, documents = folders
    original = write(documents / "Taxes" / "2025.pdf", b"p" * 5000)
    write(documents / "same size.pdf", b"q" * 5000)
    assert library.find_original(write(downloads / "2025 (1).pdf", b"p" * 5000)) == original
    assert library.find_original(write(downloads / "other.pdf", b"r" * 5000)) is None
    assert library.find_original(write(downloads / "empty.pdf", b"")) is None


def test_of_two_downloads_only_the_later_one_is_a_duplicate(library, folders):
    downloads, _ = folders
    first = write(downloads / "report.pdf", b"same")
    time.sleep(0.05)
    second = write(downloads / "report (1).pdf", b"same")
    assert library.find_original(second) == first
    assert library.find_original(first) is None


def test_filed_copy_is_preferred_as_the_original(library, folders):
    downloads, documents = folders
    write(downloads / "a.pdf", b"same")
    filed = write(documents / "a.pdf", b"same")
    time.sleep(0.05)
    assert library.find_original(write(downloads / "b.pdf", b"same")) == filed


def test_scan_groups(library, folders):
    downloads, documents = folders
    big = os.urandom(100_000)
    changed_middle = big[:50_000] + bytes([big[50_000] ^ 1]) + big[50_001:]
    write(documents / "one" / "keep.bin", big)
    time.sleep(0.02)
    write(documents / "two" / "copy.bin", big)
    write(documents / "two" / "almost.bin", changed_middle)  # same size, same first and last 16 KB
    write(downloads / "again.bin", big)
    write(documents / "small1.txt", "hello")
    write(documents / "small2.txt", "hello")
    write(documents / "small3.txt", "world")
    write(documents / "empty1.txt", "")
    write(documents / "empty2.txt", "")
    groups, shot = library.duplicates()
    assert [names(group.files) for group in groups] == [
        ["keep.bin", "copy.bin", "again.bin"], ["small1.txt", "small2.txt"]]
    assert groups[0].wasted == 200_000
    assert shot.files == 9


def test_hard_links_are_not_duplicates(library, folders):
    _, documents = folders
    a = write(documents / "a.bin", b"z" * 1000)
    os.link(a, documents / "b.bin")
    assert library.duplicates()[0] == []


def test_a_second_scan_reads_only_what_changed(library, folders, monkeypatch):
    _, documents = folders
    for name in "abc":
        write(documents / f"{name}.bin", b"z" * 100_000)
    write(documents / "unique.bin", b"u" * 123)
    read = []
    original = library_module._digest
    monkeypatch.setattr(library_module, "_digest", lambda path, whole: (read.append((os.path.basename(path), whole)),
                                                                        original(path, whole))[1])
    assert len(library.duplicates()[0][0].files) == 3
    assert sorted(read) == sorted([(f"{n}.bin", w) for n in "abc" for w in (False, True)])  # never unique.bin
    read.clear()
    assert len(library.duplicates()[0][0].files) == 3
    assert read == []
    write(documents / "b.bin", b"y" * 100_000)
    assert len(library.duplicates()[0][0].files) == 2
    assert {name for name, _ in read} == {"b.bin"}
    os.remove(documents / "a.bin"), os.remove(documents / "b.bin")
    assert library.duplicates()[0] == []
    assert library._store.db.execute("SELECT count(*) FROM digests").fetchone()[0] == 0


def test_scan_can_be_cancelled(library, folders):
    _, documents = folders
    for name in "abc":
        write(documents / f"{name}.bin", b"z" * 100_000)
    assert library.duplicates(cancelled=lambda: True)[0] == []


def test_files_arriving_together_share_one_walk(library, folders, monkeypatch):
    downloads, _ = folders
    walks = []
    original = library_module.take_snapshot
    monkeypatch.setattr(library_module, "take_snapshot", lambda *a: (walks.append(1), original(*a))[1])
    arrived = time.monotonic()
    for name in "abcde":
        library.find_original(write(downloads / name, name * 10), since=arrived)
    assert len(walks) == 1


def test_comparing_is_not_in_the_way(tmp_path):
    """Nobody should have to wait until a big file has been read."""
    path = write(tmp_path / "a.bin", b"z" * 1000)
    with library_module._open(path) as file:
        os.rename(path, tmp_path / "b.bin")
        assert file.read(4) == b"zzzz"
        os.remove(tmp_path / "b.bin")


def test_folders_that_are_missing(folders):
    downloads, documents = folders
    shot = take_snapshot([str(documents), "Q:\\Stick"], str(downloads))
    assert shot.missing == ["Q:\\Stick"] and shot.folders == [str(documents)]


def test_names_nobody_can_open_are_left_out(folders):
    downloads, documents = folders
    write(documents / "half \ud83d.txt", "x")
    os.mkdir(f"\\\\?\\{documents}\\ends in a period.")
    write(documents / "fine.txt", "x")
    shot = take_snapshot([str(documents)], str(downloads))
    os.rmdir(f"\\\\?\\{documents}\\ends in a period.")
    assert shot.folders == [str(documents)] and names(shot.by_size[1]) == ["fine.txt"]


def test_which_copies_are_surplus(library, folders):
    downloads, documents = folders
    write(documents / "Albums" / "Best of" / "photo.jpg", b"p" * 50)
    for path in (documents / "Albums" / "2026" / "photo (1).jpg", documents / "Albums" / "2026" / "photo.jpg",
                 downloads / "photo.jpg"):
        time.sleep(0.02)
        write(path, b"p" * 50)
    group = library.duplicates()[0][0]
    assert group.files[0] == str(documents / "Albums" / "Best of" / "photo.jpg")
    assert sorted(group.surplus(str(downloads))) == [
        str(documents / "Albums" / "2026" / "photo (1).jpg"), str(downloads / "photo.jpg")]


def test_the_one_without_a_copy_mark_is_kept(library, folders):
    _, documents = folders
    copy = write(documents / "Report (1).pdf", b"r" * 50)
    time.sleep(0.02)
    keep = write(documents / "Report.pdf", b"r" * 50)
    assert library.duplicates()[0][0].files == (keep, copy)
