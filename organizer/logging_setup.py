import logging
import os
from logging.handlers import RotatingFileHandler

_LOG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "organizer_log")
_LOG_FILE = os.path.join(_LOG_DIR, "app.log")

_configured = False


def configure():
    global _configured
    if _configured:
        return
    _configured = True

    os.makedirs(_LOG_DIR, exist_ok=True)
    root = logging.getLogger("lazyorganizer")
    root.setLevel(logging.INFO)

    file_handler = RotatingFileHandler(
        _LOG_FILE, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    root.addHandler(file_handler)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(logging.Formatter("[LazyOrganizer] %(message)s"))
    root.addHandler(console_handler)


def get_logger(name):
    configure()
    return logging.getLogger(f"lazyorganizer.{name}")
