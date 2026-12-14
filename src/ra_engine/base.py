"""RA/1.0 boundaries and cooperative job context."""

import calendar
import hashlib
import json
import os
import time
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID

CODES = set("INVALID NOT_FOUND CONFLICT DENIED CANCELLED UNAVAILABLE INTERNAL".split())
KINDS = "entity event relation project claim evidence note metric watch hypothesis conclusion".split()
DOMAINS = "case person enterprise history news tech business politics religion arts thought general".split()
LEVELS = ["L1", "L2", "L3", "L4"]
from research_atlas import __version__ as VERSION


class Error(Exception):
    def __init__(self, code, message, **details):
        self.error = dict(
            code=code if code in CODES else "INTERNAL", message=message, details=details
        )
        super().__init__(message)


def check(condition, message="参数格式不正确", code="INVALID", **details):
    if not condition:
        raise Error(code, message, **details)


def string(x):
    check(isinstance(x, str) and x.strip(), "需要非空字符串")
    return x


def integer(x, lo=1, hi=2**31):
    check(type(x) is int and lo <= x <= hi, "整数超出范围", minimum=lo, maximum=hi)
    return x


def amount(x):
    check(isinstance(x, str) and len(x) <= 60, "精确数值应为十进制字符串")
    result = Decimal(x)
    check(result.is_finite() and abs(result.as_tuple().exponent) <= 60, "无效数值")
    return result


def obj(x):
    check(isinstance(x, dict), "需要对象")
    return x


def array(x):
    check(isinstance(x, list), "需要数组")
    return x


def uid(x):
    check(str(UUID(string(x))) == x, "需要小写带连字符 UUID")
    return x


def day(d):
    check(len(array(d)) == 3 and type(d[0]) is int, "日期应为 [年,月,日]")
    integer(d[2], 1, calendar.monthrange(d[0], integer(d[1], 1, 12))[1])
    return d


def interval(d):
    if d is None:
        return None, None
    lo, hi = obj(d).get("lo"), d.get("hi")
    if lo is not None:
        day(lo)
    if hi is not None:
        day(hi)
    check(lo is None or hi is None or lo <= hi, "时间上下界颠倒")
    return lo, hi


def public(meta, cutoff):
    if cutoff is None:
        return True
    hi = interval(meta.get("public_at"))[1]
    return hi is not None and hi <= day(cutoff)


def anchor(k):
    uid(obj(k)["doc_id"])
    for name in ("page", "text_rev"):
        integer(k[name])
    integer(k["start"], 0)
    check(integer(k["end"]) > k["start"], "引文区间无效")
    return {n: k[n] for n in ("doc_id", "page", "text_rev", "start", "end")}


def span(p, a, b):
    return dict(
        doc_id=p["doc_id"], page=p["page"], text_rev=p["text_rev"], start=a, end=b
    )


def now():
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def encode(x):
    return json.dumps(
        x, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode()


def key(x):
    return hashlib.sha256(encode(x)).hexdigest()


def state():
    path = Path(
        os.environ.get(
            "RA_STATE_DIR",
            Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "state"))
            / "ResearchAtlas"
            / "engine",
        )
    )
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def atomic(path, data):
    from tempfile import NamedTemporaryFile

    with NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(encode(data))
        f.flush()
        os.fsync(f.fileno())
    Path(f.name).replace(path)


class Context:
    def __init__(self, core, progress, cancelled, timeout):
        check(
            callable(core) and callable(progress) and callable(cancelled),
            "缺少必要回调",
        )
        self.core, self.progress, self.cancelled = core, progress, cancelled
        self.deadline = time.monotonic() + integer(timeout, 1, 86400)

    def tick(self, done=None, total=None, message="正在处理"):
        if done is not None:
            self.progress(dict(done=done, total=total, message=message))
        check(not self.cancelled(), "任务已取消", "CANCELLED")
        check(
            time.monotonic() < self.deadline,
            "任务超时",
            "UNAVAILABLE",
            reason="timeout",
        )

    def sleep(self, seconds):
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            self.tick()
            time.sleep(max(0, min(0.1, until - time.monotonic())))

    def call(self, op, **kw):
        self.tick()
        try:
            r = self.core(op, kw)
        except Exception as e:
            raise Error(
                "INTERNAL", "核心接口异常", operation=op, reason=type(e).__name__
            ) from e
        check(
            isinstance(r, dict) and type(r.get("ok")) is bool,
            "核心响应无效",
            "INTERNAL",
        )
        if not r["ok"]:
            e = r.get("error") or {}
            exc = Error(e.get("code"), e.get("message") or "核心调用失败")
            exc.error["details"] = e.get("details") or {}
            raise exc
        check(isinstance(r.get("data"), dict), "核心数据无效", "INTERNAL")
        if op not in ("document.commit", "document.revise"):
            self.tick()
        return r["data"]

    def resolve(self, k):
        k = anchor(k)
        r = self.call("citation.resolve", **k)
        check(
            r["anchor"] == k and len(r["text"]) == k["end"] - k["start"],
            "引文校验失败",
            "CONFLICT",
        )
        return r

    def pages(self, doc_id, pages=None):
        doc = self.call("document.get", doc_id=uid(doc_id))
        nums = (
            array(pages)
            if pages is not None
            else list(range(1, integer(doc["page_count"], 0, 20000) + 1))
        )
        for i, n in enumerate(nums):
            self.tick(i, len(nums), "读取文献页")
            result = self.call(
                "document.page",
                doc_id=doc_id,
                page=integer(n, 1, doc["page_count"]),
                text_rev=None,
            )
            check(
                result["doc_id"] == doc_id and result["page"] == n,
                "核心返回了错误页面",
                "CONFLICT",
            )
            yield result
