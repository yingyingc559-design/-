import threading
from uuid import uuid4
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QMainWindow,QPushButton,QApplication
from ra_ui.schema import DOMAINS
from ra_ui.reader import Reader
from ra_ui.records import Editor


def wait(qtbot,w):
    qtbot.waitUntil(lambda:not w.jobs.busy(),timeout=10000)


def click(qtbot,page,name):
    button = page.findChild(QPushButton,name)
    assert button and button.isEnabled()
    qtbot.mouseClick(button,Qt.MouseButton.LeftButton)


def test_window(window,qtbot,services,qapp):
    w = window
    assert isinstance(w,QMainWindow) and QApplication.instance() is qapp
    assert w.tabs.currentWidget().key=="home"
    w.route("library")
    wait(qtbot,w)
    assert w.tabs.currentWidget().grid.source.rowCount()>=5
    assert w.route("library") is w.tabs.currentWidget()
    for size in [(1366,768),(1920,1080),(2560,1440),(850,530)]:
        w.resize(*size)
        qtbot.wait(20)
        assert w.tabs.width()>100
    assert w.dock.isHidden()
    before = w.styleSheet()
    w.toggle_theme()
    assert before!=w.styleSheet()
    info = [r for r in services[0].calls if r[0]=="system.info"]
    assert info and info[-1][2]!=threading.get_ident()


def test_search_reader(window,qtbot,services):
    w = window
    w.query.setText("公法")
    qtbot.keyClick(w.query,Qt.Key.Key_Return)
    wait(qtbot,w)
    hits = w.tabs.currentWidget()
    assert hits.grid.source.rowCount()==1
    hits.grid.selectRow(0)
    click(qtbot,hits,"openSearchHit")
    wait(qtbot,w)
    reader = w.tabs.currentWidget()
    assert isinstance(reader,Reader)
    assert reader.page["page"]==2 and reader.text.textCursor().selectedText()=="公法"
    click(qtbot,reader,"makeCitation")
    assert w.clip["anchor"]["start"]==5
    click(qtbot,reader,"claimSelection")
    editor = w.tabs.currentWidget()
    assert editor.kind=="claim" and editor.inputs["statement"].toPlainText()=="公法"
    editor.title.setText("文献中提及法典")
    click(qtbot,editor,"saveRecord")
    wait(qtbot,w)
    assert editor.record["rev"]==1 and not editor.dirty
    w.tabs.setCurrentWidget(reader)
    qtbot.wait(20)
    reader.make("evidence","direct_support")
    from ra_ui.window import Picker
    picker = w.findChild(Picker)
    assert picker
    wait(qtbot,w)
    picker.grid.selectRow(0)
    picker.select()
    evidence = w.tabs.currentWidget()
    assert evidence.kind=="evidence"
    evidence.save()
    wait(qtbot,w)
    a = evidence.record["fields"]["attrs"]
    assert a["anchor"]==w.clip["anchor"] and a["role"]=="direct_support"
    assert a["target_id"] in evidence.record["fields"]["links"]


def test_real_cursor(window,qtbot,services):
    c,_ = services
    doc = next(d for d in c.docs.values() if d["meta"]["title"]=="文字定位测试")
    r = window.reader(doc["doc_id"])
    wait(qtbot,window)
    cur = r.text.textCursor()
    cur.setPosition(1)
    cur.setPosition(7,QTextCursor.MoveMode.KeepAnchor)
    r.text.setTextCursor(cur)
    a = r.selection()
    assert (a["start"],a["end"])==(1,5)
    assert c.call("citation.resolve",a)["data"]["text"]=="😀e\u0301𠀀"
    r.revised.setPlainText("全新版本")
    r.save()
    wait(qtbot,window)
    assert r.page["text_rev"]==2
    window.resolve(a)
    wait(qtbot,window)
    assert window.tabs.currentWidget().page["text_rev"]==1


@pytest.mark.parametrize("domain",[k for k in DOMAINS if k!="general"])
def test_specialist_workflow(window,qtbot,services,domain):
    w = window
    page = w.route("domain:"+domain)
    wait(qtbot,w)
    assert page.grid.source.rows and page.compare.source.rows
    if domain=="religion":
        assert page.pivot.source.rowCount()==1
        assert page.pivot.source.columnCount()==5
    page.grid.selectRow(0)
    page.open_item()
    wait(qtbot,w)
    edit = w.tabs.currentWidget()
    assert isinstance(edit,Editor)
    original = edit.record["rev"]
    edit.title.setText("验收 · "+domain)
    edit.save()
    wait(qtbot,w)
    assert edit.record["rev"]==original+1, edit.feedback.text()
    i = edit.record["id"]
    assert services[0].records[i]["fields"]["domain"]==domain
    page.q.setText("验收 · "+domain)
    page.reload()
    wait(qtbot,w)
    assert len(page.compare.source.rows)==1
    assert page.compare.source.rows[0]["id"]==i


def test_conflict_preserves_draft(window,qtbot,services,monkeypatch):
    c,_ = services
    r = next(iter(c.records.values()))
    window.record(r)
    wait(qtbot,window)
    edit = window.tabs.currentWidget()
    edit.title.setText("我的草稿")
    result = c.call("record.save",dict(kind=r["kind"],id=r["id"],expected_rev=r["rev"],
                      fields={**r["fields"],"title":"其他编辑"},request_id=str(uuid4())))
    assert result["ok"]
    monkeypatch.setattr("ra_ui.records.dialog",lambda *a,**kw:False)
    edit.save()
    wait(qtbot,window)
    assert edit.title.text()=="我的草稿" and edit.dirty
    assert c.records[r["id"]]["fields"]["title"]=="其他编辑"
    assert "CONFLICT" in edit.feedback.text()


def test_progress_cancel_and_privacy(window,qtbot,services):
    _,e = services
    e.delay = .08
    p = window.route("ai")
    p.question.setPlainText("公法")
    p.ask()
    qtbot.waitUntil(lambda:p.job.count>0,timeout=5000)
    p.stop()
    wait(qtbot,window)
    assert p.job.state=="已取消"
    assert e.calls[-1][1]["options"]["allow_remote"] is False
    assert e.calls[-1][2]!=threading.get_ident()
    window.engine_info = {}
    n = len(e.calls)
    p.ask()
    assert len(e.calls)==n and "阻止" in p.feedback.text()


def test_feedback(window,qtbot,services):
    c,_ = services
    c.fail["document.list"] = "DENIED"
    lib = window.route("library")
    wait(qtbot,window)
    assert "DENIED" in lib.feedback.text()
    assert not lib.grid.source.rows


def test_graph_and_reports(window,qtbot):
    for name in ("network","timeline","map","matrix","report","jobs","settings","analysis","backup","compare","sources","import"):
        p = window.route(name)
        wait(qtbot,window)
        assert p is window.tabs.currentWidget()
        if name in ("network","timeline","map"):
            assert p.view.scene().items()
    assert not [j for j in window.jobs.items if j.state=="失败"]


def test_ingest(window,qtbot,tmp_path,services):
    path = tmp_path/"test.txt"
    path.write_text("第一页\f第二页",encoding="utf-8")
    p = window.route("import")
    p.enqueue([str(path),str(path)])
    wait(qtbot,window)
    assert len(p.items)==1
    p.run()
    wait(qtbot,window)
    assert p.items[0]["state"]=="已导入"
    assert services[0].docs[p.items[0]["doc_id"]]["meta"]["allow_remote"] is False
