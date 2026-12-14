"""Synthetic in-memory RA/1.0 services, only for isolated tests or preview."""
import copy
import difflib
import hashlib
import json
import re
import threading
import time
from collections import Counter
from pathlib import Path
from uuid import uuid4,UUID


def uid():
    return str(uuid4())


def ok(**data):
    return dict(ok=True,data=data,error=None)


def error(code="INVALID",message="参数无效"):
    return dict(ok=False,data=None,error=dict(code=code,message=message,details={}))


def page(items,p):
    offset,limit = p.get("offset",0),p.get("limit",50)
    if offset<0 or not 1<=limit<=200:
        return error()
    return ok(items=items[offset:offset+limit],total=len(items),offset=offset,limit=limit)


def digest(b):
    return hashlib.sha256(b).hexdigest()


def match(s,q):
    return str(q).casefold() in str(s or "").casefold()


def date(y):
    return dict(raw=str(y),calendar="gregorian",lo=[y,1,1],hi=[y,12,31],precision="year")


def matches_doc(d,f):
    m = d["meta"]
    if f.get("doc_id") and f["doc_id"]!=d["doc_id"]:
        return False
    if any(k in f and not match(m.get(k),f[k]) for k in ("title","author")):
        return False
    if any(k in f and m.get(k)!=f[k] for k in ("level","lang")):
        return False
    hi = (m.get("public_at") or {}).get("hi")
    return not f.get("as_of") or bool(hi and hi<=f["as_of"])


def matches_record(r,f):
    fields = r["fields"]
    a = fields["attrs"]
    if any(k in f and f[k]!=fields[k] for k in ("domain","status")):
        return False
    if "entity_type" in f and a.get("type")!=f["entity_type"]:
        return False
    if "linked_id" in f and f["linked_id"] not in fields["links"] and f["linked_id"]!=a.get("target_id"):
        return False
    if "doc_id" in f and f["doc_id"] not in [a.get("doc_id"),(a.get("anchor") or {}).get("doc_id")]:
        return False
    return not f.get("q") or match(json.dumps(fields,ensure_ascii=False),f["q"])


class FakeCore:
    def __init__(self):
        self.docs,self.records,self.versions,self.cache,self.history = {},{},{},{},{}
        self.lock = threading.RLock()
        self.calls = []
        self.closed = False
        self.fail = {}

    def close(self):
        self.closed = True

    def call(self,op,payload):
        with self.lock:
            self.calls.append((op,copy.deepcopy(payload),threading.get_ident()))
            if self.closed:
                return error("UNAVAILABLE","服务已关闭")
            if op in self.fail:
                return error(self.fail[op],"测试服务拒绝操作")
            try:
                p = json.loads(json.dumps(payload,allow_nan=False))
                rid = p.get("request_id")
                if op in ("document.commit","record.save","document.revise","document.update_meta","backup.create","backup.restore"):
                    if not rid or str(UUID(rid))!=rid:
                        return error()
                    if rid in self.cache:
                        old_op,old_p,r = self.cache[rid]
                        return copy.deepcopy(r) if (old_op,old_p)==(op,p) else error("CONFLICT","请求 ID 已使用")
                result = self.dispatch(op,p)
                if rid and result["ok"]:
                    self.cache[rid] = (op,copy.deepcopy(p),copy.deepcopy(result))
                return json.loads(json.dumps(result,allow_nan=False))
            except KeyError:
                return error("NOT_FOUND","记录、文献或版本不存在")
            except (ValueError,TypeError,IndexError,AttributeError):
                return error()
            except OSError:
                return error("DENIED","无法操作文件")

    def dispatch(self,op,p):
        if op=="system.info":
            return ok(contract="RA/1.0",version="fake-1",features=["document.update_meta","record_doc_id","record.history"])
        if op=="record.history":
            versions = self.history[p["id"]]
            if versions[0]["kind"]!=p["kind"]:
                return error("NOT_FOUND","类型不匹配")
            return page(versions[::-1],p)
        if op=="record.list":
            return page([r for r in self.records.values() if r["kind"]==p["kind"] and matches_record(r,p["filters"])],p)
        if op=="record.get":
            r = self.records[p["id"]]
            return ok(record=r) if r["kind"]==p["kind"] else error("NOT_FOUND","类型不匹配")
        if op=="record.save":
            old = self.records[p["id"]] if p["id"] else None
            if old and (old["kind"]!=p["kind"] or old["rev"]!=p["expected_rev"]):
                return error("CONFLICT","已有新版本")
            if not old and (p["id"] is not None or p["expected_rev"] is not None):
                return error()
            f = p["fields"]
            if not f["title"].strip() or f["domain"] not in "case person enterprise history news tech business politics religion arts thought general".split():
                return error()
            if f["status"] not in "pending verified disputed rejected archived".split() or not isinstance(f["attrs"],dict):
                return error()
            if p["kind"] not in "entity event relation project claim evidence note metric watch hypothesis conclusion".split():
                return error()
            if any(str(UUID(i))!=i for i in f["links"]):
                return error()
            r = dict(id=p["id"] or uid(),kind=p["kind"],rev=old["rev"]+1 if old else 1,fields=f)
            self.records[r["id"]] = r
            self.history.setdefault(r["id"],[]).append(copy.deepcopy(r))
            return ok(record=r)
        if op=="document.commit":
            if not re.fullmatch("[a-f0-9]{64}",p["sha256"]):
                return error()
            for d in self.docs.values():
                if d["sha256"]==p["sha256"]:
                    return ok(doc_id=d["doc_id"],duplicate=True,rev=d["rev"])
            i = uid()
            if [r["page"] for r in p["pages"]]!=list(range(1,len(p["pages"])+1)):
                return error()
            self.docs[i] = dict(doc_id=i,meta=p["meta"],path=p["path"],sha256=p["sha256"],page_count=len(p["pages"]),rev=1)
            self.versions[i] = [[r] for r in p["pages"]]
            return ok(doc_id=i,duplicate=False,rev=1)
        if op=="document.list":
            return page([d for d in self.docs.values() if matches_doc(d,p["filters"])],p)
        if op=="document.get":
            return ok(**self.docs[p["doc_id"]])
        if op=="document.update_meta":
            d = self.docs[p["doc_id"]]
            if d["rev"]!=p["expected_rev"]:
                return error("CONFLICT","书目已变化")
            d.update(meta=p["meta"],rev=d["rev"]+1)
            return ok(**d)
        if op in ("document.page","document.revise","citation.resolve"):
            i,n = p["doc_id"],p["page"]
            d = self.docs[i]
            if not 1<=n<=d["page_count"]:
                return error("NOT_FOUND","页码越界")
            versions = self.versions[i][n-1]
            if op=="document.revise":
                if len(versions)!=p["expected_rev"]:
                    return error("CONFLICT","正文已变化")
                versions.append(dict(page=n,text=p["text"],method="manual",quality=None,boxes=[]))
                return ok(doc_id=i,page=n,text_rev=len(versions))
            v = len(versions) if p["text_rev"] is None else p["text_rev"]
            if not 1<=v<=len(versions):
                return error("NOT_FOUND","指定修订不存在")
            r = versions[v-1]
            label = d["meta"]["labels"].get(str(n))
            if op=="document.page":
                return ok(**r,doc_id=i,label=label,text_rev=v)
            if not 0<=p["start"]<p["end"]<=len(r["text"]):
                return error()
            return ok(anchor=p,text=r["text"][p["start"]:p["end"]],title=d["meta"]["title"],label=label,path=d["path"],sha256=d["sha256"])
        if op=="search":
            if not p["q"].strip() or p["mode"] not in ("exact","all","any"):
                return error()
            tokens = [p["q"]] if p["mode"]=="exact" else p["q"].split()
            hits = []
            for i,d in self.docs.items():
                if not matches_doc(d,p["filters"]):
                    continue
                for n,versions in enumerate(self.versions[i],1):
                    s = versions[-1]["text"]
                    if p["mode"]=="all" and not all(match(s,q) for q in tokens):
                        continue
                    for m in re.finditer("|".join(map(re.escape,tokens)),s,re.I):
                        a = dict(doc_id=i,page=n,text_rev=len(versions),start=m.start(),end=m.end())
                        hits.append(dict(**a,title=d["meta"]["title"],label=d["meta"]["labels"].get(str(n)),
                                         snippet=s[max(0,m.start()-30):m.end()+32],anchor=a))
            return page(hits,p)
        if op=="backup.create":
            b = json.dumps([self.docs,self.records,self.versions],ensure_ascii=False).encode()
            f = Path(p["dest"])/("fake-"+uid()+".json")
            f.write_bytes(b)
            f.with_suffix(".sha256").write_text(digest(b),encoding="ascii")
            return ok(archive=str(f),sha256=digest(b))
        if op in ("backup.verify","backup.restore"):
            f = Path(p["archive"])
            valid = f.exists() and f.with_suffix(".sha256").exists() and digest(f.read_bytes())==f.with_suffix(".sha256").read_text()
            if op=="backup.verify":
                return ok(valid=valid,issues=[] if valid else ["校验失败"])
            if not valid or Path(p["new_dir"]).exists():
                return error()
            target = Path(p["new_dir"])
            target.mkdir()
            (target/"fake.json").write_bytes(f.read_bytes())
            return ok(restored=True,data_dir=str(target))
        return error("UNAVAILABLE","未声明操作")


class FakeEngine:
    def __init__(self,core_call,delay=.002):
        self.core = core_call
        self.delay = delay
        self.calls = []
        self.fail = {}

    def __call__(self,op,payload,*,progress,cancelled):
        self.calls.append((op,copy.deepcopy(payload),threading.get_ident()))
        if op in self.fail:
            return error(self.fail[op],"模拟服务不可用")
        try:
            if op=="engine.info":
                return ok(contract="RA/1.0",features=["local_only"])
            for n in range(5):
                if cancelled():
                    return error("CANCELLED","用户取消")
                progress(dict(done=n,total=5,message="合成测试服务处理中"))
                time.sleep(self.delay)
            if cancelled():
                return error("CANCELLED","用户取消")
            result = self.dispatch(op,json.loads(json.dumps(payload,allow_nan=False)))
            progress(dict(done=5,total=5,message="处理结束"))
            return result
        except (OSError,UnicodeError,KeyError,ValueError,TypeError):
            return error("INVALID","请使用 UTF-8 测试资料与有效参数")

    def dispatch(self,op,p):
        if op=="document.ingest":
            if p["ocr"] not in ("auto","always","never"):
                return error()
            b = Path(p["path"]).read_bytes()
            pages = [dict(page=i,text=t,method="native",quality=None,boxes=[]) for i,t in enumerate(b.decode("utf-8").split("\f"),1)]
            d = self.core("document.commit",dict(path=p["path"],request_id=p["request_id"],pages=pages,meta=p["meta"],sha256=digest(b)))
            if not d["ok"]:
                return d
            return ok(doc_id=d["data"]["doc_id"],duplicate=d["data"]["duplicate"],warnings=["预览引擎仅处理 UTF-8 文本"])
        if op=="document.ocr":
            s = Path(p["path"]).read_text(encoding="utf-8").split("\f")
            return ok(pages=[dict(page=i,text=s[i-1],method="ocr",quality=None,boxes=[]) for i in p["pages"] if 1<=i<=len(s)],
                      warnings=["模拟 OCR，未调用识别模型"])
        if op=="source.fetch":
            return ok(items=[dict(title=p["query"],url="https://example.invalid/",source_id=uid(),meta={})],warnings=["仅合成候选，未访问网络"])
        if op=="research.extract":
            rows = []
            for n in p["pages"]:
                d = self.core("document.page",dict(doc_id=p["doc_id"],page=n,text_rev=None))
                if d["ok"] and d["data"]["text"] and "claim" in p["types"]:
                    t = d["data"]["text"][:50]
                    rows.append(dict(kind="claim",fields=dict(title=t,domain="general",status="pending",links=[],
                        attrs=dict(statement=t,asserted_by=None)),anchors=[dict(doc_id=p["doc_id"],page=n,text_rev=d["data"]["text_rev"],start=0,end=len(t))]))
            return ok(candidates=rows,warnings=["节录候选，不代表事实"])
        if op=="research.ask":
            if p["mode"] not in "local open primary historical verify counter cross".split():
                return error()
            r = self.core("search",dict(q=p["question"],mode="any",filters=p["filters"],offset=0,limit=6))
            if not r["ok"]:
                return r
            items = r["data"]["items"]
            return ok(answer="### 本地检得片段\n\n"+("\n\n".join("> "+x["snippet"] for x in items) or "未检得匹配资料。"),
                      citations=[i["anchor"] for i in items],warnings=["合成预览，仅检索，无模型推断"],
                      coverage={"hits":r["data"]["total"]},model="FakeEngine · 字面检索",cost="0")
        if op=="research.compare":
            a,b = [self.core("citation.resolve",p[k]) for k in ("left","right")]
            if not a["ok"] or not b["ok"]:
                return error("NOT_FOUND","原引文无效")
            left,right = [d["data"]["text"] for d in (a,b)]
            return ok(diff="\n".join(difflib.unified_diff(left.splitlines(),right.splitlines(),lineterm="")),
                      summary="一致" if left==right else "存在差异",warnings=[])
        if op=="research.analyze":
            rows = []
            for k in ("entity","event","metric","claim","relation","note","evidence"):
                data = self.core("record.list",dict(kind=k,filters={},offset=0,limit=200))
                if not data["ok"]:
                    return data
                rows.extend(r for r in data["data"]["items"] if not p["record_ids"] or r["id"] in p["record_ids"])
            if p["type"] in ("word_frequency","patent_families","source_clusters"):
                keys = {"patent_families":"family_id","source_clusters":"origin"}
                counts = Counter()
                for r in rows:
                    f = r["fields"]
                    if p["type"] in keys:
                        if v:=f["attrs"].get(keys[p["type"]]):
                            counts[v] += 1
                    else:
                        counts.update(re.findall(r"[A-Za-z]+|[\u3400-\u9fff]",f["title"]+" "+(f["attrs"].get("body") or "")))
                return ok(columns=["项目","数量"],rows=[{"项目":s,"数量":n} for s,n in counts.most_common()],
                          summary="合成样本分组计数",warnings=[])
            if p["type"]=="financial_comparison":
                return ok(columns=["指标","期间","口径","披露日","数值"],rows=[dict(zip(["指标","期间","口径","披露日","数值"],
                    [r["fields"]["attrs"].get(k) for k in ("name","period","basis","reported_at","value")])) for r in rows if r["kind"]=="metric"],
                          summary="按披露口径单列",warnings=[])
            return error("UNAVAILABLE","当前预览引擎不提供此分析，请接入 B")
        return error("UNAVAILABLE","测试引擎未实现此操作")


def meta(title):
    return dict(title=title,author="合成研究组",edition="初版",lang="zh",source="离线合成样本",
        public_at=date(1911),level="L2",allow_remote=False,labels={"2":"十二"},extra={"category":"研究档案","tags":["示例"],"type":"文本"})


def seed(root):
    core = FakeCore()
    engine = FakeEngine(core.call)
    path = root/"fixtures"/"c"/"contract_sample.txt"
    doc = engine("document.ingest",dict(path=str(path),request_id=uid(),meta=meta("档案摘录 · 第十二页"),ocr="auto"),
                 progress=lambda p:None,cancelled=lambda:False)["data"]["doc_id"]
    for title,text,y in [("江岸日记","1910 年记事\n日记迟至 1980 年才公开。",1980),
                            ("比较文本 · 甲抄本","海上的微光\n记录者不详",1878),
                            ("比较文本 · 乙抄本","海上的晨光\n记录者不详",1880),
                            ("近代港口与交通","航运社与码头\n张三赴上海。",1913),
                            ("文字定位测试","甲😀e\u0301𠀀乙",2025)]:
        m = dict(meta(title),public_at=date(y),labels={})
        core.call("document.commit",dict(request_id=uid(),path=title+".txt",sha256=digest(text.encode()),meta=m,
            pages=[dict(page=1,text=text,method="native",quality=None,boxes=[])]))
    anchor = dict(doc_id=doc,page=2,text_rev=1,start=5,end=7)

    def add(domain,kind,title,category,links=None,status="pending",**a):
        if kind=="entity":
            a.setdefault("aliases",[])
        if kind=="event":
            a = dict({"type":category,"participants":[],"place_id":None,"when":None},**a)
        if kind=="claim":
            a = dict({"statement":title,"asserted_by":"合成案卷"},**a)
        if kind=="metric":
            a = dict({"name":title,"currency":"USD","unit":"元","period":"2020","reported_at":date(2021),"basis":category},**a)
        a.update(category=category,source="合成资料")
        f = dict(title=title,domain=domain,status=status,links=links or [],attrs=a)
        d = core.call("record.save",dict(request_id=uid(),kind=kind,id=None,expected_rev=None,fields=f))
        assert d["ok"], d
        return d["data"]["record"]["id"]

    person = add("person","entity","张三","生平",type="person",aliases=["Zhang San","チャン・サン"],born=date(1875),died=date(1940),doc_id=doc,anchor=anchor,office="编辑")
    other = add("person","entity","张三","生平",type="person",aliases=["Z. S."],born=date(1910),office="教师")
    loc = add("history","entity","上海县","地区沿革",type="place",modern="上海",lat="31.23",lon="121.47",radius_km="20",when=date(1900))
    for n,stage in enumerate(["指控","否认","原审认定","裁判撤销","最终裁判"]):
        key = add("case","claim",stage+" · 契约签署争议",stage,stage=stage,fact="契约是否成立",when=date(1908+n),
                  effect=["未裁判","未裁判","已撤销","撤销","生效"][n],status="verified" if n==4 else "pending",doc_id=doc)
        if n==0:
            claim = key
    for role,t in [("direct_support","案卷摘录"),("direct_refute","反方引述"),("dependent","同源抄录")]:
        add("case","evidence",t,"指控",links=[claim],target_id=claim,role=role,anchor=anchor,
            independent="待复核",origin="原卷 A",review="仅演示定位，不能据此认定案件事实")
    org = add("enterprise","entity","江岸航运社","股权",type="organization",when=date(1901),until=date(1909),
              company="航运社",legal_name="江岸商社",holder="甲",stake="40",vote="51",office="经理甲")
    add("enterprise","entity","江岸航运社","股权",type="organization",when=date(1910),company="航运社",
              legal_name="江岸航运社",holder="乙",stake="33",vote="46",office="经理乙")
    for i,j,rel,y in [(person,org,"任职",1902),(person,loc,"居住",1910),(org,loc,"注册",1901),(other,org,"供稿",1930)]:
        add("person","relation",rel,rel,links=[i,j],from_id=i,to_id=j,predicate=rel,when=date(y))
    add("history","event","江岸日记记事","历史事件",when=date(1910),recorded_at=date(1911),public_at=date(1980),place_id=loc,track="地方史")
    add("history","event","航运社公开通告","同期事件",when=date(1909),public_at=date(1909),track="航运史")
    for n in range(4):
        add("news","event","航线开通报道 "+str(n+1),"转载" if n else "初始报道",origin="通稿 A",when=date(1910),publisher="报社 "+str(n+1))
    for n in (1,2):
        add("tech","entity","轮机专利 "+str(n),"专利",type="technology",patent="DEMO-"+str(n),family_id="F01",when=date(1900+n))
    for value,basis,y in [("11.89","拆股前",2021),("2.97","拆股后",2022)]:
        add("business","metric","每股收益","每股收益",value=value,basis=basis,reported_at=date(y),unit="元/股")
    for t,v in [("预算","120"),("拨款","100"),("实际支出","60")]:
        add("politics","metric",t,t,value=v,phase=t)
    for n,(name,text) in enumerate([("甲抄本","海上的微光"),("乙抄本","海上的晨光"),("甲译本","A glimmer at sea"),("乙译本","Dawn at sea")]):
        add("religion","entity",name,"抄本" if n<2 else "译文",type="work",passage="1.1",witness=name,reading=text,language="zh" if n<2 else "en",
            stage=["早期表达","正式教义定式","后世接受","后世接受"][n])
    for name,y,z in [("递藏",1890,1895),("借展",1893,1894),("收藏",1901,1910),("归属变化",1909,1910)]:
        add("arts","event","河港图 · "+name,name,work="河港图",when=date(y),until=date(z),owner=None if name=="借展" else "馆藏甲",venue="馆乙" if name=="借展" else None)
    for i,t in enumerate(("democracy","democracies","democratic")):
        add("thought","entity",t,"术语",type="concept",term=t,lemma="democracy",language="en",when=date(1800+i))
    add("general","note","引文定位演示","综合",type="reading",body="## 阅读札记\n\n核对印刷页与物理页。",anchor=anchor,doc_id=doc)
    add("general","project","港口档案整理","综合",scope="1900—1915")
    return core,engine
