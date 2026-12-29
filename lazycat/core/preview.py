"""A short, readable excerpt of a file, enough to decide where it belongs.

Office files are zipped XML, so their text is streamed straight out of the
archive and reading stops as soon as there is enough of it. A 200 MB workbook
costs no more than a small one.
"""

import os
import re
import zipfile
from dataclasses import dataclass
from itertools import islice
from xml.etree import ElementTree

from lazycat.core.filetypes import extension, kind_of
from lazycat.core.log import log

TEXT_LIMIT = 2000
IMAGE_EDGE = 1024
_IMAGE_BYTES_LIMIT = 40 * 1024 * 1024
# How much of any one part of an archive gets unpacked. The text wanted is near the
# start, and a file of 1 MB can be made to unpack to many gigabytes.
_UNPACK_LIMIT = 8 * 1024 * 1024


@dataclass(frozen=True)
class Preview:
    name: str
    size: int
    text: str = ""
    jpeg: bytes = b""


def read_preview(path):
    """Never raises for a damaged or locked file; it just comes back empty."""
    name, size = os.path.basename(path), 0
    try:
        size = os.path.getsize(path)
        ext, kind = extension(name), kind_of(name)
        if kind == "image":
            return Preview(name, size, jpeg=_shrink_image(path) if size <= _IMAGE_BYTES_LIMIT else b"")
        reader = _READERS.get(ext) or (_plain_text if kind in ("text", "code") or ext in (".csv", ".tsv") else None)
        text = reader(path) if reader else ""
        return Preview(name, size, text=re.sub(r"[ \t\r\f\v]+", " ", text)[:TEXT_LIMIT].strip())
    except Exception as problem:
        log.info("No preview for %s (%s)", name, type(problem).__name__)
        return Preview(name, size)


def _plain_text(path):
    with open(path, "rb") as file:
        raw = file.read(TEXT_LIMIT * 4)
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="ignore")
    try:
        return raw.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as problem:
        # A character cut in half by the read limit is still UTF-8.
        cut_off = len(raw) == TEXT_LIMIT * 4 and problem.start > len(raw) - 4
        codec = "utf-8" if cut_off else "cp1252"
        return raw.decode(codec, errors="ignore")


def _pdf(path):
    from pypdf import PdfReader

    pieces = []

    def found(text, *_):
        pieces.append(text)
        if sum(map(len, pieces)) > TEXT_LIMIT:
            raise EOFError  # that's enough; a crowded page can take pypdf minutes

    with open(path, "rb") as file:  # given only the path, pypdf would load the whole file into memory
        try:
            for page in islice(PdfReader(file).pages, 2):
                page.extract_text(visitor_text=found)
                pieces.append("\n")
        except Exception:
            if not pieces:
                raise
    return "".join(pieces)


def _zip_listing(path):
    with zipfile.ZipFile(path) as archive:
        return "Contains:\n" + "\n".join(islice(archive.namelist(), 100))


def _local(tag):
    return tag.rpartition("}")[2]


class _Beginning:
    """The first part of a stream, as if there were nothing after it."""

    def __init__(self, stream):
        self._stream, self._left = stream, _UNPACK_LIMIT

    def read(self, size):
        data = self._stream.read(min(size, self._left))
        self._left -= len(data)
        return data


def _xml_events(archive, member):
    """(tag, element) for each element as it closes, freeing it afterwards."""
    with archive.open(member) as stream:
        try:
            for _, element in ElementTree.iterparse(_Beginning(stream)):
                yield _local(element.tag), element
                if _local(element.tag) not in ("t", "v", "is", "r"):
                    element.clear()
        except ElementTree.ParseError:
            pass  # it was cut off, or it's damaged; what came before that is still good


def _collect(events, text_tag, break_tag):
    pieces, length = [], 0
    for tag, element in events:
        if tag == text_tag and element.text:
            pieces.append(element.text)
            length += len(element.text)
        elif tag == break_tag:
            pieces.append("\n")
        if length > TEXT_LIMIT:
            break
    return "".join(pieces)


def _docx(path):
    with zipfile.ZipFile(path) as archive:
        return _collect(_xml_events(archive, "word/document.xml"), "t", "p")


def _pptx(path):
    with zipfile.ZipFile(path) as archive:
        numbers = sorted(int(m[1]) for m in map(re.compile(r"ppt/slides/slide(\d+)\.xml$").match, archive.namelist()) if m)
        text = ""
        for position, number in enumerate(numbers, 1):
            slide = _collect(_xml_events(archive, f"ppt/slides/slide{number}.xml"), "t", "p")
            text += f"[Slide {position}] " + " / ".join(line for line in slide.splitlines() if line.strip()) + "\n"
            if len(text) > TEXT_LIMIT:
                break
        return text


def _xlsx(path):
    """Sheet names and the first rows of the first sheet."""
    with zipfile.ZipFile(path) as archive:
        members = archive.namelist()
        names = [e.get("name", "") for tag, e in _xml_events(archive, "xl/workbook.xml") if tag == "sheet"]
        sheets = sorted((m for m in members if re.match(r"xl/worksheets/sheet\d+\.xml$", m)),
                        key=lambda m: int(re.search(r"(\d+)\.xml", m)[1]))
        rows, row = [], []
        if sheets:
            for tag, element in _xml_events(archive, sheets[0]):
                if tag == "c":
                    value = next((child for child in element if _local(child.tag) in ("v", "is")), None)
                    if value is not None:
                        inline = "".join(t.text or "" for t in value.iter() if _local(t.tag) in ("t", "v"))
                        row.append((element.get("t") == "s", inline))
                elif tag == "row":
                    rows.append(row)
                    row = []
                    if len(rows) == 30:
                        break
        shared = {int(text) for cells in rows for is_shared, text in cells if is_shared and text.isdigit()}
        strings = {}
        if shared and "xl/sharedStrings.xml" in members:
            position = 0
            for tag, element in _xml_events(archive, "xl/sharedStrings.xml"):
                if tag == "si":
                    position += 1
                elif tag == "t" and position in shared:
                    strings[position] = strings.get(position, "") + (element.text or "")
                if position > max(shared):
                    break
        lines = [", ".join(strings.get(int(text), "") if is_shared and text.isdigit() else text
                           for is_shared, text in cells) for cells in rows]
        return f"Sheets: {', '.join(names)}\n" + "\n".join(lines)


def _shrink_image(path):
    """A small JPEG for Claude to look at. Scaling happens while decoding, so
    a 50-megapixel photo is never held in memory at full size."""
    from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt
    from PySide6.QtGui import QImage, QImageReader, QPainter

    reader = QImageReader(path)
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and max(size.width(), size.height()) > IMAGE_EDGE:
        reader.setScaledSize(size.scaled(QSize(IMAGE_EDGE, IMAGE_EDGE), Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    if image.isNull():
        return b""
    flat = QImage(image.size(), QImage.Format.Format_RGB32)
    flat.fill(Qt.GlobalColor.white)  # JPEG has no transparency; without this it would turn black
    painter = QPainter(flat)
    painter.drawImage(0, 0, image)
    painter.end()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    flat.save(buffer, "JPEG", 80)
    return bytes(buffer.data())


_READERS = {".pdf": _pdf, ".zip": _zip_listing, ".docx": _docx, ".pptx": _pptx, ".xlsx": _xlsx, ".xlsm": _xlsx}
