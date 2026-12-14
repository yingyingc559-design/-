"""Transactional migrations. A script is applied one complete statement at a time."""

import hashlib
import sqlite3
from contextlib import closing
from pathlib import Path

from .common import DB_NAME, now, require, safe_local, sync_dir, uid

SCRIPTS = sorted(Path(__file__).with_name("migrations").glob("*.sql"))
LATEST = len(SCRIPTS)
BUSY_SECONDS = 8.0


def connect(path, *, readonly=False):
    source = path.as_uri() + "?mode=ro" if readonly else path
    db = sqlite3.connect(
        source, uri=readonly, isolation_level=None, timeout=BUSY_SECONDS
    )
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA synchronous=FULL")
    return db


def snapshot(db, dest):
    with closing(sqlite3.connect(dest)) as copy:
        db.backup(copy)
        copy.execute("PRAGMA journal_mode=DELETE")
        check(copy)
    sync_dir(dest.parent)


def check(db):
    require(
        db.execute("PRAGMA integrity_check").fetchall()[0][0] == "ok",
        "数据库完整性检查失败",
        "UNAVAILABLE",
    )
    require(
        db.execute("PRAGMA foreign_key_check").fetchone() is None,
        "外键检查失败",
        "UNAVAILABLE",
    )


def apply(db, start, end):
    for i in range(start + 1, end + 1):
        path = SCRIPTS[i - 1]
        require(int(path.stem) == i, "迁移脚本不连续", "UNAVAILABLE")
        sql = path.read_text(encoding="utf8").replace("\r\n", "\n")
        buf = ""
        for line in sql.splitlines(keepends=True):
            buf += line
            if sqlite3.complete_statement(buf):
                db.execute(buf)
                buf = ""
        require(not buf.strip(), "迁移脚本不完整", "UNAVAILABLE")
        db.execute(
            "INSERT INTO schema_migrations VALUES(?,?,?)",
            (i, hashlib.sha256(sql.encode()).hexdigest(), now()),
        )
        db.execute(f"PRAGMA user_version={i}")


def initialize(root, target=LATEST):
    root.mkdir(parents=True, exist_ok=True)
    path = safe_local(root, Path(DB_NAME))
    require(0 < target <= LATEST, "找不到迁移脚本", "UNAVAILABLE")
    with closing(connect(path)) as db:
        current = db.execute("PRAGMA user_version").fetchone()[0]
        require(0 <= current <= target, "资料库版本过新或无效", "UNAVAILABLE")
        require(
            db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal",
            "无法启用 WAL",
            "UNAVAILABLE",
        )
        with db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("PRAGMA user_version").fetchone()[0]
            if not current:
                require(
                    not db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone(),
                    "非空未知数据库，已停止初始化",
                    "DENIED",
                )
            else:
                history = db.execute(
                    "SELECT version,sha256 FROM schema_migrations ORDER BY version"
                ).fetchall()
                require(
                    len(history) == current and current <= target,
                    "迁移记录异常",
                    "UNAVAILABLE",
                )
                for i, row in enumerate(history, 1):
                    expected = hashlib.sha256(
                        SCRIPTS[i - 1].read_text(encoding="utf8").encode()
                    ).hexdigest()
                    require(
                        tuple(row) == (i, expected), "迁移脚本校验失败", "UNAVAILABLE"
                    )
                if current < target:
                    dest = safe_local(root, Path("pre_upgrade"))
                    dest.mkdir(exist_ok=True)
                    with closing(connect(path, readonly=True)) as reader:
                        snapshot(reader, dest / f"v{current}-{uid()}.sqlite3")
            apply(db, current, target)
            if target != current:
                check(db)
    return path
