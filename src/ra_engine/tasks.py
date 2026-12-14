"""Checkpoint task metadata, not documents, queries, credentials or core snapshots."""

import json
import os
import time
from contextlib import contextmanager
from datetime import UTC, datetime

from .base import (
    Error,
    array,
    atomic,
    check,
    integer,
    key,
    now,
    obj,
    state,
    string,
    uid,
)


def location(p):
    return state() / ("job-" + uid(p["job_id"]) + ".json")


def status(ctx, p):
    path = location(p)
    check(path.exists(), "找不到任务", "NOT_FOUND")
    return json.loads(path.read_bytes())


@contextmanager
def single(path):
    with path.with_suffix(".lock").open("a+b") as f:
        if not f.tell():
            f.write(b"0")
            f.flush()
        f.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            raise Error("CONFLICT", "同一批次正在运行") from e
        yield


def batch(ctx, p):
    from . import run

    items = array(p["items"])
    path = location(p)
    check(1 <= len(items) <= 5000, "任务数量超出范围")
    retries = integer(p.get("retries", 0), 0, 3)
    only = set(array(p.get("indices", list(range(len(items))))))
    for i in only:
        integer(i, 0, len(items) - 1)
    requests = set()
    for item in items:
        check(
            obj(item)["op"]
            in (
                "document.ingest",
                "document.ocr",
                "source.fetch",
                "research.ask",
                "research.extract",
                "research.analyze",
                "research.compare",
                "text.normalize",
            ),
            "禁止嵌套任务或未经确认的修订",
        )
        payload = obj(item["payload"])
        if item["op"] == "document.ingest":
            rid = uid(payload["request_id"])
            check(rid not in requests, "批次内 request_id 必须唯一")
            requests.add(rid)
        if item["op"] == "research.ask":
            check(
                obj(payload["options"]).get("model") != "remote"
                or p.get("allow_cost") is True,
                "付费批处理需单独授权",
                "DENIED",
            )
    result = []
    size = 0
    with single(path):
        if path.exists():
            job = status(ctx, p)
            check(
                job["digest"] == key(items),
                "任务描述已变化，请使用新批次 UUID",
                "CONFLICT",
            )
        else:
            job = dict(
                job_id=p["job_id"],
                digest=key(items),
                items=[dict(op=x["op"], state="queued", attempts=0) for x in items],
                created=now(),
            )

        def save(state):
            job.update(
                state=state,
                updated=now(),
                done=sum(a["state"] == "done" for a in job["items"]),
            )
            atomic(path, job)

        save("running")
        current = None
        try:
            for i, item in enumerate(items):
                current = job["items"][i]
                if (
                    i not in only
                    or current["state"] == "done"
                    or (p.get("failed_only") and current["state"] != "failed")
                ):
                    continue
                ctx.tick(job["done"], len(items), f"处理批次第 {i + 1} 项")
                for attempt in range(retries + 1):
                    current.update(
                        state="running",
                        attempts=current["attempts"] + 1,
                        error_code=None,
                    )
                    save("running")

                    def subprogress(event):
                        ctx.progress(
                            dict(
                                done=job["done"],
                                total=len(items),
                                message=f"{i + 1}/{len(items)} · " + event["message"],
                            )
                        )

                    payload = dict(item["payload"])
                    payload["timeout_s"] = min(
                        integer(payload.get("timeout_s", 600), 1, 86400),
                        max(1, int(ctx.deadline - time.monotonic() + 0.99)),
                    )
                    response = run(
                        item["op"],
                        payload,
                        core_call=ctx.core,
                        progress=subprogress,
                        cancelled=lambda: (
                            ctx.cancelled() or time.monotonic() >= ctx.deadline
                        ),
                    )
                    if response["ok"]:
                        data = response["data"]
                        current["state"] = "done"
                        if item["op"] == "document.ingest":
                            current.update(
                                doc_id=data["doc_id"], duplicate=data["duplicate"]
                            )
                        else:
                            from .base import encode

                            size += len(encode(data))
                            if size > 16000000:
                                current["result_omitted"] = True
                        if not current.get("result_omitted"):
                            result.append(dict(index=i, data=data))
                        save("running")
                        break
                    error = response["error"]
                    current.update(state="failed", error_code=error["code"])
                    if error["code"] == "CANCELLED":
                        current["state"] = "cancelled"
                        ctx.tick()
                        raise Error("CANCELLED", "批次已取消", index=i)
                    save("running")
                    if (
                        error["code"] != "UNAVAILABLE"
                        or attempt >= retries
                        or error["details"].get("retry_after")
                        or item["op"] == "research.ask"
                    ):
                        break
                    ctx.sleep(0.25 * (2**attempt))
                if current["state"] == "failed" and p.get("stop_on_error"):
                    break
            save("done" if job["done"] == len(items) else "partial")
        except Error as e:
            if current and current["state"] == "running":
                current["state"] = "cancelled"
            save("cancelled" if e.error["code"] == "CANCELLED" else "interrupted")
            raise Error(
                e.error["code"],
                e.error["message"],
                job_id=job["job_id"],
                done=job["done"],
            ) from e
    return dict(**job, results=result)


def scheduled(ctx, p):
    """One scheduler invocation; no resident thread or GUI."""
    due = string(p["due_at"])
    check(due.endswith("Z"), "计划时间需为 UTC，以 Z 结尾")
    when = datetime.fromisoformat(due)
    if datetime.now(UTC) < when:
        return dict(state="waiting", due_at=due)
    return batch(ctx, p)
