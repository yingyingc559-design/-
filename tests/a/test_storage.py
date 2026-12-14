import sqlite3
from pathlib import Path

import pytest
from ra_a_helpers import call, fail, payload, request, uuid

from ra_core import database, open_core


def test_envelope(core):
    assert call(core, "system.info")["contract"] == "RA/1.0"
    fail(core, "missing", "UNAVAILABLE")
    fail(core, "document.get", "INVALID", doc_id="bad")
    fail(core, "document.list", "INVALID", limit=True)
    fail(core, "document.list", "INVALID", limit=201)
    fail(core, "document.list", "INVALID", filters={"as_of": [1900, 2, 29]})
    core.close()
    core.close()
    fail(core, "system.info", "UNAVAILABLE")


def test_upgrade(tmp_path):
    path = database.initialize(tmp_path, 1)
    with sqlite3.connect(path) as db:
        db.execute("insert into works values(?,?)", (uuid(), "旧书"))
    db.close()
    for _ in range(2):
        open_core(tmp_path).close()
    (before,) = list((tmp_path / "pre_upgrade").glob("*.sqlite3"))
    for f, v in [(before, 1), (path, database.LATEST)]:
        db = sqlite3.connect(f)
        assert db.execute("pragma user_version").fetchone()[0] == v
        assert db.execute("select title from works").fetchone()[0] == "旧书"
        db.close()


def test_bad_migration_rolls_back(tmp_path, monkeypatch):
    path = database.initialize(tmp_path, 1)
    bad = tmp_path / "002.sql"
    bad.write_text("CREATE TABLE trouble(id);\nNOT SQL;\n")
    monkeypatch.setattr(database, "SCRIPTS", [database.SCRIPTS[0], bad])
    with pytest.raises(sqlite3.Error):
        database.initialize(tmp_path, 2)
    db = sqlite3.connect(path)
    assert db.execute("pragma user_version").fetchone()[0] == 1
    assert (
        db.execute("SELECT name FROM sqlite_master WHERE name='trouble'").fetchone()
        is None
    )
    db.close()


def test_restart_duplicate(core, tmp_path):
    path = tmp_path / "test.PDF"
    p = payload(path)
    first = call(core, "document.commit", **p)
    assert not first["duplicate"]
    doc = first["doc_id"]
    second = call(
        core, "document.commit", **(p | request(meta=p["meta"] | {"source": "库二"}))
    )
    assert second["duplicate"] and second["doc_id"] == doc
    sources = call(core, "document.sources", doc_id=doc)
    assert {r["source"] for r in sources["items"]} == {"库一", "库二"}
    content = path.read_bytes()
    path.unlink()
    core.close()
    c = open_core(tmp_path / "资料库")
    assert call(c, "document.commit", **p) == first
    fail(c, "document.commit", "CONFLICT", **(p | {"pages": []}))
    stored = call(c, "document.get", doc_id=doc)
    assert stored["meta"] == p["meta"] and Path(stored["path"]).read_bytes() == content
    assert Path(stored["path"]).suffix == ".pdf"
    assert stored["page_count"] == 2
    other = payload(path, "异文", edition="二版", extra={"work_id": sources["work_id"]})
    assert call(c, "document.commit", **other)["doc_id"] != doc
    assert (
        call(c, "document.list", filters={"work_id": sources["work_id"]})["total"] == 2
    )
    assert call(c, "document.list", filters={"edition": "二版"})["total"] == 1
    c.close()


@pytest.mark.parametrize("ext", ["png", "docx", "epub", "html", "txt", "pdf"])
def test_register(core, tmp_path, ext):
    p = payload(tmp_path / ("原件." + ext), "只登记")
    p["pages"] = []
    doc = call(core, "document.commit", **p)["doc_id"]
    assert call(core, "document.get", doc_id=doc)["page_count"] == 0


def test_bad_digest_and_interruption(core, tmp_path, monkeypatch):
    from ra_core import documents

    p = payload(tmp_path / "sample.txt")
    fail(core, "document.commit", "INVALID", **(p | {"sha256": "a" * 64}))

    def interrupt(*args):
        raise OSError("write interrupted")

    monkeypatch.setattr(documents, "index", interrupt)
    fail(core, "document.commit", "UNAVAILABLE", **p)
    assert call(core, "document.list")["total"] == 0
    core.close()
    d = tmp_path / "资料库"
    (d / "pending" / (uuid() + ".part")).write_bytes(b"partial")
    c = open_core(d)
    assert len(list((d / "quarantine").iterdir())) == 2
    assert not list((d / "pending").iterdir())
    assert call(c, "document.list")["total"] == 0
    assert call(c, "system.log", request_id=p["request_id"])["total"] == 2
    monkeypatch.undo()
    assert call(c, "document.commit", **p)["duplicate"] is False
    c.close()


def test_revisions(core, sample):
    key = {"doc_id": sample, "page": 2}
    anchor = dict(**key, text_rev=1, start=5, end=7)
    assert call(core, "citation.resolve", **anchor)["text"] == "公法"
    p = request(**key, expected_rev=1, text="更正")
    assert call(core, "document.revise", **p)["text_rev"] == 2
    assert call(core, "document.page", **key, text_rev=None)["text"] == "更正"
    assert call(core, "citation.resolve", **anchor)["text"] == "公法"
    fail(core, "document.revise", "CONFLICT", **(p | request()))
    for change in [
        {"start": -1},
        {"end": 5},
        {"end": 10},
        {"start": True},
        {"text_rev": None},
    ]:
        fail(core, "citation.resolve", "INVALID", **(anchor | change))
    for change in [{"page": 3}, {"text_rev": 3}, {"doc_id": uuid()}]:
        fail(core, "citation.resolve", "NOT_FOUND", **(anchor | change))
