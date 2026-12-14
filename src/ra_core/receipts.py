"""Bridge the small crash window between publishing an output and SQLite COMMIT."""

import json
import os
from pathlib import Path

from .common import (
    DB_NAME,
    canonical,
    digest_file,
    identifier,
    now,
    require,
    safe_local,
    sync_dir,
    uid,
)


def receipt_path(ctx):
    return safe_local(
        ctx.root, Path("pending") / (identifier(ctx.request_id) + ".receipt")
    )


def prepare(ctx, result, sha, archive_sha=None):
    path = receipt_path(ctx)
    temp = path.parent / (uid() + ".part")
    with temp.open("xb") as file:
        file.write(
            canonical(
                {
                    "digest": ctx.digest,
                    "result": result,
                    "sha256": sha,
                    "archive_sha": archive_sha,
                }
            ).encode()
        )
        file.flush()
        os.fsync(file.fileno())
    temp.replace(path)
    sync_dir(path.parent)
    ctx.after_commit.append(lambda: path.unlink(missing_ok=True))


def recover(ctx):
    path = receipt_path(ctx)
    if not path.exists():
        return None
    entry = json.loads(path.read_bytes())
    require(entry["digest"] == ctx.digest, "此请求曾用于其他导出或恢复", "CONFLICT")
    result = entry["result"]
    if "data_dir" in result:
        out = Path(result["data_dir"]) / DB_NAME
    else:
        out = Path(result.get("archive") or result["path"])
    if not out.exists():
        return None
    require(
        out.is_file() and not out.is_symlink() and digest_file(out) == entry["sha256"],
        "中断后目标已改变，请核验目标",
        "CONFLICT",
    )
    if "data_dir" in result:
        from contextlib import closing

        from .backup import audit_files, inventory
        from .database import check, connect

        with closing(connect(out, readonly=True)) as db:
            check(db)
            require(
                not audit_files(out.parent, inventory(db)), "恢复文件不完整", "CONFLICT"
            )
    if "data_dir" in result or "archive" in result:
        action = "restore" if "data_dir" in result else "create"
        ctx.db.execute(
            "INSERT INTO backup_history VALUES(?,?,?,?)",
            (
                ctx.request_id,
                action,
                entry["archive_sha"] if action == "restore" else entry["sha256"],
                now(),
            ),
        )
    ctx.after_commit.append(lambda: path.unlink(missing_ok=True))
    return result
