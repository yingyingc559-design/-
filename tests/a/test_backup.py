import csv
import hashlib
import json
import stat
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from ra_a_helpers import add, call, fail, payload, request, save

from ra_core import open_core
from ra_core.common import DB_NAME


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@pytest.fixture
def archive(core, sample, tmp_path):
    return call(core, "backup.create", **request(dest=str(tmp_path / "备份.zip")))


def test_roundtrip(core, tmp_path, sample):
    anchor = {"doc_id": sample, "page": 2, "text_rev": 1, "start": 5, "end": 7}
    bookmark = call(core, "citation.save", **request(anchor=anchor, memo="研究"))
    call(
        core,
        "document.revise",
        **request(doc_id=sample, page=2, expected_rev=1, text="新版"),
    )
    p = request(dest=str(tmp_path / "copies"))
    backup = call(core, "backup.create", **p)
    assert (
        backup == call(core, "backup.create", **p)
        and digest(backup["archive"]) == backup["sha256"]
    )
    assert call(core, "backup.verify", **backup) == {"valid": True, "issues": []}
    with zipfile.ZipFile(backup["archive"]) as z:
        assert len(z.namelist()) == 3
        manifest = json.loads(z.read("manifest.json"))
        assert manifest["contract"] == "RA/1.0"
        assert {
            k: hashlib.sha256(z.read(k)).hexdigest() for k in manifest["files"]
        } == {k: v["sha256"] for k, v in manifest["files"].items()}
    add(core, tmp_path, "备份之后")
    target = tmp_path / "恢复"
    p = request(**backup, new_dir=str(target))
    restored = call(core, "backup.restore", **p)
    assert (
        call(core, "backup.restore", **p)
        == restored
        == {"restored": True, "data_dir": str(target)}
    )
    other = open_core(target)
    assert call(other, "system.integrity")["valid"]
    assert call(other, "document.list")["total"] == 1
    doc = call(other, "document.get", doc_id=sample)
    assert (
        Path(doc["path"]).is_relative_to(target)
        and digest(doc["path"]) == doc["sha256"]
    )
    assert call(other, "citation.list")["items"][0]["id"] == bookmark["id"]
    assert call(other, "citation.resolve", **anchor)["text"] == "公法"
    assert call(other, "search", q="新版")["total"] == 1
    other.close()


def test_restore_blank_and_no_clobber(core, tmp_path, archive):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert call(core, "backup.restore", **request(**archive, new_dir=str(empty)))[
        "restored"
    ]
    for folder in [tmp_path / "资料库", tmp_path / "资料库" / "child", empty]:
        fail(
            core, "backup.restore", "DENIED", **request(**archive, new_dir=str(folder))
        )
    full = tmp_path / "other"
    full.mkdir()
    keep = full / "file"
    keep.write_bytes(b"keep")
    fail(core, "backup.restore", "CONFLICT", **request(**archive, new_dir=str(full)))
    assert keep.read_bytes() == b"keep"
    fail(core, "backup.create", "CONFLICT", **request(dest=archive["archive"]))
    fail(core, "backup.create", "DENIED", **request(dest=str(empty / "bad.zip")))


@pytest.mark.parametrize(
    "attack",
    [
        "../escape",
        "/absolute",
        "..\\escape",
        "C:/escape",
        "assets/../escape",
        "link",
        "missing",
        "change",
        "invalid_db",
        "schema",
        "manifest",
        "digest",
        "bytes",
    ],
)
def test_bad_archives(core, tmp_path, archive, attack):
    broken = tmp_path / "damage.zip"
    with zipfile.ZipFile(archive["archive"]) as source:
        items = {name: source.read(name) for name in source.namelist()}
    asset = next(k for k in items if k.startswith("assets/"))
    if attack == "missing":
        del items[asset]
    elif attack == "change":
        items[asset] = b"x" * len(items[asset])
    elif attack == "manifest":
        items["manifest.json"] = b"{}"
    elif attack == "digest":
        data = json.loads(items["manifest.json"])
        data["files"][asset]["sha256"] = "0" * 64
        items["manifest.json"] = json.dumps(data).encode()
    elif attack in ("invalid_db", "schema"):
        if attack == "invalid_db":
            items[DB_NAME] = b"not sqlite"
        else:
            import sqlite3

            scratch = tmp_path / "test.db"
            scratch.write_bytes(items[DB_NAME])
            db = sqlite3.connect(scratch)
            db.execute("CREATE TABLE unexpected(i)")
            db.close()
            items[DB_NAME] = scratch.read_bytes()
        data = json.loads(items["manifest.json"])
        data["files"][DB_NAME] = {
            "size": len(items[DB_NAME]),
            "sha256": hashlib.sha256(items[DB_NAME]).hexdigest(),
        }
        items["manifest.json"] = json.dumps(data).encode()
    elif attack == "link":
        info = zipfile.ZipInfo(asset)
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        items[info] = items.pop(asset)
    else:
        items[attack] = b"malicious"
    with zipfile.ZipFile(broken, "w") as z:
        for name, content in items.items():
            z.writestr(name, content)
    if attack == "bytes":
        broken.write_bytes(b"PK bad archive")
    report = call(core, "backup.verify", archive=str(broken))
    assert not report["valid"] and report["issues"]
    target = tmp_path / "target"
    result = core.call(
        "backup.restore", request(archive=str(broken), new_dir=str(target))
    )
    assert result["error"]["code"] in ("INVALID", "DENIED")
    assert not target.exists() and not (tmp_path / "escape").exists()


def test_corrupt_asset(core, sample, tmp_path):
    stored = Path(call(core, "document.get", doc_id=sample)["path"])
    assert not stored.stat().st_mode & stat.S_IWUSR
    stored.chmod(stat.S_IWRITE | stat.S_IREAD)
    stored.write_bytes(b"tampered")
    assert not call(core, "system.integrity")["valid"]
    dest = tmp_path / "failed.zip"
    fail(core, "backup.create", "UNAVAILABLE", **request(dest=str(dest)))
    assert not dest.exists()
    stored.unlink()
    assert not call(core, "system.integrity")["valid"]


def test_snapshot_while_committing(core, tmp_path, sample):
    other = open_core(tmp_path / "资料库")

    def task(i):
        if i % 2:
            return call(core, "backup.create", **request(dest=str(tmp_path)))
        add(other, tmp_path, str(i))

    with ThreadPoolExecutor(max_workers=4) as pool:
        backups = list(pool.map(task, range(10)))
    assert sum(bool(b) for b in backups) == 5
    for backup in backups:
        if backup:
            assert call(core, "backup.verify", **backup)["valid"]
    other.close()


def test_privacy(core, tmp_path):
    p = payload(tmp_path / "public.txt", "公开资料", level="L1", allow_remote=True)
    doc = call(core, "document.commit", **p)["doc_id"]
    assert call(core, "privacy.check", doc_ids=[doc])["allowed"]
    dest = tmp_path / "public.json"
    call(
        core,
        "export.create",
        **request(scope="documents", format="json", dest=str(dest)),
    )
    assert (
        json.loads(dest.read_text(encoding="utf8"))[0]["data"]["meta"]["level"] == "L1"
    )
    private = add(core, tmp_path, "个人资料", level="L4")
    assert call(core, "privacy.check", doc_ids=[doc, private]) == {
        "allowed": False,
        "denied": [private],
    }
    fail(
        core,
        "document.commit",
        "DENIED",
        **(p | request(meta=p["meta"] | {"level": "L3"})),
    )
    call(
        core,
        "document.commit",
        **(p | request(meta=p["meta"] | {"level": "L3", "allow_remote": False})),
    )
    assert not call(core, "privacy.check", doc_ids=[doc])["allowed"]
    fail(
        core,
        "document.commit",
        "DENIED",
        **(p | request(meta=p["meta"] | {"extra": {"api_key": "test-only"}})),
    )
    for fmt in ("csv", "json", "markdown", "archive"):
        fail(
            core,
            "export.create",
            "DENIED",
            **request(format=fmt, dest=str(tmp_path / "secret")),
        )
    assert not (tmp_path / "secret").exists()


def test_exports(core, tmp_path, sample):
    save(core, "note", "=1+2", body="研究笔记，换行\n甲乙")
    claim = save(core, "claim", "原文")
    a = {"doc_id": sample, "page": 2, "start": 5, "end": 7, "text_rev": 1}
    save(
        core, "evidence", "正证", anchor=a, target_id=claim["id"], role="direct_support"
    )
    call(core, "citation.save", **request(anchor=a))

    def export(scope, fmt, ext):
        file = tmp_path / (scope + ext)
        result = call(
            core,
            "export.create",
            **request(format=fmt, scope=scope, dest=str(file), allow_private=True),
        )
        assert result["sha256"] == digest(file)
        return file

    assert "研究笔记" in export("notes", "markdown", ".md").read_text(encoding="utf8")
    with export("notes", "csv", ".csv").open(encoding="utf8") as f:
        assert next(csv.DictReader(f))["title"] == "'=1+2"
    for scope in ("documents", "citations", "evidence", "records", "all"):
        items = json.loads(export(scope, "json", ".json").read_text(encoding="utf8"))
        assert items
        if scope == "citations":
            assert len(items) == 2 and all(i["data"]["text"] == "公法" for i in items)
        if scope == "evidence":
            assert items[0]["data"]["citation"]["text"] == "公法"
    assert call(core, "backup.verify", archive=str(export("all", "archive", ".zip")))[
        "valid"
    ]
