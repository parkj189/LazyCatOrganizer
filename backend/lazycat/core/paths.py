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


def legacy_dirs():
    """Places the first version may have left its .env and logs. A trial run with
    its own data folder has nothing to do with them."""
    if os.environ.get("LAZYCAT_HOME"):
        return []
    if not FROZEN:
        return [PACKAGE.parent.parent]
    app = Path(sys.executable).resolve().parents[2]  # this is <app>/resources/backend/LazyCatBackend.exe
    return [app, *list(app.parents)[:3]]
