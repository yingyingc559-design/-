"""Synthetic local integration benchmark. Run from project root."""

import os, tempfile, sys, platform, threading, time, json, sqlite3
from pathlib import Path
from time import perf_counter as clock
import psutil
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from research_atlas.verification import session, wait
from research_atlas.services import uid


def bench(base):
    proc = psutil.Process()
    results = {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "logical": os.cpu_count(),
        "cpu": platform.processor(),
        "memory_bytes": psutil.virtual_memory().total,
    }
    if Path("/proc/cpuinfo").exists():
        results["cpu"] = next(
            x
            for x in Path("/proc/cpuinfo").read_text().splitlines()
            if "model name" in x
        )
        for k in ["cpu.max", "memory.max"]:
            if (p := Path("/sys/fs/cgroup", k)).exists():
                results[k] = p.read_text().strip()
    rss = []
    stop = threading.Event()

    def sampler():
        while not stop.wait(0.02):
            rss.append(proc.memory_info().rss)

    threading.Thread(target=sampler, daemon=True).start()
    start = clock()
    with session(base / "基准") as (s, w):
        results["window_ready_s"] = clock() - start
        f = base / "资料.txt"

        def add(i):
            s.call(
                "document.ingest",
                request_id=uid(),
                ocr="never",
                path=str(f),
                meta=dict(title=f"合成{i}"),
            )

        start = clock()
        for i in range(1000):
            f.write_bytes(
                "\f".join(
                    f"公法 history 文献{i} 第{j}页 {'稀有目标' if i == 10 and not j else ''}"
                    for j in range(10)
                ).encode()
            )
            add(i)
            if i in (99, 999):
                results[f"elapsed_at_{i + 1}_docs_s"] = clock() - start
                assert s.call("document.list")["total"] == i + 1
            if i % 20 == 0:
                QApplication.processEvents()
        start = clock()
        for i in range(20):
            add(999)
        assert s.call("document.list")["total"] == 1000
        results["20_reimports_s"] = clock() - start
        for q, n in [("稀有目标", 1), ("公法", 10000)]:
            start = clock()
            r = s.call("search", q=q, limit=50)
            assert r["total"] == n
            results[f"search_{n}_hits_s"] = clock() - start
        start = clock()
        people = [
            s.save("entity", f"合成人物{i}", type="person")["id"] for i in range(1000)
        ]
        for a, b in zip(people, people[1:]):
            s.save("relation", "关联", from_id=a, to_id=b, predicate="通信")
        results["1000_people_999_relations_s"] = clock() - start
        t = QTimer()
        ticks = [clock()]
        t.timeout.connect(lambda: ticks.append(clock()))
        t.start(10)
        start = clock()
        p = w.route("library")
        wait(w)
        for i in range(19):
            p.grid.scrollToBottom()
            p.turn(1)
            wait(w)
            assert len(p.grid.source.rows) == 50
        assert p.offset == 950
        results["scroll_20_pages_s"] = clock() - start
        start = clock()
        g = w.route("network")
        wait(w)
        results["initial_graph_s"] = clock() - start
        assert g.limit == 40
        g.choose(next(r for r in g.content.values() if r["kind"] == "entity"))
        g.expand()
        wait(w)
        assert g.limit == 60
        for _ in range(6):
            g.more()
            QApplication.processEvents()
        wait(w)
        assert len(g.nodes) == 160
        results["rendered_nodes"] = len(g.nodes)
        assert g.limit == 160
        results["graph_limit"] = g.limit
        results["graph_loaded"] = len(g.content)
        start = clock()
        w.search("公法")
        wait(w)
        results["gui_common_query_s"] = clock() - start
        t.stop()
        results["heartbeat_count"] = len(ticks) - 1
        results["max_event_gap_s"] = max(b - a for a, b in zip(ticks, ticks[1:]))
    stop.set()
    results["peak_rss_sampled_MiB"] = max(rss) / 2**20
    return results


if __name__ == "__main__":
    app = QApplication([])
    with tempfile.TemporaryDirectory() as d:
        print(json.dumps(bench(Path(d)), indent=2, ensure_ascii=False))
