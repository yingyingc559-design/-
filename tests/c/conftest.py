import os
import sys
from pathlib import Path
import pytest

os.environ.setdefault("QT_API","pyside6")
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"src"),str(ROOT/"tests"/"c")]
from fakes import seed


@pytest.fixture
def services():
    return seed(ROOT)


@pytest.fixture
def window(qtbot,qapp,tmp_path,services):
    from ra_ui import create_window
    from unittest.mock import patch
    core,engine = services
    old = qapp.property("raUiIni")
    qapp.setProperty("raUiIni",str(tmp_path/"ui.ini"))
    win = create_window(core_call=core.call,engine_run=engine)
    # This fixture owns close and waits for the worker pool before disposal.
    win.show()
    qtbot.waitUntil(lambda:not win.jobs.busy(),timeout=10000)
    yield win
    with patch.object(win,"confirm",return_value=True):
        win.close()
        qtbot.waitUntil(lambda:not win.isVisible() and not win.jobs.busy(),timeout=10000)
    qapp.setProperty("raUiIni",old)
    win.deleteLater()
    core.close()
