import sys
import threading

from lazycat.core.log import configure, log


def test_crashes_end_up_in_the_log(home, monkeypatch):
    for module in (sys, threading):
        monkeypatch.setattr(module, "excepthook", module.excepthook)  # puts the old one back afterwards
    configure()
    try:
        worker = threading.Thread(target=lambda: 1 / 0)
        worker.start()
        worker.join()
        try:
            raise ValueError("in the window")
        except ValueError:
            sys.excepthook(*sys.exc_info())
    finally:
        for handler in list(log.handlers):
            log.removeHandler(handler)
            handler.close()
    text = (home / "logs" / "app.log").read_text(encoding="utf-8")
    assert "ZeroDivisionError" in text and "ValueError: in the window" in text
