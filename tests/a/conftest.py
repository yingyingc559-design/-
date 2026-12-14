from pathlib import Path

import pytest
from ra_a_helpers import ROOT, call, payload

from ra_core import open_core


@pytest.fixture
def core(tmp_path):
    c = open_core(tmp_path / "资料库")
    yield c
    c.close()


@pytest.fixture
def sample(core, tmp_path):
    p = payload(tmp_path / "sample.txt")
    assert (
        Path(p["path"]).read_bytes()
        == (ROOT / "fixtures/a/contract_sample.txt").read_bytes()
    )
    return call(core, "document.commit", **p)["doc_id"]
