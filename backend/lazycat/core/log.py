import logging
import sys
import threading
from logging.handlers import RotatingFileHandler

from lazycat.core.paths import data_dir

log = logging.getLogger("lazycat")


def configure():
    """Everything goes to a file, crashes included: the packaged app has no
    console where they would show up."""
    if log.handlers:
        return
    folder = data_dir() / "logs"
    folder.mkdir(exist_ok=True)
    handlers = [RotatingFileHandler(folder / "app.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")]
    if sys.stderr:
        handlers.append(logging.StreamHandler())
    for handler in handlers:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(message)s"))
        log.addHandler(handler)
    log.setLevel(logging.INFO)
    sys.excepthook = lambda *problem: log.error("Unexpected problem", exc_info=problem)
    threading.excepthook = lambda problem: log.error("Unexpected problem", exc_info=problem[:3])
