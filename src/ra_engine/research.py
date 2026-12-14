"""Grounded research. No model-authored statement is used as an authoritative quote."""

import re
from collections import Counter

from . import models
from .analysis import shingles, similarity
from .base import Error, anchor, check, day, integer, key, obj, public, span, string
from .language import keywords

MODES = "local open primary historical verify counter cross".split()
NEG = re.compile(
    r"并非|并无|未曾|没有|不实|反对|否认|争议|错误|驳斥|矛盾|质疑|撤回|未能|無法|不支持|反駁|\b(?:not|no|denies|dispute[ds]?|false|refut\w*|against|contradict\w*|retract\w*)\b",
    re.I,
)
POS = re.compile(
    r"支持|证实|确认|证据|表明|證實|\b(?:confirm\w*|support\w*|corroborat\w*)\b", re.I
)


def passage(ctx, k, chars):
    p = ctx.call(
        "document.page", doc_id=k["doc_id"], page=k["page"], text_rev=k["text_rev"]
    )
    check(
        (p["doc_id"], p["page"], p["text_rev"])
        == (k["doc_id"], k["page"], k["text_rev"]),
        "页面版本不符",
        "CONFLICT",
    )
    t = p["text"]
    a, b = k["start"], k["end"]
    check(b <= len(t) and b - a <= 1000, "检索位置超出范围", "CONFLICT")
    a = max(t.rfind("\n", 0, a) + 1, a - chars)
    end = t.find("\n", b)
    b = min(end if end != -1 else len(t), b + chars)
    loc = span(p, a, b)
    r = ctx.resolve(loc)
    check(r["text"] == t[a:b], "原文与引文不符", "CONFLICT")
    return dict(anchor=loc, text=r["text"], label=r["label"], method=p["method"])


def ask(ctx, p):
    q = string(p["question"])
    mode = p["mode"]
    f = dict(obj(p["filters"]))
    o = obj(p["options"])
    check(mode in MODES and len(q) <= 500, "问题过长或模式无效")
    if mode == "historical":
        check("as_of" in f, "历史现场模式需 filters.as_of")
    if "as_of" in f:
        day(f["as_of"])
    if "doc_id" in f:
        from .base import uid

        uid(f["doc_id"])
    if "level" in f:
        check(f["level"] in ("L1", "L2", "L3", "L4"), "隐私级别无效")
    if mode == "open":
        f["level"] = "L1"
    terms = keywords(q, o)
    limit = integer(o.get("limit", 8), 1, 30)
    radius = integer(o.get("context", 180), 1, 1000)
    cap = integer(o.get("per_term", 30), 1, 200)
    w = []
    meta = {}
    counts = {}
    found = {}
    blocked = False
    skipped = 0
    invalid = 0
    for index, word in enumerate(terms):
        ctx.tick(index, len(terms), "检索并核对原文")
        result = ctx.call(
            "search", q=word, mode="exact", filters=f, offset=0, limit=cap
        )
        counts[word] = result["total"]
        if result["total"] > cap:
            w.append("部分关键词仅核验前若干条命中")
        for hit in result["items"]:
            ctx.tick()
            k = anchor(hit["anchor"])
            i = k["doc_id"]
            if i not in meta:
                meta[i] = ctx.call("document.get", doc_id=i)["meta"]
            m = meta[i]
            level = m.get("level")
            if (
                level != "L1"
                or m.get("allow_remote") is not True
                or any(
                    m.get("extra", {}).get(v)
                    for v in (
                        "restricted_derivative",
                        "derived_from",
                        "summary_of",
                        "embedding_of",
                    )
                )
            ):
                blocked = True
            if (
                level not in ("L1", "L2", "L3", "L4")
                or ("doc_id" in f and f["doc_id"] != i)
                or ("lang" in f and f["lang"] != m.get("lang"))
                or ("level" in f and f["level"] != level)
                or not public(m, f.get("as_of"))
            ):
                skipped += 1
                continue
            try:
                x = passage(ctx, k, radius)
            except Error as exc:
                if exc.error["code"] not in ("NOT_FOUND", "CONFLICT"):
                    raise
                invalid += 1
                blocked = True
                continue
            if word.casefold() not in x["text"].casefold():
                invalid += 1
                blocked = True
                continue
            ident = tuple(x["anchor"].values())
            if ident in found:
                continue
            t = x["text"]
            extra = m.get("extra") or {}
            x.update(
                title=m["title"],
                domain=extra.get("domain", "general"),
                primary=extra.get("primary") is True
                or extra.get("source_type") == "primary",
                stance="反向线索"
                if NEG.search(t)
                else "支持线索"
                if POS.search(t)
                else "待核实",
                score=sum(word.casefold() in t.casefold() for word in terms),
            )
            found[ident] = x
            check(len(found) <= 2000, "候选过多，请缩小检索范围")
    if invalid:
        w.append("有引文无法核验，已排除")
    if mode == "historical":
        w.append("仅包含公开日期上界不晚于截止日的资料，公开时间不明者排除")
    if mode in ("verify", "counter"):
        w.append("根据措辞识别正反线索，未判定命题真伪")
    if o.get("expand"):
        w.append("扩展检索包含近义词或变体，不能据此认定语义相同")
    rows = sorted(
        found.values(),
        key=lambda x: (
            mode == "primary" and x["primary"],
            mode == "counter" and x["stance"] == "反向线索",
            x["score"],
        ),
        reverse=True,
    )
    if mode in ("cross", "verify"):
        pos = Counter()
        for x in rows:
            facet = x["domain" if mode == "cross" else "stance"]
            x["rank"] = pos[facet]
            pos[facet] += 1
        rows.sort(key=lambda x: x["rank"])
    chosen = []
    sets = []
    dups = []
    for x in rows:
        ctx.tick()
        sig = shingles(x["text"])
        twin = next(
            (
                i
                for i, s in enumerate(sets)
                if x["stance"] == chosen[i]["stance"] and similarity(sig, s) > 0.82
            ),
            None,
        )
        if twin is not None:
            dups.append(
                dict(
                    doc_id=x["anchor"]["doc_id"],
                    similar_to=chosen[twin]["anchor"]["doc_id"],
                )
            )
            continue
        if len(chosen) < limit:
            chosen.append(x)
            sets.append(sig)
    if dups:
        w.append("相同或高度相似材料已折叠，不作独立佐证")
    if any(x["method"] == "ocr" for x in chosen):
        w.append("含未校核 OCR 原文，应对照影像")
    used = False
    cached = False
    try:
        order, warn, cached = models.select(ctx, q, chosen, mode, o, blocked)
        w.extend(warn)
        if order:
            used = True
            # Preserve counterevidence even when the model omits it.
            chosen = [chosen[i] for i in order] + [
                x for i, x in enumerate(chosen) if i not in order
            ]
    except Error as e:
        if (
            e.error["code"] not in ("DENIED", "UNAVAILABLE")
            or o.get("require_model") is True
            or e.error["details"].get("reason") == "timeout"
        ):
            raise
        w.append(e.error["message"] + "，回退本地检索")
    if o.get("require_model") and not used:
        raise Error("UNAVAILABLE", "未取得可验证的模型结果")
    header = (
        "模型辅助选段，以下为已核验原文，解释待核实。"
        if used
        else "本地检索，未使用生成式 AI。以下原文供核查。"
    )
    if not chosen:
        header += "未找到可核实的相关原文。"
    lines = [header]
    citations = []
    sources = []
    for i, x in enumerate(chosen, 1):
        k = x["anchor"]
        check(ctx.resolve(k)["text"] == x["text"], "回答生成期间引文已变化", "CONFLICT")
        citations.append(k)
        lines.append(
            f"[{i}] {x['stance']} · {x['title']} · 第 {k['page']} 页/单元\n{x['text']}"
        )
        sources.append({k: v for k, v in x.items() if k not in ("score", "rank")})
    coverage = dict(
        keyword_counts=counts,
        documents_matched=len(meta),
        verified_candidates=len(found),
        included=len(chosen),
        excluded=skipped,
        invalid=invalid,
        duplicates=dups,
        sources=sources,
        stance_counts=dict(Counter(x["stance"] for x in chosen)),
        model_used=used,
        cache_hit=cached,
    )
    try:
        models.audit(
            dict(
                event="research",
                mode=mode,
                query_digest=key(q),
                citation_digests=[key(k) for k in citations],
                model_used=used,
                cache_hit=cached,
                invalid=invalid,
            )
        )
    except OSError:
        w.append("无法写入本地审计日志")
    return dict(
        answer="\n\n".join(lines),
        citations=citations,
        warnings=list(dict.fromkeys(w)),
        coverage=coverage,
        support=[x["anchor"] for x in chosen if x["stance"] == "支持线索"],
        counter=[x["anchor"] for x in chosen if x["stance"] == "反向线索"],
        model=o.get("model") if used else "本地检索",
        cost=None if used and o.get("model") == "remote" else "0",
    )
