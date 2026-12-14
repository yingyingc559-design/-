import json
import pytest
from ra_core import open_core
from ra_ui.schema import PROFILES, snapshot, attrs
from research_atlas.services import Services, uid
from research_atlas.demo import samples, seed
from contextlib import closing


@pytest.mark.parametrize("domain", list(samples()))
def test_domain(tmp_path, domain):
    root = tmp_path / "研究"
    with closing(open_core(root)) as c:
        s = Services(c)
        seed(s)
        sample = samples()[domain]
        kind = PROFILES[domain][0]
        rows = s.call(
            "record.list", kind=kind, filters={"domain": domain, "q": "合成示例"}
        )["items"]
        assert len(rows) == len(sample)
        view, msg = snapshot(rows, domain)

        def analyze(typ, records=rows, **o):
            return s.call(
                "research.analyze",
                type=typ,
                record_ids=[r["id"] for r in records],
                options=o,
            )["rows"]

        if domain == "case":
            assert len(view) == 5 and sum("标注生效" in r["state"] for r in view) == 1
            assert all(
                "无效力" in r["state"]
                for r in view
                if r["category"] in ["原审认定", "裁判撤销"]
            )
        if domain == "person":
            a, b = rows
            assert a["fields"]["title"] == b["fields"]["title"] and a["id"] != b["id"]
            assert s.call("record.list", filters={"q": "Person A"})["total"] == 1
            merge = s.call(
                "identity.merge",
                request_id=uid(),
                source_id=a["id"],
                target_id=b["id"],
                source_rev=1,
                target_rev=1,
                reason="合成撤销测试",
            )
            assert s.call("identity.resolve", id=a["id"])["canonical_id"] == b["id"]
            assert s.call(
                "identity.undo", request_id=uid(), merge_id=merge["merge_id"]
            )["undone"]
            assert s.call("identity.resolve", id=a["id"])["canonical_id"] == a["id"]
            edge = s.save(
                "relation",
                "同事",
                domain,
                from_id=a["id"],
                to_id=b["id"],
                predicate="任职",
                when=attrs(a)["when"],
                until=attrs(a)["until"],
            )
            assert analyze("network", [edge], as_of=[1911, 1, 1]) and not analyze(
                "network", [edge], as_of=[1913, 1, 1]
            )
        if domain == "enterprise":
            for year, stake, vote in [(1911, "33", "46"), (1914, "48", "51")]:
                (item,) = analyze("ownership_snapshot", as_of=[year, 1, 1])
                assert (item["direct_share"], item["voting_rights"]) == (stake, vote)
            assert view[0]["legal_name"] == "合成乙社" and any(
                r.get("office") for r in view
            )
        if domain == "history":
            assert len(snapshot(rows, domain, [1912, 1, 1])[0]) == 1 and analyze(
                "event_overlap"
            )
            assert view[0]["when"]["raw"] == "宣统二年前后"
        if domain == "news":
            assert (
                "1 组" in msg
                and len(view) == 5
                and sum(x["category"] == "转载" for x in view) == 3
            )
            assert len(analyze("corrections")) == 1
            seed(s)
            assert s.call("record.list", filters={"domain": "news"})["total"] == 5
        if domain == "tech":
            assert "2 件" in msg and "1 组" in msg
            patents = [r for r in rows if attrs(r).get("patent")]
            assert len(analyze("patent_families", patents)[0]["members"]) == 2
        if domain == "business":
            result = analyze("financial_comparison")
            assert [r["value"] for r in result] == ["11.89", "2.97"] and len(
                {r["basis"] for r in result}
            ) == 2
            assert all(r["disclosures"] == 2 for r in result)
        if domain == "politics":
            assert "60.00%" in msg and len({r["phase"] for r in view}) == 5
        if domain == "religion":
            assert (
                len(view) == 6
                and view[0]["reading"] != view[1]["reading"]
                and view[-1]["stage"] == "后世接受"
            )
        if domain == "arts":
            assert any("空档" in r["state"] for r in view)
            assert (
                view[1]["owner"] is None
                and view[2]["owner"] == "乙馆"
                and view[3]["attribution"] == "乙"
            )
        if domain == "thought":
            assert (
                len(snapshot(rows, domain, term="democracy")[0]) == 1
                and len(snapshot(rows, domain, term="democracy", related=True)[0]) == 3
            )
            assert len({r["sense"] for r in view}) == 2 and view[0]["scope"]
        a = s.call("search", q="公法")["items"][0]["anchor"]
        project = s.save("project", "核对项目", domain)
        r = s.save(kind, "已编辑", domain, [project["id"]], rows[0], **attrs(rows[0]))
        assert (
            r["rev"] == 2
            and s.call("record.list", filters={"linked_id": project["id"]})["total"]
            == 1
        )
        e = s.save(
            "evidence",
            "合成材料",
            domain,
            target_id=r["id"],
            role="direct_support",
            anchor=a,
        )
    with closing(open_core(root)) as c:
        s = Services(c)
        assert s.call("record.get", kind=kind, id=r["id"])["record"] == r
        assert s.call("evidence.trace", id=e["id"])["citation"]["text"] == "公法"
        out = tmp_path / (domain + ".json")
        s.call(
            "export.create",
            request_id=uid(),
            dest=str(out),
            format="json",
            allow_private=True,
        )
        assert r["id"] in {item["id"] for item in json.loads(out.read_bytes())}
