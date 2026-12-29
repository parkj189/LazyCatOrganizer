# Builds the Python half of the app, build/LazyCatBackend/LazyCatBackend.exe.
# `npm run dist` does that first, and then packs it together with everything else.

import sys
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

BACKEND = Path(SPECPATH).parent / "backend"
sys.path.insert(0, str(BACKEND))

from lazycat import APP_NAME, __version__

NAME = "LazyCatBackend"

analysis = Analysis(
    [str(BACKEND / "main.py")],
    pathex=[str(BACKEND)],
    # Things other packages would use if they happen to be installed, and what the previews have no use for.
    excludes=["lxml", "numpy", "pygments", "rich", "setuptools", "tkinter",
              "PIL.AvifImagePlugin", "PIL._avif", "PIL.ImageCms", "PIL._imagingcms", "PIL.ImageFont", "PIL._imagingft",
              "PIL.ImageTk", "PIL._imagingtk"],
)

numbers = (*map(int, __version__.split(".")), 0)
about = {
    "FileDescription": f"{APP_NAME} (files)",
    "FileVersion": __version__,
    "InternalName": NAME,
    "OriginalFilename": f"{NAME}.exe",
    "ProductName": APP_NAME,
    "ProductVersion": __version__,
}
exe = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    exclude_binaries=True,
    name=NAME,
    icon=str(BACKEND.parent / "app" / "icons" / "app.ico"),
    version=VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[
            StringFileInfo([StringTable("040904B0", [StringStruct(*entry) for entry in about.items()])]),
            VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
        ],
    ),
    console=True,  # it talks to the windows over its standard input and output; the console itself stays hidden
    upx=False,
)
COLLECT(exe, analysis.binaries, analysis.datas, name=NAME, upx=False)
