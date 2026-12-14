import copy
import hashlib
import json
from pathlib import Path
from uuid import uuid4

import pytest

from ra_engine import run
from ra_engine.base import public


def new():
    return str(uuid4())


def ok(**data):
    return {"ok": True, "data": data, "error": None}


def fail(code="NOT_FOUND"):
    return {"ok": False, "data": None, "error": dict(code=code, message="测试错误", details={})}


class FakeCore:
    """Test only. Snapshot page history, paging, write replay and injectable failures."""

    def __init__(self):
        self.docs = {}
        self.history = {}
        self.calls = []
        self.errors = {}
        self.records = {}
        self.requests = {}

    def add(self, text, **meta):
        doc = new()
        parts = text.split("\f")
        self.docs[doc] = dict(
            doc_id=doc,
            meta={"title": "测试", "level": "L2", "allow_remote": False, "labels": {}, **meta},
            path="fake",
            rev=1,
            page_count=len(parts),
            sha256=hashlib.sha256(text.encode()).hexdigest(),
        )
        for i, t in enumerate(parts, 1):
            self.history[doc, i] = [t]
        return doc

    def record(self, kind, title, domain="general", **attrs):
        i = new()
        self.records[i] = dict(
            id=i,
            rev=1,
            kind=kind,
            fields=dict(title=title, domain=domain, status="pending", links=[], attrs=attrs),
        )
        return i

    def call(self, op, p):
        self.calls.append((op, copy.deepcopy(p)))
        if op in self.errors:
            return fail(self.errors[op])
        req = p.get("request_id")
        if req in self.requests:
            return self.requests[req]
        r = self._call(op, p)
        if req and r["ok"]:
            self.requests[req] = r
        return copy.deepcopy(r)

    def _call(self, op, p):
        i = p.get("doc_id")
        d = self.docs.get(i)
        if op == "document.commit":
            assert hashlib.sha256(Path(p["path"]).read_bytes()).hexdigest() == p["sha256"]
            for doc in self.docs.values():
                if doc["sha256"] == p["sha256"]:
                    return ok(doc_id=doc["doc_id"], rev=1, duplicate=True)
            pages = p["pages"]
            i = self.add("", **p["meta"])
            self.docs[i].update(path=p["path"], sha256=p["sha256"], page_count=len(pages))
            for n, page in enumerate(pages, 1):
                assert n == page["page"]
                self.history[i, n] = [page["text"]]
            return ok(doc_id=i, rev=1, duplicate=False)
        if op == "document.get":
            return ok(**d) if d else fail()
        if op in ("document.page", "document.revise", "citation.resolve"):
            h = self.history.get((i, p["page"]))
            if not h:
                return fail()
            rev = p.get("text_rev") or len(h)
            if op == "document.revise":
                if p["expected_rev"] != len(h):
                    return fail("CONFLICT")
                h.append(p["text"])
                return ok(doc_id=i, page=p["page"], text_rev=len(h))
            if rev > len(h):
                return fail()
            t = h[rev - 1]
            label = d["meta"]["labels"].get(str(p["page"]))
            if op == "citation.resolve":
                if p["end"] > len(t):
                    return fail()
                return ok(
                    anchor=p,
                    text=t[p["start"] : p["end"]],
                    title=d["meta"]["title"],
                    label=label,
                    path=d["path"],
                    sha256=d["sha256"],
                )
            return ok(
                doc_id=i,
                page=p["page"],
                text=t,
                text_rev=rev,
                label=label,
                method="native",
                quality=None,
                boxes=[],
            )
        if op == "record.get":
            r = self.records.get(p["id"])
            return ok(record=r) if r and r["kind"] == p["kind"] else fail()
        if op == "record.save":
            u = self.record(p["kind"], p["fields"]["title"])
            self.records[u]["fields"] = p["fields"]
            return ok(record=self.records[u])
        if op in ("search", "document.list", "record.list"):
            rows = []
            f = p["filters"]
            if op == "record.list":
                rows = [
                    r
                    for r in self.records.values()
                    if r["kind"] == p["kind"] and all(r["fields"].get(k) == v for k, v in f.items())
                ]
            else:
                for i, d in self.docs.items():
                    m = d["meta"]
                    if not public(m, f.get("as_of")) or any(
                        {"doc_id": i, **m}.get(k) != v for k, v in f.items() if k != "as_of"
                    ):
                        continue
                    if op == "document.list":
                        rows.append(d)
                        continue
                    for n in range(1, d["page_count"] + 1):
                        h = self.history[i, n]
                        t = h[-1]
                        q = p["q"]
                        a = t.find(q)
                        while a != -1:
                            k = dict(doc_id=i, page=n, text_rev=len(h), start=a, end=a + len(q))
                            rows.append(
                                dict(
                                    **k,
                                    title=m["title"],
                                    label=m["labels"].get(str(n)),
                                    snippet=t,
                                    anchor=k,
                                )
                            )
                            a = t.find(q, a + len(q))
            a, b = p["offset"], p["limit"]
            return ok(items=rows[a : a + b], total=len(rows), offset=a, limit=b)
        return fail()


@pytest.fixture
def core(tmp_path, monkeypatch):
    for k in list(__import__("os").environ):
        if k.startswith("RA_") and k not in {
            "RA_TESSERACT",
            "RA_TESSDATA",
            "RA_NO_OCR",
            "RA_TEST_FONT",
        }:
            monkeypatch.delenv(k)
    monkeypatch.setenv("RA_STATE_DIR", str(tmp_path / "state"))
    return FakeCore()


@pytest.fixture
def api(core):
    def invoke(op, p=None, success=True, **kw):
        r = run(
            op,
            {} if p is None else p,
            core_call=core.call,
            progress=kw.get("progress", lambda x: None),
            cancelled=kw.get("cancelled", lambda: False),
        )
        json.dumps(r, allow_nan=False)
        assert r["ok"] is success, r
        return r["data"] if success else r["error"]

    return invoke
