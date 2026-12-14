"""Rule-based discovery; nothing here creates a record."""

import calendar

import regex as re

from .base import DOMAINS, array, check, span

DATE = re.compile(
    r"(?P<approx>约|約|ca\.\s*)?(?P<bce>公元前|BCE\s*)?(?<!\d)(?P<year>\d{1,4})(?:年(?:(?P<month>\d{1,2})月(?:(?P<day>\d{1,2})[日号號]?)?)?|-(?P<mo>\d{1,2})-(?P<da>\d{1,2})|(?<=\d{4})(?!\d))|(?:康熙|乾隆|光绪|光緒|宣统|宣統|民国|民國|明治|昭和|大正|平成|令和)[元一二三四五六七八九十百〇零\d]+年(?:[正一二三四五六七八九十冬腊\d]+月(?:初?[一二三四五六七八九十廿\d]+日)?)?"
)


def parse_date(m):
    d = dict(raw=m[0], calendar="era", lo=None, hi=None, precision="unknown")
    if not m["year"]:
        return d
    y = int(m["year"])
    y = 1 - y if m["bce"] else y
    month = m["month"] or m["mo"]
    dt = m["day"] or m["da"]
    mo = int(month or 1)
    delta = 2 if m["approx"] else 0
    d["calendar"] = "gregorian"
    if not 1 <= mo <= 12 or dt and not 1 <= int(dt) <= calendar.monthrange(y, mo)[1]:
        return d
    end_month = mo if month else 12
    d.update(
        lo=[y - delta, mo, int(dt or 1)],
        hi=[
            y + delta,
            end_month,
            int(dt or calendar.monthrange(y + delta, end_month)[1]),
        ],
        precision="approx" if delta else "day" if dt else "month" if month else "year",
    )
    if delta and dt:
        for a in (d["lo"], d["hi"]):
            a[2] = min(a[2], calendar.monthrange(*a[:2])[1])
    return d


RULES = {
    "person": r"(?:[赵钱孙李周吴郑王冯陈张刘林徐陳張劉孔孟司马欧黄杨朱胡郭唐][\p{Han}]{1,2}?(?=查阅|任|在|于|於|著|说|致|先生|女士|，|。|与|和|字|号|又名|担任)|\b[A-Z][a-z]+(?: [A-Z][a-z]+){1,3}\b)",
    "organization": r"[\p{Han}A-Za-z]{2,18}(?:有限公司|公司|大学|大學|协会|委員會|学会|学院|研究所)|\b[A-Z][\w& ]{1,36} (?:Ltd|Inc|University|Corporation)\b",
    "place": r"(?<=位于|位於|前往|迁至|遷至|出生于|生於|在)[\p{Han}]{1,7}?(?:省|市|縣|县|州|府|郡|镇|鎮|村)",
    "work": r"《[^《》\n]{1,120}》",
    "reference": r"(?:转引自?|轉引自?|据|參見|参见|引自|见)(?:《[^》\n]+》|[^。\n]{1,60})|10\.\d{4,9}/[\w./-]+|\[\d{1,4}\]|“[^”\n]{1,300}”",
    "claim": r"[^。！？\n]{0,100}(?:声称|表示|宣称|否认|认为|claims?|denies)[^。！？\n]{1,200}",
    "event": DATE,
}


def extract(ctx, p):
    types = array(p["types"]) or list(RULES)
    groups = {
        "entity": ["person", "organization", "place", "work"],
        "date": ["event"],
        "note": ["reference"],
    }
    names = list(dict.fromkeys(x for t in types for x in groups.get(t, [t])))
    check(set(names) <= RULES.keys(), "不支持该提取类型")
    domain = p.get("domain", "general")
    check(domain in DOMAINS)
    candidates = []
    w = ["规则识别候选，须核对身份、历法与上下文；共现不代表关系"]
    for page in ctx.pages(p["doc_id"], array(p["pages"]) or None):
        t = page["text"]
        found = []
        for name in names:
            for m in re.finditer(RULES[name], t):
                text = m[0]
                anchors = [span(page, *m.span())]
                after = t[m.end() : m.end() + 70]
                if name == "event":
                    kind = "event"
                    date = parse_date(m)
                    nearby = t[max(0, m.start() - 18) : m.end() + 24]
                    what = (
                        "letter"
                        if re.search("致|书信|敬启|来函|Dear", nearby)
                        else "tenure"
                        if re.search("任职|任期|担任|就任", nearby)
                        else "date"
                    )
                    attrs = dict(type=what, when=date, participants=[], place_id=None)
                    end_match = re.match(r"\s*(?:至|到|—|–|~)\s*", after)
                    if end_match and date["lo"]:
                        second = DATE.match(after, end_match.end())
                        if second:
                            stop = parse_date(second)
                            if stop["hi"] and stop["hi"] >= date["lo"]:
                                text += after[: second.end()]
                                date.update(raw=text, hi=stop["hi"], precision="range")
                                anchors[0] = span(
                                    page, m.start(), m.end() + second.end()
                                )
                            else:
                                w.append("区间终点待核对")
                    if date["lo"] is None:
                        w.append(f"第 {page['page']} 页日期待考 {text}")
                elif name == "claim":
                    kind = "claim"
                    attrs = dict(statement=text, asserted_by=None)
                elif name == "reference":
                    kind = "note"
                    attrs = dict(
                        type="secondary_quote"
                        if text.startswith(("转引", "轉引"))
                        else "reference",
                        body=text,
                    )
                else:
                    kind = "entity"
                    attrs = dict(type=name, aliases=[])
                    if name == "person":
                        other = re.match(
                            r"(?:，|,)?(?:又名|字|号|別名|别名)([\p{Han}]{1,5})", after
                        )
                        role = re.match(r"(?:担任|任|出任)([^。\n，]{1,20})", after)
                        if other:
                            attrs["aliases"] = [other[1]]
                        if role:
                            attrs["role_candidate"] = role[1]
                        if role or other:
                            anchors.append(
                                span(page, m.end(), m.end() + (role or other).end())
                            )
                fields = dict(
                    title=text, domain=domain, status="pending", links=[], attrs=attrs
                )
                found.append(dict(kind=kind, fields=fields, anchors=anchors))
                check(len(found) + len(candidates) <= 5000, "候选过多，请按页提取")
            ctx.tick()
        for c in sorted(found, key=lambda x: x["anchors"][0]["start"]):
            for k in c["anchors"]:
                r = ctx.resolve(k)
                check(r["text"] == t[k["start"] : k["end"]], "原文校验失败", "CONFLICT")
            candidates.append(c)
    return dict(candidates=candidates, warnings=list(dict.fromkeys(w)))
