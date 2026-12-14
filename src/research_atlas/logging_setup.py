import logging, sys, traceback, threading
from logging.handlers import RotatingFileHandler
from pathlib import Path


def failure(kind, value, tb):
    frames = [
        (Path(x.filename).name, x.name, x.lineno) for x in traceback.extract_tb(tb)
    ]
    logging.error("%s %s", kind.__name__, frames)


def setup(home):
    handler = RotatingFileHandler(
        home / "logs" / "atlas.log", maxBytes=1048576, backupCount=3, encoding="utf8"
    )
    logging.basicConfig(
        level=logging.WARNING,
        handlers=[handler],
        force=True,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    sys.excepthook = failure
    threading.excepthook = lambda x: failure(x.exc_type, x.exc_value, x.exc_traceback)
