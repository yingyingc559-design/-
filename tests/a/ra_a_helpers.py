import hashlib
import json
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))


def uuid():
    return str(uuid4())


def request(**kw):
    return dict(request_id=uuid(), **kw)


def call(core, op, **kw):
    reply = core.call(op, kw)
    assert json.loads(json.dumps(reply, allow_nan=False)) == reply
    assert (
        set(reply) == {"ok", "data", "error"}
        and reply["ok"] is True
        and reply["error"] is None
    ), reply
    return reply["data"]


def fail(core, op, code, **kw):
    reply = core.call(op, kw)
    assert (
        reply["ok"] is False
        and reply["data"] is None
        and reply["error"]["code"] == code
    ), reply
    assert reply["error"]["message"] and type(reply["error"]["details"]) is dict
    return reply["error"]


def date(y):
    return {
        "raw": str(y),
        "calendar": "gregorian",
        "lo": [y, 1, 1],
        "hi": [y, 12, 31],
        "precision": "year",
    }


def payload(path, text="甲方与乙方\f张三查阅《公法》。", **meta):
    path.write_bytes(text.encode())
    m = {
        "title": "书名",
        "author": "作者",
        "edition": "初版",
        "lang": "zh",
        "source": "库一",
        "public_at": None,
        "level": "L2",
        "allow_remote": False,
        "labels": {"2": "十二"} if "\f" in text else {},
        "extra": {},
    }
    pages = [
        {"page": i, "text": t, "method": "native", "quality": None, "boxes": []}
        for i, t in enumerate(text.split("\f"), 1)
    ]
    return request(
        path=str(path),
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        meta=m | meta,
        pages=pages,
    )


def add(core, tmp_path, text, **meta):
    return call(
        core, "document.commit", **payload(tmp_path / (uuid() + ".txt"), text, **meta)
    )["doc_id"]


def fields(title, *, domain="general", status="pending", links=None, **attrs):
    return {
        "title": title,
        "domain": domain,
        "status": status,
        "links": links or [],
        "attrs": attrs,
    }


def save(core, kind, title, **kwargs):
    return call(
        core,
        "record.save",
        **request(
            id=None, kind=kind, expected_rev=None, fields=fields(title, **kwargs)
        ),
    )["record"]


def edit(core, record, **changes):
    return call(
        core,
        "record.save",
        **request(
            id=record["id"],
            kind=record["kind"],
            expected_rev=record["rev"],
            fields=record["fields"] | changes,
        ),
    )["record"]
