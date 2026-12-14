"""Synchronous adapters run in a private pool. Only Jobs consumes results."""

import re
import time
import json
from dataclasses import dataclass, field
from threading import Event
from PySide6.QtCore import QObject, Signal, Slot, Qt, QRunnable, QThreadPool
from shiboken6 import isValid


def safe(s):
    s = re.sub(
        r"(?i)(bearer|api[_ -]?key|password|authorization|secret|token)\W+\S+",
        r"\1 [隐藏]",
        str(s),
    )
    return re.sub(r"(sk-|AKIA|ghp_)[a-zA-Z0-9_.-]+", "[隐藏]", s)[:450]


def success(**data):
    return dict(ok=True, data=data, error=None)


def failure(code, msg):
    return dict(ok=False, data=None, error=dict(code=code, message=msg, details={}))


def validate(r):
    json.dumps(r, allow_nan=False)
    if isinstance(r, dict) and {"ok", "data", "error"} <= r.keys():
        if r["ok"] is True and isinstance(r["data"], dict) and r["error"] is None:
            return r
        if r["ok"] is False and r["data"] is None and isinstance(r["error"], dict):
            if {"code", "message", "details"} <= r["error"].keys():
                return r
    return failure("INTERNAL", "服务响应不符合 RA/1.0")


@dataclass(eq=False)
class Job:
    owner: object
    op: str
    work: object
    done: object
    fail: object
    key: object
    retryable: bool
    started: float = field(default_factory=time.monotonic)
    event: Event = field(default_factory=Event)
    ended: float = 0
    state: str = "排队"
    message: str = ""
    count: int = 0
    total: object = None

    def stop(self):
        if not self.ended:
            self.state = "请求取消"
            self.event.set()

    def release(self):
        self.work = self.owner = self.done = self.fail = None
        self.retryable = False


class Run(QRunnable):
    def __init__(self, bus, job):
        super().__init__()
        self.bus, self.job = bus, job

    def run(self):
        j = self.job

        def progress(p):
            self.bus.progress.emit(j, dict(p))

        try:
            if j.event.is_set():
                r = failure("CANCELLED", "已取消")
            else:
                progress(dict(done=0, total=None, message="正在处理"))
                r = validate(j.work(progress, j.event.is_set))
        except Exception as e:
            r = failure("INTERNAL", "服务调用异常 · " + type(e).__name__)
        self.bus.result.emit(j, r)


class Jobs(QObject):
    progress = Signal(object, object)
    result = Signal(object, object)
    notice = Signal(str, bool)
    changed = Signal()
    idle = Signal()

    def __init__(self, parent, core, engine):
        super().__init__(parent)
        self.core, self.engine = core, engine
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(3)
        self.items, self.latest = [], {}
        self.closing = False
        self.result.connect(self.finish, Qt.ConnectionType.QueuedConnection)
        self.progress.connect(self.tick, Qt.ConnectionType.QueuedConnection)

    def call(
        self,
        owner,
        op,
        payload,
        done,
        *,
        engine=False,
        fail=None,
        key=None,
        retryable=True,
    ):
        body = json.dumps(payload, ensure_ascii=False, allow_nan=False)
        fn = self.engine if engine else self.core

        def invoke(progress, cancelled):
            if fn is None:
                return failure("UNAVAILABLE", "服务未注入")
            if engine:
                return fn(op, json.loads(body), progress=progress, cancelled=cancelled)
            return fn(op, json.loads(body))

        return self.start(owner, op, invoke, done, fail, key, retryable)

    def start(self, owner, op, work, done, fail=None, key=None, retryable=False):
        if self.closing:
            return
        k = (id(owner), key) if key else None
        j = Job(owner, op, work, done, fail, k, retryable)
        if k:
            if k in self.latest:
                self.latest[k].stop()
            for a in self.items:
                if a.ended and a.key == k:
                    a.release()
            self.latest[k] = j
        self.items.insert(0, j)
        if len(self.items) > 300:
            self.items[240:] = [a for a in self.items[240:] if not a.ended]
        self.pool.start(Run(self, j))
        self.changed.emit()
        return j

    @Slot(object, object)
    def tick(self, j, d):
        if not j.ended:
            if not j.event.is_set():
                j.state = "执行中"
            j.count, j.total = d.get("done", 0), d.get("total")
            j.message = safe(d.get("message", ""))
            self.changed.emit()

    @Slot(object, object)
    def finish(self, j, r):
        j.ended = time.monotonic()
        latest = not j.key or self.latest.get(j.key) is j
        if j.key and latest:
            del self.latest[j.key]
        live = latest and not self.closing and isValid(j.owner)
        err = r["error"]
        if j.key and j.event.is_set() and not err:
            err = failure("CANCELLED", "查询已取消，忽略结果")["error"]
        j.state = (
            "完成" if not err else ("已取消" if err["code"] == "CANCELLED" else "失败")
        )
        j.message = (
            safe(str(err["code"]) + " · " + str(err["message"]))
            if err
            else ("取消前调用已完成，请核对写入" if j.event.is_set() else "已完成")
        )
        try:
            if live and err:
                self.notice.emit(j.op + " · " + j.message, True)
                if j.fail:
                    j.fail(err)
            elif live:
                if j.total is not None:
                    j.count = j.total
                j.done(r["data"])
        except Exception as e:
            j.state, j.message = "失败", "界面处理异常 · " + type(e).__name__
            self.notice.emit(j.op + " · " + j.message, True)
            j.retryable = False
        finally:
            if not (live and j.retryable and err):
                j.release()
            self.changed.emit()
            if not self.busy():
                self.idle.emit()

    def retry(self, j):
        if j and j.ended and j.retryable and j.work and isValid(j.owner):
            self.start(
                j.owner, j.op, j.work, j.done, j.fail, j.key[1] if j.key else None, True
            )
            j.release()
        else:
            self.notice.emit("请在原页面重新操作", True)

    def busy(self):
        return any(not j.ended for j in self.items)

    def shutdown(self):
        self.closing = True
        for j in self.items:
            j.stop()
