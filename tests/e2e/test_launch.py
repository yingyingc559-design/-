import subprocess, sys, os, json
from pathlib import Path


def test_host(tmp_path):
    code = """
import sys,os
from PySide6.QtCore import QTimer
from research_atlas.bootstrap import application,main
app=application()
def finish():
    windows=[w for w in app.topLevelWidgets() if w.objectName()=="researchAtlasWindow"]
    if not windows or windows[0].jobs.busy():
        return QTimer.singleShot(30,finish)
    w=windows[0]
    if not w.isVisible() or not w.core_info or not w.engine_info:
        return app.exit(3)
    w.route("settings")
    w.close()
QTimer.singleShot(100,finish)
raise SystemExit(main())
"""
    env = dict(
        os.environ,
        PYTHONPATH=str(Path(__file__).resolve().parents[2] / "src"),
        QT_QPA_PLATFORM="offscreen",
    )
    root = tmp_path / "中文 资料"
    for mode in ([], ["--demo"], []):
        r = subprocess.run(
            [sys.executable, "-c", code, "--data-dir", str(root), *mode],
            timeout=30,
            env=env,
            cwd=tmp_path,
        )
        assert r.returncode == 0
    from ra_core import open_core

    for path, n in [(root, 0), (root / ".atlas/demo/data", 1)]:
        c = open_core(path)
        assert c.call("document.list", {})["data"]["total"] == n
        c.close()
