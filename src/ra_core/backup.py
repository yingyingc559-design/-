"""A complete snapshot includes only the database and its referenced assets."""

import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import zipfile
import zlib
from contextlib import closing, contextmanager
from functools import lru_cache
from pathlib import Path

from . import database, receipts
from .api import operation
from .common import (
    CONTRACT,
    DB_NAME,
    VERSION,
    Error,
    asset_rel,
    canonical,
    checksum,
    digest_file,
    file_input,
    identifier,
    integer,
    now,
    obj,
    outside,
    require,
    safe_local,
    string,
    sync_dir,
)
from .search import grams, normalize

MANIFEST = "manifest.json"
MAX_MANIFEST = 32 * 1024**2
ASSET_PATTERN = r"assets/[0-9a-f]{2}/[0-9a-f]{64}\.[a-z0-9]{1,12}"


def inventory(db):
    items = {}
    for sha, suffix, size in db.execute("SELECT sha256,suffix,size FROM assets"):
        name = asset_rel(sha, suffix).as_posix()
        items[name] = {"sha256": sha, "size": size}
    return items


def audit_files(root, items):
    issues = []
    for name, entry in items.items():
        try:
            path = safe_local(root, Path(name))
            if not path.is_file():
                issues.append("缺失 " + name)
            elif (
                path.stat().st_size != entry["size"]
                or digest_file(path) != entry["sha256"]
            ):
                issues.append("指纹不符 " + name)
        except (Error, OSError):
            issues.append("无法验证 " + name)
    return issues


def check_index(db):
    actual = db.execute("SELECT count(*) FROM page_fts").fetchone()[0]
    require(
        actual == db.execute("SELECT count(*) FROM pages").fetchone()[0],
        "全文索引数量不符",
        "UNAVAILABLE",
    )
    for text, tokens in db.execute("""SELECT v.text,f.grams FROM pages p
       JOIN page_text_versions v USING(doc_id,page,text_rev) LEFT JOIN page_fts f ON f.rowid=p.row_id"""):
        require(
            tokens == " ".join(dict.fromkeys(grams(normalize(text)))),
            "全文索引内容不符",
            "UNAVAILABLE",
        )


@operation("system.integrity")
def integrity(ctx, p):
    problems = []
    try:
        database.check(ctx.db)
        check_index(ctx.db)
        problems.extend(audit_files(ctx.root, inventory(ctx.db)))
    except Error as e:
        problems.append(str(e))
    except sqlite3.Error:
        problems.append("数据库检查失败")
    isolated = safe_local(ctx.root, Path("quarantine"))
    return {
        "valid": not problems,
        "issues": problems,
        "quarantined": sorted(f.name for f in isolated.iterdir())
        if isolated.is_dir()
        else [],
    }


@contextmanager
def published(target):
    """Write privately, flush and publish exclusively, never truncate a destination."""
    require(
        not target.exists() and not target.is_symlink(), "目标文件已存在", "CONFLICT"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=target.parent, prefix=".ra-", suffix=".part")
    os.close(fd)
    tmp = Path(name)
    try:
        yield tmp
        with tmp.open("r+b") as file:
            os.fsync(file.fileno())
        if os.name == "nt":
            tmp.rename(target)
        else:
            os.link(tmp, target)
        sync_dir(target.parent)
    finally:
        tmp.unlink(missing_ok=True)


def destination(ctx, p, extension):
    path = Path(string(p["dest"])).absolute()
    require(not path.is_symlink(), "禁止符号链接目标", "DENIED")
    if path.is_dir() or (extension == ".zip" and path.suffix.lower() != ".zip"):
        path = path / ("atlas-" + identifier(p["request_id"]) + extension)
    require(path.suffix.lower() == extension, "目标文件后缀不符")
    return outside(ctx.root, path.resolve())


def pack(ctx, tmp):
    # Core holds BEGIN IMMEDIATE. The separate read connection therefore sees
    # exactly the committed asset list and avoids backing up its own writer.
    with tempfile.TemporaryDirectory(dir=tmp.parent) as scratch:
        snapshot = Path(scratch) / DB_NAME
        with closing(database.connect(ctx.root / DB_NAME, readonly=True)) as reader:
            database.snapshot(reader, snapshot)
        with closing(database.connect(snapshot, readonly=True)) as copy:
            check_index(copy)
            files = inventory(copy)
        files[DB_NAME] = {
            "sha256": digest_file(snapshot),
            "size": snapshot.stat().st_size,
        }
        manifest = {
            "contract": CONTRACT,
            "version": VERSION,
            "schema": database.LATEST,
            "created_at": now(),
            "files": files,
        }
        data = canonical(manifest).encode()
        require(len(data) <= MAX_MANIFEST, "备份清单过大", "UNAVAILABLE")
        with zipfile.ZipFile(
            tmp, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True
        ) as archive:
            for name, spec in files.items():
                path = snapshot if name == DB_NAME else safe_local(ctx.root, Path(name))
                require(
                    path.is_file() and path.stat().st_size == spec["size"],
                    "待备份文件缺失或已改变",
                    "UNAVAILABLE",
                )
                with archive.open(name, "w", force_zip64=True) as out:
                    require(
                        digest_file(path, out) == spec["sha256"],
                        "待备份文件指纹不符",
                        "UNAVAILABLE",
                    )
            archive.writestr(MANIFEST, data)


@operation("backup.create", write=True)
def create(ctx, p):
    target = destination(ctx, p, ".zip")
    with published(target) as tmp:
        pack(ctx, tmp)
        sha = digest_file(tmp)
        ctx.db.execute(
            "INSERT INTO backup_history VALUES(?,?,?,?)",
            (p["request_id"], "create", sha, now()),
        )
        result = {"archive": str(target), "sha256": sha}
        receipts.prepare(ctx, result, sha)
    return result


def schema_signature(db):
    return tuple(
        tuple(r)
        for r in db.execute(
            "SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name"
        )
    ), tuple(
        tuple(r)
        for r in db.execute(
            "SELECT version,sha256 FROM schema_migrations ORDER BY version"
        )
    )


@lru_cache(maxsize=8)
def expected_schema(version):
    with closing(sqlite3.connect(":memory:")) as ref:
        database.apply(ref, 0, version)
        return schema_signature(ref)


def validate_db(path, version, files):
    with closing(database.connect(path, readonly=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        require(
            db.execute("PRAGMA user_version").fetchone()[0] == version, "备份版本不符"
        )
        require(schema_signature(db) == expected_schema(version), "备份数据库结构不符")
        database.check(db)
        check_index(db)
        require(inventory(db) == files, "备份文件清单与数据库不一致")
        require(
            not db.execute(
                "SELECT 1 FROM citation_anchors a JOIN page_text_versions v USING(doc_id,page,text_rev) WHERE a.end>length(v.text) LIMIT 1"
            ).fetchone(),
            "引文越界",
        )
    # FTS5 validates its posting lists on a private scratch copy.
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("INSERT INTO page_fts(page_fts) VALUES('integrity-check')")


def unique_json(pairs):
    data = dict(pairs)
    require(len(data) == len(pairs), "清单存在重复键")
    return data


def read_manifest(z):
    seen = set()
    for info in z.infolist():
        name = info.filename
        require(
            name == info.orig_filename
            and (name in (MANIFEST, DB_NAME) or re.fullmatch(ASSET_PATTERN, name)),
            "备份包含危险路径或多余成员",
            "DENIED",
        )
        require(
            name not in seen
            and not info.flag_bits & 1
            and stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG),
            "备份含重复、加密或特殊文件",
            "DENIED",
        )
        require(
            info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
            "压缩方法不受支持",
        )
        seen.add(name)
    require(
        {MANIFEST, DB_NAME} <= seen and z.getinfo(MANIFEST).file_size <= MAX_MANIFEST,
        "备份清单缺失或过大",
    )
    manifest = obj(json.loads(z.read(MANIFEST), object_pairs_hook=unique_json))
    version = integer(manifest["schema"])
    require(
        manifest["contract"] == CONTRACT and version <= database.LATEST,
        "备份契约或版本不受支持",
    )
    string(manifest["version"])
    require(string(manifest["created_at"]).endswith("Z"), "备份时间无效")
    items = obj(manifest["files"])
    require(set(items) == seen - {MANIFEST}, "备份清单不完整")
    for name, spec in items.items():
        require(
            integer(obj(spec)["size"], 0) == z.getinfo(name).file_size, "文件大小不符"
        )
        checksum(spec["sha256"])
    return version, items


def unpack(path, stage, restore):
    try:
        with zipfile.ZipFile(path) as z:
            version, items = read_manifest(z)
            need = sum(
                spec["size"]
                for name, spec in items.items()
                if restore or name == DB_NAME
            )
            require(
                need + 16 * 1024**2 < shutil.disk_usage(stage).free,
                "恢复或验证空间不足",
                "UNAVAILABLE",
            )
            for name in [DB_NAME, *sorted(set(items) - {DB_NAME})]:
                write = restore or name == DB_NAME
                out = safe_local(stage, Path(name))
                if write:
                    out.parent.mkdir(parents=True, exist_ok=True)
                digest = hashlib.sha256()
                with (
                    z.open(name) as src,
                    out.open("xb") if write else open(os.devnull, "wb") as dest,
                ):
                    for chunk in iter(lambda: src.read(1024**2), b""):
                        digest.update(chunk)
                        dest.write(chunk)
                    if write:
                        dest.flush()
                        os.fsync(dest.fileno())
                require(
                    digest.hexdigest() == items[name]["sha256"],
                    "备份成员 SHA-256 不匹配",
                )
                if name == DB_NAME:
                    validate_db(
                        out, version, {k: v for k, v in items.items() if k != DB_NAME}
                    )
            if restore:
                files = {k: v for k, v in items.items() if k != DB_NAME}
                require(not audit_files(stage, files), "恢复后文件校验失败")
                for name in files:
                    (stage / name).chmod(stat.S_IREAD)
            return version
    except (
        ValueError,
        KeyError,
        TypeError,
        RecursionError,
        EOFError,
        RuntimeError,
        NotImplementedError,
        sqlite3.Error,
        zipfile.BadZipFile,
        zlib.error,
        OverflowError,
    ) as e:
        raise Error("INVALID", "压缩包、数据库或清单损坏") from e


@operation("backup.verify")
def verify(ctx, p):
    path = file_input(p["archive"])
    issues = []
    try:
        if "sha256" in p:
            require(digest_file(path) == checksum(p["sha256"]), "压缩包 SHA-256 不匹配")
        with tempfile.TemporaryDirectory() as scratch:
            unpack(path, Path(scratch).resolve(), False)
    except Error as exc:
        issues.append(str(exc))
    return {"valid": not issues, "issues": issues}


@operation("backup.restore", write=True)
def restore(ctx, p):
    archive = file_input(p["archive"])
    path = Path(string(p["new_dir"])).absolute()
    require(not path.is_symlink(), "禁止符号链接目标", "DENIED")
    target = outside(ctx.root, path.resolve())
    require(
        not target.exists() or target.is_dir() and not any(target.iterdir()),
        "只能恢复到新的空目录",
        "CONFLICT",
    )
    sha = digest_file(archive)
    if "sha256" in p:
        require(sha == checksum(p["sha256"]), "压缩包 SHA-256 不匹配")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp).resolve()
        unpack(archive, stage, True)
        require(digest_file(archive) == sha, "恢复期间压缩包发生改变", "CONFLICT")
        ctx.db.execute(
            "INSERT INTO backup_history VALUES(?,?,?,?)",
            (p["request_id"], "restore", sha, now()),
        )
        result = {"restored": True, "data_dir": str(target)}
        receipts.prepare(ctx, result, digest_file(stage / DB_NAME), sha)
        sync_dir(stage)
        if os.name == "nt" and target.exists():
            # Windows cannot atomically replace an existing empty directory.
            require(
                target.is_dir() and not any(target.iterdir()),
                "恢复目录非空",
                "CONFLICT",
            )
            if (stage / "assets").exists():
                (stage / "assets").rename(target / "assets")
            (stage / DB_NAME).rename(target / DB_NAME)
        else:
            stage.rename(target)
        sync_dir(target.parent)
    return result
