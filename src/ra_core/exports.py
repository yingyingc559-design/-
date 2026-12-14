"""Local exports are separate from the sealed set of files in a recovery snapshot."""

import csv

from . import receipts
from .api import operation
from .backup import create, destination, published
from .common import (
    array,
    boolean,
    canonical,
    choice,
    digest_file,
    identifier,
    one,
    require,
)
from .documents import DOCS, describe, resolve
from .evidence import trace
from .records import record


@operation("privacy.check")
def privacy(ctx, p):
    ids = array(p["doc_ids"])
    require(ids, "必须列出所有拟外发文献")
    denied = []
    for key in dict.fromkeys(identifier(k) for k in ids):
        row = one(ctx.db, "SELECT level,allow_remote FROM documents WHERE id=?", (key,))
        if row["level"] != "L1" or not row["allow_remote"]:
            denied.append(key)
    return {"allowed": not denied, "denied": denied}


def authorize(db, scope, p):
    if boolean(p.get("allow_private", False)):
        return
    # Notes, excerpts and graph metadata can disclose private cross-references.
    # Only public metadata is eligible for an unconfirmed export.
    require(
        scope == "documents"
        and db.execute("SELECT 1 FROM documents WHERE level!='L1' LIMIT 1").fetchone()
        is None,
        "含私人资料或研究记录，需本次明确授权",
        "DENIED",
    )


def rows(ctx, scope):
    if scope in ("documents", "all"):
        for row in ctx.db.execute(DOCS + "1 ORDER BY d.id"):
            data = describe(ctx, row)
            data.pop("path")
            data["sources"] = [
                r[0]
                for r in ctx.db.execute(
                    "SELECT source FROM asset_sources WHERE doc_id=? ORDER BY source",
                    (row["id"],),
                )
            ]
            yield "document", row["id"], row["title"], data
    if scope in ("records", "notes", "all"):
        sql = "SELECT * FROM records WHERE deleted=0"
        if scope == "notes":
            sql += " AND kind='note'"
        for row in ctx.db.execute(sql + " ORDER BY id"):
            yield row["kind"], row["id"], row["title"], record(ctx.db, row)
    if scope in ("citations", "all"):
        for r in ctx.db.execute("SELECT * FROM bookmarks ORDER BY id"):
            data = resolve(ctx, dict(r))
            data.pop("path")
            data.update(id=r["id"], memo=r["memo"])
            yield "citation", r["id"], data["title"], data
    if scope in ("evidence", "citations", "all"):
        for r in ctx.db.execute(
            "SELECT id,title FROM records WHERE deleted=0 AND kind='evidence' ORDER BY id"
        ):
            data = trace(ctx, {"id": r["id"]})
            data["citation"].pop("path")
            data["id"] = r["id"]
            if scope == "citations":
                yield (
                    "citation",
                    r["id"],
                    r["title"],
                    data["citation"] | {"evidence_id": r["id"]},
                )
            else:
                yield "evidence_trace", r["id"], r["title"], data


def spreadsheet_cell(s):
    return (
        "'" + s
        if s.lstrip().startswith(("=", "+", "-", "@"))
        or s.startswith(("\t", "\r", "\n"))
        else s
    )


@operation("export.create", write=True)
def export(ctx, p):
    fmt = choice(p["format"], ("json", "csv", "markdown", "archive"))
    scope = choice(
        p.get("scope", "notes" if fmt == "markdown" else "all"),
        ("all", "documents", "notes", "records", "citations", "evidence"),
    )
    require(fmt != "markdown" or scope == "notes", "Markdown 仅用于研究笔记")
    require(fmt != "archive" or scope == "all", "迁移归档必须导出全库")
    authorize(ctx.db, scope, p)
    if fmt == "archive":
        return create(ctx, p)
    target = destination(ctx, p, ".md" if fmt == "markdown" else "." + fmt)
    count = 0
    with published(target) as tmp:
        with tmp.open("w", encoding="utf-8", newline="") as out:
            if fmt == "csv":
                writer = csv.writer(out)
                writer.writerow(["kind", "id", "title", "data_json"])
            elif fmt == "json":
                out.write("[")
            for kind, key, title, data in rows(ctx, scope):
                if fmt == "csv":
                    writer.writerow(
                        [kind, key, spreadsheet_cell(title), canonical(data)]
                    )
                elif fmt == "json":
                    if count:
                        out.write(",\n")
                    out.write(canonical({"kind": kind, "id": key, "data": data}))
                else:
                    body = data["fields"]["attrs"].get("body", "")
                    out.write(f"## {title}\n\n{body}\n\n{key} · rev {data['rev']}\n\n")
                count += 1
            if fmt == "json":
                out.write("]\n")
        sha = digest_file(tmp)
        result = {"path": str(target), "sha256": sha, "count": count}
        receipts.prepare(ctx, result, sha)
    return result
