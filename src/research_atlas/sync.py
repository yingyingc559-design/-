"""Explicit, one-shot scheduled jobs. Never interpret downloaded items as jobs."""

import json
from pathlib import Path
from ra_engine.base import atomic


def sync_due(service, home):
    jobs = home / "settings" / "scheduled"
    jobs.mkdir(exist_ok=True)
    report = []
    for path in sorted(jobs.glob("*.json")):
        spec = json.loads(path.read_bytes())
        for item in spec["items"]:
            if item["op"] not in ("document.ingest", "source.fetch"):
                raise ValueError("计划只支持导入与公开来源")
        data = service.call("task.scheduled", **spec)
        if data.get("results"):
            for row in data["results"]:
                atomic(
                    home
                    / "cache"
                    / (spec["job_id"] + "-" + str(row["index"]) + ".result.json"),
                    row["data"],
                )
        report.append({"state": data["state"], "done": data.get("done", 0)})
    return report
