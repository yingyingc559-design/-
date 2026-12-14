import pytest
from ra_core import open_core
from research_atlas.services import uid, Services
from pathlib import Path
import hashlib, json


@pytest.fixture
def svc(tmp_path, monkeypatch):
    monkeypatch.setenv("RA_STATE_DIR", str(tmp_path / "cache"))
    c = open_core(tmp_path / "资料 库")
    yield Services(c)
    c.close()


def ingest(svc, path, text="甲方与乙方\f张三查阅《公法》。", **m):
    path.write_bytes(text.encode())
    return svc.call(
        "document.ingest",
        request_id=uid(),
        path=str(path),
        ocr="never",
        meta={
            "title": "合成 文献",
            "level": "L2",
            "allow_remote": False,
            "labels": {"2": "十二"} if "\f" in text else {},
            **m,
        },
    )


def test_ab(svc, tmp_path):
    f = tmp_path / "contract_sample.txt"
    i = ingest(svc, f, source="原稿")["doc_id"]
    q = svc.call("search", q="公法", mode="exact")
    assert q["total"] == 1
    h = q["items"][0]
    assert (h["doc_id"], h["page"], h["label"], h["start"], h["end"]) == (
        i,
        2,
        "十二",
        5,
        7,
    )
    assert svc.call("citation.resolve", **h["anchor"])["text"] == "公法"
    assert ingest(svc, f, source="转存")["duplicate"]
    assert len(svc.call("document.sources", doc_id=i)["items"]) == 2
    assert len([x for x in (svc.core.root / "assets").rglob("*") if x.is_file()]) == 1
    assert ingest(svc, f, "再版公法", edition="二版")["doc_id"] != i
    assert svc.call("document.list", filters={"title": "合成"})["total"] == 2
    assert svc.call("research.extract", doc_id=i, pages=[2], types=["entity"])[
        "candidates"
    ]
    for mode in "local open primary verify counter cross".split():
        r = svc.call("research.ask", question="公法", mode=mode, options={}, filters={})
        assert (mode == "open") == (not r["citations"])
        for k in r["citations"]:
            assert "公法" in svc.call("citation.resolve", **k)["text"]
    meta = svc.call("document.get", doc_id=i)["meta"]
    meta.update(title="修正", level="L3")
    p = dict(request_id=uid(), doc_id=i, expected_rev=1, meta=meta)
    assert svc.call("document.update_meta", **p)["rev"] == 2
    assert svc.call("document.update_meta", **p)["rev"] == 2
    for changes in [dict(request_id=uid()), dict(meta=dict(meta, title="冲突"))]:
        assert (
            svc.core.call("document.update_meta", p | changes)["error"]["code"]
            == "CONFLICT"
        )
    assert svc.call("document.get", doc_id=i)["meta"] == meta


def test_history_unicode(svc, tmp_path):
    dt = lambda y: dict(
        raw=str(y), calendar="gregorian", precision="year", lo=[y, 1, 1], hi=[y, 12, 31]
    )
    i = ingest(
        svc,
        tmp_path / "民國 合成.txt",
        "😀𠀀張三 王五 democracy histoire Καλημέρα 公法",
        public_at=dt(1980),
        extra={
            "when": dt(1910),
            "recorded_at": dt(1911),
            "primary": True,
            "domain": "history",
        },
    )["doc_id"]
    ingest(svc, tmp_path / "未知.txt", "公法 乙")
    for cutoff, n in [([1912, 1, 1], 0), ([2026, 1, 1], 1)]:
        f = dict(as_of=cutoff)
        assert svc.call("document.list", filters=f)["total"] == n
        assert svc.call("search", q="公法", filters=f)["total"] == n
        assert (
            len(
                svc.call(
                    "research.ask",
                    mode="historical",
                    question="公法",
                    filters=f,
                    options={},
                )["citations"]
            )
            == n
        )
    for q in ("張三", "王五", "democracy", "histoire", "Καλημέρα", "😀𠀀"):
        a = svc.call("search", q=q, filters={"domain": "history", "primary": True})[
            "items"
        ][0]["anchor"]
        assert svc.call("citation.resolve", **a)["text"] == q
    assert svc.call("search", q="张三", mode="all")["total"] == 1
    assert svc.call("search", q="張三")["items"][0]["start"] == 2


def test_counterevidence(svc, tmp_path):
    ingest(svc, tmp_path / "证据.txt", "公法支持某观点\n公法不支持某观点")
    hits = svc.call("search", q="公法")["items"]
    claim = svc.save("claim", "主张", statement="合成观点")
    i = claim["id"]
    svc.save(
        "evidence", "正", role="direct_support", anchor=hits[0]["anchor"], target_id=i
    )
    old = svc.save("conclusion", "原结论", links=[i], statement="试论")
    svc.save(
        "evidence", "反", role="direct_refute", anchor=hits[1]["anchor"], target_id=i
    )
    assert svc.call("evidence.summary", target_id=i)["roles"] == dict(
        direct_support=1, direct_refute=1
    )
    assert svc.call("record.get", id=old["id"], kind="conclusion")["record"] == old
    review = svc.call("review.list", target_id=old["id"])["items"][0]
    assert review["reason"] == "counterevidence"
    result = svc.call(
        "research.ask", mode="verify", question="公法", filters={}, options={}
    )
    assert (
        result["support"] and result["counter"] and not result["coverage"]["model_used"]
    )
    assert (
        "未找到"
        in svc.call(
            "research.ask", mode="local", question="无匹配词XYZ", filters={}, options={}
        )["answer"]
    )


@pytest.mark.parametrize("level", ["L3", "L4"])
def test_isolation(svc, tmp_path, level, monkeypatch):
    from ra_engine import models
    import socket

    secret = "合成私人正文紫丁香"
    f = tmp_path / "private.txt"
    doc = ingest(svc, f, secret, level=level)["doc_id"]
    for k in ("RA_REMOTE_AI", "RA_NETWORK"):
        monkeypatch.setenv(k, "1")
    calls = []

    def blocked(*a, **kw):
        calls.append(1)
        raise AssertionError()

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(models, "complete", blocked)
    assert not svc.call("privacy.check", doc_ids=[doc])["allowed"]
    assert svc.call("search", q="紫丁香")["total"] == 1
    a = svc.call(
        "research.ask",
        mode="verify",
        filters={},
        question="紫丁香",
        options=dict(model="remote", allow_remote=True, question_public=True),
    )
    assert not calls and not a["coverage"]["model_used"] and a["warnings"]
    assert (
        svc.core.call(
            "export.create",
            dict(format="json", request_id=uid(), dest=str(tmp_path / "隐私.json")),
        )["error"]["code"]
        == "DENIED"
    )
    assert secret not in str(svc.call("system.log"))
    assert all(
        secret.encode() not in f.read_bytes()
        for f in (tmp_path / "cache").rglob("*")
        if f.is_file()
    )


def test_errors(svc, tmp_path, monkeypatch):
    from ra_core import database
    import sqlite3

    f = tmp_path / "损坏.pdf"

    def attempt():
        return svc.engine(
            "document.ingest",
            dict(request_id=uid(), meta={}, path=str(f), ocr="never"),
            progress=lambda x: None,
            cancelled=lambda: False,
        )

    assert attempt()["error"]["code"] == "NOT_FOUND"
    f.write_bytes(b"invalid")
    assert attempt()["error"]["code"] == "INVALID"
    monkeypatch.setattr(database, "BUSY_SECONDS", 0.05)
    lock = sqlite3.connect(svc.core.path)
    lock.execute("BEGIN IMMEDIATE")
    p = dict(
        kind="project",
        id=None,
        expected_rev=None,
        request_id=uid(),
        fields={"title": "排队"},
    )
    try:
        assert svc.core.call("record.save", p)["error"]["code"] == "UNAVAILABLE"
    finally:
        lock.close()
    assert svc.call("record.save", **p) == svc.call("record.save", **p)
    assert (
        svc.core.call("record.save", p | {"fields": {"title": "不同"}})["error"]["code"]
        == "CONFLICT"
    )
    assert svc.call("record.list")["total"] == 1


def test_analyses(svc, tmp_path):
    docs = [
        ingest(
            svc, tmp_path / f"{i}.txt", "democracy democratic democracies 历史" + str(i)
        )["doc_id"]
        for i in (1, 2)
    ]

    def run(t, ids, **o):
        r = svc.call("research.analyze", type=t, record_ids=ids, options=o)
        assert (
            r["rows"]
            and all(isinstance(x, str) for x in r["columns"])
            and all(isinstance(x, dict) for x in r["rows"])
        )
        return r["rows"]

    for t in ("document_variants", "source_clusters", "word_frequency", "cooccurrence"):
        run(t, docs)
    for b, n in [(False, 2), (True, 6)]:
        assert (
            run("concept_evolution", docs, query="democracy", expand=b)[0]["count"] == n
        )
    claims = [
        svc.save("claim", "同议题", statement=v)["id"] for v in ("可证", "不能证")
    ]
    run("claim_conflicts", claims)
    run("timeline", claims)


def test_local_only_even_public(svc, tmp_path, monkeypatch):
    from ra_engine import models

    ingest(svc, tmp_path / "示例.txt", "公法", level="L1", allow_remote=True)
    monkeypatch.setenv("RA_REMOTE_AI", "1")
    monkeypatch.setenv("RA_NETWORK", "1")
    monkeypatch.delenv("RA_NO_AI", raising=False)
    monkeypatch.setattr(
        models, "complete", lambda *args: pytest.fail("local_only bypass")
    )
    p = dict(
        mode="verify",
        filters={},
        question="公法",
        options=dict(
            model="remote",
            allow_remote=True,
            question_public=True,
            require_model=True,
            local_only=True,
        ),
    )
    r = svc.engine("research.ask", p, progress=lambda x: None, cancelled=lambda: False)
    assert r["error"]["code"] == "DENIED"
