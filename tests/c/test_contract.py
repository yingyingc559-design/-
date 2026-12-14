import json
from pathlib import Path
from uuid import uuid4
from ra_ui.reader import Offsets
from ra_ui.schema import snapshot,attrs,date3,historical
from ra_ui.visual import shortest
from ra_ui.exporter import write_export
from ra_ui.jobs import safe


def test_sample(services):
    core,engine = services
    path = Path(__file__).resolve().parents[2]/"fixtures"/"c"/"contract_sample.txt"
    assert path.read_bytes()=="甲方与乙方\f张三查阅《公法》。".encode()
    result = core.call("search",dict(q="公法",mode="exact",filters={},offset=0,limit=50))["data"]
    assert result["total"]==1
    hit = result["items"][0]
    a = hit["anchor"]
    assert (a["page"],hit["label"],a["start"],a["end"])==(2,"十二",5,7)
    assert core.call("citation.resolve",a)["data"]["text"]=="公法"
    p = dict(request_id=str(uuid4()),doc_id=a["doc_id"],page=2,expected_rev=1,text="已修订")
    assert core.call("document.revise",p)["data"]["text_rev"]==2
    assert core.call("document.revise",p)["data"]["text_rev"]==2
    assert core.call("citation.resolve",a)["data"]["text"]=="公法"
    assert core.call("document.revise",dict(p,request_id=str(uuid4())))["error"]["code"]=="CONFLICT"


def test_unicode():
    s = "首😀e\u0301𠀀\r\n尾"
    o = Offsets(s)
    assert o.python(3)==2
    assert o.cursor(5)==7
    assert o.python(8)==7
    assert s[o.python(1):o.python(7)]=="😀e\u0301𠀀"
    import pytest
    with pytest.raises(ValueError):
        o.python(2)


def test_domain_rules(services):
    core,_ = services
    def rows(domain,**kwargs):
        items = [r for r in core.records.values() if r["fields"]["domain"]==domain and r["kind"] not in ("relation","evidence")]
        return snapshot(items,domain,**kwargs)
    data,_ = rows("case")
    assert len(data)==5 and sum("标注生效" in x["state"] for x in data)==1
    assert "无效力" in data[2]["state"]
    assert len(rows("person")[0])==2
    assert core.call("record.list",dict(kind="entity",filters={"q":"Zhang San"},limit=50,offset=0))["data"]["total"]==1
    companies = rows("enterprise",cutoff=[1911,1,1])[0]
    assert len(companies)==1 and companies[0]["stake"]=="33" and companies[0]["vote"]=="46"
    assert not any("日记" in r["title"] for r in rows("history",cutoff=[1912,1,1])[0])
    assert "4 份" in rows("news")[1] and "1 组" in rows("news")[1]
    assert "2 件" in rows("tech")[1] and "1 组" in rows("tech")[1]
    assert [i["value"] for i in rows("business")[0]]==["11.89","2.97"]
    assert {i["phase"]:i["value"] for i in rows("politics")[0]}=={"实际支出":"60","预算":"120","拨款":"100"}
    assert len({r["witness"] for r in rows("religion")[0]})==4
    assert any("空档" in x["state"] for x in rows("arts")[0])
    assert next(x for x in rows("arts")[0] if x["category"]=="借展")["owner"] is None
    assert len(rows("thought",term="democracy")[0])==1
    assert len(rows("thought",term="democracy",related=True)[0])==3


def test_export(tmp_path):
    data = (["词","值"],[["甲","=1+2"]])
    for ext in ["csv","json"]:
        f = tmp_path/("table."+ext)
        assert write_export(f,table=data)(None,lambda:False)["ok"]
        if ext=="csv":
            assert "'=1+2" in f.read_text(encoding="utf-8-sig")
        else:
            assert json.loads(f.read_text(encoding="utf-8"))["rows"]==data[1]
    md = tmp_path/"a.md"
    assert write_export(md,body="中文")(None,lambda:False)["ok"]
    assert md.read_text(encoding="utf-8")=="中文"


def test_ancient_and_graph():
    assert date3("0-02-29")==[0,2,29]
    assert historical("-42")["hi"]==[-42,12,31]
    edges = [(1,2),(2,3),(1,4),(4,1)]
    assert shortest(edges,1,3)==[1,2,3]
    assert shortest(edges,3,1)==[]
    assert "dummy_key" not in safe("api_key=dummy_key")


def test_backup(services,tmp_path):
    c,_ = services
    path = c.call("backup.create",dict(request_id=str(uuid4()),dest=str(tmp_path)))["data"]["archive"]
    assert c.call("backup.verify",dict(archive=path))["data"]["valid"]
    assert c.call("backup.restore",dict(request_id=str(uuid4()),archive=path,new_dir=str(tmp_path/"new")))["data"]["restored"]
    Path(path).write_text("bad",encoding="utf-8")
    assert not c.call("backup.verify",dict(archive=path))["data"]["valid"]
