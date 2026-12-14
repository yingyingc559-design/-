"""Synchronous dispatch. Independent connections give readers a WAL snapshot."""

import hashlib
import json
import sqlite3
import threading
from contextlib import closing, nullcontext
from pathlib import Path

from . import database, receipts
from .common import (
    CONTRACT,
    VERSION,
    Error,
    bounds,
    canonical,
    identifier,
    listing,
    now,
    obj,
    require,
    string,
    validate_json,
)

OPS = {}
WRITES = set()


def operation(name, *, write=False):
    def register(fn):
        OPS[name] = fn
        if write:
            WRITES.add(name)
        return fn

    return register


@operation("system.info")
def info(ctx, p):
    from .records import TYPES

    return {
        "contract": CONTRACT,
        "version": VERSION,
        "features": sorted(OPS),
        "capabilities": [
            "record_doc_id",
            "search.edition",
            "search.date_from",
            "search.date_to",
            "search.domain",
            "search.primary",
            "search.exclude",
        ],
        "schema": database.LATEST,
        "data_dir": str(ctx.root),
        "entity_types": TYPES,
    }


@operation("system.log")
def log(ctx, p):
    offset, limit = bounds(p)
    clause, args = (
        ("", [])
        if "request_id" not in p
        else (" WHERE request_id=?", [identifier(p["request_id"])])
    )
    count = ctx.db.execute(
        "SELECT count(*) FROM operation_log" + clause, args
    ).fetchone()[0]
    rows = ctx.db.execute(
        "SELECT * FROM operation_log" + clause + " ORDER BY seq DESC LIMIT ? OFFSET ?",
        args + [limit, offset],
    )
    return listing([dict(r) for r in rows], count, offset, limit)


class Context:
    def __init__(self, root, db):
        self.root, self.db = root, db
        self.after_commit = []


class Core:
    def __init__(self, data_dir):
        from .documents import reconcile

        if not isinstance(data_dir, Path):
            raise TypeError("data_dir 必须为 pathlib.Path")
        self.root = data_dir.resolve()
        self.path = database.initialize(self.root)
        self.lock = threading.RLock()
        self.closed = threading.Event()
        with closing(database.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            reconcile(Context(self.root, db))

    def close(self):
        with self.lock:
            self.closed.set()

    def _run(self, op, p):
        require(not self.closed.is_set(), "资料库已关闭", "UNAVAILABLE")
        string(op)
        require(op in OPS, "操作不可用", "UNAVAILABLE")
        validate_json(obj(p))
        encoded = canonical([op, p]).encode()
        writing = op in WRITES
        if writing:
            request = identifier(p["request_id"])
            digest = hashlib.sha256(encoded).hexdigest()
        with (
            self.lock if writing else nullcontext(),
            closing(database.connect(self.path, readonly=not writing)) as db,
        ):
            require(not self.closed.is_set(), "资料库已关闭", "UNAVAILABLE")
            ctx = Context(self.root, db)
            with db:
                db.execute("BEGIN IMMEDIATE" if writing else "BEGIN")
                if writing:
                    old = db.execute(
                        "SELECT digest,result FROM idempotency_keys WHERE request_id=?",
                        (request,),
                    ).fetchone()
                    if old:
                        require(
                            old["digest"] == digest,
                            "request_id 已用于其他载荷",
                            "CONFLICT",
                        )
                        return json.loads(old["result"])
                    ctx.request_id, ctx.digest = request, digest
                data = receipts.recover(ctx) if writing else None
                if data is None:
                    data = OPS[op](ctx, p)
                result = canonical(data)
                if writing:
                    db.execute(
                        "INSERT INTO idempotency_keys VALUES(?,?,?,?)",
                        (request, digest, result, now()),
                    )
                    db.execute(
                        "INSERT INTO operation_log(request_id,op,code,at) VALUES(?,?,?,?)",
                        (request, op, "OK", now()),
                    )
            for action in ctx.after_commit:
                try:
                    action()
                except OSError:
                    # A committed file journal will be reconciled at next open.
                    continue
            return data

    def _failure(self, op, p, error):
        if isinstance(op, str) and op in WRITES and not self.closed.is_set():
            try:
                request = identifier(p["request_id"])
                with closing(database.connect(self.path)) as db:
                    db.execute("PRAGMA busy_timeout=50")
                    db.execute(
                        "INSERT INTO operation_log(request_id,op,code,at) VALUES(?,?,?,?)",
                        (request, op, error.code, now()),
                    )
            except (Error, sqlite3.Error, KeyError, TypeError, ValueError, OSError):
                # Logging cannot mask a failed transaction.
                return

    def call(self, op: str, payload: dict) -> dict:
        try:
            return {"ok": True, "data": self._run(op, payload), "error": None}
        except Error as exc:
            error = exc
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
            error = Error("INVALID", "参数缺失、类型或编码不正确")
        except sqlite3.IntegrityError:
            error = Error("CONFLICT", "数据唯一性或引用约束冲突")
        except FileExistsError:
            error = Error("CONFLICT", "目标已存在")
        except PermissionError:
            error = Error("DENIED", "没有文件访问权限")
        except (sqlite3.Error, OSError):
            error = Error("UNAVAILABLE", "数据库或文件不可用，请检查占用、磁盘和完整性")
        except Exception:  # noqa: BLE001 - translate unexpected failures at the public boundary
            error = Error("INTERNAL", "核心内部异常")
        self._failure(op, payload, error)
        return {
            "ok": False,
            "data": None,
            "error": {
                "code": error.code,
                "message": str(error),
                "details": error.details,
            },
        }
