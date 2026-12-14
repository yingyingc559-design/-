import os
from pathlib import Path
from research_atlas.verification import exercise


def test_real(qapp, tmp_path):
    d = {}
    exercise(
        tmp_path, d, Path(os.environ["RA_SHOTS"]) if os.getenv("RA_SHOTS") else None
    )
    assert len(d["steps"]) == 5 and d["hit"] == dict(
        page=2, label="十二", start=5, end=7, text_rev=1
    )
