import pytest


def date(y):
    return dict(raw=str(y), calendar="gregorian", lo=[y, 1, 1], hi=[y, 12, 31], precision="year")


def analyze(api, typ, ids, **opt):
    data = api("research.analyze", dict(type=typ, record_ids=ids, options=opt))
    assert set(data) == {"columns", "rows", "warnings", "summary"}
    return data["rows"]


def test_split_eps(api, core):
    ids = [
        core.record(
            "metric",
            "EPS",
            period=date(2011),
            reported_at=date(y),
            value=v,
            basis=b,
            unit="per_share",
            currency="USD",
            name="EPS",
        )
        for v, b, y in [("2.97", "split", 2013), ("11.89", "original", 2012)]
    ]
    rows = analyze(api, "financial_comparison", ids, kind="metric", factors={ids[1]: "0.25"})
    assert [r["value"] for r in rows] == ["11.89", "2.97"]
    assert [r["reported_at"] for r in rows] == [date(2012), date(2013)]
    assert rows[0]["adjusted"] == "2.9725" and rows[0]["period_group"] == rows[1]["period_group"]
    assert all("total" not in r for r in rows)


def test_sources(api, core):
    ids = [
        core.add(
            "Archive records indicate the public conference was held on Monday. " + str(i),
            public_at=date(2000 + i),
        )
        for i in range(4)
    ]
    groups = analyze(api, "source_clusters", ids)
    assert len(groups) == 1 and groups[0]["count"] == 4 and groups[0]["earliest_known"] == ids[0]
    assert len(analyze(api, "source_clusters", ids, as_of=[2000, 12, 31])[0]["members"]) == 1


def test_names(api, core):
    a = core.record("entity", "张三", aliases=["子敬"], birth=1900, occupation="文")
    b = core.record("entity", "张三", birth=1950, occupation="医")
    c = core.record("entity", "子敬", birth=1900)
    rows = analyze(api, "alias_candidates", [a, b, c])
    assert len(rows) == 2 and rows[0]["conflicts"] == ["birth", "occupation"]
    assert not any(op == "record.save" for op, p in core.calls)


def test_network(api, core):
    a, b, c = [core.record("entity", k) for k in "abc"]
    ids = [
        core.record("relation", "引用", from_id=i, to_id=j, predicate="cites", when=date(2000))
        for i, j in [(a, b), (b, c), (c, b)]
    ]
    e = core.record("evidence", "证据", target_id=ids[0])
    rows = analyze(
        api, "network", ids + [e], source=a, target=c, predicates=["cites"], as_of=[2000, 1, 1]
    )
    assert {r["id"]: r["path_index"] for r in rows} == {a: 0, b: 1, c: 2}
    assert next(r for r in rows if r["id"] == a)["outgoing"][0]["edges"][0]["evidence"] == [e]
    assert analyze(api, "network", ids, as_of=[2001, 1, 1]) == []
    assert analyze(api, "shared_sources", ids)[0]["source"] == b
    assert set(analyze(api, "citation_network", ids)[0]["cycle_group"]) == {b, c}


def test_compare(api, core):
    def k(t):
        return dict(doc_id=core.add(t), page=1, text_rev=1, start=0, end=len(t))

    p = dict(left=k("旧本\n公法\n甲"), right=k("新本\n公法\n乙"))
    d = api("research.compare", p)["diff"]
    assert "".join(x["left_text"] for x in d) == "旧本\n公法\n甲"
    assert any(x["op"] == "replace" for x in d)
    assert any("公法" in x["left_text"] and x["op"] == "equal" for x in d)
    assert analyze(api, "document_variants", [], **p)


@pytest.mark.parametrize(
    "typ",
    "word_frequency cooccurrence ngram kwic phrase_search concept_evolution key_passages similar_passages duplicate_text".split(),
)
def test_text(api, core, typ):
    ids = [
        core.add(
            "democracy politics democratic\ndemocracy politics democratic", public_at=date(1901)
        )
    ]
    rows = analyze(api, typ, ids, query="democracy", expand=True, decades=True)
    assert rows
    if typ == "concept_evolution":
        assert rows[0]["year"] == 1900 and rows[0]["count"] == 4 and rows[0]["tokens"] == 6
    if typ == "word_frequency":
        assert rows[0]["count"] == 2


def test_time(api, core):
    a = core.record("event", "任期", when=date(1900), participants=["A"])
    b = core.record("event", "任期2", when=date(1900), participants=["A"])
    assert analyze(api, "shared_tenures", [a, b])[0]["overlap"]
    assert analyze(api, "event_overlap", [a, b])[0]["lo"] == [1900, 1, 1]
    assert len(analyze(api, "timeline", [a, b])) == 2
    r = core.record(
        "relation",
        "股权",
        from_id=a,
        to_id=b,
        direct_share="51",
        voting_rights="70",
        when=date(1900),
    )
    assert analyze(api, "ownership_snapshot", [r], as_of=[1900, 5, 3])[0]["voting_rights"] == "70"
    assert not analyze(api, "ownership_snapshot", [r], as_of=[1901, 1, 1])


def test_figures(api, core):
    ids = [
        core.record("metric", "revenue", period=date(y), value=v, sample_id=k)
        for y, v, k in [(1900, "20", "A"), (1900, "80", "B"), (1901, "200", "A"), (1901, None, "C")]
    ]
    rows = analyze(api, "market_concentration", ids)
    assert (
        rows[0]["hhi"] == "0.68"
        and rows[1]["growth"] == "1"
        and rows[1]["missing"] == 1
        and rows[1]["exits"] == ["B"]
    )
    assert analyze(api, "sensitivity", ids, scenarios={"low": "0.8"})[0]["result"] == "16.0"
    assert analyze(api, "statistics", ids)[1]["anomaly"]


def test_topics(api, core):
    ids = [
        core.record(
            "claim",
            "说法",
            statement=t,
            when=date(i),
            family_id="family",
            stage="trial",
            predicate="loan",
            correction=True,
        )
        for i, t in enumerate(("A", "B"))
    ]
    assert len(analyze(api, "claim_conflicts", ids)[0]["reasons"]) == 2
    assert len(analyze(api, "patent_families", ids)) == 1
    for typ in ("provenance", "technology_stages", "policy_process", "corrections"):
        assert len(analyze(api, typ, ids)) == 2


def test_term_dictionary(api, core):
    i = core.add("公法公法 democracy democracies democratic")
    counts = {
        r["token"]: r["count"]
        for r in analyze(api, "word_frequency", [i], vocabulary=["公法"], lemma=True)
    }
    assert counts == {"公法": 2, "democracy": 2, "democratic": 1}


def test_other_types(api, core):
    ids = [core.add(t) for t in ("draft", "amended", "final")]
    for typ in ("statement_comparison", "policy_diff", "translation_alignment", "version_history"):
        rows = analyze(api, typ, ids)
        assert {r["pair"] for r in rows} == {1, 2}
    a, b, c = [core.record("entity", s) for s in "ABC"]
    r = [
        core.record("relation", "关系", from_id=i, to_id=j, predicate=k)
        for i, j, k in [(a, b, "transaction"), (c, a, "director"), (c, b, "director")]
    ]
    assert analyze(api, "related_transactions", r)[0]["shared_nodes"] == [c]
