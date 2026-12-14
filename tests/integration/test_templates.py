from pathlib import Path
from contextlib import closing
from ra_core import open_core
from research_atlas.services import Services, uid
import pytest
from ra_engine.templates import SCHEMAS


@pytest.mark.parametrize("name", list(SCHEMAS))
def test_templates(tmp_path, name, monkeypatch):
    root = Path(__file__).resolve().parents[2]
    with closing(open_core(tmp_path / "库")) as c:
        s = Services(c)
        blank = root / "Templates" / (name + "模板.xlsx")
        assert not s.call("template.read", path=str(blank))["items"]
        file = root / "fixtures" / "templates" / (name + ".xlsx")
        if name == "研究证据":
            import ra_core.documents, ra_core.records

            ids = iter(
                [
                    uid(),
                    "22222222-2222-4222-8222-222222222222",
                    "33333333-3333-4333-8333-333333333333",
                ]
            )
            monkeypatch.setattr(ra_core.documents, "uid", lambda: next(ids))
            monkeypatch.setattr(
                ra_core.records, "uid", lambda: "11111111-1111-4111-8111-111111111111"
            )
            s.call(
                "document.ingest",
                request_id=uid(),
                meta={},
                ocr="never",
                path=str(file.parent / "sample.txt"),
            )
            s.save("claim", "合成陈述", statement="公法")
            monkeypatch.undo()
        (row,) = s.call("template.read", path=str(file))["items"]
        assert row["row"] == 5
        if name == "文献导入":
            assert s.call(
                "document.ingest",
                request_id=uid(),
                meta=row["meta"],
                ocr="never",
                path=row["path"],
            )["doc_id"]
        else:
            assert (
                s.save(row["kind"], row["title"], row["domain"], **row["attrs"])["rev"]
                == 1
            )
