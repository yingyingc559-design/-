import pytest
from ra_a_helpers import add, call, date, fail, request


def hits(core, q, mode="exact", **kwargs):
    return call(core, "search", q=q, mode=mode, **kwargs)["items"]


def test_unified_contract(core, sample):
    (r,) = hits(core, "公法")
    k = {"doc_id": sample, "page": 2, "text_rev": 1, "start": 5, "end": 7}
    assert r["anchor"] == k and all(r[i] == v for i, v in k.items())
    assert r["label"] == "十二" and "公法" in r["snippet"]
    assert call(core, "citation.resolve", **k)["text"] == "公法"
    call(
        core,
        "document.revise",
        **request(doc_id=sample, page=2, expected_rev=1, text="新版"),
    )
    assert not hits(core, "公法")
    assert hits(core, "新版")[0]["text_rev"] == 2
    assert call(core, "citation.resolve", **k)["text"] == "公法"
    assert call(core, "search.rebuild", **request()) == {"indexed": 2}
    assert hits(core, "新版")[0]["page"] == 2


@pytest.mark.parametrize(
    "q,mode,total",
    [
        ("甲", "exact", 1),
        ("法", "all", 1),
        ("甲方", "exact", 1),
        ("方张", "exact", 0),
        ("甲 张", "all", 0),
        ("甲 张", "any", 2),
        ("張三", "exact", 0),
        ("張三", "all", 1),
        ("張三 公法", "all", 2),
        ('" OR *', "exact", 0),
    ],
)
def test_modes(core, sample, q, mode, total):
    assert len(hits(core, q, mode)) == total


def test_mixed_and_unicode(core, tmp_path):
    doc = add(core, tmp_path, "𠀀ß臺灣ＡAtlas 漢字\n近代史\fAtlas 公法")
    (r,) = hits(core, "ss台湾aatlas", "all")
    assert (r["start"], r["end"]) == (1, 10)
    assert call(core, "citation.resolve", **r["anchor"])["text"] == "ß臺灣ＡAtlas"
    assert hits(core, "ＡAtlas 漢字")[0]["doc_id"] == doc
    assert len(hits(core, "atlas 汉字", "all")) == 2
    assert len(hits(core, "atlas", "all", exclude=["漢字"])) == 1
    assert not hits(core, "ATLAS", "exact")
    assert hits(core, "Atlas")[1]["page"] == 2
    call(core, "dictionary.set", **request(term="法律", variants=["公法"]))
    assert hits(core, "法律", "any")[0]["page"] == 2
    assert not hits(core, "法律", "all", dictionary=False)
    assert not hits(core, "法律", "exact")


def test_dates_and_metadata(core, tmp_path):
    early = add(core, tmp_path, "日记甲", public_at=date(1910), source="z")
    late = add(
        core,
        tmp_path,
        "日记乙",
        public_at=date(1980),
        extra={"recorded_at": date(1911)},
        source="a",
    )
    add(core, tmp_path, "日记丙", public_at=None, lang="en", author="某人")
    add(core, tmp_path, "日记丁", public_at=date(1911) | {"hi": None})
    add(core, tmp_path, "日记戊", public_at=date(1911) | {"hi": [1913, 1, 1]})
    ancient = add(core, tmp_path, "秦", public_at=date(-200))
    f = {"as_of": [1912, 1, 1]}
    assert [r["doc_id"] for r in hits(core, "日记", filters=f)] == [early]
    assert {r["doc_id"] for r in call(core, "document.list", filters=f)["items"]} == {
        early,
        ancient,
    }
    assert hits(core, "日记", sort="source")[0]["doc_id"] == late
    assert hits(core, "日记", sort="time")[0]["doc_id"] == early
    assert len(hits(core, "日记")) == 5
    assert (
        len(
            hits(
                core,
                "日记",
                filters={
                    "lang": "en",
                    "author": "某",
                    "level": "L2",
                    "title": "书",
                    "doc_type": "txt",
                    "edition": "初版",
                },
            )
        )
        == 1
    )
    assert hits(core, "日记", filters={"doc_id": early})[0]["doc_id"] == early
    fail(core, "search", "INVALID", q="x", filters={"as_of": [0, 2, 30]})


def test_offsets_pages(core, tmp_path):
    add(core, tmp_path, "文" * 204 + "\f文")
    a = call(core, "search", q="文", limit=200)
    b = call(core, "search", q="文", offset=200)
    assert a["total"] == 205 and len(a["items"]) == 200
    assert [i["start"] for i in a["items"] + b["items"]] == [*range(204), 0]
    assert b["items"][-1]["page"] == 2


def test_across_pages(core, tmp_path):
    doc = add(core, tmp_path, "前公\f法\f史后")
    (match,) = call(core, "search.cross_page", q="公法史", filters={"doc_id": doc})[
        "items"
    ]
    assert [a["page"] for a in match["anchors"]] == [1, 2, 3]
    assert (
        "".join(call(core, "citation.resolve", **a)["text"] for a in match["anchors"])
        == "公法史"
    )
    call(
        core,
        "document.revise",
        **request(doc_id=doc, page=2, text="理", expected_rev=1),
    )
    assert call(core, "search.cross_page", q="公法史")["total"] == 0
    assert call(core, "citation.resolve", **match["anchors"][1])["text"] == "法"
    history = call(core, "document.history", doc_id=doc, page=2)["items"]
    assert [r["text_rev"] for r in history] == [2, 1]


def test_privacy_audit(core, sample):
    assert call(core, "privacy.history", doc_id=sample)["items"][0]["level"] == "L2"
    call(
        core,
        "privacy.update",
        **request(
            doc_id=sample,
            expected_rev=1,
            level="L1",
            allow_remote=True,
            reason="明确授权",
        ),
    )
    assert call(core, "privacy.check", doc_ids=[sample])["allowed"]
    fail(
        core,
        "privacy.update",
        "CONFLICT",
        **request(
            doc_id=sample, expected_rev=1, level="L3", allow_remote=False, reason="撤销"
        ),
    )
    call(
        core,
        "privacy.update",
        **request(
            doc_id=sample, expected_rev=2, level="L3", allow_remote=False, reason="撤销"
        ),
    )
    assert not call(core, "privacy.check", doc_ids=[sample])["allowed"]
    assert call(core, "privacy.history", doc_id=sample)["total"] == 3
