"""Index each page as distinct Unicode code points and adjacent pairs."""

import heapq
import itertools
import unicodedata
from functools import lru_cache
from importlib.resources import files

from .api import operation
from .common import array, boolean, bounds, choice, listing, page_list, require, string


@lru_cache(maxsize=1)
def conversion():
    # Character mappings only. Never change the stored page or invent offsets.
    rows = (
        files("opencc")
        .joinpath("dictionary", "TSCharacters.txt")
        .read_text(encoding="utf8")
        .splitlines()
    )
    return {
        s[0]: s.split("\t")[1].split()[0] for s in rows if "\t" in s and s[1] == "\t"
    }


@lru_cache(maxsize=32768)
def folded(ch):
    return "".join(
        conversion().get(c, c) for c in unicodedata.normalize("NFKC", ch).casefold()
    )


def normalize(text):
    return "".join(map(folded, text))


def grams(text):
    yield from (f"u{ord(c):x}" for c in text)
    yield from pairs(text)


def pairs(text):
    return (f"b{ord(a):x}x{ord(b):x}" for a, b in itertools.pairwise(text))


def index(db, rowid, text):
    tokens = " ".join(dict.fromkeys(grams(normalize(text))))
    db.execute("INSERT INTO page_fts(rowid,grams) VALUES(?,?)", (rowid, tokens))


@operation("dictionary.set", write=True)
def dictionary(ctx, p):
    term = normalize(string(p["term"]))
    variants = {normalize(string(t)) for t in array(p["variants"])} - {term}
    require(len(variants) <= 128, "词典变体过多")
    ctx.db.execute("DELETE FROM dictionary WHERE term=?", (term,))
    ctx.db.executemany(
        "INSERT INTO dictionary VALUES(?,?)", [(term, t) for t in sorted(variants)]
    )
    return {"term": term, "variants": sorted(variants)}


@operation("dictionary.list")
def words(ctx, p):
    return page_list(
        [
            dict(r)
            for r in ctx.db.execute("SELECT * FROM dictionary ORDER BY term,variant")
        ],
        p,
    )


@operation("search.rebuild", write=True)
def rebuild(ctx, p):
    db = ctx.db
    db.execute("DELETE FROM page_fts")
    count = 0
    for rowid, text in db.execute(
        "SELECT p.row_id,v.text FROM pages p JOIN page_text_versions v USING(doc_id,page,text_rev)"
    ):
        index(db, rowid, text)
        count += 1
    db.execute("INSERT INTO page_fts(page_fts) VALUES('integrity-check')")
    return {"indexed": count}


def alternatives(db, term, p):
    key = normalize(term)
    values = {key}
    if boolean(p.get("dictionary", True)):
        for base, variant in db.execute(
            """SELECT term,variant FROM dictionary
            WHERE term=? OR term IN (SELECT term FROM dictionary WHERE variant=?)""",
            (key, key),
        ):
            values.update([base, variant])
    if boolean(p.get("aliases", False)):
        values.update(
            r[0]
            for r in db.execute(
                """SELECT DISTINCT n.key FROM entity_names n
            JOIN records r ON n.id=r.id JOIN entity_names other ON other.id=n.id
            WHERE other.key=? AND r.deleted=0""",
                (key,),
            )
        )
    return sorted(values)


def expression(term):
    if len(term) == 1:
        return next(grams(term))
    # Cap query complexity. Candidate pages are always verified in full.
    tokens = list(dict.fromkeys(pairs(term)))
    if len(tokens) > 16:
        tokens = [tokens[i * (len(tokens) - 1) // 15] for i in range(16)]
    return "(" + " AND ".join(tokens) + ")"


def occurrences(text, groups, mode):
    matches = set()
    count = 0
    for group in groups:
        found = False
        for term in group:
            start = text.find(term)
            while start >= 0:
                found = True
                matches.add((start, start + len(term)))
                start = text.find(term, start + 1)
        if found:
            count += 1
        elif mode == "all":
            return 0, set()
    return count, matches


def spans(raw, groups, excluded, mode):
    if mode == "exact":
        if any(t in raw for t in excluded):
            return 0, set()
        return occurrences(raw, groups, mode)
    text = normalize(raw)
    if any(t in text for t in excluded):
        return 0, set()
    count, hits = occurrences(text, groups, mode)
    if hits and len(text) != len(raw):
        # A single original code point may casefold into several code points.
        positions = [i for i, ch in enumerate(raw) for _ in folded(ch)]
        hits = {(positions[a], positions[b - 1] + 1) for a, b in hits}
    return count, hits


@operation("search")
def search(ctx, p):
    from .documents import filters

    off, size = bounds(p)
    where, args = filters(p)
    q = string(p["q"])
    mode = choice(p.get("mode", "exact"), ("exact", "all", "any"))
    order = choice(p.get("sort", "relevance"), ("relevance", "time", "source"))
    excluded = [string(t) for t in array(p.get("exclude", []))]
    if mode == "exact":
        groups = [[q]]
    else:
        require(len(q.split()) <= 32, "最多 32 个检索词")
        groups = [alternatives(ctx.db, t, p) for t in dict.fromkeys(q.split())]
        excluded = list(map(normalize, excluded))
    require(sum(map(len, groups)) <= 256, "扩展检索词过多")
    join = " OR " if mode == "any" else " AND "
    query = join.join(
        "("
        + " OR ".join(expression(normalize(t) if mode == "exact" else t) for t in group)
        + ")"
        for group in groups
    )
    sql = (
        """SELECT d.id,d.title,d.source,d.public_hi,p.page,p.label,p.text_rev,v.text
      FROM page_fts f JOIN pages p ON p.row_id=f.rowid
      JOIN page_text_versions v USING(doc_id,page,text_rev)
      JOIN documents d ON d.id=p.doc_id WHERE page_fts MATCH ? AND """
        + where
    )
    total = 0

    def results():
        nonlocal total
        for row in ctx.db.execute(sql, [query, *args]):
            raw = row["text"]
            count, hits = spans(raw, groups, excluded, mode)
            total += len(hits)
            if order == "time":
                rank = (row["public_hi"] is None, row["public_hi"])
            elif order == "source":
                rank = (row["source"] is None, row["source"])
            else:
                rank = (-count, -len(hits))
            for a, b in hits:
                anchor = {
                    "doc_id": row["id"],
                    "page": row["page"],
                    "text_rev": row["text_rev"],
                    "start": a,
                    "end": b,
                }
                key = rank + (row["id"], row["page"], a, b)
                yield (
                    key,
                    dict(
                        **anchor,
                        title=row["title"],
                        label=row["label"],
                        snippet=raw[max(0, a - 40) : b + 40],
                        anchor=anchor,
                    ),
                )

    best = heapq.nsmallest(off + size, results(), key=lambda x: x[0])
    return listing([r for _, r in best[off:]], total, off, size)


@operation("search.cross_page")
def cross_page(ctx, p):
    """Carry only the last len(q)-1 code points and their physical locations."""
    from .documents import filters

    off, limit = bounds(p)
    phrase = string(p["q"])
    require(len(phrase) >= 2, "跨页短语至少两个字")
    keep = len(phrase) - 1
    where, params = filters(p)
    rows = ctx.db.execute(
        """SELECT d.id,d.title,p.page,p.text_rev,v.text FROM documents d
        JOIN pages p ON d.id=p.doc_id JOIN page_text_versions v USING(doc_id,page,text_rev)
        WHERE """
        + where
        + " ORDER BY d.id,p.page",
        params,
    )
    prior = None
    suffix = ""
    positions = []
    items = []
    total = 0
    for doc, title, page, rev, text in rows:
        if prior != (doc, page - 1):
            suffix, positions = "", []
        prior = (doc, page)
        window = suffix + text[:keep]
        i = window.find(phrase)
        while 0 <= i < len(suffix):
            if off <= total < off + limit:
                anchors = []
                for num, version, j in positions[i:]:
                    if anchors and anchors[-1]["page"] == num:
                        anchors[-1]["end"] = j + 1
                    else:
                        anchors.append(
                            {
                                "doc_id": doc,
                                "page": num,
                                "text_rev": version,
                                "start": j,
                                "end": j + 1,
                            }
                        )
                anchors.append(
                    {
                        "doc_id": doc,
                        "page": page,
                        "text_rev": rev,
                        "start": 0,
                        "end": i + len(phrase) - len(suffix),
                    }
                )
                items.append(
                    {"doc_id": doc, "title": title, "text": phrase, "anchors": anchors}
                )
            total += 1
            i = window.find(phrase, i + 1)
        suffix = (suffix + text[-keep:])[-keep:]
        positions = (
            positions
            + [(page, rev, j) for j in range(max(0, len(text) - keep), len(text))]
        )[-keep:]
    return listing(items, total, off, limit)
