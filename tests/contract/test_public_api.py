import json, inspect
from ra_core import open_core
from ra_engine import run
from ra_ui import create_window
from research_atlas import __version__
from research_atlas.services import Services


def test_contract(tmp_path):
    assert list(inspect.signature(run).parameters) == [
        "op",
        "payload",
        "core_call",
        "progress",
        "cancelled",
    ]
    assert list(inspect.signature(create_window).parameters) == [
        "core_call",
        "engine_run",
        "parent",
    ]
    c = open_core(tmp_path)
    try:
        svc = Services(c)
        a, b = svc.call("system.info"), svc.call("engine.info")
        assert (
            a["contract"] == b["contract"] == "RA/1.0"
            and a["version"] == b["version"] == __version__
        )
        assert set(
            "document.ingest document.ocr source.fetch research.ask research.extract research.analyze research.compare".split()
        ) <= set(b["features"])
        assert set(
            "word_frequency cooccurrence timeline network source_clusters claim_conflicts financial_comparison document_variants concept_evolution event_overlap patent_families ownership_snapshot".split()
        ) <= set(b["analysis"])
        for op in a["features"] + b["features"]:
            bad = {"bad": float("nan")}
            r = (
                c.call(op, bad)
                if op in a["features"]
                else svc.engine(op, bad, progress=print, cancelled=lambda: False)
            )
            assert (
                r["ok"] is False
                and r["data"] is None
                and r["error"]["code"] == "INVALID"
            ), op
            json.dumps(r, allow_nan=False)
    finally:
        c.close()
