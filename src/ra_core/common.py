"""RA/1.0 validation and portable file primitives."""

import hashlib
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from research_atlas import __version__ as VERSION

CONTRACT = "RA/1.0"
LEVELS = ("L1", "L2", "L3", "L4")
DOMAINS = [
    "case",
    "person",
    "enterprise",
    "history",
    "news",
    "tech",
    "business",
    "politics",
    "religion",
    "arts",
    "thought",
    "general",
]
KINDS = [
    "entity",
    "event",
    "relation",
    "project",
    "claim",
    "evidence",
    "note",
    "metric",
    "watch",
    "hypothesis",
    "conclusion",
]
STATUSES = ["pending", "verified", "disputed", "rejected", "archived"]
ROLES = [
    "direct_support",
    "indirect_support",
    "direct_refute",
    "indirect_refute",
    "partial",
    "background",
    "dependent",
    "uncertain",
]
DB_NAME = "atlas.sqlite3"


class Error(Exception):
    def __init__(self, code, message, **details):
        super().__init__(message)
        self.code, self.details = code, details


def require(ok, message="参数不合法", code="INVALID", **details):
    if not ok:
        raise Error(code, message, **details)


def now():
    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def uid():
    return str(uuid4())


def identifier(v):
    require(
        isinstance(v, str) and len(v) == 36 and str(UUID(v)) == v,
        "需要小写带连字符的 UUID",
    )
    return v


def string(v, blank=False):
    require(
        isinstance(v, str) and "\0" not in v and (blank or bool(v.strip())),
        "需要有效字符串",
    )
    return v


def integer(v, minimum=1):
    require(type(v) is int and minimum <= v < 2**63, "整数超出范围")
    return v


def boolean(v):
    require(type(v) is bool, "需要布尔值")
    return v


def choice(v, options):
    require(isinstance(v, str) and v in options, "无效枚举值", allowed=list(options))
    return v


def obj(v):
    require(type(v) is dict, "需要 JSON 对象")
    return v


def array(v):
    require(type(v) is list, "需要数组")
    return v


def canonical(v):
    return json.dumps(
        v, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def validate_json(v):
    if type(v) is dict:
        for key, item in v.items():
            string(key)
            require(
                not re.sub("[^a-z]", "", key.lower()).endswith(
                    (
                        "apikey",
                        "accesstoken",
                        "refreshtoken",
                        "secretkey",
                        "password",
                        "clientsecret",
                        "authorization",
                    )
                ),
                "资料库禁止保存密钥字段",
                "DENIED",
            )
            validate_json(item)
    elif type(v) is list:
        for item in v:
            validate_json(item)
    elif type(v) is str:
        string(v, True)
    else:
        require(v is None or type(v) in (bool, int, float), "参数必须可以 JSON 序列化")


def day(v):
    require(
        len(array(v)) == 3 and all(type(i) is int for i in v), "日期格式应为 [年,月,日]"
    )
    y, m, d = v
    leap = y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)
    require(
        abs(y) <= 10**12
        and 1 <= m <= 12
        and 1 <= d <= (31, 28 + leap, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)[m - 1],
        "公历日期越界",
    )
    return y * 10000 + m * 100 + d


def historical(v):
    if v is None:
        return None, None
    obj(v)
    for key in ("raw", "calendar", "precision"):
        if v.get(key) is not None:
            string(v[key], True)
    lo, hi = [day(v[k]) if v.get(k) is not None else None for k in ("lo", "hi")]
    require(lo is None or hi is None or lo <= hi, "日期上下界倒置")
    return lo, hi


def bounds(p):
    off = integer(p.get("offset", 0), 0)
    size = integer(p.get("limit", 50))
    require(size <= 200, "limit 最大为 200")
    require(off + size < 2**63, "分页范围越界")
    return off, size


def listing(items, total, offset, limit):
    return {"items": items, "total": total, "offset": offset, "limit": limit}


def page_list(items, p):
    off, size = bounds(p)
    return listing(items[off : off + size], len(items), off, size)


def one(db, sql, args=()):
    row = db.execute(sql, args).fetchone()
    require(row is not None, "未找到指定数据", "NOT_FOUND")
    return row


def matching(current, expected):
    require(integer(expected) == current, "版本冲突", "CONFLICT", current_rev=current)


def digest_file(path, out=None):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
            if out is not None:
                out.write(chunk)
    return digest.hexdigest()


def checksum(value):
    require(re.fullmatch("[a-f0-9]{64}", string(value)), "需要小写 SHA-256")
    return value


def file_input(name):
    path = Path(string(name)).resolve()
    require(path.is_file(), "找不到普通文件", "NOT_FOUND")
    return path


def outside(root, path):
    require(not path.resolve().is_relative_to(root), "禁止写入当前资料库", "DENIED")
    for parent in (path, *path.parents):
        require(not (parent / DB_NAME).exists(), "目标位于已有资料库内", "DENIED")
    return path


def sync_dir(path):
    if os.name == "posix":
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def asset_rel(sha, suffix):
    checksum(sha)
    require(re.fullmatch(r"\.[a-z0-9]{1,12}", suffix), "文件扩展名无效")
    return Path("assets") / sha[:2] / (sha + suffix)


def safe_local(root, rel):
    f = root / rel
    require(
        f.resolve() == f and ".." not in f.parts and f.is_relative_to(root),
        "资料库路径异常",
        "DENIED",
    )
    return f
