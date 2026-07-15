import base64
import io
import os
import zipfile

from organizer.config import IMAGE_EXTENSIONS, IMAGE_MAX_DIMENSION, PREVIEW_CHAR_LIMIT, TEXT_EXTENSIONS
from organizer.logging_setup import get_logger

logger = get_logger(__name__)

_IMAGE_SIZE_CAP_BYTES = 20 * 1024 * 1024  # skip encoding pathologically huge source images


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


def _read_zip_preview(path):
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
    except (zipfile.BadZipFile, OSError):
        return ""
    return "\n".join(names[:200])


def _read_docx_preview(path):
    try:
        from docx import Document
    except ImportError:
        return ""
    try:
        doc = Document(path)
        return "\n".join(p.text for p in doc.paragraphs if p.text)
    except Exception:
        return ""


def _read_xlsx_preview(path):
    try:
        from openpyxl import load_workbook
    except ImportError:
        return ""
    # read_only mode keeps a lazy file handle open until .close() - if that
    # leaked, a later move/delete of this file (still pending user approval
    # at this point) could fail unpredictably on Windows, so the close is
    # not optional.
    wb = None
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
        lines = []
        for sheet_name in wb.sheetnames[:3]:
            ws = wb[sheet_name]
            lines.append(f"[Sheet: {sheet_name}]")
            for row in list(ws.iter_rows(values_only=True))[:50]:
                lines.append(", ".join("" if c is None else str(c) for c in row))
        return "\n".join(lines)
    except Exception:
        return ""
    finally:
        if wb is not None:
            wb.close()


def _read_pptx_preview(path):
    try:
        from pptx import Presentation
    except ImportError:
        return ""
    try:
        prs = Presentation(path)
        lines = []
        for i, slide in enumerate(prs.slides):
            if i >= 20:
                break
            texts = [
                shape.text_frame.text
                for shape in slide.shapes
                if shape.has_text_frame and shape.text_frame.text
            ]
            if texts:
                lines.append(f"[Slide {i + 1}] " + " / ".join(texts))
        return "\n".join(lines)
    except Exception:
        return ""


def _read_image_preview(path):
    """Downscale + JPEG-re-encode the image and base64-encode it for Claude
    vision. Always re-encodes to JPEG regardless of source format - loses
    animation/transparency, but keeps payload size predictable and nothing
    that matters is lost for a filing decision. Returns
    (base64_str, media_type), or (None, None) on any failure."""
    try:
        if os.path.getsize(path) > _IMAGE_SIZE_CAP_BYTES:
            return None, None
        from PIL import Image

        with Image.open(path) as img:
            img = img.convert("RGB")
            img.thumbnail((IMAGE_MAX_DIMENSION, IMAGE_MAX_DIMENSION), Image.LANCZOS)
            buffer = io.BytesIO()
            img.save(buffer, format="JPEG", quality=85)
            return base64.standard_b64encode(buffer.getvalue()).decode("ascii"), "image/jpeg"
    except Exception as exc:
        logger.warning(f"Could not build image preview for {path}: {exc}")
        return None, None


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
    elif ext == ".zip":
        preview = _read_zip_preview(path)[:PREVIEW_CHAR_LIMIT]
    elif ext == ".docx":
        preview = _read_docx_preview(path)[:PREVIEW_CHAR_LIMIT]
    elif ext == ".xlsx":
        preview = _read_xlsx_preview(path)[:PREVIEW_CHAR_LIMIT]
    elif ext == ".pptx":
        preview = _read_pptx_preview(path)[:PREVIEW_CHAR_LIMIT]
    # other file types (archives other than zip, installers, video, ...)
    # get no content preview - only the name/extension/size are used.

    result = {"name": name, "ext": ext, "size": size, "preview": preview}

    if ext in IMAGE_EXTENSIONS:
        image_base64, image_media_type = _read_image_preview(path)
        if image_base64:
            result["image_base64"] = image_base64
            result["image_media_type"] = image_media_type

    return result
