"""File and folder names: what Windows accepts, and which names belong together."""

import os
import re

_ILLEGAL = '<>:"|?*'
_RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
    device + digit for device in ("COM", "LPT") for digit in "123456789\u00b9\u00b2\u00b3"
}

# Windows' classic limit is 260 including the terminating null. Explorer and
# Office still trip over anything longer, so longer paths are refused up front.
MAX_PATH = 259


def name_problem(name):
    """Why Windows would reject this one file or folder name, or None if it's fine.
    Reads on from the thing being named: "File name can't be empty"."""
    if not name.strip():
        return "can't be empty"
    if "/" in name or "\\" in name:
        return "can't contain / or \\"
    if any(ch in _ILLEGAL for ch in name):
        return 'can\'t contain any of < > : " | ? *'
    if any(ord(ch) < 32 for ch in name):
        return "can't contain control characters"
    if name != name.rstrip(" ."):
        return "can't end with a space or a period"
    if name.split(".")[0].rstrip().upper() in _RESERVED:
        return "is reserved by Windows"
    return None


def clean_subfolder(raw):
    """Turn typed text like "Finance/Invoices" into a relative path with one or
    more folders. Returns (path, None), or (None, what's wrong with it)."""
    parts = [part.strip() for part in re.split(r"[/\\]+", raw.strip()) if part.strip()]
    if not parts:
        return None, "Give the new folder a name."
    if any(part in (".", "..") for part in parts):
        return None, "The new folder has to stay inside the one you picked."
    for part in parts:
        problem = name_problem(part)
        if problem:
            return None, f'Folder name "{part}" {problem}.'
    return "\\".join(parts), None


def same_path(a, b):
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def is_inside(path, folder):
    path, folder = (os.path.normcase(os.path.normpath(p)) for p in (path, folder))
    return path == folder or path.startswith(folder.rstrip("\\") + "\\")


# -- series -----------------------------------------------------------------

_COPY_SUFFIX = re.compile(r"(\s*\(\d+\)|\s*-\s*copy(\s*\(\d+\))?|\s+copy(\s*\d+)?)+$")
_MONTH = re.compile(
    r"\b(jan(uary)?|feb(ruary)?|mar(ch)?|apr(il)?|may|june?|july?|aug(ust)?|sept?(ember)?|oct(ober)?|nov(ember)?"
    r"|dec(ember)?)\b"
)
# Names every camera, scanner and browser hands out. Two files called
# "image.png" have nothing in common, so these never form a series.
_GENERIC = set(
    "image img photo picture pic screenshot screen shot scan scanned document doc file download untitled unnamed "
    "new copy final draft version output export data attachment report page video audio recording capture dsc "
    "unknown temp test at am pm".split()
)


def series_key(filename):
    """A key shared by files that are obviously the next in a series, such as
    "Tracker_April 2026.xlsx" and "Tracker_May 2026 (1).xlsx". None if the name
    is too generic to say anything."""
    stem, ext = os.path.splitext(filename.lower())
    stem = _COPY_SUFFIX.sub("", stem)
    stem = re.sub(r"[_\W]+", " ", stem)
    stem = re.sub(r"\d+", "#", _MONTH.sub("#", stem))
    words = re.sub(r"(# ?)+", "# ", stem).split()
    telling = [word for word in words if word != "#" and word.strip("#") not in _GENERIC]
    if sum(len(word.strip("#")) for word in telling) < 4:
        return None
    return " ".join(words) + ext
