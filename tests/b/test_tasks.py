import pytest
from conftest import new


def task(path):
    return dict(
        op="document.ingest", payload=dict(request_id=new(), path=str(path), meta={}, ocr="never")
    )


def test_batch_cancel_resume(api, core, tmp_path):
    files = [tmp_path / f"{i}.txt" for i in range(3)]
    for i, path in enumerate(files):
        path.write_bytes(f"{i}\fpage2".encode())
    p = dict(job_id=new(), items=list(map(task, files)))
    log = []

    def stopped():
        return bool(log and "2/3" in log[-1]["message"] and "第 2 页" in log[-1]["message"])

    assert (
        api("task.batch", p, False, progress=log.append, cancelled=stopped)["code"] == "CANCELLED"
    )
    assert len(core.docs) == 1 and next(iter(core.docs.values()))["page_count"] == 2
    before = api("task.status", dict(job_id=p["job_id"]))
    assert before["state"] == "cancelled" and before["done"] == 1
    assert api("task.batch", p)["done"] == 3
    assert api("task.batch", p)["results"] == []
    assert len(core.docs) == 3 and len([op for op, d in core.calls if op == "document.commit"]) == 3
    assert api("task.batch", dict(p, items=p["items"][:2]), False)["code"] == "CONFLICT"


def test_failure(api, core, tmp_path):
    path = tmp_path / "a.txt"
    p = dict(job_id=new(), items=[task(path)])
    assert api("task.batch", p)["state"] == "partial"
    path.write_bytes(b"go")
    assert api("task.batch", dict(p, failed_only=True, indices=[0]))["items"][0]["attempts"] == 2
    assert len(core.docs) == 1


def test_retry(api, core, tmp_path):
    path = tmp_path / "a.txt"
    path.write_bytes(b"go")
    core.errors["document.commit"] = "UNAVAILABLE"
    p = dict(job_id=new(), items=[task(path)], retries=1)
    assert api("task.batch", p)["items"][0]["attempts"] == 2 and not core.docs


def test_schedule(api, core):
    p = dict(
        job_id=new(),
        items=[dict(op="text.normalize", payload={"text": "abc"})],
        due_at="2999-01-01T00:00:00Z",
    )
    assert api("task.scheduled", p)["state"] == "waiting"
    p["due_at"] = "2000-01-01T00:00:00Z"
    assert api("task.scheduled", p)["state"] == "done"
    assert api("task.scheduled", p)["results"] == []


def test_info(api):
    d = api("engine.info")
    assert d["contract"] == "RA/1.0" and "research.ask" in d["features"] and "pdf" in d["parsers"]


@pytest.mark.parametrize(
    "op,p",
    [
        ("document.ingest", {}),
        ("document.ocr", {}),
        ("document.correct", {}),
        ("research.ask", {}),
        ("research.analyze", {}),
        ("research.compare", {}),
        ("research.extract", {}),
        ("source.fetch", {}),
        ("task.batch", {}),
        ("task.status", {}),
        ("task.scheduled", {}),
        ("text.normalize", {}),
    ],
)
def test_invalid(api, op, p):
    assert api(op, p, False)["code"] == "INVALID"
