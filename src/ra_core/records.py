"""Revisioned objects and relational projections for graph, identity and time queries."""

import json
import re

from .api import operation
from .common import (
    DOMAINS,
    KINDS,
    LEVELS,
    ROLES,
    STATUSES,
    Error,
    array,
    bounds,
    canonical,
    choice,
    day,
    historical,
    identifier,
    listing,
    matching,
    now,
    obj,
    one,
    page_list,
    require,
    string,
    uid,
)
from .documents import resolve
from .search import normalize

DATE_FIELDS = [
    "when",
    "until",
    "born",
    "died",
    "start_at",
    "end_at",
    "recorded_at",
    "published_at",
    "public_at",
    "acquired_at",
    "verified_at",
    "valid_from",
    "valid_to",
    "effective_from",
    "effective_to",
    "reported_at",
]
NAME_FIELDS = [
    "aliases",
    "original_names",
    "courtesy_names",
    "art_names",
    "pen_names",
    "religious_names",
    "transliterations",
    "translations",
    "variants",
]
TYPES = [
    "person",
    "organization",
    "place",
    "work",
    "concept",
    "technology",
    "artwork",
    "legal_instrument",
    "case",
    "family",
    "school",
    "industry",
    "product",
]
ORIGINS = [
    "primary_source",
    "quotation",
    "factual_claim",
    "author_view",
    "interpretation",
    "hypothesis",
    "ai_inference",
    "reviewed_conclusion",
]


def lookup(db, id_, kind=None, *, deleted=False):
    row = one(db, "SELECT * FROM records WHERE id=?", (identifier(id_),))
    require(
        (deleted or not row["deleted"])
        and (kind is None or row["kind"] == choice(kind, KINDS)),
        "记录不存在",
        "NOT_FOUND",
    )
    return row


def record(db, row):
    fields = one(
        db,
        "SELECT fields FROM record_history WHERE id=? AND rev=?",
        (row["id"], row["rev"]),
    )[0]
    return {
        "kind": row["kind"],
        "id": row["id"],
        "rev": row["rev"],
        "fields": json.loads(fields),
    }


@operation("record.get")
def get(ctx, p):
    return {"record": record(ctx.db, lookup(ctx.db, p["id"], choice(p["kind"], KINDS)))}


def redirects(db, key):
    row = db.execute(
        "SELECT target_id FROM identity_merges WHERE source_id=? AND undone_at IS NULL",
        (key,),
    ).fetchone()
    root = row[0] if row else key
    members = [
        r[0]
        for r in db.execute(
            "SELECT source_id FROM identity_merges WHERE target_id=? AND undone_at IS NULL ORDER BY source_id",
            (root,),
        )
    ]
    return [root, *members]


def adjacent(db, key):
    members = redirects(db, key)
    ids = set()
    for member in members:
        ids.update(
            r[0]
            for r in db.execute(
                "SELECT dst FROM record_links WHERE src=? UNION SELECT src FROM record_links WHERE dst=?",
                (member, member),
            )
        )
    return sorted({redirects(db, id_)[0] for id_ in ids} - set(members))


@operation("record.related")
def related(ctx, p):
    key = lookup(ctx.db, p["id"])["id"]
    records = []
    for other in adjacent(ctx.db, key):
        r = lookup(ctx.db, other, deleted=True)
        if not r["deleted"]:
            records.append(record(ctx.db, r))
    return page_list(records, p)


@operation("record.list")
def records(ctx, p):
    off, size = bounds(p)
    conditions = [
        "r.deleted=0",
        "NOT EXISTS(SELECT 1 FROM identity_merges m WHERE m.source_id=r.id AND m.undone_at IS NULL)",
    ]
    params = []
    if p.get("kind") is not None:
        conditions.append("r.kind=?")
        params.append(choice(p["kind"], KINDS))
    for key, value in obj(p.get("filters", {})).items():
        if key in ("domain", "status", "entity_type"):
            if key == "domain":
                choice(value, DOMAINS)
            elif key == "status":
                choice(value, STATUSES)
            conditions.append("r." + key + "=?")
            params.append(string(value))
        elif key == "ids":
            require(len(array(value)) <= 200, "最多过滤 200 项")
            conditions.append("r.id IN (SELECT value FROM json_each(?))")
            params.append(canonical([identifier(i) for i in value]))
        elif key == "doc_id":
            conditions.append("""(json_extract(r.attrs,'$.doc_id')=? OR json_extract(r.attrs,'$.anchor.doc_id')=?
            OR EXISTS (SELECT 1 FROM json_each(r.attrs,'$.anchors') a WHERE a.type='object'
            AND json_extract(a.value,'$.doc_id')=?))""")
            params.extend([identifier(value)] * 3)
        elif key == "linked_id":
            conditions.append("r.id IN (SELECT value FROM json_each(?))")
            params.append(canonical(adjacent(ctx.db, identifier(value))))
        elif key == "q":
            conditions.append("""(instr(lower(r.title),lower(?)) OR instr(lower(r.attrs),lower(?)) OR EXISTS
             (SELECT 1 FROM entity_names n WHERE (n.id=r.id OR n.id IN (SELECT source_id FROM identity_merges
             WHERE target_id=r.id AND undone_at IS NULL)) AND instr(n.key,?)))""")
            params.extend([string(value), value, normalize(value)])
        elif key == "when":
            point = day(value)
            conditions.append(
                "EXISTS(SELECT 1 FROM historical_dates t WHERE t.id=r.id AND t.role='when' AND t.lo<=? AND t.hi>=?)"
            )
            params.extend([point, point])
        else:
            raise Error("INVALID", "不支持的记录过滤条件", field=key)
    where = " FROM records r WHERE " + " AND ".join(conditions)
    total = ctx.db.execute("SELECT count(*)" + where, params).fetchone()[0]
    rows = ctx.db.execute(
        "SELECT r.*" + where + " ORDER BY r.updated_at,r.id LIMIT ? OFFSET ?",
        params + [size, off],
    )
    return listing([record(ctx.db, r) for r in rows], total, off, size)


def references(kind, attrs, links):
    for i, key in enumerate(links):
        yield "links", i, identifier(key)
    scalar = {
        "relation": ["from_id", "to_id"],
        "event": ["place_id"],
        "evidence": ["target_id"],
    }.get(kind, [])
    for role in scalar:
        if attrs.get(role) is not None:
            yield role, 0, identifier(attrs[role])
    if kind == "event":
        for i, value in enumerate(array(attrs.get("participants", []))):
            if isinstance(value, dict):
                if "role" in value:
                    string(value["role"])
                value = value.get("id", value.get("entity_id"))
            yield "participants", i, identifier(value)
    if kind == "claim":
        by = attrs.get("asserted_by")
        if isinstance(by, str) and re.fullmatch("[0-9a-f-]{36}", by):
            yield "asserted_by", 0, identifier(by)
    for i, target in enumerate(array(attrs.get("depends_on", []))):
        yield "depends_on", i, identifier(target)


def validate_fields(ctx, kind, fields):
    fields = dict(obj(fields))
    string(fields["title"])
    choice(fields.setdefault("domain", "general"), DOMAINS)
    choice(fields.setdefault("status", "pending"), STATUSES)
    links = array(fields.setdefault("links", []))
    attrs = obj(fields.setdefault("attrs", {}))
    if "level" in attrs:
        choice(attrs["level"], LEVELS)
    if "origin" in attrs:
        choice(attrs["origin"], ORIGINS)
        require(
            attrs["origin"] != "reviewed_conclusion" or kind == "conclusion",
            "审核结论必须单独建档",
        )
    if kind == "entity":
        if attrs.get("type") is not None:
            string(attrs["type"])
        for name in array(attrs.get("aliases", [])):
            string(name)
        for authority, value in obj(attrs.get("identifiers", {})).items():
            string(authority)
            string(value)
    elif kind == "relation":
        identifier(attrs["from_id"])
        identifier(attrs["to_id"])
        string(attrs["predicate"])
    elif kind == "evidence":
        identifier(attrs["target_id"])
        choice(attrs["role"], ROLES)
        resolve(ctx, obj(attrs["anchor"]))
    elif kind == "metric":
        string(attrs["name"])
        if attrs.get("value") is not None:
            require(
                re.fullmatch(r"[+-]?\d+(?:\.\d+)?", string(attrs["value"]), re.ASCII),
                "精确数值须为十进制字符串",
            )
        for k in ("unit", "currency", "basis"):
            if attrs.get(k) is not None:
                string(attrs[k], True)
        if isinstance(attrs.get("period"), dict):
            historical(attrs["period"])
        elif attrs.get("period") is not None:
            string(attrs["period"])
    elif kind == "note" and "body" in attrs:
        string(attrs["body"], True)
    elif kind == "claim" and "statement" in attrs:
        string(attrs["statement"])
    for role, _, dst in references(kind, attrs, links):
        lookup(ctx.db, dst)
    return fields


def project(db, key, kind, rev, fields):
    attrs = fields["attrs"]
    for table, col in [
        ("entity_names", "id"),
        ("entity_identifiers", "id"),
        ("historical_dates", "id"),
        ("record_links", "src"),
    ]:
        db.execute(f"DELETE FROM {table} WHERE {col}=?", (key,))
    for role, i, dst in references(kind, attrs, fields["links"]):
        db.execute("INSERT INTO record_links VALUES(?,?,?,?)", (key, dst, role, i))
    for field in DATE_FIELDS:
        if attrs.get(field) is not None:
            lo, hi = historical(attrs[field])
            db.execute(
                "INSERT INTO historical_dates VALUES(?,?,?,?,?)",
                (key, field, canonical(attrs[field]), lo, hi),
            )
    if kind == "entity":
        names = [("title", fields["title"])]
        for role in NAME_FIELDS:
            values = attrs.get(role, [])
            for name in values if isinstance(values, list) else [values]:
                if isinstance(name, str):
                    names.append((role, string(name)))
        db.executemany(
            "INSERT OR IGNORE INTO entity_names VALUES(?,?,?,?)",
            [(key, name, normalize(name), role) for role, name in names],
        )
        db.executemany(
            "INSERT INTO entity_identifiers VALUES(?,?,?)",
            [(key, k, v) for k, v in attrs.get("identifiers", {}).items()],
        )
    if kind == "metric":
        db.execute(
            "INSERT INTO metric_observations VALUES(?,?,?,?,?,?,?,?,?)",
            (
                key,
                rev,
                attrs["name"],
                attrs.get("value"),
                attrs.get("unit"),
                attrs.get("currency"),
                canonical(attrs.get("period")),
                canonical(attrs.get("reported_at")),
                attrs.get("basis"),
            ),
        )
    if kind == "evidence":
        a = attrs["anchor"]
        db.execute(
            "INSERT INTO citation_anchors VALUES(?,?,?,?,?,?,?)",
            (key, rev, a["doc_id"], a["page"], a["text_rev"], a["start"], a["end"]),
        )
        db.execute(
            "INSERT INTO evidence_links VALUES(?,?,?,?)",
            (key, rev, attrs["target_id"], attrs["role"]),
        )


def write_record(ctx, p, action):
    from .evidence import notify

    db = ctx.db
    kind = choice(p["kind"], KINDS)
    key = p["id"]
    previous = None
    if key is None:
        require(
            action == "save" and p["expected_rev"] is None,
            "新建记录需要空 id 和 expected_rev",
        )
        key = uid()
        rev = 1
    else:
        current = lookup(db, key, kind, deleted=action == "restore")
        require(
            bool(current["deleted"]) == (action == "restore"),
            "记录状态冲突",
            "CONFLICT",
        )
        matching(current["rev"], p["expected_rev"])
        previous = record(db, current)["fields"]
        rev = current["rev"] + 1
        if kind == "entity":
            members = redirects(db, key)
            require(
                key == members[0] and (len(members) == 1 or action == "save"),
                "请先撤销身份合并",
                "CONFLICT",
            )
            if len(members) > 1:
                require(
                    obj(p["fields"])["attrs"].get("type") == current["entity_type"],
                    "合并期间禁止更改类型",
                    "CONFLICT",
                )
    fields = validate_fields(ctx, kind, p["fields"] if action == "save" else previous)
    at = now()
    attrs = fields["attrs"]
    entity_type = attrs.get("type") if kind == "entity" else None
    db.execute(
        """INSERT INTO records VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
    title=excluded.title,domain=excluded.domain,status=excluded.status,entity_type=excluded.entity_type,
    attrs=excluded.attrs,rev=excluded.rev,deleted=excluded.deleted,updated_at=excluded.updated_at""",
        (
            key,
            kind,
            fields["title"],
            fields["domain"],
            fields["status"],
            entity_type,
            canonical(attrs),
            rev,
            action == "delete",
            at,
        ),
    )
    db.execute(
        "INSERT INTO record_history VALUES(?,?,?,?,?,?)",
        (key, rev, fields["status"], canonical(fields), action, at),
    )
    project(db, key, kind, rev, fields)
    if kind == "evidence":
        notify(ctx, key, rev, previous, fields, action)
    return {"record": {"kind": kind, "id": key, "rev": rev, "fields": fields}}


@operation("record.save", write=True)
def save(ctx, p):
    return write_record(ctx, p, "save")


@operation("record.delete", write=True)
def delete(ctx, p):
    return write_record(ctx, p, "delete")


@operation("record.restore", write=True)
def restore(ctx, p):
    return write_record(ctx, p, "restore")


@operation("record.history")
def history(ctx, p):
    row = lookup(ctx.db, p["id"], deleted=True)
    items = []
    for r in ctx.db.execute(
        "SELECT * FROM record_history WHERE id=? ORDER BY rev DESC", (row["id"],)
    ):
        items.append(
            {
                "record": {
                    "kind": row["kind"],
                    "id": row["id"],
                    "rev": r["rev"],
                    "fields": json.loads(r["fields"]),
                },
                "action": r["action"],
                "at": r["at"],
            }
        )
    return page_list(items, p)


@operation("identity.candidates")
def candidates(ctx, p):
    db = ctx.db
    row = lookup(db, p["id"], "entity")
    rows = db.execute(
        """SELECT r.* FROM records r WHERE r.kind='entity' AND r.deleted=0
     AND r.entity_type IS ? AND (r.id IN (SELECT n.id FROM entity_names n JOIN entity_names own USING(key)
     WHERE own.id=?) OR r.id IN (SELECT a.id FROM entity_identifiers a JOIN entity_identifiers own
     USING(authority,identifier) WHERE own.id=?)) ORDER BY r.title,r.id""",
        (row["entity_type"], row["id"], row["id"]),
    )
    members = redirects(db, row["id"])
    return page_list([record(db, r) for r in rows if r["id"] not in members], p)


@operation("identity.merge", write=True)
def merge(ctx, p):
    db = ctx.db
    a, b = [lookup(db, p[role + "_id"], "entity") for role in ("source", "target")]
    matching(a["rev"], p["source_rev"])
    matching(b["rev"], p["target_rev"])
    require(
        a["id"] != b["id"] and a["entity_type"] == b["entity_type"],
        "不能合并自身或不同类型",
    )
    require(
        redirects(db, a["id"]) == [a["id"]] and redirects(db, b["id"])[0] == b["id"],
        "不允许嵌套合并",
        "CONFLICT",
    )
    mid = uid()
    db.execute(
        "INSERT INTO identity_merges VALUES(?,?,?,?,?,?,?,NULL)",
        (mid, a["id"], b["id"], a["rev"], b["rev"], string(p["reason"]), now()),
    )
    return {"merge_id": mid, "canonical_id": b["id"]}


@operation("identity.undo", write=True)
def undo(ctx, p):
    mid = identifier(p["merge_id"])
    require(
        ctx.db.execute(
            "UPDATE identity_merges SET undone_at=? WHERE id=? AND undone_at IS NULL",
            (now(), mid),
        ).rowcount
        == 1,
        "合并不存在或已撤销",
        "CONFLICT",
    )
    return {"merge_id": mid, "undone": True}


@operation("identity.resolve")
def identity(ctx, p):
    key = lookup(ctx.db, p["id"], "entity")["id"]
    ids = redirects(ctx.db, key)
    audit = ctx.db.execute(
        "SELECT * FROM identity_merges WHERE source_id=? OR target_id=? ORDER BY created_at",
        (key, key),
    )
    return {"canonical_id": ids[0], "members": ids, "history": [dict(r) for r in audit]}


@operation("record.identify")
def identify(ctx, p):
    return {"record": record(ctx.db, lookup(ctx.db, p["id"]))}
