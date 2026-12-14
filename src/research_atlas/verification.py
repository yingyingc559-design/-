"""Exercise the installed GUI against an isolated synthetic library."""

import hashlib
import json
from time import monotonic, sleep
from pathlib import Path
from contextlib import contextmanager
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton
from ra_core import open_core
from ra_ui import create_window
from ra_ui.window import Picker
from .services import Services, uid


def check(value, message):
    if not value:
        raise RuntimeError(message)


def wait(w):
    end = monotonic() + 40
    while True:
        QApplication.processEvents()
        sleep(0.01)
        QApplication.processEvents()
        if not w.jobs.busy():
            break
        check(monotonic() < end, "后台任务超时")
    bad = [(j.op, j.message) for j in w.jobs.items if j.state == "失败"]
    check(not bad, str(bad))


def click(w, page, name):
    b = page.findChild(QPushButton, name)
    check(b and b.isEnabled(), name)
    QTest.mouseClick(b, Qt.MouseButton.LeftButton)
    wait(w)


@contextmanager
def session(root):
    app = QApplication.instance()
    old = app.property("raUiIni")
    app.setProperty("raUiIni", str(root.parent / (root.name + ".ini")))
    c = open_core(root)
    s = Services(c)
    w = create_window(core_call=c.call, engine_run=s.engine)
    try:
        w.resize(*((1920, 1080) if root.name == "恢复 库" else (1366, 768)))
        w.show()
        wait(w)
        yield s, w
    finally:
        w.jobs.shutdown()
        w.jobs.pool.waitForDone()
        QApplication.processEvents()
        w.close()
        w.deleteLater()
        app.setProperty("raUiIni", old)
        c.close()


def exercise(base, report, shots=None):
    def capture(name):
        if shots:
            shots.mkdir(exist_ok=True, parents=True)
            check(w.grab().save(str(shots / (name + ".png"))), "截图失败")

    from PIL import Image
    from ra_ui.reader import render, pixmap

    tiff = base / "扫描件.tiff"
    Image.new("RGB", (30, 20), "white").save(
        tiff, save_all=True, append_images=[Image.new("RGB", (30, 20), "blue")]
    )
    result = render(tiff, 2, 80)(None, lambda: False)
    check(
        result["ok"]
        and pixmap(result["data"]).toImage().pixelColor(5, 5).blue() == 255
        and pixmap(result["data"]).toImage().pixelColor(5, 5).red() == 0,
        "TIFF 第二帧",
    )
    report["tiff_second_page"] = True
    steps = report["steps"] = []
    root = base / "中文 资料库"
    f = base / "contract_sample.txt"
    f.write_bytes("甲方与乙方\f张三查阅《公法》。".encode())
    with session(root) as (s, w):
        page = w.route("import")
        page.enqueue([str(f)])
        wait(w)
        page.items[0]["meta"]["labels"] = {"2": "十二"}
        click(w, page, "startImport")
        check(page.items[0]["state"] == "已导入", "导入失败")
        doc = page.items[0]["doc_id"]
        steps.append("import")
        w.query.setText("公法")
        QTest.keyClick(w.query, Qt.Key.Key_Return)
        wait(w)
        hits = w.tabs.currentWidget()
        (h,) = hits.grid.source.rows
        a = h["anchor"]
        check(
            (h["doc_id"], h["page"], h["label"], h["start"], h["end"])
            == (doc, 2, "十二", 5, 7),
            "定位偏差",
        )
        check(s.call("citation.resolve", **a)["text"] == "公法", "引文错误")
        report["hit"] = {k: h[k] for k in ("page", "label", "start", "end", "text_rev")}
        hits.grid.selectRow(0)
        click(w, hits, "openSearchHit")
        reader = w.tabs.currentWidget()
        check(reader.text.textCursor().selectedText() == "公法", "选区不匹配")
        click(w, reader, "makeCitation")
        check(w.clip["anchor"] == a, "引文剪贴板")
        check(s.call("citation.list")["items"][0]["anchor"] == a, "引文簿")
        capture("reader")
        steps.append("search-cite")

        def save(editor):
            click(w, editor, "saveRecord")
            check(editor.record["rev"] == 1 and not editor.dirty, "保存" + editor.kind)
            return editor.record["id"]

        person = save(
            w.new(
                "entity", "person", dict(type="person", aliases=["Zhang San"]), "张三"
            )
        )
        w.tabs.setCurrentWidget(reader)
        click(w, reader, "claimSelection")
        claim = w.tabs.currentWidget()
        claim.title.setText("合成资料提及公法")
        claim.links.setText(person)
        target = save(claim)
        w.tabs.setCurrentWidget(reader)
        reader.make("evidence", "direct_support")
        wait(w)
        picker = w.findChild(Picker)
        picker.grid.selectRow(0)
        picker.select()
        evidence = save(w.tabs.currentWidget())
        note = save(
            w.new(
                "note",
                "history",
                dict(type="research", body="合成研究笔记", anchor=a),
                "阅读记录",
                [target],
            )
        )
        steps.append("person-claim-evidence-note")
        capture("note")
    with session(root) as (s, w):
        for kind, i in (
            ("entity", person),
            ("claim", target),
            ("evidence", evidence),
            ("note", note),
        ):
            w.open_record(kind, i)
            wait(w)
            check(w.tabs.currentWidget().record["id"] == i, "重启后对象不匹配")
        anchor = s.call("record.get", kind="evidence", id=evidence)["record"]["fields"][
            "attrs"
        ]["anchor"]
        check(a == anchor, "证据定位")
        book = w.route("bookmarks")
        wait(w)
        check(book.grid.source.rows[0]["anchor"] == a, "重启后引文簿")
        book.grid.selectRow(0)
        book.jump()
        wait(w)
        w.resolve(anchor)
        wait(w)
        check(
            w.tabs.currentWidget().text.textCursor().selectedText() == "公法",
            "原文回跳",
        )
        check(
            s.call(
                "document.revise",
                request_id=uid(),
                doc_id=doc,
                page=2,
                expected_rev=1,
                text="校订本",
            )["text_rev"]
            == 2,
            "校订",
        )
        check(s.call("citation.resolve", **a)["text"] == "公法", "原版本")
        steps.append("restart-revise-resolve")
        export = base / "研究结果.json"
        s.call(
            "export.create",
            format="json",
            dest=str(export),
            allow_private=True,
            request_id=uid(),
        )
        check(note in json.dumps(json.loads(export.read_text("utf-8-sig"))), "导出缺失")
        backup = s.call("backup.create", dest=str(base / "备份.zip"), request_id=uid())
        check(s.call("backup.verify", archive=backup["archive"])["valid"], "备份验证")
        new = base / "恢复 库"
        check(
            s.call(
                "backup.restore",
                archive=backup["archive"],
                new_dir=str(new),
                request_id=uid(),
            )["restored"],
            "恢复",
        )
    with session(new) as (s, w):
        check(
            s.call("document.list")["total"] == 1
            and s.call("record.list")["total"] == 4,
            "恢复数量",
        )
        d = s.call("document.get", doc_id=doc)
        check(
            hashlib.sha256(Path(d["path"]).read_bytes()).hexdigest()
            == d["sha256"]
            == hashlib.sha256(f.read_bytes()).hexdigest(),
            "指纹",
        )
        check(
            s.call("record.get", kind="note", id=note)["record"]["fields"]["attrs"][
                "body"
            ]
            == "合成研究笔记",
            "笔记恢复",
        )
        check(
            s.call("record.get", kind="evidence", id=evidence)["record"]["fields"][
                "attrs"
            ]["target_id"]
            == target,
            "证据恢复",
        )
        check(
            s.call("document.page", doc_id=doc, page=2)["text"] == "校订本",
            "恢复新版本",
        )
        check(s.call("citation.resolve", **a)["text"] == "公法", "恢复旧版本")
        w.route("library")
        wait(w)
        capture("restored-1920")
        steps.append("export-backup-restore")
