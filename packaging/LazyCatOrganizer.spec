# Builds the Windows app, dist/LazyCatOrganizer/LazyCatOrganizer.exe:
#
#     python -m PyInstaller --noconfirm packaging/LazyCatOrganizer.spec

import re
import sys
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

ROOT = Path(SPECPATH).parent
PACKAGE = ROOT / "lazycat"
sys.path.insert(0, str(ROOT))

from lazycat import APP_NAME, __version__

# Parts of Qt that PyInstaller packs to be safe and that this app never touches.
UNUSED = re.compile(r"""PySide6/(
    translations/.*
  | opengl32sw\.dll
  | Qt6Svg\.dll
  | plugins/(generic|iconengines|networkinformation|platforminputcontexts|qmltooling|tls)/.*
  | plugins/platforms/(?!qwindows).*
  | plugins/imageformats/q(icns|pdf|svg|tga|wbmp)\.dll
)
| lib(crypto|ssl)-3-x64\.dll   # for Qt's own HTTPS, from whichever program on the PATH has them
""", re.VERBOSE | re.IGNORECASE)


def used(files):
    return [file for file in files if not UNUSED.fullmatch(file[0].replace("\\", "/"))]


analysis = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    datas=[(str(PACKAGE / "assets"), "lazycat/assets"), (str(PACKAGE / "ui" / "qml"), "lazycat/ui/qml")],
    hookspath=[str(ROOT / "packaging" / "hooks")],
    # Things other packages would use if they happen to be installed.
    excludes=["PIL", "lxml", "numpy", "pygments", "rich", "setuptools", "tkinter"],
)

numbers = (*map(int, __version__.split(".")), 0)
about = {
    "FileDescription": APP_NAME,
    "FileVersion": __version__,
    "InternalName": APP_NAME,
    "OriginalFilename": f"{APP_NAME}.exe",
    "ProductName": APP_NAME,
    "ProductVersion": __version__,
}
exe = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    exclude_binaries=True,
    name=APP_NAME,
    icon=str(PACKAGE / "assets" / "app.ico"),
    version=VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[
            StringFileInfo([StringTable("040904B0", [StringStruct(*entry) for entry in about.items()])]),
            VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
        ],
    ),
    console=False,
    upx=False,
)
COLLECT(exe, used(analysis.binaries), used(analysis.datas), name=APP_NAME, upx=False)
