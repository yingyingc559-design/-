import os, sqlite3, sys, platform, struct
from pathlib import Path
from contextlib import closing
from . import __version__


def environment():
    import PySide6, ra_ui
    from ra_core.database import SCRIPTS
    from ra_core.search import conversion
    from PySide6.QtPdf import QPdfDocument
    from ra_engine.ocr import diagnostic

    if sys.version_info[:2] != (3, 12) or struct.calcsize("P") != 8:
        raise RuntimeError("需要 CPython 3.12 x64")
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE VIRTUAL TABLE t USING fts5(body)")
        db.execute("SELECT json('{}')")
    for f in ("atlas.svg", "style.qss"):
        if not (Path(ra_ui.__file__).parent / "resources" / f).is_file():
            raise FileNotFoundError(f)
    if len(SCRIPTS) < 5 or not conversion():
        raise RuntimeError("缺少数据库脚本或词典")
    o = diagnostic()
    return dict(
        version=__version__,
        platform=platform.platform(),
        python=platform.python_version(),
        qt=PySide6.__version__,
        sqlite=sqlite3.sqlite_version,
        fts5=True,
        schema=len(SCRIPTS),
        ocr=o["available"],
        languages=o["languages"],
        remote_ai=False,
        local_model_configured=bool(
            os.getenv("RA_LOCAL_NAME")
            and os.getenv("RA_LOCAL_URL")
            and os.getenv("RA_LOCAL_AI") == "1"
        ),
    )
