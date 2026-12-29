"""Where the app keeps its own files."""

import os
import sys
from pathlib import Path

from lazycat import APP_NAME

FROZEN = getattr(sys, "frozen", False)
PACKAGE = Path(__file__).resolve().parent.parent


def data_dir():
    """Settings, history and logs. LAZYCAT_HOME points tests and trial runs
    somewhere else, so they never touch the real thing."""
    home = os.environ.get("LAZYCAT_HOME")
    folder = Path(home) if home else Path(os.environ["LOCALAPPDATA"]) / APP_NAME
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def asset(name):
    return PACKAGE / "assets" / name


def legacy_dirs():
    """Places the old Python + web version may have left its .env and logs."""
    start = Path(sys.executable).resolve().parent if FROZEN else PACKAGE.parent
    return [start, *list(start.parents)[:3]] if FROZEN else [start]
