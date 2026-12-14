"""Run after onedir build on Windows. The clean installer test is in smoke-test.ps1."""

import json, os, subprocess, sys
from pathlib import Path
import pytest


@pytest.mark.skipif(
    sys.platform != "win32", reason="Requires a native Windows onedir build"
)
def test_frozen_windows(tmp_path):
    root = Path(__file__).resolve().parents[2]
    exe = root / "dist/ResearchAtlas/ResearchAtlas.exe"
    if not exe.exists() and not os.getenv("RA_REQUIRE_BUNDLE"):
        pytest.skip("Use scripts/build-windows.ps1 first")
    assert exe.exists()
    out = tmp_path / "报告.json"
    env = dict(os.environ, QT_QPA_PLATFORM="windows")
    env.pop("PYTHONPATH", None)
    subprocess.run(
        [exe, "--self-test", "--report", out, "--screenshots", tmp_path / "界面"],
        env=env,
        cwd=tmp_path,
        timeout=180,
        check=True,
    )
    r = json.loads(out.read_bytes())
    assert r["ok"] and r["hit"] == {
        "page": 2,
        "label": "十二",
        "start": 5,
        "end": 7,
        "text_rev": 1,
    }
    assert (tmp_path / "界面/reader.png").stat().st_size > 1000
