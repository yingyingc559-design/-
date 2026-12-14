"""Research Atlas Account B. No GUI, service or storage initialization at import."""

from decimal import InvalidOperation
from importlib import import_module

from .base import VERSION, Context, Error, check, encode, obj, string

OPS = {
    "engine.info": None,
    "document.ingest": "documents.ingest",
    "document.ocr": "ocr.recognize",
    "document.correct": "documents.correct",
    "text.normalize": "language.normalize",
    "template.read": "templates.read",
    "source.fetch": "sources.fetch",
    "research.extract": "extract.extract",
    "research.ask": "research.ask",
    "research.compare": "analysis.compare",
    "research.analyze": "analysis.analyze",
    "task.batch": "tasks.batch",
    "task.status": "tasks.status",
    "task.scheduled": "tasks.scheduled",
}


def info():
    from .analysis import TYPES
    from .documents import PARSERS
    from .ocr import diagnostic
    from .research import MODES
    from .sources import PROVIDERS

    return dict(
        contract="RA/1.0",
        version=VERSION,
        features=list(OPS),
        capabilities=["local_only"],
        parsers=sorted(PARSERS),
        ocr=diagnostic(),
        providers=sorted(PROVIDERS),
        analysis=sorted(TYPES),
        modes=MODES,
    )


def run(op: str, payload: dict, *, core_call, progress, cancelled) -> dict:
    try:
        check(string(op) in OPS, "没有此操作", "NOT_FOUND")
        obj(payload)
        encode(payload)
        ctx = Context(core_call, progress, cancelled, payload.get("timeout_s", 600))
        ctx.tick(0, None, "开始处理")
        if op == "engine.info":
            data = info()
        else:
            mod, fn = OPS[op].split(".")
            data = getattr(import_module("." + mod, __name__), fn)(ctx, payload)
        encode(data)
        return dict(ok=True, data=data, error=None)
    except Error as e:
        err = e
    except ImportError as e:
        err = Error("UNAVAILABLE", "缺少组件", module=e.name)
    except FileNotFoundError:
        err = Error("NOT_FOUND", "找不到文件或指定工具")
    except PermissionError:
        err = Error("DENIED", "访问被拒绝")
    except (
        KeyError,
        ValueError,
        TypeError,
        InvalidOperation,
        IndexError,
        OverflowError,
        AttributeError,
    ) as e:
        err = Error("INVALID", "请求参数或输入数据无效", reason=type(e).__name__)
    except Exception as e:
        err = Error("INTERNAL", "处理异常", reason=type(e).__name__)
    return dict(ok=False, data=None, error=err.error)
