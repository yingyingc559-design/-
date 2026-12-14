"""Standalone preview only, with temporary preferences and synthetic services."""
import os
import sys
import tempfile
import argparse
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"src"),str(ROOT/"tests"/"c")]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--offscreen",action="store_true")
    parser.add_argument("--shots",type=Path)
    parser.add_argument("--smoke",action="store_true")
    parser.add_argument("--width",type=int,default=1366)
    parser.add_argument("--height",type=int,default=768)
    parser.add_argument("--dark",action="store_true")
    args = parser.parse_args()
    if args.offscreen:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from ra_ui import create_window
    from fakes import seed
    app = QApplication(sys.argv[:1])
    with tempfile.TemporaryDirectory() as tmp:
        app.setProperty("raUiIni",str(Path(tmp)/"preview.ini"))
        core,engine = seed(ROOT)
        win = create_window(core_call=core.call,engine_run=engine)
        win.resize(args.width,args.height)
        if args.dark:
            win.toggle_theme()
        win.show()
        result = []
        if args.shots or args.smoke:
            def first(kind,domain):
                return next(r for r in core.records.values() if r["kind"]==kind and r["fields"]["domain"]==domain)
            def person():
                win.record(first("entity","person"))
            def domain(name):
                win.route("domain:"+name).tabs.setCurrentIndex(1)
            def ai():
                p = win.route("ai")
                p.question.setPlainText("公法")
                p.ask()
            steps = iter([("01-home",lambda:win.route("home")),("02-library",lambda:win.route("library")),
                ("03-reader",lambda:win.reader(next(iter(core.docs)),first("evidence","case")["fields"]["attrs"]["anchor"])),
                ("04-search",lambda:win.search("公法")),("05-person",person),("06-case",lambda:win.route("matrix")),
                ("07-enterprise",lambda:domain("enterprise")),("08-religion",lambda:domain("religion")),
                ("09-network",lambda:win.route("network")),("10-timeline",lambda:win.route("timeline")),
                ("11-ai",ai),("12-settings",lambda:win.route("settings")),("13-map",lambda:win.route("map"))])
            def fail(msg):
                print(msg,file=sys.stderr)
                result.append(1)
                win.close()
            def step():
                if win.jobs.busy():
                    return QTimer.singleShot(80,step)
                pair = next(steps,None)
                if not pair:
                    return win.close()
                try:
                    name,action = pair
                    action()
                    QTimer.singleShot(220,lambda:capture(name))
                except Exception as exc:
                    fail(repr(exc))
            def capture(name):
                if win.jobs.busy():
                    return QTimer.singleShot(80,lambda:capture(name))
                try:
                    errors = [j.op+" "+j.message for j in win.jobs.items if j.state=="失败"]
                    if errors:
                        raise RuntimeError(errors)
                    if name=="08-religion" and win.tabs.currentWidget().tabs.currentIndex()!=2:
                        if not win.tabs.currentWidget().tabs.isTabVisible(2):
                            raise RuntimeError("逐段对照页无法显示")
                        win.tabs.currentWidget().tabs.setCurrentIndex(2)
                        return QTimer.singleShot(120,lambda:capture(name))
                    pix = win.grab()
                    if pix.isNull():
                        raise RuntimeError("渲染失败")
                    if args.shots:
                        args.shots.mkdir(parents=True,exist_ok=True)
                        if not pix.save(str(args.shots/(name+".png"))):
                            raise RuntimeError("截图写入失败")
                    print(name,app.platformName(),pix.width(),pix.height())
                    QTimer.singleShot(30,step)
                except Exception as e:
                    fail(repr(e))
            QTimer.singleShot(200,step)
        code = app.exec()
        core.close()
        return code or int(bool(result))


if __name__=="__main__":
    raise SystemExit(main())
