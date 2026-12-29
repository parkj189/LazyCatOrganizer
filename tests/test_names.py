import pytest

from lazycat.core.names import clean_subfolder, is_inside, name_problem, series_key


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
                                  "document (3).pdf", "scan0001.pdf", "download.zip", "1234.txt"])
def test_generic_names_are_no_series(name):
    assert series_key(name) is None


def test_different_series():
    assert series_key("Tracker_April 2026.xlsx") != series_key("Budget_April 2026.xlsx")
    assert series_key("Tracker 1.xlsx") != series_key("Tracker 1.pdf")
