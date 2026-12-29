"""Takes the place of PyInstaller's own hook, which packs every QML module Qt
has. These are the ones the app imports, and what those import themselves."""

from pathlib import Path

import PySide6

MODULES = (
    "QtQml", "QtQml/Models", "QtQml/WorkerScript",
    "QtQuick", "QtQuick/Layouts", "QtQuick/Templates", "QtQuick/Window",
)

hiddenimports = ["PySide6.QtCore", "PySide6.QtNetwork"]
binaries, datas = [], []
for module in MODULES:
    for file in (Path(PySide6.__file__).parent / "qml" / module).iterdir():
        if file.suffix == ".dll":
            binaries.append((str(file), f"PySide6/qml/{module}"))
        elif file.name == "qmldir":
            datas.append((str(file), f"PySide6/qml/{module}"))
