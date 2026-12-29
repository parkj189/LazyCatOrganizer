import time

import pytest

from lazycat.core.filetypes import keep_extension
from lazycat.core.names import (
    clean_subfolder,
    is_copy_name,
    is_inside,
    is_usable,
    name_problem,
    path_length,
    series_key,
)


@pytest.mark.parametrize("name", ["report.pdf", "보고서 2026.docx", "a.b.c", "con-artist.txt", ".gitignore"])
def test_good_names(name):
    assert name_problem(name) is None


@pytest.mark.parametrize("name", ["", "   ", "a/b", "a\\b", "what?.txt", "trailing.", "trailing ", "CON", "nul.txt",
                                  "com1.log", "a\tb", "x:y"])
def test_bad_names(name):
    assert name_problem(name)


def test_subfolders():
    assert clean_subfolder("Finance") == ("Finance", None)
    assert clean_subfolder(" Finance / Invoices ") == ("Finance\\Invoices", None)
    assert clean_subfolder("Finance\\\\Invoices//2026") == ("Finance\\Invoices\\2026", None)
    for bad in ("", " / ", "../Windows", "a/../b", "C:\\Windows", "a/b?"):
        path, problem = clean_subfolder(bad)
        assert path is None and problem


def test_is_inside():
    assert is_inside("C:\\Docs\\Sub", "c:\\docs")
    assert is_inside("C:\\Docs", "C:\\Docs\\")
    assert not is_inside("C:\\Docs2", "C:\\Docs")
    assert is_inside("D:\\x", "D:\\")


@pytest.mark.parametrize("a, b", [
    ("Tracker_April 2026.xlsx", "Tracker_May 2026 (1).xlsx"),
    ("Invoice-0012 Hydro.pdf", "Invoice-0013 Hydro - Copy.pdf"),
    ("payslip_2026-01-15.pdf", "payslip_2026-02-15.pdf"),
])
def test_same_series(a, b):
    assert series_key(a) == series_key(b) is not None


@pytest.mark.parametrize("name", ["image.png", "Screenshot 2026-05-01 at 10.11.12 AM.png", "IMG_2041.jpg",
                                  "document (3).pdf", "scan0001.pdf", "download.zip", "1234.txt",
                                  "Invoice 2026-03.pdf", "Lecture 7 notes.pdf", "Assignment_2 (1).docx"])
def test_generic_names_are_no_series(name):
    assert series_key(name) is None


def test_a_name_with_many_copy_marks_is_quick():
    started = time.monotonic()
    series_key("Tracker" + " copy (1)" * 26 + " x.xlsx")
    assert time.monotonic() - started < 0.5


def test_copies_by_name():
    assert is_copy_name("Report (1).pdf", "report.pdf") and is_copy_name("Report - Copy (2).pdf", "Report.pdf")
    assert not is_copy_name("Report.pdf", "Report.pdf") and not is_copy_name("Report (1).pdf", "Other.pdf")
    assert not is_copy_name("Report (1).pdf", "Report.docx")


def test_names_from_other_systems():
    assert is_usable("보고서 😀.pdf") and is_usable("a.b")
    assert not is_usable("half \ud83d.pdf") and not is_usable("folder.") and not is_usable("folder ")
    assert path_length("C:\\😀") == 5


def test_a_typed_name_keeps_the_ending():
    assert keep_extension("Rental contract", "scan.PDF") == "Rental contract.PDF"
    assert keep_extension("Rental v1.2", "scan.pdf") == "Rental v1.2.pdf"
    assert keep_extension("Rental.pdf", "scan.PDF") == "Rental.pdf"
    assert keep_extension("photo.jpg", "photo.jpeg") == "photo.jpg"
    assert keep_extension("README", "LICENSE") == "README"


def test_different_series():
    assert series_key("Tracker_April 2026.xlsx") != series_key("Budget_April 2026.xlsx")
    assert series_key("Tracker 1.xlsx") != series_key("Tracker 1.pdf")
