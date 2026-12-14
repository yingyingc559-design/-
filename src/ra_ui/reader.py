import bisect
import base64
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QPixmap, QImageReader
from PySide6.QtWidgets import QListView, QTextEdit
from .widgets import *


class Offsets:
    """Qt document positions to original Python code points, including CRLF."""

    def __init__(self, text):
        self.cp, self.qt = [0], [0]
        i = 0
        while i < len(text):
            n = 2 if ord(text[i]) > 65535 else 1
            i += 2 if text.startswith("\r\n", i) else 1
            self.cp.append(i)
            self.qt.append(self.qt[-1] + n)

    @staticmethod
    def lookup(n, src, dst):
        i = bisect.bisect_left(src, n)
        if i == len(src) or n != src[i]:
            raise ValueError("偏移落在代理对或换行符内部，无法精确定位")
        return dst[i]

    def python(self, n):
        return self.lookup(n, self.qt, self.cp)

    def cursor(self, n):
        return self.lookup(n, self.cp, self.qt)


def render(path, page, width):
    def worker(progress, cancelled):
        p = Path(path)
        if str(p).startswith(("//", "\\\\")) or not p.is_file():
            return failure("NOT_FOUND", "本地原件不存在")
        if p.suffix.lower() == ".pdf":
            from PySide6.QtPdf import QPdfDocument

            pdf = QPdfDocument(None)
            if pdf.load(str(p)) != QPdfDocument.Error.None_:
                return failure("UNAVAILABLE", "PDF 无法打开，可能受到密码保护")
            size = pdf.pagePointSize(page - 1)
            if size.isEmpty():
                return failure("NOT_FOUND", "PDF 无此页")
            size.scale(width, 4096, Qt.AspectRatioMode.KeepAspectRatio)
            image = pdf.render(page - 1, size.toSize())
            pdf.close()
        elif p.suffix.lower() in (".tif", ".tiff"):
            # Rely on Pillow for multipage TIFF rather than a system Qt image plugin.
            from PIL import Image, ImageOps
            from io import BytesIO

            try:
                with Image.open(p, formats=["TIFF"]) as frame:
                    frame.seek(page - 1)
                    if frame.width * frame.height > 60_000_000:
                        return failure("INVALID", "图像过大，请分区查看")
                    if cancelled():
                        return failure("CANCELLED", "预览已取消")
                    frame.thumbnail((width, 4096))
                    buf = BytesIO()
                    ImageOps.exif_transpose(frame).convert("RGB").save(buf, "PNG")
                    return success(png=base64.b64encode(buf.getvalue()).decode("ascii"))
            except EOFError:
                return failure("NOT_FOUND", "图像没有该帧")
            except (OSError, Image.DecompressionBombError, ValueError):
                return failure("INVALID", "TIFF 无法解码或尺寸过大")
        else:
            reader = QImageReader(str(p))
            reader.setAutoTransform(True)
            if page > 1 and not reader.jumpToImage(page - 1):
                return failure("NOT_FOUND", "图像没有该帧")
            size = reader.size()
            if not size.isEmpty():
                reader.setScaledSize(
                    size.scaled(width, 4096, Qt.AspectRatioMode.KeepAspectRatio)
                )
            image = reader.read()
        if image.isNull():
            return failure("UNAVAILABLE", "原件不支持图像预览")
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buf, "PNG")
        return success(png=base64.b64encode(bytes(buf.data())).decode("ascii"))

    return worker


def pixmap(d):
    pix = QPixmap()
    pix.loadFromData(base64.b64decode(d["png"]))
    return pix


class PagesModel(QAbstractTableModel):
    def __init__(self, parent):
        super().__init__(parent)
        self.count, self.labels = 0, {}

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else self.count

    def columnCount(self, parent=QModelIndex()):
        return 1

    def data(self, i, role):
        if role == Qt.ItemDataRole.DisplayRole:
            n = i.row() + 1
            return f"第 {n} 页   " + self.labels.get(str(n), "")


class Reader(Page):
    def __init__(self, app, doc_id, anchor=None):
        super().__init__(app, "文献阅读")
        self.doc_id, self.anchor = doc_id, anchor
        self.doc = self.page = self.other = None
        self.generation = 0
        self.zoom = int(app.setting("readingSize", 13))
        self.image_width = 1050
        self.page_no = named(QSpinBox(), "physicalPage")
        self.page_no.setRange(1, 1)
        self.page_no.editingFinished.connect(self.jump_number)
        self.info = label("", "pageVersion")
        self.find = line("文内检索", "readerFind")
        self.find.returnPressed.connect(self.search)
        self.add(
            bar(
                btn("目录", lambda: self.left.setVisible(self.left.isHidden())),
                btn("上一页", lambda: self.turn(-1), "prevPage"),
                self.page_no,
                btn("下一页", lambda: self.turn(1), "nextPage"),
                self.info,
                btn("−", lambda: self.scale(-1)),
                btn("+", lambda: self.scale(1)),
                btn("适宽", self.fit),
                btn("最新", lambda: self.go(self.page_no.value())),
                btn("研究栏", lambda: self.right.setVisible(self.right.isHidden())),
            )
        )
        self.split = self.add(named(QSplitter(), "readerSplit"), 1)
        self.left = QTabWidget()
        self.pages = named(QListView(), "pageIndex")
        self.page_model = PagesModel(self)
        self.pages.setModel(self.page_model)
        self.pages.clicked.connect(lambda i: self.go(i.row() + 1))
        self.thumb = label("", "pageThumbnail")
        self.thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.left.addTab(panel(self.pages, self.thumb), "页面")
        self.hits = Grid([("片段", "snippet"), ("页", "page")], "readerResults")
        self.hits.opened.connect(lambda r: self.go(r["page"], r["anchor"]))
        self.left.addTab(
            panel(self.find, btn("文内定位", self.search), self.hits), "检索"
        )
        self.split.addWidget(self.left)
        self.middle = QTabWidget()
        self.text = memo("", "pageText", True)
        self.text.setFont(
            QFont(app.setting("readingFont", "Microsoft YaHei UI"), self.zoom)
        )
        self.middle.addTab(self.text, "正文")
        self.img = label("原始页", "originalImage")
        self.img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.canvas = scroll(self.img)
        self.canvas.setWidgetResizable(False)
        self.middle.addTab(self.canvas, "原始页")
        self.revised = memo("", "correctedText")
        self.revised.textChanged.connect(self.mark_dirty)
        self.middle.addTab(
            panel(
                self.revised,
                bar(
                    btn("OCR 到草稿", self.ocr, "ocrPage"),
                    btn("恢复原文", self.reset_edit),
                    btn("提交新修订", self.save, "revisePage", "primary"),
                ),
            ),
            "校订",
        )
        self.split.addWidget(self.middle)
        self.right = named(QTabWidget(), "readerContext")
        self.context = Grid(
            [("关联记录", "fields.title"), ("类型", "kind")], "readerRelated"
        )
        self.context.opened.connect(app.record)
        self.category = box(
            dict(
                note="笔记与译文",
                evidence="证据",
                entity="人物与概念",
                event="事件",
                claim="主张",
            ),
            "readerKind",
        )
        self.right.addTab(
            panel(
                self.category,
                btn("查找关联", self.related),
                self.context,
                btn("AI 助手", lambda: app.ai(doc_id)),
            ),
            "研究",
        )
        self.parallel = memo("", "parallelText", True)
        self.right.addTab(
            panel(btn("选择文献", self.choose_parallel), self.parallel), "对照"
        )
        self.split.addWidget(self.right)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([175, 600, 245])
        self.add(
            bar(
                btn("复制", self.text.copy),
                btn("创建引文", self.bookmark, "makeCitation", "primary"),
                btn("笔记", lambda: self.make("note"), "noteSelection"),
                btn("主张", lambda: self.make("claim"), "claimSelection"),
                btn(
                    "支持",
                    lambda: self.make("evidence", "direct_support"),
                    "supportSelection",
                ),
                btn(
                    "反驳",
                    lambda: self.make("evidence", "direct_refute"),
                    "refuteSelection",
                ),
                btn("关联对象", self.link),
                btn("译文", lambda: self.make("translation")),
                btn("版本", self.versions),
                btn("比较", self.compare),
            )
        )
        self.call("document.get", dict(doc_id=doc_id), self.ready, key="document")

    def ready(self, d):
        self.doc = d
        self.heading.setText(d["meta"]["title"])
        self.app.title_for(self, d["meta"]["title"])
        self.page_model.beginResetModel()
        self.page_model.count = d["page_count"]
        self.page_model.labels = d["meta"].get("labels") or {}
        self.page_model.endResetModel()
        if not d["page_count"]:
            return self.msg("文献没有可读页面", True)
        self.page_no.setMaximum(d["page_count"])
        self.app.remember(d)
        if self.anchor:
            self.go(self.anchor["page"], self.anchor)
        else:
            self.go(
                min(d["page_count"], int(self.app.setting("page/" + self.doc_id, 1)))
            )

    def jump_number(self):
        if not self.page or self.page_no.value() != self.page["page"]:
            self.go(self.page_no.value())

    def turn(self, step):
        self.go(self.page_no.value() + step)

    def go(self, n, a=None):
        if not self.doc or not 1 <= n <= self.doc["page_count"] or self.saving:
            return
        if self.dirty and not self.app.confirm("放弃当前校订草稿并跳转？"):
            self.page_no.setValue(self.page["page"])
            return
        self.dirty = False
        self.generation += 1
        self.page = None
        self.page_no.setValue(n)
        self.text.clear()
        self.text.setExtraSelections([])
        self.revised.clear()
        self.revised.setReadOnly(True)
        self.thumb.clear()
        self.img.clear()
        self.info.setText("加载中")
        self.parallel.clear()
        self.call(
            "document.page",
            dict(doc_id=self.doc_id, page=n, text_rev=a["text_rev"] if a else None),
            lambda d: self.loaded(d, a),
            key="page",
            fail=self.page_error,
        )

    def page_error(self, e):
        self.info.setText("加载失败")
        self.error(e)

    def loaded(self, d, a):
        if a and any(d[k] != a[k] for k in ("doc_id", "page", "text_rev")):
            self.info.setText("版本错误")
            return self.msg("返回的引文版本不一致，已停止定位", True)
        self.page = d
        self.feedback.hide()
        self.info.setText(
            f"/ {self.doc['page_count']}  印刷 {d.get('label') or '—'}  r{d['text_rev']} · {d['method']}"
        )
        self.text.setPlainText(d["text"])
        self.offsets = Offsets(d["text"])
        self.reset_edit()
        self.revised.setReadOnly(bool(a))
        self.pages.setCurrentIndex(self.page_model.index(d["page"] - 1, 0))
        if self.app.setting("remember", "yes") == "yes":
            self.app.settings.setValue("page/" + self.doc_id, d["page"])
        if a:
            self.middle.setCurrentIndex(0)
            try:
                c = self.text.textCursor()
                c.setPosition(self.offsets.cursor(a["start"]))
                c.setPosition(
                    self.offsets.cursor(a["end"]), QTextCursor.MoveMode.KeepAnchor
                )
                self.text.setTextCursor(c)
                self.text.centerCursor()
                sel = QTextEdit.ExtraSelection()
                sel.cursor = c
                sel.format.setBackground(QColor("#ffd978"))
                sel.format.setForeground(QColor("#16252d"))
                self.text.setExtraSelections([sel])
                self.msg("已按原引文版本定位。校订请先加载最新版本。")
            except ValueError as e:
                self.msg(str(e), True)
        self.render_image()
        if self.other:
            self.load_parallel()

    def render_image(self):
        if not self.page:
            return
        gen, path = self.generation, self.doc.get("path") or ""

        def received(d):
            if gen == self.generation:
                pm = pixmap(d)
                self.img.setPixmap(pm)
                self.img.resize(pm.size())
                self.thumb.setPixmap(
                    pm.scaled(
                        126,
                        155,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )

        def missing(e):
            if gen == self.generation:
                self.img.setText(safe(e["message"]))
                self.img.adjustSize()

        if Path(path).suffix.lower() in (
            ".pdf",
            ".png",
            ".jpg",
            ".jpeg",
            ".webp",
            ".tif",
            ".tiff",
            ".bmp",
        ):
            self.jobs.start(
                self,
                "本地原页",
                render(path, self.page["page"], self.image_width),
                received,
                missing,
                key="image",
            )
        else:
            missing({"message": "无图像页，请查看正文或在图书馆打开原件。"})

    def scale(self, step):
        self.zoom = min(40, max(8, self.zoom + step))
        self.image_width = min(3200, max(200, self.image_width + step * 110))
        self.text.setFont(
            QFont(self.app.setting("readingFont", "Microsoft YaHei UI"), self.zoom)
        )
        self.app.settings.setValue("readingSize", self.zoom)
        self.render_image()

    def fit(self):
        self.middle.setCurrentIndex(1)
        self.image_width = max(150, self.canvas.viewport().width() - 22)
        self.render_image()

    def selection(self):
        if not self.page or self.middle.currentIndex() != 0:
            raise ValueError("请在正文页选择原文")
        c = self.text.textCursor()
        if not c.hasSelection():
            raise ValueError("请先选择正文片段")
        start, end = map(self.offsets.python, (c.selectionStart(), c.selectionEnd()))
        return dict(
            doc_id=self.doc_id,
            page=self.page["page"],
            text_rev=self.page["text_rev"],
            start=start,
            end=end,
        )

    def bookmark(self):
        clip = self.cite()
        if clip and self.app.has("citation.save"):
            self.call(
                "citation.save",
                dict(request_id=uid(), anchor=clip["anchor"]),
                lambda d: self.msg("引文已存入资料库，可在引文簿重开"),
                retryable=False,
            )

    def cite(self):
        try:
            a = self.selection()
        except ValueError as e:
            self.msg(str(e), True)
            return
        self.app.clip = dict(anchor=a, text=self.page["text"][a["start"] : a["end"]])
        self.msg(f"本次会话已保留引文 · [{a['start']}, {a['end']})")
        self.app.inspect(self.app.clip)
        return self.app.clip

    def make(self, kind, role=None, linked=None):
        c = self.cite()
        if not c:
            return
        a = dict(
            anchor=c["anchor"], doc_id=self.doc_id, source=self.doc["meta"]["title"]
        )
        if kind == "claim":
            a["statement"] = c["text"]
        elif kind == "evidence":
            a["role"] = role
            return self.app.choose_record(
                lambda r: self.app.new(
                    "evidence",
                    r["fields"]["domain"],
                    dict(a, target_id=r["id"]),
                    c["text"][:70],
                    [r["id"]],
                ),
                "claim",
            )
        else:
            a.update(
                type="translation" if kind == "translation" else "excerpt",
                body="> " + c["text"] + "\n\n",
            )
            kind = "note"
        self.app.new(kind, "general", a, c["text"][:70], linked)

    def link(self):
        if self.cite():
            self.app.choose_record(lambda r: self.make("note", linked=[r["id"]]))

    def mark_dirty(self):
        if self.page:
            self.dirty = self.revised.toPlainText() != self.page["text"].replace(
                "\r\n", "\n"
            ).replace("\r", "\n")

    def reset_edit(self):
        if self.page:
            self.revised.setPlainText(self.page["text"])
            self.dirty = False

    def save(self):
        if not self.page or self.revised.isReadOnly() or not self.dirty:
            return self.msg("请加载最新正文并修改后再提交", True)
        p = self.page
        self.saving = True
        self.revised.setReadOnly(True)

        def saved(d):
            self.saving = self.dirty = False
            self.middle.setCurrentIndex(0)
            self.go(p["page"])
            self.msg("校订已提交 · r" + str(d["text_rev"]))

        def problem(e):
            self.saving = False
            self.revised.setReadOnly(False)
            self.error(e)
            if e["code"] == "CONFLICT":
                self.call(
                    "document.page",
                    dict(doc_id=self.doc_id, page=p["page"], text_rev=None),
                    self.conflict,
                )

        self.call(
            "document.revise",
            dict(
                request_id=uid(),
                doc_id=self.doc_id,
                page=p["page"],
                expected_rev=p["text_rev"],
                text=self.revised.toPlainText(),
            ),
            saved,
            fail=problem,
            retryable=False,
        )

    def conflict(self, d):
        if self.page and self.page["page"] == d["page"]:
            self.parallel.setPlainText(
                "最新 r" + str(d["text_rev"]) + "\n\n" + d["text"]
            )
            self.right.show()
            self.right.setCurrentIndex(1)
            self.msg(
                "冲突 · 右栏显示最新正文。保留了草稿，可复制后点“最新”重新校订。", True
            )

    def ocr(self):
        if not self.page or self.revised.isReadOnly():
            return self.msg("请先加载最新正文", True)
        gen, original = self.generation, self.revised.toPlainText()

        def done(d):
            if (
                self.generation != gen
                or self.revised.isReadOnly()
                or original != self.revised.toPlainText()
            ):
                return self.msg("页面或草稿已变化，未覆盖当前内容", True)
            if not d["pages"]:
                return self.msg("未返回 OCR 结果", True)
            if self.dirty and not self.app.confirm("用 OCR 结果替换当前校订草稿？"):
                return
            self.revised.setPlainText(d["pages"][0]["text"])
            self.msg("识别已放入草稿，请核对。" + show(d["warnings"]))

        self.call(
            "document.ocr",
            dict(
                path=self.doc["path"],
                pages=[self.page["page"]],
                lang=self.app.setting("ocrLang", "zh"),
            ),
            done,
            engine=True,
            key="ocr",
            retryable=False,
        )

    def search(self):
        if self.find.text().strip():

            def done(d):
                self.hits.fill(d["items"])
                self.msg("双击定位 · 显示前 200 条，共 " + str(d["total"]) + " 条")

            self.call(
                "search",
                dict(
                    q=self.find.text(),
                    mode="exact",
                    filters={"doc_id": self.doc_id},
                    offset=0,
                    limit=200,
                ),
                done,
                key="find",
            )

    def related(self):
        if not self.app.has("record_doc_id"):
            return self.msg(
                "需 A 提供 record_doc_id 过滤，可在记录详情中查看来源。", True
            )

        def done(d):
            self.context.fill(d["items"])
            self.msg(f"相关记录 {d['total']} 条，最多显示 200 条")

        self.call(
            "record.list",
            dict(
                kind=self.category.currentData(),
                filters={"doc_id": self.doc_id},
                offset=0,
                limit=200,
            ),
            done,
            key="related",
        )

    def versions(self):
        if self.doc:
            self.app.library(self.doc["meta"]["title"])

    def choose_parallel(self):
        def chosen(d):
            self.other = d
            self.load_parallel()

        self.app.choose_doc(chosen)

    def load_parallel(self):
        if self.other and self.page:
            n, gen = self.page["page"], self.generation
            title = self.other["meta"]["title"]

            def done(d):
                if self.generation == gen:
                    self.parallel.setPlainText(
                        title + " · 同物理页 " + str(n) + "\n\n" + d["text"]
                    )

            self.call(
                "document.page",
                dict(doc_id=self.other["doc_id"], page=n, text_rev=None),
                done,
                key="parallel",
            )

    def compare(self):
        if self.page and self.page["text"]:
            self.app.compare(
                dict(
                    doc_id=self.doc_id,
                    page=self.page["page"],
                    text_rev=self.page["text_rev"],
                    start=0,
                    end=len(self.page["text"]),
                )
            )
        else:
            self.msg("当前页无可比较正文", True)


class Compare(Page):
    def __init__(self, app, first=None):
        super().__init__(app, "平行阅读与版本比较")
        self.parts = []
        self.split = self.add(QSplitter(), 3)
        self.column(first)
        self.column()
        self.add(
            bar(
                btn("增加对照栏", self.column),
                btn("比较前两栏", self.diff, "compareTexts", "primary"),
                btn("导出差异", lambda: app.export_text(self.output.toPlainText())),
            )
        )
        self.output = self.add(memo("", "comparisonOutput", True), 1)

    def column(self, a=None):
        if len(self.parts) >= 4:
            return self.msg("最多四栏", True)
        title = label("请选择文献", "", True)
        page = QSpinBox()
        page.setRange(1, 1000000)
        text = memo("", "witness" + str(len(self.parts)), True)
        part = dict(anchor=None, doc=None)
        self.parts.append(part)
        key = "compare" + str(len(self.parts))

        def apply(d):
            part["anchor"] = d["anchor"]
            page.setValue(d["anchor"]["page"])
            text.setPlainText(d["text"])
            title.setText(d["title"] + " · r" + str(d["anchor"]["text_rev"]))

        def read():
            if not part["doc"]:
                return self.msg("请先选择文献", True)

            def loaded(d):
                if not d["text"]:
                    return self.msg("该页没有正文", True)
                apply(
                    dict(
                        title=part["doc"]["meta"]["title"],
                        text=d["text"],
                        anchor=dict(
                            doc_id=d["doc_id"],
                            page=d["page"],
                            text_rev=d["text_rev"],
                            start=0,
                            end=len(d["text"]),
                        ),
                    )
                )

            part["anchor"] = None
            text.clear()
            self.call(
                "document.page",
                dict(doc_id=part["doc"]["doc_id"], page=page.value(), text_rev=None),
                loaded,
                key=key,
            )

        def chosen(doc):
            part["doc"] = doc
            page.setMaximum(max(1, doc["page_count"]))
            read()

        def clip():
            if self.app.clip:
                self.call("citation.resolve", self.app.clip["anchor"], apply, key=key)
            else:
                self.msg("请先在阅读器创建引文", True)

        self.split.addWidget(
            panel(
                title,
                bar(
                    btn("选书", lambda: self.app.choose_doc(chosen)),
                    page,
                    btn("载入", read),
                    btn("引文", clip),
                ),
                text,
            )
        )
        if a:
            self.call("citation.resolve", a, apply, key=key)

    def diff(self):
        a, b = (p["anchor"] for p in self.parts[:2])
        if not a or not b:
            return self.msg("请先加载两栏", True)
        self.call(
            "research.compare",
            dict(left=a, right=b),
            lambda d: self.output.setPlainText(
                show(d["summary"])
                + "\n\n"
                + show(d["diff"])
                + "\n"
                + show(d["warnings"])
            ),
            engine=True,
            key="diff",
        )
