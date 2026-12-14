"""Search views always carry half-open raw code point offsets."""

from functools import lru_cache
from unicodedata import normalize as unicode_normalize

import regex as re

from .base import array, check, integer, obj, string

TOKEN = re.compile(
    r"\p{Han}|[\p{L}\p{M}&&[^\p{Han}]]+(?:['’-][\p{L}\p{M}&&[^\p{Han}]]+)*|\p{N}+",
    re.V1,
)
PUNCT = str.maketrans("。、“”‘’–—", ".,\"\"''--")
FAMILIES = [
    ["democracy", "democracies", "democratic"],
    ["polity", "polities"],
    ["history", "histories", "historical"],
    ["人權", "人权", "human rights"],
    ["民主", "民權", "民权", "democracy"],
    ["孔子", "孔丘", "Confucius", "Kongzi"],
    ["北京", "Peking", "Beijing"],
    ["臺", "台"],
    ["國", "国"],
    ["裏", "裡", "里"],
]


@lru_cache(2)
def converter(mode):
    from opencc import OpenCC

    return OpenCC(mode)


def view(t, opt, ctx=None):
    mode = opt.get("convert", "none")
    check(mode in ("none", "t2s", "s2t"), "繁简方向无效")
    conv = converter(mode) if mode != "none" else None
    fn = opt.get("form", "NFKC")
    check(fn in ("NFKC", "NFC", "NFD", "NFKD", "none"), "归一化形式错误")
    buf = []
    mapping = []
    for i, m in enumerate(re.finditer(r"\X", t)):
        if ctx and i % 4096 == 0:
            ctx.tick()
        s = m[0] if fn == "none" else unicode_normalize(fn, m[0])
        if opt.get("casefold", True):
            s = s.casefold()
        if opt.get("punctuation", True):
            s = s.translate(PUNCT)
        if conv:
            s = conv.convert(s)
        buf.append(s)
        mapping.extend([[m.start(), m.end()]] * len(s))
    return "".join(buf), mapping


def variants(term, opt):
    keys = [string(term)]
    if not opt.get("expand", False):
        return keys
    t = term.casefold()
    keys.append(t)
    for mode in ("s2t", "t2s"):
        keys.append(converter(mode).convert(term))
    for k, v in obj(opt.get("synonyms", {})).items():
        family = [string(k), *(string(i) for i in array(v))]
        if t in {a.casefold() for a in family}:
            keys.extend(family)
    for family in FAMILIES:
        if any(t == a.casefold() for a in family):
            keys.extend(family)
    if re.fullmatch("[a-z]{3,}", t):
        if t.endswith("ies"):
            keys.append(t[:-3] + "y")
        elif t.endswith("s") and not t.endswith("ss"):
            keys.append(t[:-1])
        else:
            keys.append(
                t[:-1] + "ies" if t.endswith("y") and t[-2] not in "aeiou" else t + "s"
            )
    keys = list(dict.fromkeys(keys))
    check(len(keys) <= 64 and all(len(k) <= 500 for k in keys), "变体数或长度过大")
    return keys


def normalize(ctx, p):
    raw = p["text"]
    opt = obj(p.get("options", {}))
    check(isinstance(raw, str) and len(raw) <= 500000, "单次规范化上限为 50 万码点")
    t, mp = view(raw, opt, ctx)
    tokens = [
        dict(text=m[0], start=mp[m.start()][0], end=mp[m.end() - 1][1])
        for m in tokenizer(opt).finditer(t)
    ]
    hits = []
    terms = variants(p["query"], opt) if "query" in p else []
    for word in terms:
        v, _ = view(word, opt)
        pattern = re.escape(v)
        if re.fullmatch("[a-zA-Z]+", v):
            pattern = r"(?<![a-zA-Z])" + pattern + r"(?![a-zA-Z])"
        for match in re.finditer(pattern, t):
            a, b = mp[match.start()][0], mp[match.end() - 1][1]
            hits.append(dict(start=a, end=b, text=raw[a:b], variant=word))
            check(len(hits) <= 100000, "命中过多，请缩小范围")
    hits = sorted(
        {(x["start"], x["end"]): x for x in reversed(hits)}.values(),
        key=lambda h: h["start"],
    )
    return dict(
        original=raw,
        normalized=t,
        mapping=mp,
        tokens=tokens,
        variants=terms,
        hits=hits,
        warnings=["扩展词是检索线索，不表示概念等同"] if opt.get("expand") else [],
    )


def keywords(q, opt):
    if "keywords" in opt:
        keys = [string(x) for x in array(opt["keywords"])]
    else:
        keys = re.findall(r"[\p{Han}]{2,}|[\p{L}\p{M}]+|\d+", q)
        for phrase in re.findall(r"\p{Han}{3,}", q):
            keys.extend(phrase[j : j + 2] for j in range(len(phrase) - 1))
        keys = [q.strip()] + [
            x
            for x in keys
            if x.lower()
            not in (
                "the",
                "and",
                "who",
                "what",
                "does",
                "was",
                "is",
                "a",
                "of",
                "是否",
                "什么",
                "如何",
                "为何",
                "哪些",
            )
        ]
    check(keys, "未提供有效关键词")
    return list(dict.fromkeys(v for k in keys for v in variants(k, opt)))[
        : integer(opt.get("max_terms", 12), 1, 32)
    ]


def lemma(word):
    """Conservative optional English plural normalization, not a semantic merger."""
    if not re.fullmatch("[a-z]{4,}", word):
        return word
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith(("sses", "ches", "shes", "xes", "zes")):
        return word[:-2]
    if word.endswith("s") and not word.endswith(("ss", "is", "us", "ics", "ous")):
        return word[:-1]
    return word


def tokenizer(opt):
    vocab = array(opt.get("vocabulary", []))
    if not vocab:
        return TOKEN
    check(len(vocab) <= 2000 and all(len(string(x)) <= 100 for x in vocab), "词表过大")
    return re.compile(
        "|".join(re.escape(x) for x in sorted(vocab, key=len, reverse=True))
        + "|"
        + TOKEN.pattern,
        re.V1 | re.I,
    )
