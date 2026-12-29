import io
import os
import tracemalloc
import zipfile

import pytest
from conftest import record, write
from PIL import Image
from pypdf import PageObject, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from lazycat.core import classify, preview
from lazycat.core.classify import ASK, DELETE, MOVE, NEW_FOLDER, best_guess, folder_labels, from_experience, read_answer
from lazycat.core.preview import IMAGE_EDGE, TEXT_LIMIT, Preview, read_preview

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
S = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
A = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'


def archive(path, members):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as file:
        for name, content in members.items():
            file.writestr(name, content)
    return str(path)


def test_text(tmp_path):
    assert read_preview(write(tmp_path / "a.txt", "안녕  hello\t\tworld")).text == "안녕 hello world"
    assert read_preview(write(tmp_path / "b.csv", "a,b\n1,2")).text == "a,b\n1,2"
    assert read_preview(write(tmp_path / "c.txt", "caf\xe9".encode("cp1252"))).text == "caf\xe9"
    assert read_preview(write(tmp_path / "d.txt", "wide".encode("utf-16"))).text == "wide"
    long = read_preview(write(tmp_path / "e.txt", "é" * 9001)).text
    assert long == "é" * TEXT_LIMIT


def test_word(tmp_path):
    body = "".join(f"<w:p><w:r><w:t>Line {n}</w:t></w:r></w:p>" for n in range(3000))
    path = archive(tmp_path / "a.docx", {"word/document.xml": f"<w:document {W}><w:body>{body}</w:body></w:document>"})
    text = read_preview(path).text
    assert text.startswith("Line 0\nLine 1\n") and len(text) == TEXT_LIMIT


def test_powerpoint(tmp_path):
    def slide(text):
        return f"<p {A}><a:p><a:r><a:t>{text}</a:t></a:r></a:p><a:p><a:r><a:t>more</a:t></a:r></a:p></p>"
    path = archive(tmp_path / "a.pptx", {f"ppt/slides/slide{n}.xml": slide(f"Number {n}") for n in (10, 2, 1)})
    assert read_preview(path).text == "[Slide 1] Number 1 / more\n[Slide 2] Number 2 / more\n[Slide 3] Number 10 / more"


def test_excel(tmp_path):
    rows = '<row><c t="s"><v>1</v></c><c t="s"><v>0</v></c></row><row><c><v>12.5</v></c>' \
           '<c t="inlineStr"><is><t>inline</t></is></c></row>'
    path = archive(tmp_path / "a.xlsx", {
        "xl/workbook.xml": f'<workbook {S}><sheets><sheet name="Budget"/><sheet name="Notes"/></sheets></workbook>',
        "xl/sharedStrings.xml": f"<sst {S}><si><t>second</t></si><si><r><t>fir</t></r><r><t>st</t></r></si>"
                                f"<si><t>unused</t></si></sst>",
        "xl/worksheets/sheet1.xml": f"<worksheet {S}><sheetData>{rows}</sheetData></worksheet>",
    })
    assert read_preview(path).text == "Sheets: Budget, Notes\nfirst, second\n12.5, inline"


def test_zip(tmp_path):
    path = archive(tmp_path / "a.zip", {"src/main.py": "x", "README.md": "y"})
    assert read_preview(path).text == "Contains:\nsrc/main.py\nREADME.md"


def test_only_the_beginning_is_unpacked(tmp_path, monkeypatch):
    """A file of 1 MB can be made to unpack to gigabytes."""
    monkeypatch.setattr(preview, "_UNPACK_LIMIT", 50_000)
    filler = "<w:p/>" * 20_000
    path = archive(tmp_path / "a.docx", {
        "word/document.xml": f"<w:document {W}><w:p><w:t>Start</w:t></w:p>{filler}<w:t>End</w:t></w:document>"})
    assert read_preview(path).text == "Start"
    # And if there is no end to a single piece of text
    path = archive(tmp_path / "b.docx", {"word/document.xml": f"<w:document {W}><w:t>{'a' * 99_000}</w:t></w:document>"})
    assert read_preview(path) == Preview("b.docx", os.path.getsize(path))


def pdf(path, *pages):
    """Every page is a list of lines."""
    writer = PdfWriter()
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    for lines in pages:
        page = writer.add_blank_page(600, 800)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        content = DecodedStreamObject()
        content.set_data("\n".join(f"BT /F1 9 Tf 50 {790 - 10 * number} Td ({line}) Tj ET"
                                   for number, line in enumerate(lines)).encode("ascii"))
        page[NameObject("/Contents")] = writer._add_object(content)
    writer.write(path)
    return str(path)


def test_pdf(tmp_path):
    path = pdf(tmp_path / "a.pdf", ["Rental agreement", "between two people"], ["Second page"], ["Third page"])
    assert read_preview(path).text.split("\n") == ["Rental agreement", "between two people", "Second page"]


def test_a_crowded_pdf_page_is_not_read_to_its_end(tmp_path, monkeypatch):
    path, seen = pdf(tmp_path / "a.pdf", [f"Line {number}" for number in range(9000)]), []
    extract = PageObject.extract_text

    def counted(self, visitor_text):
        return extract(self, visitor_text=lambda *found: (seen.append(1), visitor_text(*found)))

    monkeypatch.setattr(PageObject, "extract_text", counted)
    text = read_preview(path).text
    assert text.startswith("Line 0\nLine 1\n") and 0 <= TEXT_LIMIT - len(text) < 3 and len(seen) < 900


def test_big_pdfs_are_not_loaded_as_a_whole(tmp_path):
    path = str(tmp_path / "a.pdf")
    pdf = PdfWriter()
    pdf.add_blank_page(100, 100)
    pdf.add_attachment("ballast.bin", bytes(30_000_000))
    pdf.write(path)
    read_preview(path)  # imports pypdf
    tracemalloc.start()
    try:
        assert read_preview(path).size > 30_000_000
        assert tracemalloc.get_traced_memory()[1] < 5_000_000
    finally:
        tracemalloc.stop()


def test_pictures_are_shrunk(tmp_path):
    Image.new("RGBA", (4000, 3000)).save(tmp_path / "big.png")
    seen = Image.open(io.BytesIO(read_preview(str(tmp_path / "big.png")).jpeg))
    assert seen.size == (IMAGE_EDGE, 768)
    assert min(seen.getpixel((10, 10))) > 250  # transparent became white, not black


def test_a_photo_taken_sideways_is_turned_upright(tmp_path):
    photo, turned = Image.new("RGB", (3000, 1500), "navy"), Image.Exif()
    photo.paste("yellow", (0, 0, 300, 1500))  # the left edge, which belongs at the top
    turned[0x0112] = 6
    photo.save(tmp_path / "photo.jpg", exif=turned)
    seen = Image.open(io.BytesIO(read_preview(str(tmp_path / "photo.jpg")).jpeg))
    assert seen.size == (512, IMAGE_EDGE)
    assert min(seen.getpixel((256, 10))[:2]) > 200 and max(seen.getpixel((256, 1000))[:2]) < 60


@pytest.mark.parametrize("mode, ending", [("1", "png"), ("L", "bmp"), ("LA", "png"), ("P", "gif"), ("I;16", "png"),
                                          ("CMYK", "jpg"), ("RGBA", "webp"), ("RGB", "tiff"), ("RGBA", "ico")])
def test_every_kind_of_picture_gets_a_preview(tmp_path, mode, ending):
    grey = Image.new("L", (64, 64), 120)
    picture = Image.new("I;16", (64, 64), 120 * 256) if mode == "I;16" else grey.convert(mode)
    picture.save(tmp_path / f"a.{ending}")
    seen = Image.open(io.BytesIO(read_preview(str(tmp_path / f"a.{ending}")).jpeg)).convert("L").resize((1, 1))
    assert mode == "1" or abs(seen.getpixel((0, 0)) - 120) < 12


@pytest.mark.parametrize("name", ["a.pdf", "a.docx", "a.xlsx", "a.pptx", "a.zip", "a.png", "a.bin"])
def test_damaged_files_only_lose_their_preview(tmp_path, name):
    preview = read_preview(write(tmp_path / name, b"not what it says"))
    assert preview == Preview(name, 16)


def test_labels_leave_out_what_is_above_the_library():
    roots = ["C:\\Users\\someone\\Documents", "C:\\Users\\someone\\Pictures"]
    folders = [roots[0], roots[0] + "\\Finance\\2026", roots[1]]
    assert folder_labels(folders, roots) == ["Documents", "Documents\\Finance\\2026", "Pictures"]
    roots = ["C:\\A\\Documents", "D:\\B\\Documents", "E:\\"]
    assert folder_labels([*roots, "E:\\Work"], roots) == ["A\\Documents", "B\\Documents", "E:\\", "E:\\Work"]
    # Downloads can be watched and a library folder as well. It's still only one folder.
    downloads = "C:\\Users\\someone\\Downloads"
    assert classify.readable(downloads + "\\New\\a.txt", [downloads, downloads.lower()]) == "Downloads › New › a.txt"


def test_request():
    folders = ["C:\\Users\\jane.doe\\Docs", "C:\\Users\\jane.doe\\Docs\\New"]
    request = classify.build_request(Preview("a.pdf", 5, "text"), folders, ["Docs", "Docs\\New"], {folders[1].lower()})
    system = request["system"][0]
    assert system["text"].endswith("Folders:\n1. Docs\n2. Docs\\New *")
    assert system["cache_control"] == {"type": "ephemeral"}
    assert "jane.doe" not in str(request)
    assert "<excerpt>\ntext\n</excerpt>" in request["messages"][0]["content"][0]["text"]


def test_answers_are_checked(tmp_path):
    docs, own = str(tmp_path / "Docs"), str(tmp_path / "Docs" / "Own")
    os.makedirs(own)
    folders, preview = [docs, own], Preview("scan 1.PDF", 5)

    def answered(**changes):
        answer = {"action": MOVE, "folder": 1, "new_subfolder": "", "filename": "Lease.pdf", "reason": " Fits. ",
                  "rename_folder_to": ""}
        return read_answer({**answer, **changes}, preview, folders, {os.path.normcase(own)})

    good = answered()
    assert (good.action, good.folder, good.filename, good.reason) == (MOVE, docs, "Lease.pdf", "Fits.")
    assert answered(filename="Lease.exe").filename == "scan 1.PDF"
    assert answered(filename="a/b.pdf").filename == "scan 1.PDF"
    assert answered(folder=3).action == ASK and answered(folder=0).folder == ""
    assert answered(folder=-1).folder == ""
    new = answered(action=NEW_FOLDER, new_subfolder="Home/Lease")
    assert (new.action, new.folder, new.new_subfolder) == (NEW_FOLDER, docs, "Home\\Lease")
    assert answered(action=NEW_FOLDER, new_subfolder="own").folder.lower() == own.lower()
    assert answered(action=NEW_FOLDER, new_subfolder="own").action == MOVE
    assert answered(action=NEW_FOLDER, new_subfolder="..\\..").action == ASK
    assert answered(action=NEW_FOLDER, new_subfolder="").action == ASK
    assert answered(action=DELETE).folder == ""
    assert answered(folder=2, rename_folder_to="Leases").rename_folder_to == "Leases"
    assert answered(folder=2, rename_folder_to="own").rename_folder_to == ""
    assert answered(folder=1, rename_folder_to="Leases").rename_folder_to == ""
    assert not answered(action=ASK).confident and good.confident
    # Invisible characters that turn the text around: this would read "Rental cod.exe.pdf".
    assert answered(filename="Rental \u202efdp.exe.\u202cpdf").filename == "Rental fdp.exe.pdf"
    assert answered(action=NEW_FOLDER, new_subfolder="Bills\u200b").new_subfolder == "Bills"


def test_learning_from_earlier_files(store, tmp_path):
    folder, other = tmp_path / "Trackers", tmp_path / "Other"
    folder.mkdir(), other.mkdir()
    roots = [str(tmp_path)]
    assert from_experience("Tracker_May.xlsx", store, roots) is None
    record(store, "moved", "C:\\In\\Tracker_April.xlsx", str(folder / "Tracker_April.xlsx"))
    learned = from_experience("Tracker_May.xlsx", store, roots)
    assert (learned.action, learned.folder, learned.source, learned.confident) == (MOVE, str(folder), "learned", True)
    assert from_experience("Tracker_May.xlsx", store, [str(other)]) is None  # not part of the library any more
    assert from_experience("image.png", store, roots) is None
    record(store, "moved", "C:\\In\\Tracker_June.xlsx", str(other / "Tracker_June.xlsx"))
    assert from_experience("Tracker_May.xlsx", store, roots) is None  # no longer unanimous


def test_guessing_offline():
    folders = ["C:\\D", "C:\\D\\Finance", "C:\\D\\Finance\\Invoices", "C:\\D\\Photos"]
    labels = ["D", "D\\Finance", "D\\Finance\\Invoices", "D\\Photos"]

    def guess(name, kind, text=""):
        return best_guess(Preview(name, 1, text), kind, folders, labels, "Offline.")

    assert guess("hydro_invoice_2026.pdf", "pdf").folder == folders[2]
    assert guess("IMG_1.jpg", "image").folder == folders[3]
    assert guess("zzz.bin", "other").folder == folders[0]
    assert guess("doc.pdf", "pdf", "quarterly finance summary").folder == folders[1]
    assert not guess("hydro_invoice_2026.pdf", "pdf").confident
    assert best_guess(Preview("a", 1), "other", [], [], "Offline.").folder == ""
