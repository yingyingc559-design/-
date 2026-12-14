"""Research tables. All inferred links are candidates, never writes."""

import re
from collections import Counter, defaultdict
from decimal import Decimal as D
from difflib import SequenceMatcher
from itertools import combinations

import networkx as nx

from .base import (
    KINDS,
    Error,
    amount,
    anchor,
    array,
    check,
    day,
    integer,
    interval,
    obj,
    public,
    span,
    string,
    uid,
)
from .language import lemma, normalize, tokenizer

TEXT = set(
    "word_frequency cooccurrence ngram kwic phrase_search concept_evolution key_passages similar_passages duplicate_text".split()
)
VARIANTS = set(
    "document_variants statement_comparison policy_diff translation_alignment version_history".split()
)
REL = set("network citation_network shared_sources related_transactions".split())
PEOPLE = set("alias_candidates event_overlap shared_tenures".split())
DATES = set(
    "timeline ownership_snapshot provenance corrections policy_process patent_families technology_stages".split()
)
NUM = set("financial_comparison statistics market_concentration sensitivity".split())
TYPES = (
    TEXT
    | VARIANTS
    | REL
    | PEOPLE
    | DATES
    | NUM
    | {"claim_conflicts", "source_clusters"}
)
LEAD = "计算结果仅为研究线索，不能据此认定关系、独立性或因果"


def table(rows, summary, warnings=(), columns=()):
    cols = dict.fromkeys(columns)
    for r in rows:
        cols.update(dict.fromkeys(r))
    return dict(
        columns=list(cols),
        rows=rows,
        summary=summary,
        warnings=list(dict.fromkeys(warnings)),
    )


def modified(k, start, end):
    if end == start:
        return None
    return {**k, "start": k["start"] + start, "end": k["start"] + end}


def alignment(ctx, k, h):
    left = ctx.resolve(k)["text"]
    right = ctx.resolve(h)["text"]
    check(max(len(left), len(right)) <= 200000, "请分段比较，每段最多 20 万码点")

    def lines(t):
        blocks = t.splitlines(keepends=True)
        idx = [0]
        for b in blocks:
            idx.append(idx[-1] + len(b))
        return blocks, idx

    a, ai = lines(left)
    b, bi = lines(right)
    rows = []

    def add(op, l, r, u, v, block):
        rows.append(
            dict(
                op=op,
                left_text=left[l:r],
                right_text=right[u:v],
                left=modified(k, l, r),
                right=modified(h, u, v),
                left_range=[k["start"] + l, k["start"] + r],
                right_range=[h["start"] + u, h["start"] + v],
                paragraphs=block,
                suspect=op != "equal" and "\ufffd" in left[l:r] + right[u:v],
            )
        )

    for op, i, j, m, n in SequenceMatcher(None, a, b).get_opcodes():
        ctx.tick()
        x, y, s, t = ai[i], ai[j], bi[m], bi[n]
        block = [i + 1, j, m + 1, n]
        if op == "replace" and (y - x) * (t - s) < 30000000:
            for act, p, q, r, u in SequenceMatcher(
                None, left[x:y], right[s:t], autojunk=False
            ).get_opcodes():
                add(act, x + p, x + q, s + r, s + u, block)
        else:
            add(op, x, y, s, t, block)
    # Each emitted sub-anchor is independently resolvable. Do not trust a
    # parent match if the core later returns conflicting character offsets.
    check(len(rows) <= 5000, "差异片段过多，请分段")
    for row in rows:
        for side in ("left", "right"):
            if row[side]:
                check(
                    ctx.resolve(row[side])["text"] == row[side + "_text"],
                    "差异片段未通过引文校验",
                    "CONFLICT",
                )
    return rows


def compare(ctx, p):
    rows = alignment(ctx, anchor(p["left"]), anchor(p["right"]))
    counts = Counter(r["op"] for r in rows)
    return dict(
        diff=rows,
        summary=f"相同 {counts['equal']} 段，新增 {counts['insert']} 段，删除 {counts['delete']} 段，替换 {counts['replace']} 段",
        warnings=["按原文对齐，差异不自动视为讹误或误译"],
    )


def record(ctx, i, k=None):
    uid(i)
    check(k is None or k in KINDS, "无效知识类型")
    for kind in [k] if k else KINDS:
        try:
            return ctx.call("record.get", kind=kind, id=i)["record"]
        except Error as e:
            if e.error["code"] != "NOT_FOUND":
                raise
    raise Error("NOT_FOUND", "未找到知识记录", id=i)


def project(r):
    f = r["fields"]
    attrs = dict(f["attrs"])
    if isinstance(attrs.get("period"), str):
        text = attrs["period"]
        attrs["period"] = dict(
            raw=text, calendar="gregorian", lo=None, hi=None, precision="unknown"
        )
        if re.fullmatch(r"-?[0-9]{1,6}", text):
            attrs["period"].update(
                lo=[int(text), 1, 1], hi=[int(text), 12, 31], precision="year"
            )
    return {
        **attrs,
        "id": r["id"],
        "kind": r["kind"],
        "title": f["title"],
        "status": f["status"],
        "domain": f["domain"],
        "links": f["links"],
    }


def records(ctx, ids, o):
    hints = obj(o.get("kinds", {}))
    out = []
    for i, x in enumerate(ids):
        ctx.tick(i, len(ids), "读取研究记录")
        out.append(project(record(ctx, x, hints.get(x, o.get("kind")))))
    return out


def corpus(ctx, ids, o, w):
    out = []
    length = 0
    for x in dict.fromkeys(array(o.get("doc_ids", ids))):
        doc = ctx.call("document.get", doc_id=uid(x))
        if not public(doc["meta"], o.get("as_of")):
            w.append("已排除公开时间未知或晚于截止日的文献")
            continue
        pages = []
        for page in ctx.pages(x, o.get("pages")):
            length += len(page["text"])
            check(length <= 3000000, "请缩小分析语料范围")
            pages.append(page)
        data = "\n".join(p["text"] for p in pages)

        m = doc["meta"]
        out.append(
            dict(
                id=x,
                title=m["title"],
                text=data,
                pages=pages,
                public_at=m.get("public_at"),
                **{
                    k: m.get("extra", {}).get(k)
                    for k in (
                        "event_id",
                        "source_id",
                        "correction",
                        "retracted",
                        "version",
                    )
                },
            )
        )
    return out


def year_of(d):
    return (interval(d)[0] or [None])[0]


def date_key(d):
    return interval(d)[0] or [10**10, 1, 1]


def time_of(r):
    return (
        r.get("when") or r.get("period") or r.get("public_at") or r.get("reported_at")
    )


def shingles(t, n=5):
    t = re.sub(r"\W+", "", t.casefold())
    return set(t[i : i + n] for i in range(max(1, len(t) - n + 1))) if t else set()


def similarity(a, b):
    return len(a & b) / len(a | b) if a or b else 0


def clusters(ctx, docs, o, w):
    check(len(docs) <= 600, "同源比较最多 600 份")
    sets = [shingles(r["text"], integer(o.get("shingle", 5), 1, 20)) for r in docs]
    threshold = float(o.get("threshold", 0.72))
    check(0 < threshold <= 1)
    graph = nx.Graph()
    graph.add_nodes_from(range(len(docs)))
    for i, j in combinations(range(len(docs)), 2):
        ctx.tick()
        s = similarity(sets[i], sets[j])
        if s >= threshold:
            graph.add_edge(i, j, score=round(s, 5))
    rows = []
    events = set()
    for group in nx.connected_components(graph):
        members = [docs[i] for i in sorted(group)]
        dated = [d for d in members if interval(d.get("public_at"))[0] is not None]
        first = min(dated, key=lambda d: date_key(d["public_at"])) if dated else None
        events.update(d["event_id"] for d in members if d.get("event_id"))
        rows.append(
            dict(
                members=[d["id"] for d in members],
                count=len(members),
                earliest_known=first["id"] if first else None,
                earliest_date=first["public_at"] if first else None,
                edges=[
                    dict(left=docs[i]["id"], right=docs[j]["id"], similarity=e["score"])
                    for i, j, e in graph.subgraph(group).edges(data=True)
                ],
            )
        )
    return table(
        rows,
        f"{len(docs)} 份材料，{len(rows)} 个可能同源组，显式事件编号 {len(events)} 个",
        w
        + [
            "按字符片段 Jaccard 相似度聚类，转载方向与事件总数须另证，最早按已知下界排序"
        ],
    )


def text_analysis(ctx, typ, docs, o, w):
    if typ == "source_clusters":
        return clusters(ctx, docs, o, w)
    counts = Counter()
    pairs = Counter()
    rows = []
    periods = defaultdict(Counter)
    parts = []
    window = integer(o.get("window", 5), 1, 100)
    n = integer(o.get("n", 2), 1, 10)
    limit = integer(o.get("limit", 100), 1, 5000)
    if typ in ("phrase_search", "kwic", "concept_evolution"):
        query = string(o["query"])
    total = 0
    pattern = tokenizer(o)

    def terms(t):
        for match in pattern.finditer(t):
            s = match[0].casefold()
            yield lemma(s) if o.get("lemma") else s

    for d in docs:
        y = year_of(d["public_at"])
        if y is not None and o.get("decades"):
            y = y // 10 * 10
        for p in d["pages"]:
            t = p["text"]
            ctx.tick()
            tokens = list(terms(t))
            total += len(tokens)
            check(total <= 1500000, "请缩小词元范围")
            counts.update(tokens)
            if typ == "ngram":
                pairs.update(
                    tuple(tokens[i : i + n]) for i in range(len(tokens) - n + 1)
                )
            if typ == "cooccurrence":
                check(total * window <= 5000000, "请缩小窗口或语料")
                for i, a in enumerate(tokens):
                    pairs.update(
                        tuple(sorted((a, b)))
                        for b in tokens[i + 1 : i + 1 + window]
                        if a != b
                    )
            if typ in ("phrase_search", "kwic", "concept_evolution"):
                hits = normalize(ctx, dict(text=t, query=query, options=o))["hits"]
                periods[y].update({"tokens": len(tokens), "count": len(hits)})
                for h in hits:
                    a, b = h["start"], h["end"]
                    k = span(p, a, b)
                    if len(rows) < limit:
                        rows.append(
                            dict(
                                anchor=k,
                                left=t[max(0, a - window) : a],
                                match=t[a:b],
                                right=t[b : b + window],
                                year=y,
                            )
                        )
            if typ in ("similar_passages", "duplicate_text", "key_passages"):
                for m in re.finditer(r"[^\r\n]+", t):
                    if m[0].strip():
                        parts.append((m[0], span(p, *m.span())))
    if typ == "word_frequency":
        rows = [
            dict(token=k, count=v, denominator=total, relative=round(v / total, 8))
            for k, v in counts.most_common(limit)
        ]
    elif typ in ("ngram", "cooccurrence"):
        rows = [dict(tokens=list(k), count=v) for k, v in pairs.most_common(limit)]
        if typ == "cooccurrence":
            w.append(LEAD)
    elif typ == "concept_evolution":
        contexts = rows
        rows = [
            dict(
                year=y,
                **v,
                per_million=round(v["count"] * 1e6 / v["tokens"], 4)
                if v["tokens"]
                else None,
                examples=[x for x in contexts if x["year"] == y][:5],
            )
            for y, v in sorted(periods.items(), key=lambda kv: (kv[0] is None, kv[0]))
        ]
        w.append("采用公开日期下界；最早检得不等于起源，变体不表示义项相同")
    elif typ == "key_passages":
        for t, k in parts:
            v = [counts[s] for s in terms(t)]
            if v:
                rows.append(
                    dict(anchor=k, text=t, score=round(sum(v) / len(v) ** 0.5, 5))
                )
        rows = sorted(rows, key=lambda x: -x["score"])[:limit]
    elif typ in ("similar_passages", "duplicate_text"):
        check(len(parts) <= 1200, "请分批比较段落")
        sh = [shingles(t) for t, k in parts]
        for i, j in combinations(range(len(parts)), 2):
            ctx.tick()
            score = (
                similarity(sh[i], sh[j])
                if typ == "similar_passages"
                else int(parts[i][0] == parts[j][0])
            )
            if score >= float(o.get("threshold", 0.8)):
                rows.append(
                    dict(left=parts[i][1], right=parts[j][1], score=round(score, 4))
                )
                if len(rows) == limit:
                    break
        w.append("相似段落可能构成重复证据")
    if o.get("expand"):
        w.append("扩展词仅为候选")
    for r in rows:
        for a in [r] + r.get("examples", []):
            for k in ("anchor", "left", "right"):
                if isinstance(a.get(k), dict):
                    ctx.resolve(a[k])
    return table(rows, f"{len(docs)} 份文献，{total} 个词元，显示 {len(rows)} 行", w)


def active(r, o, strict=False):
    d = time_of(r)
    lo, hi = interval(d)
    if r.get("until"):
        hi = interval(r["until"])[1]
    if "as_of" in o:
        cut = day(o["as_of"])
        if lo is None or lo > cut or (hi and hi < cut):
            return False
    if "start" in o and hi and hi < day(o["start"]):
        return False
    if "end" in o and lo and lo > day(o["end"]):
        return False
    if "predicates" in o and r.get("predicate") not in array(o["predicates"]):
        return False
    return True


def relationships(ctx, typ, rs, o, w):
    g = nx.DiGraph()
    evidence = defaultdict(list)
    for r in rs:
        if r["kind"] == "evidence":
            if r.get("anchor"):
                ctx.resolve(r["anchor"])
            evidence[r.get("target_id")].append(r["id"])
        if r["kind"] == "entity":
            g.add_node(r["id"])
    for r in rs:
        if not active(r, o):
            continue
        a, b = r.get("from_id"), r.get("to_id")
        if a and b:
            if typ == "citation_network" and r.get("predicate") not in o.get(
                "predicates", ["cites", "quotes", "secondary", "引用", "转引"]
            ):
                continue
            if not g.has_edge(a, b):
                g.add_edge(a, b, edges=[])
            g[a][b]["edges"].append(
                dict(
                    id=r["id"],
                    predicate=r.get("predicate"),
                    when=r.get("when"),
                    evidence=evidence[r["id"]] + r.get("evidence_ids", []),
                    links=r["links"],
                )
            )
        elif r["kind"] == "event" and typ == "network":
            for v in r.get("participants", []):
                if isinstance(v, str):
                    g.add_edge(
                        v,
                        r["id"],
                        edges=[
                            dict(
                                id=r["id"],
                                predicate="participant",
                                evidence=evidence[r["id"]],
                            )
                        ],
                    )
    check(len(g) <= 1500, "网络规模超过同步分析限制")
    rows = []
    w.append(LEAD)
    if typ == "shared_sources":
        for n in g:
            if g.in_degree(n) > 1:
                rows.append(dict(source=n, citing=list(g.predecessors(n))))
    elif typ == "related_transactions":
        for a, b, data in g.edges(data=True):
            if any(e["predicate"] in ("transaction", "交易") for e in data["edges"]):
                common = (set(g.predecessors(a)) & set(g.predecessors(b))) - {a, b}
                other = [
                    e
                    for e in data["edges"]
                    if e["predicate"] not in ("transaction", "交易")
                ]
                if common or other:
                    rows.append(
                        dict(
                            from_id=a,
                            to_id=b,
                            shared_nodes=sorted(common),
                            edges=data["edges"],
                        )
                    )
    elif typ == "citation_network":
        for group in nx.strongly_connected_components(g):
            if len(group) > 1 or any(g.has_edge(n, n) for n in group):
                rows.append(
                    dict(
                        cycle_group=sorted(group),
                        edges=[
                            dict(from_id=a, to_id=b, **e)
                            for a, b, e in g.subgraph(group).edges(data=True)
                        ],
                    )
                )
    else:
        ctx.tick()
        projection = g if o.get("directed") else g.to_undirected()
        bc = nx.betweenness_centrality(projection, k=min(len(g), 200) or None, seed=0)
        if len(g) > 200:
            w.append("中介中心性采用 200 个样本节点估计")
        degree = nx.degree_centrality(projection)
        path = []
        if "source" in o or "target" in o:
            a, b = o["source"], o["target"]
            check(a in g and b in g, "路径端点不在图中", "NOT_FOUND")
            if nx.has_path(projection, a, b):
                path = nx.shortest_path(projection, a, b)
            else:
                w.append("端点之间没有路径")
        for i, group in enumerate(nx.weakly_connected_components(g), 1):
            for v in sorted(group):
                rows.append(
                    dict(
                        id=v,
                        component=i,
                        degree=degree[v],
                        betweenness=bc[v],
                        path_index=path.index(v) if v in path else None,
                        outgoing=[dict(to_id=b, **ed) for b, ed in g[v].items()],
                    )
                )
    return table(rows, f"{len(g)} 个节点，{g.number_of_edges()} 对有向连边", w)


def people(ctx, typ, rs, o, w):
    rows = []
    check(len(rs) <= 2000, "两两比较最多 2000 条")
    for a, b in combinations(rs, 2):
        ctx.tick()
        if typ == "alias_candidates":
            names = lambda r: {
                re.sub(r"\W", "", t.casefold())
                for t in [r["title"]] + r.get("aliases", [])
            }
            shared = (names(a) & names(b)) - {""}
            if not shared:
                continue
            indicators = {}
            for k in ("birth", "death", "region", "occupation", "place_id", "type"):
                indicators[k] = (
                    a[k] == b[k]
                    if a.get(k) is not None and b.get(k) is not None
                    else None
                )
            rows.append(
                dict(
                    left=a["id"],
                    right=b["id"],
                    names=sorted(shared),
                    matches=indicators,
                    conflicts=[k for k, x in indicators.items() if x is False],
                )
            )
        else:
            lo, hi = interval(time_of(a))
            u, v = interval(time_of(b))
            if a.get("until"):
                hi = interval(a["until"])[1]
            if b.get("until"):
                v = interval(b["until"])[1]

            def people_ids(row):
                return {
                    x.get("id") or x.get("entity_id") if isinstance(x, dict) else x
                    for x in row.get("participants", [])
                }

            common = people_ids(a) & people_ids(b)
            if a.get("from_id") and a.get("from_id") == b.get("from_id"):
                common.add(a["from_id"])
            if typ == "shared_tenures" and not common:
                continue
            if not all([lo, hi, u, v]):
                w.append("日期不完整的区间已排除")
                continue
            start, end = max(lo, u), min(hi, v)
            if start <= end or o.get("include_disjoint"):
                rows.append(
                    dict(
                        left=a["id"],
                        right=b["id"],
                        overlap=start <= end,
                        lo=start if start <= end else None,
                        hi=end if start <= end else None,
                        common=sorted(common),
                    )
                )
        check(len(rows) <= 50000, "候选过多，请缩小范围")
    return table(rows, f"{len(rows)} 对候选", w + [LEAD])


def temporal(ctx, typ, rs, o, w):
    if typ == "patent_families":
        groups = defaultdict(list)
        rs = [
            r
            for r in rs
            if r.get("category")
            not in ("技术", "论文", "原型", "产品", "商业化", "标准", "失败路线")
            or r.get("patent")
        ]
        for r in rs:
            groups[r.get("family_id") or r.get("priority_id") or r["id"]].append(r)
        return table(
            [
                dict(
                    family_id=k,
                    members=[r["id"] for r in group],
                    publications=[r["title"] for r in group],
                    linked_works=sorted(
                        set(
                            v
                            for r in group
                            for v in r["links"] + r.get("paper_ids", [])
                        )
                    ),
                )
                for k, group in groups.items()
            ],
            f"{len(rs)} 条记录，按标识合并为 {len(groups)} 组",
            w + ["没有族号时使用优先权标识，再缺失则单列"],
        )
    rows = []
    if typ == "ownership_snapshot":
        day(o["as_of"])
    for r in rs:
        if typ == "ownership_snapshot":
            if not active(r, o) or not any(
                k in r for k in ("stake", "voting_rights", "direct_share")
            ):
                continue
            rows.append(
                dict(
                    id=r["id"],
                    holder=r.get("from_id") or r.get("holder"),
                    company=r.get("to_id") or r.get("company") or r["id"],
                    direct_share=r.get("direct_share", r.get("stake")),
                    voting_rights=r.get("voting_rights", r.get("vote")),
                    when=r.get("when"),
                    unit=r.get("unit"),
                )
            )
            continue
        if typ == "corrections" and not (
            r.get("correction")
            or r.get("retracted")
            or r.get("status") in ("disputed", "rejected")
        ):
            continue
        if "as_of" in o and not public(r, o["as_of"]):
            continue
        t = time_of(r)
        if not t:
            w.append("未知日期排在末尾")
        row = {k: v for k, v in r.items() if k not in ("text", "pages")}
        if typ == "provenance":
            row["role"] = r.get("predicate") or r.get("type")
        if typ in ("policy_process", "technology_stages"):
            row["stage"] = r.get("stage", r.get("type"))
        row["date"] = t
        rows.append(row)
    rows.sort(key=lambda r: date_key(r.get("date", r.get("when"))))
    if typ == "ownership_snapshot":
        w.append("仅直接持股与表决权，缺失结束日期视为开放区间，须核实")
    return table(rows, f"{len(rows)} 条，保留原始日期表述", w)


def conflicts(ctx, rs, w):
    groups = defaultdict(list)
    rows = []
    for r in rs:
        k = r.get("issue_id") or r.get("target_id") or r.get("subject_id") or r["title"]
        if r.get("anchor"):
            ctx.resolve(r["anchor"])
        groups[(k, r.get("predicate"))].append(r)
    for (subject, pred), group in groups.items():
        reasons = []
        roles = {r.get("role") for r in group}
        if any("support" in (s or "") for s in roles) and any(
            "refute" in (s or "") for s in roles
        ):
            reasons.append("支持与反驳并存")
        if len({str(r.get("value", r.get("statement"))) for r in group}) > 1:
            reasons.append("陈述或数值存在差异")
        times = [interval(time_of(r)) for r in group if time_of(r)]
        if any(a and b and a > b for a, _ in times for _, b in times):
            reasons.append("日期区间互斥")
        if reasons:
            rows.append(
                dict(
                    subject=subject,
                    predicate=pred,
                    reasons=reasons,
                    members=[r["id"] for r in group],
                    statements=[r.get("statement", r.get("value")) for r in group],
                )
            )
    return table(
        rows,
        f"{len(rows)} 组争议候选",
        w + ["分组依赖同一议题或对象，差异不代表断言为假"],
    )


def decimal(v):
    return format(v, "f") if v is not None else None


def financial(ctx, typ, rs, o, w):
    rows = []
    groups = defaultdict(list)
    if typ == "financial_comparison":
        for r in rs:
            lo, hi = interval(r.get("period"))
            k = (
                r.get("company_id"),
                r.get("name"),
                str(lo),
                str(hi),
                r.get("unit"),
                r.get("currency"),
                r["id"] if not lo or not hi else None,
            )
            groups[k].append(r)
        for n, g in enumerate(groups.values(), 1):
            for r in sorted(g, key=lambda a: date_key(a.get("reported_at"))):
                val = r.get("value")
                f = obj(o.get("factors", {})).get(r["id"])
                row = {
                    k: r.get(k)
                    for k in (
                        "id",
                        "company_id",
                        "name",
                        "period",
                        "reported_at",
                        "basis",
                        "value",
                        "unit",
                        "currency",
                        "stage",
                        "title",
                    )
                }
                row.update(
                    period_group=n,
                    disclosures=len(g),
                    adjustment_factor=f,
                    adjusted=decimal(amount(val) * amount(f))
                    if val is not None and f is not None
                    else None,
                )
                rows.append(row)
        return table(
            rows,
            f"{len(groups)} 组期间，{len(rows)} 次披露，逐条保留，未相加",
            w + ["拆股、重述和会计口径需复核；只按显式因子换算"],
        )
    if typ == "sensitivity":
        for r in rs:
            for name, mult in obj(o["scenarios"]).items():
                v = r.get("value")
                rows.append(
                    dict(
                        id=r["id"],
                        scenario=name,
                        factor=mult,
                        original=v,
                        result=decimal(amount(v) * amount(mult))
                        if v is not None
                        else None,
                        unit=r.get("unit"),
                        currency=r.get("currency"),
                    )
                )
        return table(rows, f"{len(rows)} 个情景值", w)
    by = o.get("group_by", "year")
    check(
        by
        in (
            "year",
            "month",
            "region",
            "source",
            "category",
            "period",
            "domain",
            "occupation",
            "stage",
            "status",
            "type",
        ),
        "不支持的分组",
    )
    for r in rs:
        d = time_of(r)
        lo = interval(d)[0]
        v = (
            lo[0]
            if by == "year" and lo
            else lo[:2]
            if by == "month" and lo
            else d
            if by == "period"
            else r.get(by)
        )
        if by == "month" and d and d.get("precision") in ("year", "approx"):
            v = None
        key = (r.get("name"), r.get("currency"), r.get("unit"), r.get("basis"), str(v))
        groups[key].append((v, r))
    previous = {}

    def sort(item):
        val = item[1][0][0]
        return (
            val is None,
            date_key(val)
            if isinstance(val, dict)
            else val
            if by in ("year", "month")
            else str(val),
        )

    for k, items in sorted(groups.items(), key=sort):
        group = items[0][0]
        g = [r for _, r in items]
        sample = {r["sample_id"] for r in g if r.get("sample_id")}
        nums = [amount(r["value"]) for r in g if r.get("value") is not None]
        s = sum(nums, D(0))
        total = len(g)
        count = len(nums)
        prev, prior = previous.get(k[:-1], (None, set()))
        chronological = by in ("year", "month", "period") and group is not None
        rate = (s - prev) / abs(prev) if prev and count and chronological else None
        shares = []
        hhi = None
        if s > 0 and min(nums) >= 0:
            shares = [
                dict(id=r["id"], share=decimal(amount(r["value"]) / s))
                for r in g
                if r.get("value") is not None
            ]
            hhi = sum((v / s) ** 2 for v in nums)
        if typ == "market_concentration" and not shares:
            w.append("负值或合计非正，无法计算份额")
        row = dict(
            group=group,
            name=k[0],
            currency=k[1],
            unit=k[2],
            basis=k[3],
            count=total,
            denominator=len(rs),
            relative=round(total / len(rs), 8),
            missing=total - count,
            coverage=round(count / total, 8),
            mean=decimal(s / count) if count else None,
            growth=decimal(rate),
            anomaly=abs(rate) > amount(o.get("change_threshold", "0.5"))
            if rate is not None
            else None,
            exits=sorted(prior - sample) if chronological else [],
            hhi=decimal(hhi),
        )
        if typ == "market_concentration":
            row.update(shares=shares, total=decimal(s) if count else None)
        rows.append(row)
        previous[k[:-1]] = (s if count else None, sample)
    return table(
        rows,
        f"{len(rs)} 条记录，{len(rows)} 组",
        w
        + [
            "增长基于相邻已观测组合计，仅适用可加且口径一致的独立样本；退出仅表示下期未见"
        ],
    )


def analyze(ctx, p):
    typ = string(p["type"])
    ids = array(p["record_ids"])
    o = obj(p["options"])
    w = []
    check(typ in TYPES, "分析类型未实现", "UNAVAILABLE")
    check(len(ids) <= 5000 and len(set(ids)) == len(ids), "记录过多或重复")
    for i in ids:
        uid(i)
    if "as_of" in o:
        day(o["as_of"])
    if typ in VARIANTS:
        ks = array(o.get("anchors", [o.get("left"), o.get("right")]))
        if not all(ks) and (ids or o.get("doc_ids")):
            ks = []
            for d in corpus(ctx, ids, o, w):
                for page in d["pages"]:
                    if page["text"]:
                        ks.append(span(page, 0, len(page["text"])))
        check(2 <= len(ks) <= 100 and all(ks), "至少提供两段引文")
        if "as_of" in o:
            check(
                all(
                    public(
                        ctx.call("document.get", doc_id=anchor(k)["doc_id"])["meta"],
                        o["as_of"],
                    )
                    for k in ks
                ),
                "比较引文不满足公开时间限制",
                "DENIED",
            )
        rows = []
        for i in range(1, len(ks)):
            diff = alignment(ctx, anchor(ks[i - 1]), anchor(ks[i]))
            rows.extend(dict(pair=i, **d) for d in diff)
        return table(
            rows,
            f"{len(ks)} 段按输入顺序逐版比较",
            w + ["以段落和字符对齐，翻译语义及异文正误须人工判断"],
        )
    if typ == "source_clusters" and o.get("kind"):
        rs = records(ctx, ids, o)
        if "as_of" in o:
            rs = [r for r in rs if public(r, o["as_of"])]
        for r in rs:
            r["text"] = string(r.get("body", r.get("text")))
        return clusters(ctx, rs, o, w)
    if typ in TEXT or typ == "source_clusters":
        return text_analysis(ctx, typ, corpus(ctx, ids, o, w), o, w)
    if typ in ("corrections", "timeline") and "doc_ids" in o:
        rs = corpus(ctx, ids, o, w)
    else:
        rs = records(ctx, ids, o)
    if typ in DATES:
        return temporal(ctx, typ, rs, o, w)
    if typ in REL:
        return relationships(ctx, typ, rs, o, w)
    if typ in PEOPLE:
        return people(ctx, typ, rs, o, w)
    if typ in NUM:
        return financial(ctx, typ, rs, o, w)
    return conflicts(ctx, rs, w)
