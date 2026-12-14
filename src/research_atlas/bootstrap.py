import argparse, json, sys, tempfile, os
from pathlib import Path
from contextlib import ExitStack, closing
from . import __version__
from .paths import Layout


def emit(data, path):
    txt = json.dumps(data, ensure_ascii=False, indent=2)
    if path:
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(txt, encoding="utf8")
    if sys.stdout:
        print(txt)


def application():
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QTranslator, QLibraryInfo
    from PySide6.QtGui import QFont

    app = QApplication.instance() or QApplication(["Research Atlas"])
    app.setApplicationName("Research Atlas")
    app.setApplicationVersion(__version__)
    font = QFont()
    font.setFamilies(["Microsoft YaHei UI", "Noto Sans CJK SC", "Segoe UI", "Arial"])
    app.setFont(font)
    translator = QTranslator(app)
    if translator.load(
        "qtbase_zh_CN", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    ):
        app.installTranslator(translator)
    return app


def welcome(layout):
    from PySide6.QtWidgets import QMessageBox, QFileDialog

    box = QMessageBox()
    box.setWindowTitle("欢迎使用 Research Atlas")
    box.setText("个人跨学科知识与历史研究平台")
    box.setInformativeText(
        "默认离线。先导入文献，再搜索、选中正文并创建引文。请定期备份到其他磁盘。\n当前资料库  "
        + str(layout.library)
    )
    use = box.addButton("使用当前目录", QMessageBox.ButtonRole.AcceptRole)
    demo = box.addButton("独立演示库", QMessageBox.ButtonRole.ActionRole)
    choose = box.addButton("选择资料库", QMessageBox.ButtonRole.ActionRole)
    box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(use)
    box.exec()
    clicked = box.clickedButton()
    if clicked is choose:
        path = QFileDialog.getExistingDirectory(
            None, "选择空目录或含 atlas.sqlite3 的目录", str(layout.home)
        )
        if not path:
            return None
        path = Path(path).resolve()
        if layout.portable and not path.is_relative_to(layout.home.resolve()):
            raise ValueError("便携目录之外")
        return Layout(path / ".atlas", path, layout.portable)
    if clicked is demo:
        return layout.demo()
    return layout if clicked is use else None


def run(args, stack, report):
    from .config import configure
    from .logging_setup import setup
    from .diagnostics import environment
    from .services import Services, uid
    from ra_core import open_core

    layout = Layout.resolve(args)
    if args.self_test:
        if args.data_dir:
            args.data_dir.mkdir(exist_ok=True, parents=True)
        scratch = Path(
            stack.enter_context(tempfile.TemporaryDirectory(dir=args.data_dir))
        ).resolve()
        layout = Layout(scratch, scratch / "store", False)
        import logging

        stack.callback(logging.shutdown)
    layout.prepare()
    setup(layout.home)
    normal = not (args.self_test or args.diagnostics or args.sync_due)
    app = application() if normal or args.self_test else None
    initial = layout
    if not args.self_test:
        selected = layout.home / "settings" / "selected.json"
        if args.demo and normal:
            layout = layout.demo()
        elif normal and (
            args.choose
            or (not selected.exists() and not args.data_dir and not args.safe_mode)
        ):
            layout = welcome(layout)
            if not layout:
                return
        elif not args.data_dir and selected.exists():
            path = json.loads(selected.read_bytes()).get("library")
            if path:
                path = (layout.home / path).resolve() if layout.portable else Path(path)
                if layout.portable and not path.is_relative_to(layout.home.resolve()):
                    raise ValueError("便携资料库必须位于 AtlasData")
                if not (path / "atlas.sqlite3").is_file():
                    raise FileNotFoundError("选定资料库不可用")
                layout = Layout(path / ".atlas", path, layout.portable)
    layout.prepare()
    setup(layout.home)
    configure(layout, args.safe_mode or args.self_test)
    report.update(environment())
    report.update(portable=layout.portable, demo=layout == initial.demo())
    if args.self_test:
        from .verification import exercise

        exercise(scratch, report, args.screenshots)
        return
    core = stack.enter_context(closing(open_core(layout.library)))
    service = Services(core)
    report["library"] = str(layout.library)
    if args.diagnostics:
        report["core"] = service.call("system.info")
        report["engine"] = service.call("engine.info")
        report["integrity"] = service.call("system.integrity")
        if report["integrity"].get("valid") is False:
            raise RuntimeError("资料库完整性错误")
        return
    if args.sync_due:
        from .sync import sync_due

        report["jobs"] = sync_due(service, layout.home)
        if any(j["state"] not in ("done", "waiting") for j in report["jobs"]):
            raise RuntimeError("计划任务未全部完成")
        return
    from ra_ui import create_window
    from ra_engine.base import atomic
    from .shutdown import drain
    from PySide6.QtGui import QAction

    if layout == initial.demo():
        from .demo import seed

        marker = layout.home / "settings" / "demo-v1.json"
        if not marker.exists():
            if (
                (layout.library / "atlas.sqlite3").is_file()
                and service.call("document.list")["total"]
                and not (layout.home / "settings" / "seeding").exists()
            ):
                raise RuntimeError("已有资料库不能用作演示库")
            (layout.home / "settings" / "seeding").touch()
            seed(service)
            atomic(marker, dict(seeded=True))
    elif not args.data_dir and not args.safe_mode:
        chosen = (
            layout.library.relative_to(initial.home.resolve())
            if initial.portable
            else layout.library
        )
        atomic(selected, dict(library=str(chosen) if layout != initial else None))
    app.setProperty(
        "raConfig",
        str(layout.home / "settings" / "config.json") if not args.safe_mode else "",
    )
    app.setProperty(
        "raUiIni",
        str(layout.home / "settings" / ("safe.ini" if args.safe_mode else "ui.ini")),
    )
    app.setProperty(
        "raQueue",
        str(layout.home / "settings" / "pending.json") if not args.safe_mode else "",
    )
    window = create_window(core_call=core.call, engine_run=service.engine)
    stack.callback(drain, window)
    window.setWindowTitle(
        "Research Atlas "
        + __version__
        + (" · 独立演示库" if report["demo"] else " · 研究工作台")
    )
    window.statusBar().showMessage("资料库  " + str(layout.library))
    if not args.safe_mode and Path(app.property("raQueue")).is_file():
        window.route("import")
    from PySide6.QtCore import QProcess

    def another(flag):
        args = [] if getattr(sys, "frozen", False) else ["-m", "research_atlas"]
        if layout.portable:
            args.append("--portable")
        if not QProcess.startDetached(sys.executable, args + [flag]):
            window.notify("无法启动第二个资料库窗口", True)

    menu = window.menuBar().addMenu("资料库")
    for title, flag in [("在新窗口选择资料库", "--choose"), ("独立演示库", "--demo")]:
        action = QAction(title, window)
        action.triggered.connect(lambda checked=False, f=flag: another(f))
        menu.addAction(action)
    window.show()
    if app.exec() != 0:
        raise RuntimeError("Qt 运行异常")


def main():
    p = argparse.ArgumentParser(prog="ResearchAtlas")
    p.add_argument("--data-dir", type=Path)
    p.add_argument("--report", type=Path)
    p.add_argument("--screenshots", type=Path)
    for name in ("safe-mode", "portable", "demo", "choose"):
        p.add_argument("--" + name, action="store_true")
    mode = p.add_mutually_exclusive_group()
    for name in ("version", "diagnostics", "self-test", "sync-due"):
        mode.add_argument("--" + name, action="store_true")
    args = p.parse_args()
    if args.version:
        if args.report:
            emit(dict(version=__version__), args.report)
        elif sys.stdout:
            print(__version__)
        return 0
    report = {"ok": False, "version": __version__}
    if args.self_test and not args.report:
        args.report = (
            args.data_dir or Path(tempfile.gettempdir())
        ) / "atlas-self-test.json"
    try:
        with ExitStack() as stack:
            run(args, stack, report)
        report["ok"] = True
    except Exception as exc:
        from .logging_setup import failure

        failure(*sys.exc_info())
        report.update(
            error=type(exc).__name__,
            op=getattr(exc, "op", None),
            code=getattr(exc, "code", None),
        )
        if not (args.self_test or args.diagnostics or args.sync_due):
            from PySide6.QtWidgets import QMessageBox

            app = application()
            QMessageBox.critical(
                None,
                "Research Atlas",
                "启动或运行失败。请检查目录写入权限、数据库和 logs/atlas.log。便携版必须使用可写的 AtlasData。可用 --choose 重新选库。\n"
                + type(exc).__name__,
            )
    if args.report or args.diagnostics or args.sync_due:
        emit(report, args.report)
    return 0 if report["ok"] else 1
