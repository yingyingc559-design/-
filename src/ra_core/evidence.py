"""Provenance, conservative independence counts and human review."""

import json
from collections import Counter, defaultdict

from .api import operation
from .common import (
    boolean,
    canonical,
    choice,
    identifier,
    integer,
    now,
    one,
    page_list,
    require,
    string,
    uid,
)
from .documents import get as document
from .documents import resolve
from .records import lookup, record

RELATIONS = [
    "original",
    "reprint",
    "citation",
    "transcription",
    "common_source",
    "translation",
    "paraphrase",
    "unknown",
]
REFUTATIONS = ("direct_refute", "indirect_refute")


def affected(db, seeds):
    sql = """WITH RECURSIVE impacts(id) AS (
       SELECT value FROM json_each(?)
       UNION SELECT l.src FROM record_links l JOIN impacts i ON l.dst=i.id
       JOIN records r ON r.id=l.src WHERE r.deleted=0 AND l.role IN ('depends_on','links')
    ) SELECT r.* FROM records r JOIN impacts i ON r.id=i.id
    WHERE r.kind='conclusion' AND r.deleted=0 ORDER BY r.id"""
    return list(db.execute(sql, (canonical(seeds),)))


def notify(ctx, key, rev, previous, fields, action):
    attrs = fields["attrs"]
    if previous is None and attrs["role"] not in REFUTATIONS:
        return
    reason = (
        "counterevidence"
        if attrs["role"] in REFUTATIONS and action != "delete"
        else "evidence_changed"
    )
    if action == "delete" or fields["status"] == "rejected":
        reason = "evidence_withdrawn"
    targets = {attrs["target_id"]}
    if previous:
        targets.add(previous["attrs"]["target_id"])
    # Both the old and the new claim may require attention after retargeting.
    targets.update(r["id"] for r in affected(ctx.db, [key, *targets]))
    for target in sorted(targets):
        ctx.db.execute(
            "INSERT INTO review_queue VALUES(?,?,?,?,?,?,NULL,NULL)",
            (uid(), target, key, rev, reason, now()),
        )


@operation("evidence.impact")
def impact(ctx, p):
    row = lookup(ctx.db, p["id"], "evidence", deleted=True)
    seeds = [
        row["id"],
        *(
            r[0]
            for r in ctx.db.execute(
                "SELECT DISTINCT target_id FROM evidence_links WHERE id=?", (row["id"],)
            )
        ),
    ]
    return page_list([record(ctx.db, r) for r in affected(ctx.db, seeds)], p)


@operation("review.list")
def reviews(ctx, p):
    conditions, args = [], []
    if p.get("target_id") is not None:
        conditions.append("target_id=?")
        args.append(identifier(p["target_id"]))
    if not boolean(p.get("include_resolved", False)):
        conditions.append("resolved_at IS NULL")
    rows = ctx.db.execute(
        "SELECT * FROM review_queue WHERE "
        + (" AND ".join(conditions) or "1")
        + " ORDER BY created_at,id",
        args,
    )
    return page_list([dict(r) for r in rows], p)


@operation("review.resolve", write=True)
def complete(ctx, p):
    key = identifier(p["id"])
    require(
        ctx.db.execute(
            "UPDATE review_queue SET resolved_at=?,comment=? WHERE id=? AND resolved_at IS NULL",
            (now(), string(p["comment"]), key),
        ).rowcount
        == 1,
        "复核项不存在或已完成",
        "CONFLICT",
    )
    return {"id": key, "resolved": True}


@operation("evidence.trace")
def trace(ctx, p):
    row = lookup(ctx.db, p["id"], "evidence", deleted=True)
    rev = integer(p.get("rev", row["rev"]))
    a = one(
        ctx.db,
        "SELECT doc_id,page,text_rev,start,end FROM citation_anchors WHERE id=? AND rev=?",
        (row["id"], rev),
    )
    citation = resolve(ctx, dict(a))
    meta = document(ctx, a)["meta"]
    positions = ctx.db.execute(
        """SELECT paragraph,start,end FROM passages WHERE doc_id=? AND page=? AND text_rev=?
     AND end>? AND start<? ORDER BY paragraph""",
        tuple(a),
    )
    history = one(
        ctx.db,
        "SELECT fields,action FROM record_history WHERE id=? AND rev=?",
        (row["id"], rev),
    )
    return {
        "citation": citation,
        "author": meta["author"],
        "edition": meta["edition"],
        "source": meta["source"],
        "paragraphs": [dict(r) for r in positions],
        "fields": json.loads(history["fields"]),
        "rev": rev,
        "action": history["action"],
    }


@operation("source.link", write=True)
def source_link(ctx, p):
    db = ctx.db
    child = identifier(p["doc_id"])
    parent = p.get("parent_id")
    relation = choice(p["relation"], RELATIONS)
    one(db, "SELECT 1 FROM documents WHERE id=?", (child,))
    if parent is not None:
        one(db, "SELECT 1 FROM documents WHERE id=?", (identifier(parent),))
        require(child != parent and relation != "original", "来源关系无效")
    else:
        require(relation in ("original", "unknown"), "此关系需要来源文献")
    key = uid()
    db.execute(
        "INSERT INTO source_dependencies VALUES(?,?,?,?,?)",
        (key, child, parent, relation, now()),
    )
    return {"id": key}


@operation("source.list")
def sources(ctx, p):
    key = identifier(p["doc_id"])
    rows = ctx.db.execute(
        "SELECT * FROM source_dependencies WHERE doc_id=? OR parent_id=? ORDER BY at,id",
        (key, key),
    )
    items = [dict(r) for r in rows]
    if boolean(p.get("include_retracted", False)):
        items.extend(
            dict(r)
            for r in ctx.db.execute(
                "SELECT * FROM source_retractions WHERE doc_id=? OR parent_id=? ORDER BY retracted_at,id",
                (key, key),
            )
        )
    return page_list(items, p)


def group_sources(db, docs):
    # Dependencies through documents without a citation also join the group.
    edges = defaultdict(set)
    confirmed = set()
    uncertain = set()
    for child, parent, relation in db.execute(
        "SELECT doc_id,parent_id,relation FROM source_dependencies"
    ):
        if relation == "original":
            confirmed.add(child)
        elif relation == "unknown":
            uncertain.add(child)
        else:
            edges[child].add(parent)
            edges[parent].add(child)
    seen = set()
    groups = []
    for key in sorted(docs):
        if key in seen:
            continue
        group = set()
        todo = [key]
        while todo:
            current = todo.pop()
            if current not in group:
                group.add(current)
                todo.extend(edges[current] - group)
        seen.update(group)
        known = bool(group & confirmed) and not (group & uncertain)
        groups.append(
            {
                "doc_ids": sorted(group & docs),
                "confirmed": known,
                "origins": sorted(group & confirmed),
            }
        )
    return groups


@operation("evidence.summary")
def summary(ctx, p):
    db = ctx.db
    target = lookup(db, p["target_id"])["id"]
    rows = db.execute(
        """SELECT r.id,r.status,e.role,a.doc_id FROM records r
    JOIN evidence_links e USING(id,rev) JOIN citation_anchors a USING(id,rev)
    WHERE e.target_id=? AND r.deleted=0 ORDER BY r.id""",
        (target,),
    )
    material = [dict(r) for r in rows]
    active = [r for r in material if r["status"] not in ("rejected", "archived")]
    docs = {r["doc_id"] for r in active}
    sources = {
        r[0]
        for r in db.execute(
            "SELECT DISTINCT source FROM asset_sources WHERE doc_id IN (SELECT value FROM json_each(?))",
            (canonical(sorted(docs)),),
        )
    }
    groups = group_sources(db, docs)
    return {
        "evidence": material,
        "roles": dict(Counter(r["role"] for r in active)),
        "document_count": len(docs),
        "source_count": len(sources),
        "same_source_count": sum(len(g["doc_ids"]) - 1 for g in groups),
        "independent_count": sum(g["confirmed"] for g in groups),
        "unconfirmed_count": sum(
            len(g["doc_ids"]) for g in groups if not g["confirmed"]
        ),
        "groups": groups,
    }


@operation("source.unlink", write=True)
def remove_link(ctx, p):
    key = identifier(p["id"])
    row = one(ctx.db, "SELECT * FROM source_dependencies WHERE id=?", (key,))
    ctx.db.execute(
        "INSERT INTO source_retractions VALUES(?,?,?,?,?,?,?)",
        (*tuple(row), string(p["reason"]), now()),
    )
    ctx.db.execute("DELETE FROM source_dependencies WHERE id=?", (key,))
    return {"id": key, "retracted": True}
