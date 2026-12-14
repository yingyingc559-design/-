from research_atlas.verification import session, wait
from research_atlas.demo import seed
from ra_ui.schema import DOMAINS
import pytest


def test_routes(qapp, tmp_path):
    with session(tmp_path / "现场") as (s, w):
        seed(s)
        for key in w.routes:
            if key in ("read", "correct"):
                continue
            p = w.route(key)
            wait(w)
            assert p is w.tabs.currentWidget()
            if key.startswith("domain:"):
                assert p.grid.source.rows and p.compare.source.rows
            if key == "domain:religion":
                assert p.pivot.source.columnCount() == 7
        a = w.route("ai")
        a.question.setPlainText("公法")
        a.ask()
        wait(w)
        assert a.anchors and a.rows[0]["page"] == 2
        doc = a.anchors[0]["doc_id"]
        page = w.route("sources")
        page.doc.setText(doc)
        page.pages.setText("2")
        page.extract()
        wait(w)
        assert page.grid.source.rows
        assert s.call("record.list", filters={"doc_id": doc})["total"] > 30


def test_recover_queue(qapp, tmp_path):
    f = tmp_path / "资料.txt"
    f.write_bytes("笔记".encode())
    queue = tmp_path / "queue.json"
    qapp.setProperty("raQueue", str(queue))
    try:
        with session(tmp_path / "断点") as (s, w):
            p = w.route("import")
            p.enqueue([str(f)])
            wait(w)
            rid = p.items[0]["request_id"]
            assert queue.exists()
        with session(tmp_path / "断点") as (s, w):
            p = w.route("import")
            assert p.items[0]["request_id"] == rid and p.items[0]["state"] == "待导入"
            p.run()
            wait(w)
            assert s.call("document.list")["total"] == 1 and not queue.exists()
    finally:
        qapp.setProperty("raQueue", None)


def test_pdf_and_expansion(qapp, tmp_path):
    import pymupdf
    from research_atlas.services import uid

    file = tmp_path / "原页 甲.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((60, 80), "democracy democratic democracies")
        pdf.save(file)
    with session(tmp_path / "pdf") as (s, w):
        doc = s.call(
            "document.ingest", request_id=uid(), path=str(file), meta={}, ocr="never"
        )["doc_id"]
        r = w.reader(doc)
        wait(w)
        assert not r.img.pixmap().isNull()
        a = w.search("democracy")
        wait(w)
        assert len(a.grid.source.rows) == 1
        a.mode.setCurrentIndex(a.mode.findData("expanded"))
        a.reload()
        wait(w)
        assert len(a.grid.source.rows) == 3


def test_review_and_matrix(qapp, tmp_path):
    from research_atlas.services import uid

    with session(tmp_path / "复核") as (s, w):
        seed(s)
        a = s.call("search", q="公法")["items"][0]["anchor"]
        i = s.save("claim", "待验证", statement="示例")["id"]
        s.save("evidence", "正", target_id=i, anchor=a, role="direct_support")
        s.save("conclusion", "原研究结论", links=[i])
        s.save("evidence", "反", target_id=i, anchor=a, role="direct_refute")
        w.matrix(i)
        wait(w)
        p = w.tabs.currentWidget()
        assert len(p.grid.source.rows) == 2 and "直接反驳 1" in p.counts.text()
        r = w.route("review")
        wait(w)
        assert len(r.grid.source.rows) == 2
        r.grid.selectRow(0)
        r.trace()
        wait(w)
        assert w.tabs.currentWidget().text.textCursor().selectedText() == "公法"
        r.grid.selectRow(0)
        r.comment.setText("已复核，保留原判断")
        r.complete()
        wait(w)
        assert len(r.grid.source.rows) == 1


def test_multipage_tiff(qapp, tmp_path):
    from PIL import Image
    from ra_ui.reader import render, pixmap

    f = tmp_path / "多页 扫描.tif"
    Image.new("RGB", (40, 30), "white").save(
        f, save_all=True, append_images=[Image.new("RGB", (40, 30), "red")]
    )
    second = render(f, 2, 20)(None, lambda: False)
    assert second["ok"]
    assert pixmap(second["data"]).toImage().pixelColor(1, 1).name() == "#ff0000"
    assert render(f, 3, 20)(None, lambda: False)["error"]["code"] == "NOT_FOUND"
    assert render(f, 1, 20)(None, lambda: True)["error"]["code"] == "CANCELLED"
