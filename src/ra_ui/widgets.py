import re
import json
from pathlib import Path
from uuid import UUID, uuid4
from PySide6.QtCore import (
    Qt,
    Signal,
    QModelIndex,
    QAbstractTableModel,
    QSortFilterProxyModel,
)
from PySide6.QtGui import QFont, QColor, QTextCursor
from PySide6.QtWidgets import (
    QWidget,
    QLabel,
    QPushButton,
    QComboBox,
    QLineEdit,
    QPlainTextEdit,
    QVBoxLayout,
    QHBoxLayout,
    QFormLayout,
    QDialog,
    QDialogButtonBox,
    QAbstractItemView,
    QTableView,
    QScrollArea,
    QSizePolicy,
    QTabWidget,
    QSplitter,
    QCheckBox,
    QTextBrowser,
    QSpinBox,
    QFileDialog,
    QMessageBox,
)
from .jobs import safe, success, failure


def uid():
    return str(uuid4())


def valid_id(s):
    if str(UUID(s)) != s:
        raise ValueError("请输入带连字符的小写 UUID")
    return s


def pretty(o):
    return json.dumps(o, ensure_ascii=False, indent=2, allow_nan=False)


def show(o):
    if o is None:
        return "—"
    if isinstance(o, dict):
        return str(o["raw"]) if "raw" in o else json.dumps(o, ensure_ascii=False)
    if isinstance(o, list):
        return "、".join(map(show, o))
    return str(o)


def named(w, name):
    if name:
        w.setObjectName(name)
    return w


def label(text="", name="", wrap=False):
    w = named(QLabel(), name)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setText(text)
    w.setWordWrap(wrap)
    w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return w


def line(hint="", name="", v=""):
    w = named(QLineEdit(), name)
    w.setPlaceholderText(hint)
    w.setText(str(v or ""))
    w.setClearButtonEnabled(True)
    w.setMinimumWidth(55)
    return w


def memo(text="", name="", read=False):
    w = named(QPlainTextEdit(), name)
    w.setReadOnly(read)
    w.setPlainText(text)
    w.setMinimumSize(75, 56)
    return w


def box(vals, name="", current=None):
    w = named(QComboBox(), name)
    for k, v in vals.items() if isinstance(vals, dict) else ((v, v) for v in vals):
        w.addItem(str(v), k)
    if current is not None:
        w.setCurrentIndex(max(0, w.findData(current)))
    w.setSizeAdjustPolicy(
        QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
    )
    w.setMinimumContentsLength(
        min(14, max((len(w.itemText(i)) for i in range(w.count())), default=5))
    )
    return w


def btn(t, fn, name="", role=""):
    w = named(QPushButton(t), name)
    w.setProperty("role", role)
    w.setAutoDefault(False)
    w.clicked.connect(lambda checked=False: fn())
    return w


def panel(*items, h=False, margin=0):
    w = QWidget()
    l = (QHBoxLayout if h else QVBoxLayout)(w)
    l.setContentsMargins(margin, margin, margin, margin)
    l.setSpacing(6)
    for x in items:
        if x is None:
            l.addStretch()
        elif isinstance(x, tuple):
            l.addWidget(*x)
        else:
            l.addWidget(label(x, wrap=not h) if isinstance(x, str) else x)
    return w


def row(*items):
    return panel(*items, h=True)


def scroll(w):
    s = QScrollArea()
    s.setWidgetResizable(True)
    s.setWidget(w)
    s.setFrameShape(QScrollArea.Shape.NoFrame)
    return s


def bar(*items):
    content = row(*items)
    s = scroll(content)
    s.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    s.setFixedHeight(max(55, content.minimumSizeHint().height() + 24))
    s.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return s


def form(rows):
    w = QWidget()
    l = QFormLayout(w)
    l.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    l.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
    for k, v in rows:
        l.addRow(k, label(v, wrap=True) if isinstance(v, str) else v)
    return w


def dialog(parent, title, body, width=570, height=480):
    d = QDialog(parent)
    d.resize(width, height)
    d.setWindowTitle(title)
    layout = QVBoxLayout(d)
    layout.addWidget(scroll(body))
    buttons = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
    )
    buttons.button(QDialogButtonBox.StandardButton.Ok).setText("确定")
    buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
    buttons.accepted.connect(d.accept)
    buttons.rejected.connect(d.reject)
    layout.addWidget(buttons)
    return d.exec() == QDialog.DialogCode.Accepted


class Preview(QTextBrowser):
    def __init__(self):
        super().__init__()
        self.setOpenLinks(False)

    def loadResource(self, typ, url):
        return None


class Model(QAbstractTableModel):
    def __init__(self, columns, parent):
        super().__init__(parent)
        self.columns, self.rows = columns, []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.columns)

    def headerData(self, n, orientation, role):
        if role == Qt.ItemDataRole.DisplayRole:
            return (
                self.columns[n][0]
                if orientation == Qt.Orientation.Horizontal
                else str(n + 1)
            )

    def data(self, i, role):
        if not i.isValid() or role not in (
            Qt.ItemDataRole.DisplayRole,
            Qt.ItemDataRole.ToolTipRole,
            Qt.ItemDataRole.UserRole,
        ):
            return None
        v = self.rows[i.row()]
        key = self.columns[i.column()][1]
        if callable(key):
            v = key(v)
        else:
            for k in key.split("."):
                v = v.get(k) if isinstance(v, dict) else None
        if role == Qt.ItemDataRole.UserRole:
            return v if isinstance(v, (int, float)) else show(v).casefold()
        return show(v)

    def replace(self, rows, cols=None):
        self.beginResetModel()
        self.rows = rows
        if cols is not None:
            self.columns = cols
        self.endResetModel()


class Grid(QTableView):
    picked = Signal(object)
    opened = Signal(object)

    def __init__(self, cols, name):
        super().__init__()
        named(self, name)
        self.source = Model(cols, self)
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.source)
        self.proxy.setSortRole(Qt.ItemDataRole.UserRole)
        self.setModel(self.proxy)
        self.setSortingEnabled(True)
        self.sortByColumn(-1, Qt.SortOrder.AscendingOrder)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(
            max(32, self.fontMetrics().height() + 12)
        )
        self.horizontalHeader().setDefaultSectionSize(132)
        self.horizontalHeader().setStretchLastSection(True)
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.setMinimumSize(100, 70)
        self.selectionModel().currentRowChanged.connect(self.pick)
        self.activated.connect(self.open_index)

    def pick(self, i, old):
        if i.isValid():
            self.picked.emit(self.item(i))

    def open_index(self, i):
        if i.isValid():
            self.opened.emit(self.item(i))

    def item(self, i=None):
        if i is None:
            i = self.currentIndex()
        if i.isValid():
            n = self.proxy.mapToSource(i).row()
            if 0 <= n < len(self.source.rows):
                return self.source.rows[n]

    def chosen(self):
        return [self.item(i) for i in self.selectionModel().selectedRows()]

    def fill(self, rows, cols=None, select=True):
        self.source.replace(rows, cols)
        if self.source.columns:
            self.setColumnWidth(0, 225)
        if rows and select:
            self.selectRow(0)

    def values(self):
        return (
            [c[0] for c in self.source.columns],
            [
                [self.proxy.index(i, j).data() for j in range(self.proxy.columnCount())]
                for i in range(self.proxy.rowCount())
            ],
        )


class Page(QWidget):
    dirty = False
    saving = False

    def __init__(self, app, title):
        super().__init__()
        self.app, self.jobs = app, app.jobs
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(12, 8, 12, 8)
        self.lay.setSpacing(6)
        self.heading = self.add(label(title, "pageTitle"))
        self.feedback = self.add(label("", "pageFeedback", True))
        self.feedback.hide()

    def add(self, w, n=0):
        self.lay.addWidget(w, n)
        return w

    def msg(self, s, bad=False):
        self.feedback.setProperty("bad", bad)
        self.feedback.style().unpolish(self.feedback)
        self.feedback.style().polish(self.feedback)
        self.feedback.setText(safe(s))
        self.feedback.setVisible(bool(s))
        self.app.notify(s, bad)

    def error(self, e):
        self.msg(str(e["code"]) + " · " + str(e["message"]), True)

    def call(self, op, p, done, **kw):
        kw.setdefault("fail", self.error)
        return self.jobs.call(self, op, p, done, **kw)


class Paged(Page):
    def setup_grid(self, cols, name):
        self.grid = Grid(cols, name)
        self.offset = 0
        self.limit = box({50: "50 条", 100: "100 条", 200: "200 条"}, "pageSize")
        self.limit.currentIndexChanged.connect(lambda: self.reload())
        self.position = label("", "pagePosition")
        self.prev = btn("上一页", lambda: self.turn(-1), "previousPage")
        self.nxt = btn("下一页", lambda: self.turn(1), "nextPage")
        self.footer = bar(
            self.prev,
            self.position,
            self.nxt,
            self.limit,
            None,
            "本页排序",
            btn("导出本页", lambda: self.app.export_grid(self.grid), "exportPage"),
        )

    def fetch(self, op, **params):
        self.op, self.params = op, params
        self.offset = 0
        self.request()

    def turn(self, n):
        if hasattr(self, "params"):
            self.offset = max(0, self.offset + n * self.limit.currentData())
            self.request()

    def request(self):
        self.prev.setEnabled(False)
        self.nxt.setEnabled(False)
        self.grid.fill([])
        self.position.setText("加载中…")
        self.call(
            self.op,
            dict(self.params, offset=self.offset, limit=self.limit.currentData()),
            self.loaded,
            fail=self.load_failed,
            key="list",
        )

    def load_failed(self, e):
        self.position.setText("加载失败")
        self.prev.setEnabled(bool(self.offset))
        self.error(e)

    def loaded(self, d):
        self.feedback.hide()
        self.position.setText(
            f"{d['offset'] + 1 if d['items'] else 0}–{d['offset'] + len(d['items'])} / {d['total']}"
        )
        self.prev.setEnabled(d["offset"] > 0)
        self.nxt.setEnabled(d["offset"] + d["limit"] < d["total"])
        self.present(d["items"])

    def present(self, items):
        self.grid.fill(items)
        if not items:
            self.msg("未找到匹配结果，请检查条件。")
