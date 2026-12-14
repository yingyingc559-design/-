import hashlib
import importlib
import json
import os
import pkgutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from ra_a_helpers import ROOT, add, call, fail, payload, request

import ra_core
from ra_core import open_core
from ra_core.common import DB_NAME, Error


def crash(root, op, body):
    code = """
import os,sys,json
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from ra_core import open_core,documents,api
core=open_core(Path(sys.argv[2]))
op=sys.argv[3]
def die(*args):
    os._exit(73)
if op=='document.commit':
    documents.index=die
else:
    fn=api.OPS[op]
    def publish_then_die(ctx,p):
        fn(ctx,p)
        die()
    api.OPS[op]=publish_then_die
print(core.call(op,json.loads(sys.stdin.buffer.read())))
"""
    run = subprocess.run(
        [sys.executable, "-I", "-c", code, str(ROOT / "src"), str(root), op],
        input=json.dumps(body).encode(),
        check=False,
        capture_output=True,
        timeout=30,
    )
    assert run.returncode == 73, run


def test_crash_before_db_commit(tmp_path):
    p = payload(tmp_path / "original.txt")
    root = tmp_path / "library"
    crash(root, "document.commit", p)
    c = open_core(root)
    assert (
        call(c, "document.list")["total"] == 0
        and call(c, "search", q="公法")["total"] == 0
    )
    r = call(c, "system.integrity")
    assert len(r["quarantined"]) == 1 and r["valid"]
    assert call(c, "document.commit", **p)["duplicate"] is False
    assert call(c, "search", q="公法")["total"] == 1
    c.close()


@pytest.mark.parametrize("op", ["backup.create", "backup.restore", "export.create"])
def test_replay_after_publish(tmp_path, op):
    root = tmp_path / "library"
    core = open_core(root)
    add(core, tmp_path, "测试数据")
    if op == "backup.create":
        p = request(dest=str(tmp_path / "new.zip"))
    elif op == "backup.restore":
        archive = call(
            core, "backup.create", **request(dest=str(tmp_path / "from.zip"))
        )
        p = request(**archive, new_dir=str(tmp_path / "recovered"))
    else:
        p = request(
            format="json",
            scope="documents",
            allow_private=True,
            dest=str(tmp_path / "data.json"),
        )
    core.close()
    crash(root, op, p)
    core = open_core(root)
    r = call(core, op, **p)
    assert r == call(core, op, **p)
    assert call(core, "system.log", request_id=p["request_id"])["total"] == 1
    if op == "backup.create":
        assert call(core, "backup.verify", **r)["valid"]
    if op == "backup.restore":
        c = open_core(Path(r["data_dir"]))
        assert call(c, "system.integrity")["valid"]
        c.close()
    if op == "export.create":
        assert hashlib.sha256(Path(r["path"]).read_bytes()).hexdigest() == r["sha256"]
    assert not list((root / "pending").iterdir())
    core.close()


def test_modified_output_during_recovery(tmp_path):
    root = tmp_path / "library"
    target = tmp_path / "copy.zip"
    p = request(dest=str(target))
    crash(root, "backup.create", p)
    target.write_bytes(b"new data")
    core = open_core(root)
    fail(core, "backup.create", "CONFLICT", **p)
    assert target.read_bytes() == b"new data"
    core.close()


def test_schema_drift_is_refused(tmp_path):
    open_core(tmp_path).close()
    db = sqlite3.connect(tmp_path / DB_NAME)
    with db:
        db.execute("UPDATE schema_migrations SET sha256='bad' WHERE version=1")
    db.close()
    with pytest.raises(Error):
        open_core(tmp_path)


def test_full_import_and_api(core):
    for item in pkgutil.iter_modules(ra_core.__path__):
        importlib.import_module("ra_core." + item.name)
    operations = call(core, "system.info")["features"]
    required = [
        "system.info",
        "record.save",
        "record.get",
        "record.list",
        "document.commit",
        "document.get",
        "document.list",
        "document.page",
        "document.revise",
        "search",
        "citation.resolve",
        "backup.create",
        "backup.verify",
        "backup.restore",
    ]
    assert set(required) <= set(operations)
    # Inspect a fresh interpreter even when a combined pytest run has already loaded Qt.
    code = """
import sys,pkgutil,importlib
sys.path.insert(0,sys.argv[1])
import ra_core
for item in pkgutil.iter_modules(ra_core.__path__):
    importlib.import_module("ra_core." + item.name)
assert not any(s.startswith(("PySide6", "ra_engine", "ra_ui")) for s in sys.modules)
"""
    subprocess.run([sys.executable,"-I","-c",code,str(ROOT/"src")], check=True,timeout=30)
    for op in operations:
        fail(core, op, "INVALID", bad=set())
        fail(core, op, "INVALID", bad=float("nan"))


def test_stream_multiple_chunks(core, tmp_path):
    path = tmp_path / "large.bin"
    data = os.urandom(2 * 1024**2 + 13)
    path.write_bytes(data)
    r = call(
        core,
        "document.commit",
        **request(
            path=str(path),
            sha256=hashlib.sha256(data).hexdigest(),
            meta={"title": "多块"},
            pages=[],
        ),
    )
    path.write_bytes(b"changed")
    assert (
        Path(call(core, "document.get", doc_id=r["doc_id"])["path"]).read_bytes()
        == data
    )


def test_query_escaping(core, tmp_path):
    value = "1' OR 1=1 --"
    add(core, tmp_path, "safe", author="other")
    add(core, tmp_path, value, author=value)
    assert call(core, "document.list", filters={"author": value})["total"] == 1
    assert call(core, "search", q=value)["total"] == 1
    fail(core, "document.list", "INVALID", filters={value: "x"})
    fail(core, "search", "INVALID", q="a", filters={"level": "L9"})


def test_late_schema_upgrade_preserves_assets(tmp_path):
    root = tmp_path / "library"
    core = open_core(root)
    doc = add(core, tmp_path, "初版")
    core.close()
    db = sqlite3.connect(root / DB_NAME)
    with db:
        db.execute("DROP TABLE privacy_history")
        db.execute("DROP TABLE source_retractions")
        db.execute("DROP TABLE bookmarks")
        db.execute("DELETE FROM schema_migrations WHERE version>=4")
        db.execute("PRAGMA user_version=3")
    db.close()
    core = open_core(root)
    assert len(list((root / "pre_upgrade").glob("v3-*.sqlite3"))) == 1
    assert call(core, "search", q="初版")["items"][0]["doc_id"] == doc
    assert call(core, "system.integrity")["valid"]
    core.close()
