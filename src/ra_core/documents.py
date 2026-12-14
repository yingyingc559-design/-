"""Immutable content-addressed files and versioned page text."""

import json
import os
import re
import stat
from pathlib import Path

from .api import operation
from .common import (
    DB_NAME,
    LEVELS,
    Error,
    array,
    asset_rel,
    boolean,
    bounds,
    canonical,
    checksum,
    choice,
    day,
    digest_file,
    file_input,
    historical,
    identifier,
    integer,
    listing,
    matching,
    now,
    obj,
    one,
    page_list,
    require,
    safe_local,
    string,
    sync_dir,
    uid,
)
from .search import index


def reconcile(ctx):
    """Called under BEGIN IMMEDIATE so no live import can be mistaken for debris."""
    pending = safe_local(ctx.root, Path("pending"))
    pending.mkdir(exist_ok=True)
    quarantine = safe_local(ctx.root, Path("quarantine"))
    for f in pending.iterdir():
        if f.is_symlink() or not f.is_file():
            continue
        match = re.fullmatch(r"([a-f0-9]{64})(\.[a-z0-9]{1,12})\.intent", f.name)
        if re.fullmatch(r"[a-f0-9-]{36}\.receipt", f.name):
            if ctx.db.execute(
                "SELECT 1 FROM idempotency_keys WHERE request_id=?", (f.stem,)
            ).fetchone():
                f.unlink(missing_ok=True)
        elif match:
            sha, suffix = match.groups()
            asset = safe_local(ctx.root, asset_rel(sha, suffix))
            if (
                asset.exists()
                and not ctx.db.execute(
                    "SELECT 1 FROM assets WHERE sha256=? AND suffix=?", (sha, suffix)
                ).fetchone()
            ):
                quarantine.mkdir(exist_ok=True)
                asset.rename(quarantine / (uid() + "-" + asset.name))
            f.unlink(missing_ok=True)
        elif re.fullmatch(r"[a-f0-9-]{36}\.part", f.name):
            quarantine.mkdir(exist_ok=True)
            f.rename(quarantine / (uid() + ".part"))


def store(ctx, path, expected):
    folder = safe_local(ctx.root, Path("pending"))
    tmp = folder / (uid() + ".part")
    try:
        with tmp.open("xb") as out:
            sha = digest_file(path, out)
            out.flush()
            os.fsync(out.fileno())
        require(sha == expected, "文件指纹不匹配")
        prior = ctx.db.execute("SELECT * FROM assets WHERE sha256=?", (sha,)).fetchone()
        suffix = prior["suffix"] if prior else path.suffix.lower()
        if not re.fullmatch(r"\.[a-z0-9]{1,12}", suffix):
            suffix = ".bin"
        asset = safe_local(ctx.root, asset_rel(sha, suffix))
        asset.parent.mkdir(parents=True, exist_ok=True)
        if asset.exists():
            require(
                digest_file(asset) == sha, "已存文件损坏，已保留现场", "UNAVAILABLE"
            )
        else:
            marker = safe_local(ctx.root, Path("pending") / (asset.name + ".intent"))
            with marker.open("wb") as out:
                out.flush()
                os.fsync(out.fileno())
            sync_dir(folder)
            os.replace(tmp, asset)
            sync_dir(asset.parent)
            sync_dir(asset.parent.parent)
            ctx.after_commit.append(lambda: marker.unlink(missing_ok=True))
        asset.chmod(stat.S_IREAD)
        if not prior:
            ctx.db.execute(
                "INSERT INTO assets VALUES(?,?,?,?)",
                (sha, suffix, asset.stat().st_size, now()),
            )
        return suffix
    finally:
        tmp.unlink(missing_ok=True)


def validate_meta(m):
    obj(m)
    string(m["title"])
    for k in ("author", "edition", "lang", "source"):
        if m.get(k) is not None:
            string(m[k], True)
    historical(m.get("public_at"))
    level = choice(m.get("level", "L3"), LEVELS)
    remote = boolean(m.get("allow_remote", False))
    require(not remote or level == "L1", "仅明确授权的 L1 资料允许外发", "DENIED")
    extra = obj(m.get("extra", {}))
    for field in ("recorded_at", "published_at", "acquired_at", "verified_at"):
        if field in extra:
            historical(extra[field])
    for k, v in obj(m.get("labels", {})).items():
        require(re.fullmatch("[1-9][0-9]*", k), "印刷页码键无效")
        string(v, True)
    return level, remote, extra


def add_version(db, doc, num, rev, text, method, quality, boxes):
    db.execute(
        "INSERT INTO page_text_versions VALUES(?,?,?,?,?,?,?,?)",
        (doc, num, rev, text, method, quality, canonical(boxes), now()),
    )
    start = 0
    for n, line in enumerate(text.splitlines(True), 1):
        end = start + len(line)
        db.execute(
            "INSERT INTO passages VALUES(?,?,?,?,?,?)", (doc, num, rev, n, start, end)
        )
        start = end
    rowid = one(db, "SELECT rowid FROM pages WHERE doc_id=? AND page=?", (doc, num))[0]
    index(db, rowid, text)


@operation("document.commit", write=True)
def commit(ctx, p):
    db = ctx.db
    path = file_input(p["path"])
    if path.is_relative_to(ctx.root):
        first = path.relative_to(ctx.root).parts[0].casefold()
        require(
            first not in ("assets", "pre_upgrade", "pending", "quarantine")
            and not first.startswith(DB_NAME),
            "禁止将内部存储文件作为新原件导入",
            "DENIED",
        )
    sha = checksum(p["sha256"])
    m = p["meta"]
    level, remote, extra = validate_meta(m)
    pages = array(p["pages"])
    labels = m.get("labels", {})
    seen = set()
    for page in pages:
        num = integer(obj(page)["page"])
        require(num not in seen, "重复物理页码")
        seen.add(num)
        string(page["text"], True)
        choice(page["method"], ("native", "ocr", "manual"))
        q = page.get("quality")
        require(
            q is None or (type(q) in (int, float) and 0 <= q <= 1), "质量值超出范围"
        )
        array(page.get("boxes", []))
    require(all(int(k) in seen for k in labels), "印刷页无对应物理页")
    suffix = store(ctx, path, sha)
    old = db.execute("SELECT * FROM documents WHERE sha256=?", (sha,)).fetchone()
    source = m.get("source")
    if old:
        doc = old["id"]
        strict = max(level, old["level"])
        allowed = bool(old["allow_remote"] and remote)
        rev = old["rev"] + int(strict != old["level"] or allowed != old["allow_remote"])
        db.execute(
            "UPDATE documents SET level=?,allow_remote=?,rev=? WHERE id=?",
            (strict, allowed, rev, doc),
        )
    else:
        doc = uid()
        rev = 1
        work = identifier(extra["work_id"]) if "work_id" in extra else uid()
        db.execute("INSERT OR IGNORE INTO works VALUES(?,?)", (work, m["title"]))
        doc_type = string(extra.get("doc_type", suffix[1:]))
        public = m.get("public_at")
        db.execute(
            "INSERT INTO documents VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                doc,
                work,
                sha,
                m["title"],
                m.get("author"),
                m.get("edition"),
                m.get("lang"),
                source,
                doc_type,
                canonical(public),
                historical(public)[1],
                level,
                remote,
                canonical(extra),
                rev,
                now(),
            ),
        )
        for page in pages:
            num = page["page"]
            db.execute(
                "INSERT INTO pages(doc_id,page,label,text_rev) VALUES(?,?,?,1)",
                (doc, num, labels.get(str(num))),
            )
            add_version(
                db,
                doc,
                num,
                1,
                page["text"],
                page["method"],
                page.get("quality"),
                page.get("boxes", []),
            )
    if not old or old["rev"] != rev:
        db.execute(
            "INSERT INTO privacy_history VALUES(?,?,?,?,?,?,?,?)",
            (
                doc,
                rev,
                old["level"] if old else None,
                old["allow_remote"] if old else None,
                strict if old else level,
                allowed if old else remote,
                "重复导入收紧权限" if old else "初次导入",
                now(),
            ),
        )
    if source:
        db.execute(
            "INSERT OR IGNORE INTO asset_sources VALUES(?,?,?)", (doc, source, now())
        )
    db.execute(
        "INSERT INTO import_batches VALUES(?,?,?,?)",
        (p["request_id"], doc, old is not None, now()),
    )
    return {"doc_id": doc, "duplicate": old is not None, "rev": rev}


def filters(p):
    f = obj(p.get("filters", {}))
    parts, args = [], []
    for k, v in f.items():
        if k in ("lang", "edition", "level", "doc_type", "work_id", "doc_id"):
            if k == "level":
                choice(v, LEVELS)
            if k in ("doc_id", "work_id"):
                identifier(v)
            parts.append(("d.id" if k == "doc_id" else "d." + k) + "=?")
            args.append(string(v))
        elif k in ("author", "title"):
            parts.append("instr(lower(d." + k + "),lower(?))>0")
            args.append(string(v))
        elif k == "source":
            parts.append(
                "EXISTS(SELECT 1 FROM asset_sources s WHERE s.doc_id=d.id AND instr(s.source,?)>0)"
            )
            args.append(string(v))
        elif k in ("date_from", "date_to"):
            parts.append("d.public_hi>=?" if k == "date_from" else "d.public_hi<=?")
            args.append(day(v))
        elif k == "domain":
            parts.append("json_extract(d.extra,'$.domain')=?")
            args.append(string(v))
        elif k == "primary":
            parts.append("coalesce(json_extract(d.extra,'$.primary'),0)=?")
            args.append(boolean(v))
        elif k == "as_of":
            parts.append("d.public_hi IS NOT NULL AND d.public_hi<=?")
            args.append(day(v))
        else:
            raise Error("INVALID", "不支持的文献过滤条件", field=k)
    return " AND ".join(parts) or "1", args


DOCS = """SELECT d.*,a.suffix,(SELECT count(*) FROM pages WHERE doc_id=d.id) page_count
 FROM documents d JOIN assets a USING(sha256) WHERE """


def describe(ctx, row):
    doc = row["id"]
    labels = {
        str(r[0]): r[1]
        for r in ctx.db.execute(
            "SELECT page,label FROM pages WHERE doc_id=? AND label IS NOT NULL", (doc,)
        )
    }
    meta = {
        k: row[k] for k in ("title", "author", "edition", "lang", "source", "level")
    }
    meta.update(
        allow_remote=bool(row["allow_remote"]),
        public_at=json.loads(row["public_at"]),
        extra=json.loads(row["extra"]),
        labels=labels,
    )
    path = safe_local(ctx.root, asset_rel(row["sha256"], row["suffix"]))
    require(path.is_file(), "原始文件缺失", "UNAVAILABLE")
    return {
        "doc_id": doc,
        "meta": meta,
        "path": str(path),
        "sha256": row["sha256"],
        "page_count": row["page_count"],
        "rev": row["rev"],
    }


@operation("document.get")
def get(ctx, p):
    return describe(ctx, one(ctx.db, DOCS + "d.id=?", (identifier(p["doc_id"]),)))


@operation("document.sources")
def sources(ctx, p):
    doc = identifier(p["doc_id"])
    row = one(ctx.db, "SELECT work_id,doc_type FROM documents WHERE id=?", (doc,))
    items = [
        dict(r)
        for r in ctx.db.execute(
            "SELECT source,first_seen FROM asset_sources WHERE doc_id=? ORDER BY first_seen,source",
            (doc,),
        )
    ]
    return dict(**row, items=items)


@operation("document.list")
def docs(ctx, p):
    off, size = bounds(p)
    where, args = filters(p)
    count = ctx.db.execute(
        "SELECT count(*) FROM documents d WHERE " + where, args
    ).fetchone()[0]
    rows = ctx.db.execute(
        DOCS + where + " ORDER BY d.created_at,d.id LIMIT ? OFFSET ?",
        args + [size, off],
    )
    return listing([describe(ctx, row) for row in rows], count, off, size)


@operation("document.page")
def read_page(ctx, p):
    rev = p.get("text_rev")
    if rev is not None:
        integer(rev)
    row = one(
        ctx.db,
        """SELECT v.doc_id,v.page,p.label,v.text,v.text_rev,v.method,v.quality,v.boxes
        FROM pages p JOIN page_text_versions v USING(doc_id,page)
        WHERE p.doc_id=? AND p.page=? AND v.text_rev=coalesce(?,p.text_rev)""",
        (identifier(p["doc_id"]), integer(p["page"]), rev),
    )
    return dict(row) | {"boxes": json.loads(row["boxes"])}


@operation("document.revise", write=True)
def revise(ctx, p):
    doc, num, text = (
        identifier(p["doc_id"]),
        integer(p["page"]),
        string(p["text"], True),
    )
    db = ctx.db
    row = one(
        db,
        "SELECT rowid AS rowid,text_rev FROM pages WHERE doc_id=? AND page=?",
        (doc, num),
    )
    matching(row["text_rev"], p["expected_rev"])
    rev = row["text_rev"] + 1
    db.execute("DELETE FROM page_fts WHERE rowid=?", (row["rowid"],))
    add_version(db, doc, num, rev, text, "manual", None, [])
    db.execute("UPDATE pages SET text_rev=? WHERE rowid=?", (rev, row["rowid"]))
    db.execute("UPDATE documents SET rev=rev+1 WHERE id=?", (doc,))
    return {"doc_id": doc, "page": num, "text_rev": rev}


@operation("citation.resolve")
def resolve(ctx, p):
    start, end = integer(p["start"], 0), integer(p["end"])
    integer(p["text_rev"])
    page = read_page(ctx, p)
    require(start < end <= len(page["text"]), "引文偏移超出原始文本范围")
    source = get(ctx, p)
    anchor = {k: p[k] for k in ("doc_id", "page", "text_rev", "start", "end")}
    return {
        "anchor": anchor,
        "text": page["text"][start:end],
        "title": source["meta"]["title"],
        "label": page["label"],
        "path": source["path"],
        "sha256": source["sha256"],
    }


@operation("citation.save", write=True)
def save_citation(ctx, p):
    a = resolve(ctx, obj(p["anchor"]))["anchor"]
    memo = p.get("memo")
    if memo is not None:
        string(memo, True)
    key = uid()
    ctx.db.execute(
        "INSERT INTO bookmarks VALUES(?,?,?,?,?,?,?,?)",
        (key, a["doc_id"], a["page"], a["text_rev"], a["start"], a["end"], memo, now()),
    )
    return {"id": key, "anchor": a}


@operation("citation.list")
def bookmarks(ctx, p):
    sql = "SELECT * FROM bookmarks"
    params = []
    if "doc_id" in p:
        sql += " WHERE doc_id=?"
        params.append(identifier(p["doc_id"]))
    rows = ctx.db.execute(sql + " ORDER BY created_at,id", params)
    return page_list(
        [
            {
                "id": r["id"],
                "memo": r["memo"],
                "created_at": r["created_at"],
                "anchor": {
                    k: r[k] for k in ("doc_id", "page", "text_rev", "start", "end")
                },
            }
            for r in rows
        ],
        p,
    )


@operation("document.history")
def history(ctx, p):
    doc, num = identifier(p["doc_id"]), integer(p["page"])
    one(ctx.db, "SELECT 1 FROM pages WHERE doc_id=? AND page=?", (doc, num))
    rows = ctx.db.execute(
        """SELECT text_rev,method,quality,length(text) AS characters,created_at
        FROM page_text_versions WHERE doc_id=? AND page=? ORDER BY text_rev DESC""",
        (doc, num),
    )
    return page_list([dict(r) for r in rows], p)


@operation("privacy.update", write=True)
def change_access(ctx, p):
    doc = identifier(p["doc_id"])
    row = one(ctx.db, "SELECT rev,level,allow_remote FROM documents WHERE id=?", (doc,))
    matching(row["rev"], p["expected_rev"])
    level = choice(p["level"], LEVELS)
    allowed = boolean(p["allow_remote"])
    require(not allowed or level == "L1", "仅 L1 可以授权外发", "DENIED")
    rev = row["rev"] + 1
    ctx.db.execute(
        "UPDATE documents SET level=?,allow_remote=?,rev=? WHERE id=?",
        (level, allowed, rev, doc),
    )
    ctx.db.execute(
        "INSERT INTO privacy_history VALUES(?,?,?,?,?,?,?,?)",
        (
            doc,
            rev,
            row["level"],
            row["allow_remote"],
            level,
            allowed,
            string(p["reason"]),
            now(),
        ),
    )
    return {"doc_id": doc, "rev": rev, "level": level, "allow_remote": allowed}


@operation("privacy.history")
def access_history(ctx, p):
    rows = ctx.db.execute(
        "SELECT * FROM privacy_history WHERE doc_id=? ORDER BY rev DESC",
        (identifier(p["doc_id"]),),
    )
    return page_list(
        [
            dict(r)
            | {
                "allow_remote": bool(r["allow_remote"]),
                "previous_allow_remote": None
                if r["previous_allow_remote"] is None
                else bool(r["previous_allow_remote"]),
            }
            for r in rows
        ],
        p,
    )


@operation("document.update_meta", write=True)
def update_meta(ctx, p):
    doc = identifier(p["doc_id"])
    prev = get(ctx, p)
    matching(prev["rev"], p["expected_rev"])
    m = p["meta"]
    level, remote, extra = validate_meta(m)
    require(
        extra.get("work_id") == prev["meta"]["extra"].get("work_id"),
        "不能在编辑书目时变更作品标识",
    )
    labels = m.get("labels", {})
    db = ctx.db
    pages = {r[0] for r in db.execute("SELECT page FROM pages WHERE doc_id=?", (doc,))}
    require(all(int(k) in pages for k in labels), "印刷页无对应物理页")
    change_access(ctx, dict(p, level=level, allow_remote=remote, reason="编辑书目"))
    public = m.get("public_at")
    source = m.get("source")
    db.execute(
        """UPDATE documents SET title=?,author=?,edition=?,lang=?,source=?,public_at=?,
        public_hi=?,extra=?,doc_type=? WHERE id=?""",
        (
            m["title"],
            m.get("author"),
            m.get("edition"),
            m.get("lang"),
            source,
            canonical(public),
            historical(public)[1],
            canonical(extra),
            string(extra.get("doc_type", Path(prev["path"]).suffix[1:])),
            doc,
        ),
    )
    if source:
        db.execute(
            "INSERT OR IGNORE INTO asset_sources VALUES(?,?,?)", (doc, source, now())
        )
    db.execute("UPDATE pages SET label=NULL WHERE doc_id=?", (doc,))
    db.executemany(
        "UPDATE pages SET label=? WHERE doc_id=? AND page=?",
        [(v, doc, int(k)) for k, v in labels.items()],
    )
    return get(ctx, p)
