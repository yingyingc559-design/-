"""Reproducible synthetic benchmark. No research corpus or network access."""

import argparse
import hashlib
import json
import platform
import sqlite3
import statistics
import sys
import tempfile
import time
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from ra_core import open_core


def run(documents, pages, repeat):
    report = {
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "platform": platform.system() + " " + platform.machine(),
        "documents": documents,
        "pages": documents * pages,
        "repeat": repeat,
        "characters": 0,
        "search": [],
    }
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / "synthetic.txt"
        core = open_core(Path(tmp) / "test")

        def execute(op, **kwargs):
            reply = core.call(op, kwargs)
            if not reply["ok"]:
                raise RuntimeError(reply["error"])
            return reply["data"]

        start = time.perf_counter()
        for d in range(documents):
            items = []
            for n in range(1, pages + 1):
                text = "".join(
                    f"第{d}卷第{n}页，第{i}段。近代研究记录 Research Atlas 历史与档案，整理编号 {n * d + i}。\n"
                    for i in range(18)
                )
                if n % 5 == 0:
                    text += "公法 case study"
                if d == 0 and n == 1:
                    text += "獨有詞"
                report["characters"] += len(text)
                items.append(
                    {
                        "page": n,
                        "text": text,
                        "method": "native",
                        "quality": None,
                        "boxes": [],
                    }
                )
            file.write_bytes("\f".join(i["text"] for i in items).encode())
            execute(
                "document.commit",
                request_id=str(uuid4()),
                path=str(file),
                sha256=hashlib.sha256(file.read_bytes()).hexdigest(),
                meta={"title": f"测试语料 {d}"},
                pages=items,
            )
        report["import_s"] = round(time.perf_counter() - start, 3)
        for query, mode, expected in [
            ("独有词", "all", 1),
            ("法", "exact", documents * (pages // 5)),
            ("公法", "exact", documents * (pages // 5)),
            ("公法 case", "all", 2 * documents * (pages // 5)),
            ("Atlas", "exact", 18 * documents * pages),
            ("无此字串", "exact", 0),
        ]:
            times = []
            for _ in range(repeat):
                t = time.perf_counter()
                r = execute("search", q=query, mode=mode, limit=50)
                times.append((time.perf_counter() - t) * 1000)
                if r["total"] != expected:
                    raise AssertionError((query, r["total"], expected))
            report["search"].append(
                {
                    "q": query,
                    "mode": mode,
                    "total": expected,
                    "median_ms": round(statistics.median(times), 2),
                    "max_ms": round(max(times), 2),
                }
            )
        core.close()
    return report


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--documents", type=int, default=100)
    args.add_argument("--pages", type=int, default=20)
    args.add_argument("--repeat", type=int, default=5)
    print(json.dumps(run(**vars(args.parse_args())), ensure_ascii=False, indent=2))
