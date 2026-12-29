"""What kind of file something is, judged by its extension."""

import os

# kind -> (description, extensions). The kinds are also sprite names: see
# FILE_KINDS in tools/pixel_props.py.
_KINDS = {
    "pdf": ("PDF document", ".pdf"),
    "doc": ("Document", ".doc .docx .odt .rtf .pages .epub"),
    "sheet": ("Spreadsheet", ".xls .xlsx .xlsm .ods .csv .tsv .numbers"),
    "slides": ("Presentation", ".ppt .pptx .odp .key"),
    "image": ("Image", ".jpg .jpeg .png .gif .webp .bmp .heic .tif .tiff .svg .ico .psd .ai"),
    "archive": ("Archive", ".zip .7z .rar .tar .gz .bz2 .xz .tgz .iso"),
    "text": ("Text file", ".txt .md .log .tex .srt .nfo"),
    "code": (
        "Code or config",
        ".py .js .ts .jsx .tsx .java .c .cpp .h .cs .go .rs .php .rb .kt .swift .r .lua .sql .sh .ps1 .bat "
        ".html .css .vue .svelte .json .xml .yaml .yml .toml .ini .cfg .env .ipynb",
    ),
    "audio": ("Audio", ".mp3 .wav .flac .m4a .ogg .aac .wma"),
    "video": ("Video", ".mp4 .mov .mkv .avi .webm .wmv .m4v"),
    "app": ("App or installer", ".exe .msi .msix .appx .dmg .apk .jar"),
}
_BY_EXTENSION = {ext: kind for kind, (_, exts) in _KINDS.items() for ext in exts.split()}


def extension(name):
    return os.path.splitext(name)[1].lower()


def kind_of(name):
    return _BY_EXTENSION.get(extension(name), "other")


def keep_extension(name, original):
    """What somebody typed as a new name, with the ending that makes the file
    open in the right program. Another ending is fine if it is a real one."""
    ext = os.path.splitext(original)[1]
    return name if extension(name) == ext.lower() or kind_of(name) != "other" else name + ext


def describe(name):
    kind = kind_of(name)
    return _KINDS[kind][0] if kind in _KINDS else "File"


def format_size(size):
    if size < 1024:
        return f"{size} B"
    for unit in ("KB", "MB", "GB"):
        size /= 1024
        if size < 1024:
            return f"{size:.1f} {unit}"
    return f"{size / 1024:.1f} TB"
