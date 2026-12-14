"""RA/1.0 native workbench. The host provides QApplication and the two adapters."""

from PySide6.QtCore import QSettings, QTimer, QEvent
from PySide6.QtGui import QAction, QKeySequence, QIcon
from PySide6.QtWidgets import (
    QMainWindow,
    QDockWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QToolBar,
    QApplication,
    QInputDialog,
    QProgressBar,
    QStatusBar,
)
from .widgets import *
from .jobs import Jobs
from .archive import Reviews, Bookmarks, Identity, Templates
from .records import Editor, Records, Matrix, REC_COLS
from .reader import Reader, Compare
from .library import Library, Queue, Search, DOC_COLS
from .visual import Visual, Analysis
from .tools import Assistant, Settings, Backup, Tasks, Report, Sources
from .schema import *
from .exporter import write_export

SECTIONS = [
    (
        "研究工作台",
        "Workspace",
        [
            ("home", "首页", "Home"),
            ("recent", "最近阅读", "Recent"),
            ("favorites", "收藏夹", "Favorites"),
            ("project", "研究专题", "Projects"),
            ("pending", "待核查事项", "Review"),
            ("review", "证据复核", "Reassess"),
            ("bookmarks", "引文簿", "Citations"),
            ("identity", "身份核对", "Identity"),
            ("jobs", "任务中心", "Tasks"),
        ],
    ),
    (
        "资料管理",
        "Library",
        [
            ("library", "数字图书馆", "Library"),
            ("import", "批量导入", "Import"),
            ("templates", "模板导入", "Templates"),
            ("search", "全文搜索", "Search"),
            ("read", "文献阅读", "Reader"),
            ("sources", "资料来源与提取", "Sources"),
            ("compare", "版本与多语言对照", "Compare"),
            ("correct", "OCR 校订", "OCR review"),
        ],
    ),
    (
        "研究对象",
        "Objects",
        [(f"type:{k}", v, k.replace("_", " ").title()) for k, v in TYPES.items()]
        + [
            ("event", "历史事件", "Events"),
            ("relation", "关系", "Relations"),
            ("metric", "指标", "Metrics"),
        ],
    ),
    (
        "专业研究",
        "Research",
        [
            (f"domain:{k}", v, k.title() + " research")
            for k, v in DOMAINS.items()
            if k != "general"
        ],
    ),
    (
        "研究工具",
        "Tools",
        [
            ("network", "知识图谱", "Graph"),
            ("timeline", "历史时间轴", "Timeline"),
            ("map", "历史地图", "Map"),
            ("claim", "事实主张", "Claims"),
            ("matrix", "证据管理", "Evidence"),
            ("hypothesis", "假说管理", "Hypotheses"),
            ("analysis", "统计分析", "Analysis"),
            ("ai", "AI 研究助手", "Assistant"),
        ],
    ),
    (
        "个人知识管理",
        "Knowledge",
        [
            ("note", "研究笔记", "Notes"),
            ("articles", "知识文章", "Articles"),
            ("questions", "待研究问题", "Questions"),
            ("watch", "追踪规则", "Watches"),
            ("conclusion", "研究结论", "Conclusions"),
            ("report", "报告与导出", "Report"),
        ],
    ),
    (
        "系统",
        "System",
        [
            ("settings", "设置与隐私", "Settings"),
            ("backup", "备份与恢复", "Backup"),
            ("diagnostics", "系统诊断", "Diagnostics"),
            ("help", "帮助", "Help"),
        ],
    ),
]

SCOPE = {
    "full": "全文",
    "person": "人物",
    "organization": "组织",
    "event": "事件",
    "case": "案件",
    "concept": "概念",
    "note": "笔记",
    "evidence": "证据",
    "doc": "书目",
}


class Picker(QDialog):
    def __init__(self, app, callback, kind=None, doc=False):
        super().__init__(app)
        self.app, self.callback, self.doc = app, callback, doc
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle("选择文献" if doc else "选择知识记录")
        self.resize(740, 470)
        self.kind = box({kind: KINDS[kind]} if kind else KINDS, "pickerKind")
        self.q = line("书名或记录关键词", "pickerQuery")
        self.grid = Grid(DOC_COLS if doc else REC_COLS, "pickerTable")
        self.info = label("", "pickerInfo", True)
        toolbar = row(self.kind, (self.q, 1), btn("查询", self.fetch))
        self.kind.setVisible(not doc)
        lay = QVBoxLayout(self)
        lay.addWidget(toolbar)
        lay.addWidget(self.grid)
        lay.addWidget(self.info)
        lay.addWidget(
            row(
                btn("上一页", lambda: self.fetch(max(0, self.offset - 50))),
                btn("下一页", self.next_page),
                None,
                btn("选择", self.select, "chooseRecord", "primary"),
            )
        )
        self.q.returnPressed.connect(lambda: self.fetch())
        self.grid.opened.connect(lambda r: self.select())
        self.offset = self.total = 0
        self.fetch()

    def next_page(self):
        if self.offset + 50 < self.total:
            self.fetch(self.offset + 50)

    def fetch(self, n=0):
        q = self.q.text().strip()
        params = dict(
            filters={("title" if self.doc else "q"): q} if q else {}, offset=n, limit=50
        )
        if not self.doc:
            params["kind"] = self.kind.currentData()
        self.grid.fill([])

        def done(d):
            self.grid.fill(d["items"])
            self.offset, self.total = n, d["total"]
            self.info.setText(f"第 {n // 50 + 1} 页 · 共 {self.total} 项")

        self.app.jobs.call(
            self,
            "document.list" if self.doc else "record.list",
            params,
            done,
            key="picker",
            fail=lambda e: self.info.setText(safe(e["message"])),
        )

    def select(self):
        if r := self.grid.item():
            callback = self.callback
            self.accept()
            callback(r)
        else:
            self.info.setText("请先选择记录")


class Home(Page):
    def __init__(self, app, mode="home"):
        super().__init__(
            app,
            {"home": "研究工作台", "recent": "最近阅读", "favorites": "收藏夹"}[mode],
        )
        self.mode = mode
        if mode == "home":
            self.add(
                bar(
                    btn(
                        "导入资料", lambda: app.route("import"), "homeImport", "primary"
                    ),
                    btn("全文检索", lambda: app.route("search")),
                    btn("新建笔记", lambda: app.new("note")),
                    btn("核查证据", lambda: app.matrix()),
                    btn("研究专题", lambda: app.route("project")),
                )
            )
            self.add(
                label("文献速览   /   双击阅读，选中后在右侧核对来源", "sectionTitle")
            )
        self.grid = self.add(Grid(DOC_COLS, "homeDocuments"), 2)
        self.grid.opened.connect(lambda r: app.reader(r["doc_id"]))
        self.grid.picked.connect(app.inspect)
        self.add(
            bar(
                btn("刷新", self.reload),
                btn("收藏切换", self.star),
                btn("数字图书馆", lambda: app.library()),
            )
        )
        if mode == "home":
            self.add(label("待核查主张", "sectionTitle"))
            self.pending = self.add(Grid(REC_COLS, "homeClaims"), 1)
            self.pending.opened.connect(app.record)
            self.pending.picked.connect(app.inspect)
        self.reload()

    def star(self):
        if self.grid.item():
            self.app.favorite(self.grid.item()["doc_id"])
            self.reload()

    def reload(self):
        if self.mode == "home":
            self.call(
                "document.list",
                dict(filters={}, offset=0, limit=20),
                lambda d: self.grid.fill(d["items"]),
                key="docs",
            )
            self.call(
                "record.list",
                dict(kind="claim", filters={"status": "pending"}, offset=0, limit=20),
                lambda d: self.pending.fill(d["items"]),
                key="claims",
            )
        else:
            ids = self.app.saved(self.mode)
            self.grid.fill([])
            self.msg(f"本机共 {len(ids)} 项 · 仅保存标识符")
            self.items = {}
            for i in ids:

                def done(d, ids=ids):
                    self.items[d["doc_id"]] = d
                    self.grid.fill([self.items[x] for x in ids if x in self.items])

                self.call("document.get", {"doc_id": i}, done, key=i)


class Workbench(QMainWindow):
    def __init__(self, core_call, engine_run, parent):
        super().__init__(parent)
        named(self, "researchAtlasWindow")
        self.setWindowTitle("Research Atlas   /   研究工作台")
        self.setWindowIcon(
            QIcon(str(Path(__file__).parent / "resources" / "atlas.svg"))
        )
        self.setAcceptDrops(True)
        self.resize(1380, 870)
        self.setMinimumSize(580, 350)
        ini = QApplication.instance().property("raUiIni")
        self.settings = (
            QSettings(ini, QSettings.Format.IniFormat)
            if ini
            else QSettings("ResearchAtlas", "RA-Desktop")
        )
        self.jobs = Jobs(self, core_call, engine_run)
        self.inspected = self.clip = None
        self.core_info, self.engine_info = {}, {}
        self.tabs = named(QTabWidget(), "workspaceTabs")
        self.tabs.setMovable(True)
        self.tabs.setTabsClosable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.setElideMode(Qt.TextElideMode.ElideRight)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.setCentralWidget(self.tabs)
        self.tree = named(QTreeWidget(), "navigationTree")
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.setUniformRowHeights(True)
        self.tree.setExpandsOnDoubleClick(False)
        self.tree.itemClicked.connect(self.nav_click)
        self.tree.installEventFilter(self)
        self.left = self.add_dock("功能导航", "navigationDock", self.tree, True)
        self.details = memo("", "inspectorText", True)
        self.brief = memo("", "inspectorSummary", True)
        self.detail_tabs = QTabWidget()
        self.detail_tabs.addTab(self.brief, "摘要")
        self.detail_tabs.addTab(self.details, "字段")
        self.cover = label("", "coverPreview")
        self.cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.dock = self.add_dock(
            "资料与证据",
            "inspectionDock",
            panel(
                self.cover,
                self.detail_tabs,
                btn("打开详情或引文", self.open_inspected),
                margin=7,
            ),
        )
        self.resizeDocks([self.left, self.dock], [188, 270], Qt.Orientation.Horizontal)
        self.toolbar = named(QToolBar(), "globalToolbar")
        self.toolbar.setMovable(False)
        self.addToolBar(self.toolbar)
        self.scope = box(SCOPE, "searchScope")
        self.query = line("搜索文献、对象和证据    Ctrl+K", "globalQuery")
        self.query.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.query.returnPressed.connect(self.global_search)
        self.toolbar.addAction(self.left.toggleViewAction())
        self.toolbar.addWidget(self.scope)
        self.toolbar.addWidget(self.query)
        self.toolbar.addWidget(
            btn("搜索", self.global_search, "globalSearch", "primary")
        )
        self.toolbar.addSeparator()
        for title, fn in [
            ("新笔记", lambda: self.new("note")),
            ("导入", lambda: self.route("import")),
            ("跳转", self.quick),
        ]:
            self.toolbar.addWidget(btn(title, fn))
        self.toolbar.addAction(self.dock.toggleViewAction())
        self.status = named(QStatusBar(), "statusBar")
        self.setStatusBar(self.status)
        self.progress = named(QProgressBar(), "taskProgress")
        self.progress.setFixedWidth(112)
        self.status.addPermanentWidget(self.progress)
        self.tasks = btn("任务", lambda: self.route("jobs"), "openTasks")
        self.status.addPermanentWidget(self.tasks)
        self.jobs.changed.connect(self.update_tasks)
        self.jobs.notice.connect(self.notify)
        self.jobs.idle.connect(self.idle)
        self.menu_items = []
        self.make_menus()
        self.theme()
        self.navigation()
        self.route("home")
        if self.setting("remember", "yes") == "yes":
            if self.settings.contains("geometry"):
                self.restoreGeometry(self.settings.value("geometry"))
            if self.settings.contains("state"):
                self.restoreState(self.settings.value("state"))
            for key in self.saved("tabs")[:15]:
                if key.startswith("read:"):
                    self.reader(key.split(":")[1])
                elif key.startswith("record:"):
                    parts = key.split(":")
                    if len(parts) == 3 and parts[1] in KINDS:
                        self.open_record(parts[1], parts[2])
                elif key in self.routes and key not in ("read", "correct", "import"):
                    self.route(key)
        self.diagnose()
        self.update_tasks()

    def setting(self, key, fallback):
        return self.settings.value(key, fallback)

    def saved(self, key):
        try:
            value = json.loads(self.setting(key, "[]"))
            return (
                [x for x in value if isinstance(x, str)]
                if isinstance(value, list)
                else []
            )
        except (ValueError, TypeError):
            return []

    def remember(self, d):
        if self.setting("remember", "yes") == "yes":
            i = d["doc_id"]
            self.settings.setValue(
                "recent",
                json.dumps([i] + [x for x in self.saved("recent") if x != i][:29]),
            )

    def favorite(self, i):
        fav = self.saved("favorites")
        if i in fav:
            fav.remove(i)
            self.notify("已取消收藏")
        else:
            fav.insert(0, i)
            self.notify("已加入收藏")
        self.settings.setValue("favorites", json.dumps(fav))

    def add_dock(self, title, name, widget, left=False):
        d = named(QDockWidget(title, self), name)
        d.setWidget(widget)
        d.setMinimumWidth(150)
        self.addDockWidget(
            Qt.DockWidgetArea.LeftDockWidgetArea
            if left
            else Qt.DockWidgetArea.RightDockWidgetArea,
            d,
        )
        return d

    def make_menus(self):
        for zh, en, entries in [
            (
                "文件",
                "File",
                [
                    ("导入资料", "Import", "Ctrl+I", "import"),
                    ("新建笔记", "New note", "Ctrl+N", lambda: self.new("note")),
                    ("报告与导出", "Report", "Ctrl+Shift+E", "report"),
                    (
                        "关闭标签",
                        "Close tab",
                        "Ctrl+W",
                        lambda: self.close_tab(self.tabs.currentIndex()),
                    ),
                ],
            ),
            (
                "查找",
                "Find",
                [
                    ("全局搜索", "Search", "Ctrl+K", self.query.setFocus),
                    ("快速跳转", "Jump", "Ctrl+P", self.quick),
                    ("保存记录", "Save", "Ctrl+S", self.save_current),
                    ("切换主题", "Theme", "Ctrl+Shift+T", self.toggle_theme),
                ],
            ),
            (
                "视图",
                "View",
                [
                    (
                        "功能导航",
                        "Navigation",
                        "F6",
                        self.left.toggleViewAction().trigger,
                    ),
                    (
                        "资料检查",
                        "Inspector",
                        "F7",
                        self.dock.toggleViewAction().trigger,
                    ),
                    ("设置中心", "Settings", "Ctrl+,", "settings"),
                    ("帮助", "Help", "F1", "help"),
                ],
            ),
        ]:
            m = self.menuBar().addMenu(zh)
            self.menu_items.append((m.menuAction(), zh, en))
            for name, english, shortcut, fn in entries:
                action = QAction(name, self)
                action.setShortcut(QKeySequence(shortcut))
                action.triggered.connect(
                    lambda checked=False, f=fn: (
                        self.route(f) if isinstance(f, str) else f()
                    )
                )
                m.addAction(action)
                self.menu_items.append((action, name, english))

    def save_current(self):
        page = self.tabs.currentWidget()
        if isinstance(page, (Editor, Reader)):
            page.save()
        else:
            self.notify("请在记录编辑器或文献校订页保存")

    def navigation(self):
        self.tree.clear()
        self.routes = {}
        english = self.setting("language", "zh") == "en"
        for action, zh, en in self.menu_items:
            action.setText(en if english else zh)
        for j, (zh, en, items) in enumerate(SECTIONS):
            root = QTreeWidgetItem(self.tree, [en if english else zh])
            font = root.font(0)
            font.setBold(True)
            root.setFont(0, font)
            for k, z, e in items:
                name = e if english else z
                child = QTreeWidgetItem(root, [name])
                child.setData(0, Qt.ItemDataRole.UserRole, k)
                self.routes[k] = name
            root.setExpanded(j in (0, 1, 3))

    def nav_click(self, item, col):
        if key := item.data(0, Qt.ItemDataRole.UserRole):
            self.route(key)
        else:
            item.setExpanded(not item.isExpanded())

    def eventFilter(self, obj, e):
        if obj is getattr(self, "tree", None) and e.type() == QEvent.Type.KeyPress:
            if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and obj.currentItem():
                self.nav_click(obj.currentItem(), 0)
                return True
        return super().eventFilter(obj, e)

    def quick(self):
        value, ok = QInputDialog.getItem(
            self, "快速跳转", "输入页面名称", list(self.routes.values()), 0, True
        )
        if ok:
            key = next(
                (k for k, t in self.routes.items() if value.casefold() in t.casefold()),
                None,
            )
            if key:
                self.route(key)
            else:
                self.notify("未匹配到页面", True)

    def global_search(self):
        q, k = self.query.text().strip(), self.scope.currentData()
        if k == "full":
            return self.search(q)
        if k == "doc":
            return self.library(q)
        kind = "entity" if k in TYPES else k
        self.tab(
            "query:" + uid(),
            "查找 · " + q,
            Records(self, kind=kind, subtype=k if k in TYPES else None, query=q),
        )

    def lookup(self, key):
        return next(
            (
                self.tabs.widget(i)
                for i in range(self.tabs.count())
                if self.tabs.widget(i).key == key
            ),
            None,
        )

    def tab(self, key, title, page):
        page.key = key
        page.setObjectName("page_" + key.split(":")[0])
        idx = self.tabs.addTab(page, title[:20])
        self.tabs.setTabToolTip(idx, title)
        self.tabs.setCurrentIndex(idx)
        self.compact(page)
        return page

    def route(self, key):
        if old := self.lookup(key):
            self.tabs.setCurrentWidget(old)
            if isinstance(old, (Home, Reviews, Bookmarks, Matrix)):
                old.reload()
            return old
        if key in ("read", "correct"):

            def chosen(r):
                p = self.reader(r["doc_id"])
                if key == "correct":
                    p.middle.setCurrentIndex(2)

            return self.choose_doc(chosen)
        if key in ("home", "recent", "favorites"):
            p = Home(self, key)
        elif key.startswith("type:"):
            p = Records(self, kind="entity", subtype=key.split(":")[1])
        elif key.startswith("domain:"):
            p = Records(self, domain=key.split(":")[1])
        elif key in KINDS:
            p = Records(self, kind=key)
        elif key == "pending":
            p = Records(self, kind="claim", status="pending")
        elif key in ("articles", "questions"):
            p = Records(
                self,
                kind="note",
                note_type="article" if key == "articles" else "question",
            )
        elif key in ("timeline", "network", "map"):
            p = Visual(self, key)
        elif key in ("diagnostics", "help"):
            p = Page(self, self.routes[key])
            if key == "diagnostics":
                p.add(btn("重新检测", self.diagnose))
                p.output = p.add(memo(self.info_text(), "diagnosticReport", True), 1)
            else:
                p.add(memo(HELP, "helpText", True), 1)
        else:
            p = {
                "templates": Templates,
                "bookmarks": Bookmarks,
                "review": Reviews,
                "identity": Identity,
                "library": Library,
                "search": Search,
                "import": Queue,
                "matrix": Matrix,
                "ai": Assistant,
                "compare": Compare,
                "analysis": Analysis,
                "sources": Sources,
                "report": Report,
                "jobs": Tasks,
                "settings": Settings,
                "backup": Backup,
            }[key](self)
        return self.tab(key, self.routes[key], p)

    def library(self, title=""):
        if not title:
            return self.route("library")
        return self.tab("bookQuery:" + uid(), "书目检索", Library(self, title))

    def search(self, q):
        return (
            self.tab("hits:" + uid(), "搜索 · " + q, Search(self, q))
            if q
            else self.route("search")
        )

    def reader(self, doc_id, anchor=None, related=False):
        key = "citation:" + uid() if anchor else "read:" + doc_id
        p = self.lookup(key)
        if p:
            self.tabs.setCurrentWidget(p)
        else:
            p = self.tab(
                key, "原引文" if anchor else "阅读", Reader(self, doc_id, anchor)
            )
        if related:
            p.right.show()
            p.related()
        return p

    def show_citations(self, anchors):
        if not anchors:
            return self.notify("没有关联引文", True)
        if len(anchors) == 1:
            return self.resolve(anchors[0])
        n, ok = QInputDialog.getInt(self, "原引文", "选择引文序号", 1, 1, len(anchors))
        if ok:
            self.resolve(anchors[n - 1])

    def resolve(self, a):
        def done(d):
            if d["anchor"] != a:
                return self.notify("返回的引文定位不一致", True)
            self.clip = {"anchor": a, "text": d["text"]}
            self.inspect(d)
            self.reader(a["doc_id"], a)

        self.jobs.call(self, "citation.resolve", a, done)

    def new(self, kind, domain="general", a=None, title="", links=None):
        fields = dict(
            title=title,
            domain=domain,
            status="pending",
            attrs=a or {},
            links=links or [],
        )
        return self.tab(
            "draft:" + uid(),
            "新建" + KINDS[kind],
            Editor(self, dict(kind=kind, id=None, rev=None, fields=fields)),
        )

    def record(self, r):
        return self.open_record(r["kind"], r["id"])

    def open_record(self, kind, i):
        key = f"record:{kind}:{i}"
        if old := self.lookup(key):
            self.tabs.setCurrentWidget(old)
            return old

        def done(d):
            if not self.lookup(key):
                self.tab(key, d["record"]["fields"]["title"], Editor(self, d["record"]))

        self.jobs.call(self, "record.get", dict(kind=kind, id=i), done, key=key)

    def rekey(self, p, r):
        p.key = "record:" + r["kind"] + ":" + r["id"]
        self.title_for(p, r["fields"]["title"])

    def title_for(self, p, title):
        n = self.tabs.indexOf(p)
        if n >= 0:
            self.tabs.setTabText(n, title[:20])
            self.tabs.setTabToolTip(n, title)

    def matrix(self, i=""):
        if i:
            return self.tab("target:" + uid(), "证据矩阵", Matrix(self, i))
        return self.route("matrix")

    def ai(self, i=""):
        return self.tab("ask:" + uid(), "研究助手", Assistant(self, i))

    def compare(self, a):
        return self.tab("compare:" + uid(), "平行阅读", Compare(self, a))

    def visual(self, mode, records):
        return self.tab(
            "scene:" + uid(), self.routes[mode], Visual(self, mode, records)
        )

    def analysis(self, ids, k):
        return self.tab("analyze:" + uid(), ANALYSES[k], Analysis(self, ids, k))

    def choose_doc(self, fn):
        Picker(self, fn, doc=True).open()

    def choose_record(self, fn, kind=None):
        Picker(self, fn, kind=kind).open()

    def inspect(self, r):
        self.inspected = r
        self.cover.clear()
        clean = sanitize(r)
        self.details.setPlainText(pretty(clean))
        summary = []
        if "meta" in clean and isinstance(clean["meta"], dict):
            m = clean["meta"]
            names = dict(
                title="书名",
                author="作者",
                edition="版本",
                lang="语言",
                public_at="公开日",
                source="来源",
                level="隐私",
            )
            summary = [t + "   " + show(m.get(k)) for k, t in names.items()]
            summary += [
                "物理页数   " + show(clean.get("page_count")),
                "标签   " + show((m.get("extra") or {}).get("tags")),
            ]
        elif "fields" in clean:
            f = clean["fields"]
            summary = [
                f["title"],
                DOMAINS.get(f["domain"], "") + "   ·   " + STATUS.get(f["status"], ""),
            ]
            labels = spec(f["domain"], clean["kind"])
            for k, v in f["attrs"].items():
                if v not in (None, "", [], {}):
                    summary.append(labels.get(k, k) + "   " + show(v))
            summary.append("关联对象   " + show(f.get("links")))
        elif clean.get("anchor"):
            a = clean["anchor"]
            summary = [
                clean.get("title") or "原始引文",
                clean.get("text") or clean.get("quote") or clean.get("snippet") or "",
                f"物理页 {a['page']}  ·  文本 r{a['text_rev']}",
                f"码点 [ {a['start']}, {a['end']} )",
            ]
        self.brief.setPlainText("\n\n".join(summary) if summary else pretty(clean))

    def open_inspected(self):
        r = self.inspected or {}
        if r.get("anchor"):
            self.resolve(r["anchor"])
        elif "fields" in r and r.get("id"):
            self.record(r)
        elif r.get("doc_id"):
            self.reader(r["doc_id"])
        else:
            self.notify("当前项无可打开的记录")

    def refresh_lists(self):
        for i in range(self.tabs.count()):
            page = self.tabs.widget(i)
            if isinstance(page, (Records, Library, Matrix, Home)):
                page.reload()

    def diagnose(self):
        def ready(d, engine):
            if engine:
                self.engine_info = d
            else:
                self.core_info = d
            if d.get("contract") != "RA/1.0":
                self.notify("服务契约不匹配，请检查系统诊断", True)
            if p := self.lookup("diagnostics"):
                p.output.setPlainText(self.info_text())

        self.core_info, self.engine_info = {}, {}
        for op, flag in [("system.info", False), ("engine.info", True)]:
            self.jobs.call(
                self, op, {}, lambda d, e=flag: ready(d, e), engine=flag, key=op
            )

    def info_text(self):
        return pretty(sanitize({"core": self.core_info, "engine": self.engine_info}))

    def has(self, name, engine=False):
        info = self.engine_info if engine else self.core_info
        f = info.get("features", [])
        return info.get("contract") == "RA/1.0" and (
            name in info.get("capabilities", [])
            or (f.get(name) is True if isinstance(f, dict) else name in (f or []))
        )

    def export_text(self, body, ext="md"):
        filters = (
            "JSON (*.json)"
            if ext == "json"
            else "Markdown (*.md);;HTML (*.html);;PDF (*.pdf)"
        )
        path, _ = QFileDialog.getSaveFileName(self, "导出", "research." + ext, filters)
        if path:
            self.write(path, body=body)

    def export_grid(self, grid):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "导出当前表格",
            "atlas.csv",
            "CSV (*.csv);;JSON (*.json);;Excel (*.xlsx)",
        )
        if path:
            self.write(path, table=grid.values())

    def write(self, path, **kw):
        if not self.confirm(
            "导出内容可能包含私人资料。确认保存在此位置并使用明文格式？"
        ):
            return
        if base := self.core_info.get("data_dir"):
            root = Path(base).resolve()
            target = Path(path).resolve()
            if target.is_relative_to(root) or any(
                (d / "atlas.sqlite3").exists() for d in target.parents
            ):
                return self.notify("请导出到资料库外，避免覆盖数据库或原件。", True)
        self.jobs.start(
            self,
            "导出",
            write_export(path, **kw),
            lambda d: self.notify("已导出 " + d["name"]),
        )

    def update_tasks(self):
        active = [j for j in self.jobs.items if not j.ended]
        self.tasks.setText("任务 " + str(len(active)))
        self.progress.setVisible(bool(active))
        if active:
            j = active[0]
            self.progress.setRange(0, j.total or 0)
            self.progress.setValue(j.count or 0)
            self.progress.setToolTip(j.op + " · " + j.message)

    def notify(self, msg, bad=False):
        if msg:
            self.status.showMessage(
                ("⚠ " if bad else "") + safe(msg), 11000 if bad else 6000
            )

    def toggle_theme(self):
        self.settings.setValue(
            "theme", "dark" if self.setting("theme", "light") == "light" else "light"
        )
        self.theme()

    def theme(self):
        dark = self.setting("theme", "light") == "dark"
        colors = (
            [
                "#202427",
                "#272d31",
                "#30383e",
                "#e3e8eb",
                "#434c52",
                "#225968",
                "#146673",
                "#ff9993",
                "#142f38",
            ]
            if dark
            else [
                "#f2f5f7",
                "#ffffff",
                "#f5f8fa",
                "#203140",
                "#d5dee4",
                "#cde8ec",
                "#126877",
                "#aa3136",
                "#d9eff0",
            ]
        )
        sheet = (Path(__file__).parent / "resources" / "style.qss").read_text(
            encoding="utf-8"
        )
        for i, c in enumerate(colors):
            sheet = sheet.replace("@" + str(i), c)
        self.setFont(QFont("Microsoft YaHei UI", int(self.setting("size", 10))))
        self.setStyleSheet(sheet)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.route("import").enqueue(
            [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        )
        e.acceptProposedAction()

    def compact(self, p):
        if isinstance(p, Reader):
            if self.width() < 1300:
                p.right.hide()
            if self.width() < 950:
                p.left.hide()
        if isinstance(p, Library) and self.width() < 950:
            p.side.hide()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "dock"):
            if self.width() < 1180:
                self.dock.hide()
            if self.width() < 880:
                self.left.hide()
            self.compact(self.tabs.currentWidget())

    def confirm(self, text):
        return (
            QMessageBox.question(
                self,
                "Research Atlas",
                text,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            == QMessageBox.StandardButton.Yes
        )

    def close_tab(self, i):
        if i < 0:
            return
        p = self.tabs.widget(i)
        if getattr(p, "saving", False) or getattr(p, "running", False):
            return self.notify("正在提交或导入，请等待任务结束", True)
        if (
            isinstance(p, Queue)
            and p.journal is None
            and any(r["state"] == "待导入" for r in p.items)
            and not self.confirm("放弃尚未提交的队列？")
        ):
            return
        if getattr(p, "dirty", False) and not self.confirm("放弃本页未保存的更改？"):
            return
        for j in self.jobs.items:
            if j.owner is p and not j.ended:
                j.stop()
        self.tabs.removeTab(i)
        p.deleteLater()

    def idle(self):
        if self.jobs.closing:
            QTimer.singleShot(0, self.close)

    def closeEvent(self, e):
        pages = [self.tabs.widget(i) for i in range(self.tabs.count())]
        if not self.jobs.closing:
            if any(getattr(p, "dirty", False) for p in pages) and not self.confirm(
                "仍有未保存草稿，确认放弃并退出？"
            ):
                e.ignore()
                return
            self.jobs.shutdown()
        if self.jobs.busy() or not self.jobs.pool.waitForDone(0):
            e.ignore()
            self.setEnabled(False)
            self.notify("等待后台服务结束，正在安全关闭…")
            if not self.jobs.busy():
                QTimer.singleShot(40, self.close)
            return
        if self.setting("remember", "yes") == "yes":
            keys = [
                p.key
                for p in pages
                if p.key in self.routes or p.key.startswith(("read:", "record:"))
            ]
            self.settings.setValue("tabs", json.dumps(keys[-15:]))
            self.settings.setValue("geometry", self.saveGeometry())
            self.settings.setValue("state", self.saveState())
        self.settings.sync()
        e.accept()


def sanitize(o):
    if isinstance(o, dict):
        return {
            k: "[已隐藏]"
            if re.search("key|secret|token|password|authorization", k, re.I)
            else sanitize(v)
            for k, v in o.items()
        }
    if isinstance(o, list):
        return [sanitize(x) for x in o]
    if isinstance(o, str):
        return re.sub(r"(?:sk-|AKIA|ghp_)[a-zA-Z0-9_.-]+", "[已隐藏]", o)
    return o


HELP = """Research Atlas    RA/1.0

Ctrl+K 搜索    Ctrl+P 跳转   Ctrl+W 关闭标签
Ctrl+I 导入    Ctrl+N 新笔记    Ctrl+S 保存编辑
F6 导航    F7 检查栏    Ctrl+Shift+T 主题

从图书馆双击文献，选中正文后创建引文或证据。支持与反驳操作会先选择主张。
文献校订生成新版本。旧引文会在独立标签按原版本重新打开。
专题对比仅汇总已查询的当前页。日期留空表示回溯，年采用天文纪年。
日期支持单个年份、年-月-日或符合契约的 JSON。关系、笔记和证据都可按 ID 关联。
图谱滚轮缩放，拖动空白处平移。关系证据通过选中边后查询。
表格按列头排序。横向内容过长时滚动工具栏，调整分隔条或按 F7 收起检查栏。
AI 外发关闭。勿把密钥或隐私资料填写到来源检索词。
"""
