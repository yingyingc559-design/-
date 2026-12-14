from pathlib import Path
import json, sys, subprocess, os
from research_atlas import __version__
from research_atlas.services import uid
from ra_core import open_core


def test_cli(tmp_path):
    env = {
        **os.environ,
        "PYTHONPATH": str(Path(__file__).resolve().parents[2] / "src"),
        "QT_QPA_PLATFORM": "offscreen",
    }
    report = tmp_path / "report.json"

    def invoke(*args, code=0):
        r = subprocess.run(
            [sys.executable, "-m", "research_atlas", *args, "--report", str(report)],
            cwd=tmp_path,
            env=env,
            timeout=90,
        )
        assert r.returncode == code
        return json.loads(report.read_bytes())

    assert invoke("--version")["version"] == __version__
    assert invoke("--portable", "--diagnostics")["portable"]
    assert (tmp_path / "AtlasData/data/atlas.sqlite3").is_file()
    db = tmp_path / "目录 A"
    assert invoke("--data-dir", db, "--self-test")["ok"]
    assert not (db / "atlas.sqlite3").exists()
    assert invoke("--data-dir", db, "--safe-mode", "--diagnostics")["integrity"][
        "valid"
    ]
    assert not invoke("--portable", "--data-dir", db, "--diagnostics", code=1)["ok"]
    f = tmp_path / "更新.txt"
    f.write_bytes("周期更新".encode())
    plan = db / ".atlas/settings/scheduled"
    plan.mkdir()
    job = dict(
        job_id=uid(),
        due_at="2000-01-01T00:00:00Z",
        items=[
            dict(
                op="document.ingest",
                payload=dict(request_id=uid(), path=str(f), meta={}, ocr="never"),
            )
        ],
    )
    (plan / "one.json").write_text(json.dumps(job), encoding="utf8")
    for _ in range(2):
        assert invoke("--data-dir", db, "--sync-due")["jobs"][0]["state"] == "done"
    c = open_core(db)
    assert c.call("document.list", {})["data"]["total"] == 1
    c.close()
