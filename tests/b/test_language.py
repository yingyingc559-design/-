import pytest


@pytest.mark.parametrize(
    "text,key,original",
    [
        ("Straße", "ss", "ß"),
        ("e\u0301", "é", "e\u0301"),
        ("Α\u0313θηνᾶ", "ἀ", "Α\u0313"),
        ("ﬃ", "ffi", "ﬃ"),
        ("古文，仁者。", ",", "，"),
        ("اللغة العربية", "العربية", "العربية"),
        ("שָׁלוֹם", "שָׁ", "שָׁ"),
        ("日本語", "語", "語"),
        ("Cæsar", "æ", "æ"),
    ],
)
def test_mapping(api, text, key, original):
    d = api("text.normalize", dict(text=text, query=key))
    if key == "ss":
        assert d["mapping"][4:6] == [[4, 5], [4, 5]]
        return
    assert d["hits"][0]["text"] == original


def test_forms(api):
    p = dict(text="democracy democracies democratic", query="democracy")
    assert len(api("text.normalize", p)["hits"]) == 1
    d = api("text.normalize", dict(p, options={"expand": True}))
    assert len(d["hits"]) == 3 and d["warnings"]
    for t, q in [
        ("歷史與歷史", "历史"),
        ("歷史與歷史", "歷史"),
        ("Kongzi 孔丘", "孔子"),
        ("阿甲 小甲", "甲"),
    ]:
        a = api(
            "text.normalize",
            dict(text=t, query=q, options=dict(expand=True, synonyms={"甲": ["阿甲", "小甲"]})),
        )
        assert len(a["hits"]) >= 2


def test_extract(api, core):
    i = core.add(
        "公元前1年张三查阅《公法》。乾隆三年，王五字子敬。约1900年2月1日致张三。转引《论语》。"
    )
    c = api("research.extract", dict(doc_id=i, pages=[1], types=["entity", "event", "reference"]))[
        "candidates"
    ]
    assert all(x["fields"]["status"] == "pending" for x in c)
    assert any(x["fields"]["title"] == "张三" for x in c)
    dates = [x["fields"]["attrs"]["when"] for x in c if x["kind"] == "event"]
    assert [x["lo"] for x in dates] == [[0, 1, 1], None, [1898, 2, 1]]
    assert any(x["fields"]["attrs"].get("aliases") == ["子敬"] for x in c)
    assert any(x["fields"]["attrs"].get("type") == "secondary_quote" for x in c)
    assert not core.records


def test_term_dates(api, core):
    d = core.add("任期1900年至1905年。在上海市。")
    cs = api("research.extract", dict(doc_id=d, pages=[], types=["place", "date"]))["candidates"]
    dates = [c["fields"]["attrs"]["when"] for c in cs if c["kind"] == "event"]
    assert dates[0]["hi"] == [1905, 12, 31] and dates[0]["precision"] == "range"
    assert any(c["fields"]["title"] == "上海市" for c in cs)
