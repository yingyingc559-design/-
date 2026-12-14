"""Native, bounded graphics scenes. No remote maps or tiles."""

import math
import datetime
from collections import deque
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QImage, QPainter, QPen, QBrush, QPolygonF
from PySide6.QtWidgets import (
    QGraphicsView,
    QGraphicsScene,
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsPolygonItem,
    QGraphicsLineItem,
    QGraphicsSimpleTextItem,
)
from .widgets import *
from .schema import *


def shortest(edges, start, end):
    q = deque([(start, [start])])
    visited = {start}
    while q:
        u, path = q.popleft()
        if u == end:
            return path
        for a, b in edges:
            if a == u and b not in visited:
                q.append((b, path + [b]))
                visited.add(b)
    return []


def year(p):
    if not p:
        return None
    y, m, d = p
    base = 2000 + y % 400
    return y + (datetime.date(base, m, d) - datetime.date(base, 1, 1)).days / (
        366 if calendar.isleap(y) else 365
    )


def bind(item, r):
    item.setData(0, r)
    item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
    item.setToolTip(r["fields"]["title"] + " · " + show(attrs(r).get("source")))
    return item


class Canvas(QGraphicsView):
    chosen = Signal(object)
    opened = Signal(object)

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setMinimumSize(150, 100)
        self.setObjectName("atlasScene")
        self.scene().selectionChanged.connect(self.pick)

    def wheelEvent(self, e):
        s = 1.18 if e.angleDelta().y() > 0 else 1 / 1.18
        if 0.02 < self.transform().m11() * s < 25:
            self.scale(s, s)
        e.accept()

    def fit(self):
        r = self.scene().itemsBoundingRect().adjusted(-20, -20, 20, 20)
        self.scene().setSceneRect(r)
        self.fitInView(r, Qt.AspectRatioMode.KeepAspectRatio)
        if self.transform().m11() > 1.5:
            self.resetTransform()

    def pick(self):
        for o in self.scene().selectedItems():
            if o.data(0):
                self.chosen.emit(o.data(0))
                break

    def mouseDoubleClickEvent(self, e):
        o = self.itemAt(e.position().toPoint())
        if o and o.data(0):
            self.opened.emit(o.data(0))
        else:
            super().mouseDoubleClickEvent(e)

    def export(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "导出图像", "atlas.png", "PNG (*.png)"
        )
        if path:
            img = QImage(2100, 1300, QImage.Format.Format_ARGB32)
            img.fill(self.palette().base().color())
            p = QPainter(img)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.scene().render(
                p,
                QRectF(0, 0, 2100, 1300),
                self.scene().itemsBoundingRect().adjusted(-16, -16, 16, 16),
            )
            p.end()
            self.app.notify("已导出 PNG" if img.save(path, "PNG") else "不能写入图像")

    def text(self, s, x, y, r=None):
        t = self.scene().addSimpleText(str(s))
        t.setBrush(self.palette().text())
        t.setPos(x, y)
        if r:
            bind(t, r)
        return t


class Node(QGraphicsEllipseItem):
    def __init__(self, x, y, r, color):
        super().__init__(-11, -11, 22, 22)
        self.edges = []
        self.setPos(x, y)
        self.setBrush(QBrush(QColor(color)))
        self.setPen(QPen(QColor("#d6e8ef"), 2))
        bind(self, r)
        self.setFlags(
            self.flags()
            | QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setZValue(2)

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            for e in self.edges:
                e.refresh()
        return super().itemChange(change, value)


class Edge(QGraphicsLineItem):
    def __init__(self, a, b, r, scene):
        super().__init__()
        self.a, self.b = a, b
        a.edges.append(self)
        b.edges.append(self)
        self.arrow = QGraphicsPolygonItem(self)
        self.caption = QGraphicsSimpleTextItem(
            str(attrs(r).get("predicate") or "关联"), self
        )
        self.caption.setBrush(QBrush(QColor("#598f9d")))
        self.setPen(QPen(QColor("#749dac"), 2))
        self.arrow.setBrush(QBrush(QColor("#749dac")))
        self.arrow.setPen(QPen(QColor("#749dac")))
        bind(self, r)
        bind(self.caption, r)
        scene.addItem(self)
        self.refresh()

    def refresh(self):
        a, b = self.a.pos(), self.b.pos()
        self.setLine(a.x(), a.y(), b.x(), b.y())
        p = b - a
        u = p / max(1.0, math.hypot(p.x(), p.y()))
        side = QPointF(-u.y(), u.x()) * 5
        tip = b - u * 12
        self.arrow.setPolygon(
            QPolygonF([tip, tip - u * 10 + side, tip - u * 10 - side])
        )
        self.caption.setPos((a + b) * 0.5)


class Visual(Page):
    def __init__(self, app, mode, records=None):
        super().__init__(
            app,
            {"network": "知识图谱", "timeline": "历史时间轴", "map": "历史地图"}[mode],
        )
        self.mode, self.content, self.limit = mode, {}, 40
        self.focus_record = None
        self.view = Canvas(app)
        self.view.chosen.connect(self.choose)
        self.view.opened.connect(app.record)
        self.q = line("节点或标题", "visualQuery")
        self.q.returnPressed.connect(self.locate)
        self.date = line("截至 年-月-日", "visualDate")
        self.type = box({"": "全部类型", **TYPES}, "visualType")
        self.group = line("关系名或轨道", "visualGroup")
        self.support = QCheckBox("有证据")
        self.add(
            bar(
                self.q,
                btn("定位", self.locate),
                self.type,
                self.group,
                self.date,
                self.support,
                btn("重绘", self.draw, "filterVisual"),
            )
        )
        if mode == "network":
            self.a, self.b = box({}, "routeStart"), box({}, "routeEnd")
            self.add(
                bar(
                    btn("展开邻接", self.expand),
                    btn("关系证据", self.matrix),
                    self.a,
                    "→",
                    self.b,
                    btn("最短路径", self.path),
                )
            )
        self.add(self.view, 1)
        self.info = self.add(label("", "sceneInfo", True))
        self.add(
            bar(
                btn("缩小", lambda: self.view.scale(0.8, 0.8)),
                btn("放大", lambda: self.view.scale(1.25, 1.25)),
                btn("适应画布", self.view.fit),
                btn("增加 20 项", self.more),
                btn("导出 PNG", self.view.export),
            )
        )
        if records:
            self.take(records)
            if mode == "network":
                self.query("relation")
        else:
            for k in {
                "network": ["entity", "relation"],
                "map": ["entity", "event"],
                "timeline": ["event", "entity", "relation", "metric"],
            }[mode]:
                self.query(k)
        self.query("evidence")

    def query(self, k):
        self.call(
            "record.list",
            dict(kind=k, filters={}, offset=0, limit=100),
            lambda d: self.take(d["items"]),
        )

    def take(self, rows):
        for r in rows:
            self.content[r["id"]] = r
        self.draw()

    def more(self):
        before = self.limit
        self.limit = min(160, self.limit + 20)
        if before == 100 and self.mode == "network":
            for kind in ("entity", "relation"):
                self.call(
                    "record.list",
                    dict(kind=kind, filters={}, offset=100, limit=60),
                    lambda d: self.take(d["items"]),
                )
        self.draw()

    def choose(self, r):
        self.focus_record = r
        self.app.inspect(r)

    def matrix(self):
        if self.focus_record:
            self.app.matrix(self.focus_record["id"])
        else:
            self.msg("请先选择关系或节点", True)

    def expand(self):
        if not self.focus_record:
            return self.msg("请先选择节点", True)
        target = self.focus_record["id"]

        def links(d):
            self.take(d["items"])
            adjacent = {target} | {
                i
                for r in d["items"]
                for i in (attrs(r).get("from_id"), attrs(r).get("to_id"))
                if i
            }
            self.content = {
                i: self.content[i] for i in sorted(adjacent) if i in self.content
            } | self.content

            def reveal(data):
                item = data["record"]
                self.content = {item["id"]: item} | self.content
                self.draw()

            missing = list(
                dict.fromkeys(
                    i
                    for r in d["items"]
                    for i in (attrs(r).get("from_id"), attrs(r).get("to_id"))
                    if i and i not in self.content
                )
            )
            for i in missing[:12]:
                self.call("record.get", dict(kind="entity", id=i), reveal)
            self.more()

        self.call(
            "record.list",
            dict(kind="relation", filters={"linked_id": target}, offset=0, limit=50),
            links,
        )

    def locate(self):
        q = self.q.text().casefold()
        for i in self.view.scene().items():
            r = i.data(0)
            if (
                r
                and q
                in (r["fields"]["title"] + show(attrs(r).get("aliases"))).casefold()
            ):
                self.view.scene().clearSelection()
                i.setSelected(True)
                self.view.centerOn(i)
                self.choose(r)
                return
        self.msg("当前画布内未找到", True)

    def path(self):
        found = (
            shortest(self.edges, self.a.currentData(), self.b.currentData())
            if self.a.count()
            else []
        )
        for k, n in self.nodes.items():
            n.setSelected(k in found)
        self.msg(
            " → ".join(self.content[i]["fields"]["title"] for i in found)
            or "已载入的有向边中没有通路"
        )

    def draw(self):
        try:
            cutoff = date3(self.date.text())
        except ValueError as e:
            return self.msg(str(e), True)
        self.focus_record = None
        self.view.scene().clear()
        evidence = {
            attrs(r).get("target_id")
            for r in self.content.values()
            if r["kind"] == "evidence"
        }
        candidates = []
        group = self.group.text().strip()
        for r in self.content.values():
            a = attrs(r)
            if r["kind"] == "evidence":
                continue
            if (
                self.type.currentData()
                and r["kind"] != "relation"
                and a.get("type") != self.type.currentData()
            ):
                continue
            if cutoff and (
                (bound(a) and bound(a) > cutoff)
                or (bound(a, "until", "hi") and bound(a, "until", "hi") < cutoff)
            ):
                continue
            if (
                group
                and (self.mode != "network" or r["kind"] == "relation")
                and group not in (a.get("predicate"), a.get("track"), a.get("category"))
            ):
                continue
            if (
                self.support.isChecked()
                and r["id"] not in evidence
                and (self.mode != "network" or r["kind"] == "relation")
            ):
                continue
            candidates.append(r)
        message = getattr(self, "draw_" + self.mode)(candidates)
        self.info.setText(message + " · 首批各类 100 条，可增加至 160 项")
        self.view.fit()

    def draw_network(self, rows):
        entities = [r for r in rows if r["kind"] != "relation"][: self.limit]
        self.nodes, self.edges = {}, []
        self.a.clear()
        self.b.clear()
        for j, r in enumerate(entities):
            angle, radius = j * 2.39996, 93 * math.sqrt(j)
            node = Node(
                math.cos(angle) * radius * 1.35,
                math.sin(angle) * radius,
                r,
                "#14897f" if attrs(r).get("type") == "person" else "#397cbd",
            )
            self.nodes[r["id"]] = node
            self.view.scene().addItem(node)
            cap = self.view.text(r["fields"]["title"][:18], 16, -12, r)
            cap.setParentItem(node)
            for w in (self.a, self.b):
                w.addItem(r["fields"]["title"] + " · " + r["id"][:6], r["id"])
        if self.b.count() > 1:
            self.b.setCurrentIndex(1)
        for r in rows:
            if r["kind"] == "relation":
                a = attrs(r)
                u, v = a.get("from_id"), a.get("to_id")
                if u in self.nodes and v in self.nodes:
                    Edge(self.nodes[u], self.nodes[v], r, self.view.scene())
                    self.edges.append((u, v))
        return f"{len(entities)} 节点 · {len(self.edges)} 有向边 · 拖动节点，双击看详情"

    def draw_timeline(self, rows):
        data = []
        for r in rows:
            a = attrs(r)
            k = next(
                (key for key in ("when", "born", "reported_at") if bound(a, key)), None
            )
            if k:
                start = year(bound(a, k))
                stop = year(
                    bound(a, "until", "hi")
                    or bound(a, "died", "hi")
                    or bound(a, k, "hi")
                    or bound(a, k)
                )
                data.append((start, stop, r, k))
        if not data:
            return "没有带日期的记录，可填写发生时间或生卒日期"
        data = sorted(data, key=lambda v: v[0])[: self.limit]
        lo, hi = min(i[0] for i in data), max(i[1] for i in data)
        span = max(1 / 365, hi - lo)
        scene = self.view.scene()
        for i in range(11):
            x = i * 105
            scene.addLine(x, 5, x, len(data) * 45 + 110, QPen(QColor("#8c9da6"), 0.6))
            self.view.text(f"{lo + span * i / 10:.2f}", x, -25)
        tracks = {}
        for start, stop, r, k in data:
            track = attrs(r).get("track") or DOMAINS[r["fields"]["domain"]]
            tracks.setdefault(track, []).append((start, stop, r, k))
        y = 15
        for t, vals in tracks.items():
            self.view.text(t, -175, y)
            for start, stop, r, k in vals:
                x = 1050 * (start - lo) / span
                a = attrs(r)
                fuzzy = a[k].get("precision") in ("approx", "range", "unknown")
                rect = scene.addRect(
                    x,
                    y + 24,
                    max(6, (stop - start) * 1050 / span),
                    10,
                    QPen(QColor("#128883")),
                    QBrush(
                        QColor("#46b5aa"),
                        Qt.BrushStyle.Dense4Pattern
                        if fuzzy
                        else Qt.BrushStyle.SolidPattern,
                    ),
                )
                bind(rect, r)
                self.view.text(show(a[k]) + "  " + r["fields"]["title"], x + 2, y, r)
                y += 44
        return "公历比例轴 · 天文纪年 · 纹理表示约略范围"

    def draw_map(self, rows):
        scene = self.view.scene()
        for lon in range(-180, 181, 30):
            scene.addLine(lon * 4, -360, lon * 4, 360, QPen(QColor("#8299a5"), 0.6))
            self.view.text(str(lon) + "°", lon * 4, -390)
        for lat in range(-90, 91, 30):
            scene.addLine(-720, -lat * 4, 720, -lat * 4, QPen(QColor("#8299a5"), 0.6))
            self.view.text(str(lat) + "°", -777, -lat * 4)
        count = 0
        for r in rows:
            a = attrs(r)
            pos = (
                attrs(self.content[a["place_id"]])
                if a.get("place_id") in self.content
                else a
            )
            try:
                lat, lon = float(pos["lat"]), float(pos["lon"])
                radius = min(300, max(0, float(pos.get("radius_km") or 0) * 4 / 111))
            except (TypeError, KeyError, ValueError):
                continue
            if not -90 <= lat <= 90 or not -180 <= lon <= 180:
                continue
            x, y = lon * 4, -lat * 4
            if radius:
                rx = min(720, radius / max(0.01, math.cos(math.radians(lat))))
                scene.addEllipse(
                    x - rx,
                    y - radius,
                    2 * rx,
                    2 * radius,
                    QPen(QColor("#659eaa")),
                    QBrush(QColor(34, 148, 168, 45)),
                )
            color = QColor("#bb7044" if r["kind"] == "event" else "#13877e")
            bind(scene.addEllipse(x - 6, y - 6, 12, 12, QPen(color), QBrush(color)), r)
            self.view.text(
                r["fields"]["title"] + "  " + (pos.get("modern") or ""),
                x + 9,
                y - 18,
                r,
            )
            count += 1
            if count >= self.limit:
                break
        return f"离线经纬网 · {count} 处 · 青色地点，棕色事件，范围近似，悬停查看来源"


class Analysis(Page):
    def __init__(self, app, ids=None, kind="word_frequency"):
        super().__init__(app, "统计分析")
        self.kind = box(ANALYSES, "analysisType", kind)
        self.ids = line("记录 UUID，逗号分隔", "analysisIds", ", ".join(ids or []))
        self.options = line("引擎选项 JSON", "analysisOptions", "{}")
        self.add(
            label(
                '词频、共现、聚类、异文及概念演变使用文献 UUID。股权快照需 {"as_of":[1911,1,1]}，概念演变需 {"query":"democracy"}。',
                wrap=True,
            )
        )
        self.add(
            bar(
                self.kind,
                self.ids,
                self.options,
                btn("运行", self.run, "runAnalysis", "primary"),
                btn("导出表格", lambda: app.export_grid(self.grid)),
            )
        )
        self.summary = self.add(
            label("请选择分析类型和记录。", "analysisSummary", True)
        )
        tabs = self.add(QTabWidget(), 1)
        self.grid = Grid([], "analysisTable")
        self.chart = Canvas(app)
        self.x, self.y = box({}, "chartX"), box({}, "chartY")
        self.mode = box(
            ["柱状图", "折线图", "分布图", "趋势图", "时间序列"], "chartMode"
        )
        tabs.addTab(self.grid, "数据")
        tabs.addTab(
            panel(
                bar(
                    self.mode,
                    "横轴",
                    self.x,
                    "数值",
                    self.y,
                    btn("绘图", self.plot),
                    btn("导出图像", self.chart.export),
                ),
                self.chart,
            ),
            "可视化",
        )

    def run(self):
        try:
            options = json.loads(self.options.text() or "{}")
            if not isinstance(options, dict):
                raise ValueError("选项须为 JSON 对象")
            json.dumps(options, allow_nan=False)
            ids = [
                valid_id(x.strip())
                for x in re.split("[,，]", self.ids.text())
                if x.strip()
            ]
        except ValueError as e:
            return self.msg(str(e), True)
        self.call(
            "research.analyze",
            dict(type=self.kind.currentData(), record_ids=ids, options=options),
            self.loaded,
            engine=True,
            key="analysis",
        )

    def loaded(self, d):
        self.summary.setText(safe(show(d["summary"]) + "  " + show(d["warnings"])))
        self.grid.fill(d["rows"], [(k, lambda r, k=k: r.get(k)) for k in d["columns"]])
        for w in (self.x, self.y):
            w.clear()
            w.addItems(d["columns"])
        self.y.setCurrentIndex(len(d["columns"]) - 1)
        self.chart.scene().clear()

    def plot(self):
        mode = self.mode.currentText()
        points = []
        for r in self.grid.source.rows[:500]:
            try:
                v = float(r[self.y.currentText()])
                if math.isfinite(v):
                    points.append((show(r.get(self.x.currentText())), v))
            except (KeyError, ValueError, TypeError):
                continue
        scene = self.chart.scene()
        scene.clear()
        if not points:
            return self.msg("所选列无可绘制数值", True)
        if mode == "时间序列":
            points.sort()
        if mode == "分布图":
            vals = [v for _, v in points]
            step = (max(vals) - min(vals)) / 10 or 1
            buckets = [0] * 10
            for v in vals:
                buckets[min(9, int((v - min(vals)) / step))] += 1
            points = [(f"{min(vals) + i * step:.3g}", n) for i, n in enumerate(buckets)]
        if mode == "趋势图":
            points = [
                (k, sum(y for _, y in points[max(0, i - 2) : i + 1]) / min(3, i + 1))
                for i, (k, v) in enumerate(points)
            ]
        lo, hi = min(0, min(y for _, y in points)), max(0, max(y for _, y in points))
        scale = 350 / (hi - lo or 1)
        dx = max(10, 860 / len(points))
        pen = QPen(QColor("#168a85"), 2)
        scene.addLine(0, 0, dx * len(points) + 20, 0, QPen(QColor("#8298a2")))
        previous = None
        for i, (name, val) in enumerate(points):
            x, y = (i + 0.5) * dx, -val * scale
            if mode in ("柱状图", "分布图"):
                obj = scene.addRect(
                    x - dx * 0.3, min(0, y), dx * 0.6, abs(y), pen, QBrush(pen.color())
                )
            else:
                if previous:
                    scene.addLine(*previous, x, y, pen)
                obj = scene.addEllipse(x - 3, y - 3, 6, 6, pen, QBrush(pen.color()))
            obj.setToolTip(f"{name} · {val:g}")
            previous = (x, y)
            if i % max(1, math.ceil(len(points) / 10)) == 0:
                self.chart.text(name[:12], x - 10, -lo * scale + 12)
                self.chart.text(f"{val:.3g}", x - 10, y - 24)
        self.chart.fit()
        self.msg(
            "最多绘制前 500 行。时间序列按横轴文本排序等距排列，趋势为三项移动均值。"
        )
