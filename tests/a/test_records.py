import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from ra_a_helpers import add, call, date, edit, fail, fields, request, save

from ra_core import database, open_core


def test_record_crud(core):
    payload = request(
        id=None,
        expected_rev=None,
        kind="entity",
        fields=fields("同名", domain="case", type="person"),
    )
    first = call(core, "record.save", **payload)["record"]
    assert first["rev"] == 1 and first["fields"] == payload["fields"]
    key = {"kind": "entity", "id": first["id"]}
    rev2 = edit(core, first, status="verified")
    assert rev2["rev"] == 2 and call(core, "record.get", **key)["record"] == rev2
    assert first == call(core, "record.save", **payload)["record"]
    fail(
        core,
        "record.save",
        "CONFLICT",
        **request(**key, expected_rev=1, fields=first["fields"]),
    )
    deleted = call(core, "record.delete", **request(**key, expected_rev=2))["record"]
    assert deleted["rev"] == 3
    fail(core, "record.get", "NOT_FOUND", **key)
    assert call(core, "record.list", kind="entity")["total"] == 0
    call(core, "record.restore", **request(**key, expected_rev=3))
    assert call(core, "record.get", **key)["record"]["fields"] == rev2["fields"]
    items = call(core, "record.history", id=first["id"])["items"]
    assert [i["action"] for i in items] == ["restore", "delete", "save", "save"]
    assert items[-1]["record"] == first


@pytest.mark.parametrize(
    "kind",
    [
        "entity",
        "event",
        "claim",
        "note",
        "project",
        "watch",
        "hypothesis",
        "conclusion",
    ],
)
def test_extensible(core, kind):
    r = save(
        core, kind, "条目", professional={"结论": ["原文", "异文"], "source": None}
    )
    assert call(core, "record.get", kind=kind, id=r["id"])["record"] == r


@pytest.mark.parametrize(
    "domain",
    [
        "case",
        "person",
        "enterprise",
        "history",
        "news",
        "tech",
        "business",
        "politics",
        "religion",
        "arts",
        "thought",
        "general",
    ],
)
def test_domains(core, domain):
    r = save(
        core,
        "project",
        "研究",
        domain=domain,
        metadata={"version": "原本", "items": [1, None]},
    )
    assert call(core, "record.list", kind="project", filters={"domain": domain})[
        "items"
    ] == [r]


def test_names_and_merge(core, tmp_path):
    a, b = [
        save(
            core,
            "entity",
            "王文",
            type="person",
            aliases=[alias],
            domain=domain,
            identifiers={"local": str(i)},
        )
        for i, (alias, domain) in enumerate([("甲公", "person"), ("乙公", "arts")])
    ]
    add(core, tmp_path, "乙公访友")
    assert (
        call(core, "search", q="王文", mode="all", aliases=True)["items"][0]["start"]
        == 0
    )
    assert call(
        core,
        "record.list",
        kind="entity",
        filters={"entity_type": "person", "status": "pending", "q": "甲公"},
    )["items"] == [a]
    assert call(core, "identity.candidates", id=a["id"])["items"] == [b]
    event = save(
        core,
        "event",
        "访友",
        participants=[{"id": b["id"], "role": "访客"}],
        when=date(0),
    )
    assert call(core, "record.list", kind="event", filters={"when": [0, 2, 29]})[
        "items"
    ] == [event]
    assert call(core, "record.related", id=b["id"])["items"] == [event]
    m = call(
        core,
        "identity.merge",
        **request(
            source_id=b["id"],
            target_id=a["id"],
            source_rev=1,
            target_rev=1,
            reason="人工核对",
        ),
    )
    assert call(core, "identity.resolve", id=b["id"])["canonical_id"] == a["id"]
    assert call(core, "record.list", kind="entity")["items"] == [a]
    assert call(core, "record.get", kind="entity", id=b["id"])["record"] == b
    assert call(core, "record.list", kind="event", filters={"linked_id": a["id"]})[
        "items"
    ] == [event]
    assert call(core, "record.related", id=event["id"])["items"] == [a]
    call(core, "identity.undo", **request(merge_id=m["merge_id"]))
    assert call(core, "identity.resolve", id=b["id"])["history"][0][
        "undone_at"
    ].endswith("Z")
    assert call(core, "record.related", id=event["id"])["items"] == [b]
    assert call(core, "record.related", id=a["id"])["total"] == 0


def test_relationships(core):
    a = save(core, "entity", "人", type="person")
    b = save(core, "entity", "机构", type="organization")
    r = save(
        core,
        "relation",
        "入职",
        from_id=a["id"],
        to_id=b["id"],
        predicate="任职",
        when=date(1990),
    )
    assert {x["id"] for x in call(core, "record.related", id=r["id"])["items"]} == {
        a["id"],
        b["id"],
    }
    assert call(core, "record.related", id=a["id"])["items"] == [r]


def test_restatement(core):
    firm = save(core, "entity", "甲公司", type="organization", domain="enterprise")

    def disclosure(amount, year):
        return save(
            core,
            "metric",
            "历史财报",
            domain="business",
            links=[firm["id"]],
            name="收入",
            value=amount,
            unit="万元",
            currency="CNY",
            period="2022",
            reported_at=date(year),
            basis="初报" if year == 2023 else "重述",
        )

    a = disclosure("100.0000", 2023)
    b = disclosure("97.5300", 2024)
    assert a["id"] != b["id"]
    assert call(core, "record.list", kind="metric", filters={"linked_id": firm["id"]})[
        "items"
    ] == [a, b]
    edit(core, b, attrs=b["fields"]["attrs"] | {"value": "97.5200"})
    assert call(core, "record.history", id=b["id"])["items"][-1]["record"] == b
    fail(
        core,
        "record.save",
        "INVALID",
        **request(
            id=None,
            kind="metric",
            expected_rev=None,
            fields=fields("非法", name="价格", value=1.1),
        ),
    )


def test_concurrent_calls(core, tmp_path):
    second = open_core(tmp_path / "资料库")
    p = request(
        id=None, expected_rev=None, kind="note", fields=fields("跨连接", body="原文")
    )
    with ThreadPoolExecutor(max_workers=8) as pool:

        def task(i):
            c = (core, second)[i % 2]
            r = call(c, "record.save", **p)
            save(c, "note", str(i))
            assert call(c, "record.list", kind="note")["total"] >= 2
            return r["record"]["id"]

        ids = set(pool.map(task, range(32)))
        assert len(ids) == 1 and call(core, "record.list", kind="note")["total"] == 33

        def race(i):
            return (core, second)[i % 2].call(
                "record.save",
                request(
                    id=next(iter(ids)),
                    kind="note",
                    expected_rev=1,
                    fields=fields(str(i)),
                ),
            )

        results = list(pool.map(race, range(12)))
        assert sum(r["ok"] for r in results) == 1
        assert all(r["ok"] or r["error"]["code"] == "CONFLICT" for r in results)
    second.close()


def test_busy(core, tmp_path, monkeypatch):
    monkeypatch.setattr(database, "BUSY_SECONDS", 0.05)
    db = sqlite3.connect(tmp_path / "资料库" / database.DB_NAME)
    try:
        db.execute("BEGIN IMMEDIATE")
        assert call(core, "record.list")["total"] == 0
        fail(
            core,
            "record.save",
            "UNAVAILABLE",
            **request(id=None, expected_rev=None, kind="note", fields=fields("等待")),
        )
    finally:
        db.close()
    assert call(core, "record.list")["total"] == 0
