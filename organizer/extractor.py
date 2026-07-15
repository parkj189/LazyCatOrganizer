import os

from organizer.config import PREVIEW_CHAR_LIMIT, TEXT_EXTENSIONS


def _read_text_preview(path):
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read(PREVIEW_CHAR_LIMIT)
    except OSError:
        return ""


def _read_pdf_preview(path):
    try:
        from pypdf import PdfReader
    except ImportError:
        return ""
    try:
        reader = PdfReader(path)
        if not reader.pages:
            return ""
        return reader.pages[0].extract_text() or ""
    except Exception:
        return ""


def extract_summary(path):
    """Build a lightweight, AI-readable summary of a downloaded file."""
    name = os.path.basename(path)
    ext = os.path.splitext(name)[1].lower()
    try:
        size = os.path.getsize(path)
    except OSError:
        size = 0

    preview = ""
    if ext in TEXT_EXTENSIONS:
        preview = _read_text_preview(path)
    elif ext == ".pdf":
        preview = _read_pdf_preview(path)[:PREVIEW_CHAR_LIMIT]
    # other file types (images, archives, installers, video, ...) get no
    # content preview - only the name/extension/size are used for now.
    # Future extension: run image files through Claude vision for a preview.

    return {"name": name, "ext": ext, "size": size, "preview": preview}
