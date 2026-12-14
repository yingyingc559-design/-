import copy
from PySide6.QtCore import QUrl, QCoreApplication, QSaveFile, QIODevice
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem
from .widgets import *
from .schema import *
from .reader import render, pixmap

DOC_COLS = [
    ("书名", "meta.title"),
    ("作者", "meta.author"),
    ("年代", "meta.public_at"),
    ("版本", "meta.edition"),
    ("语言", "meta.lang"),
    ("分类", "meta.extra.category"),
    ("来源", "meta.source"),
    ("页数", "page_count"),
    ("识别状态", "meta.extra.ocr_status"),
    ("核查", "meta.extra.review"),
    ("导入时间", "meta.extra.imported_at"),
    ("隐私", "meta.level"),
    ("修订", "rev"),
]


def meta_edit(page, m):
    fields = dict(
        title="书名",
        author="作者",
        edition="版本",
        lang="语言",
        source="资料来源",
        public_at="公开日",
        level="隐私级别",
        labels="印刷页映射",
        category="分类",
        tags="标签",
        type="资料类型",
        extra="其他元数据",
    )
    controls = {}
    extra = copy.deepcopy(m.get("extra") or {})
    for k, t in fields.items():
        v = extra.pop(k, None) if k in ("category", "tags", "type") else m.get(k)
        if k == "level":
            w = box(LEVELS, "meta_level", v or "L2")
        elif k in ("labels", "extra"):
            w = memo(pretty((extra if k == "extra" else v) or {}), "meta_" + k)
            w.setMaximumHeight(110)
        else:
            w = line(
                "日期或完整日期 JSON" if k == "public_at" else t,
                "meta_" + k,
                json.dumps(v, ensure_ascii=False)
                if isinstance(v, dict)
                else show(v)
                if v is not None
                else "",
            )
        controls[k] = w
    remote = QCheckBox("明确授权此 L1 资料用于外部推理（本界面仍仅本地）")
    remote.setChecked(bool(m.get("allow_remote")))
    if not dialog(
        page,
        "书目信息与授权",
        panel(form([(t, controls[k]) for k, t in fields.items()]), remote),
        620,
        650,
    ):
        return
    try:
        e = json.loads(controls["extra"].toPlainText())
        labels = json.loads(controls["labels"].toPlainText())
        if not (
            isinstance(e, dict)
            and isinstance(labels, dict)
            and all(
                k.isdigit() and int(k) > 0 and isinstance(v, str)
                for k, v in labels.items()
            )
        ):
            raise ValueError("请检查印刷页映射和扩展 JSON")
        for k in ("category", "type"):
            if controls[k].text():
                e[k] = controls[k].text()
        e["tags"] = [
            x.strip() for x in re.split("[,，、]", controls["tags"].text()) if x.strip()
        ]
        level = controls["level"].currentData()
        if remote.isChecked() and level != "L1":
            raise ValueError("外发授权仅适用于 L1")
        out = dict(
            m,
            level=level,
            allow_remote=remote.isChecked(),
            labels=labels,
            extra=e,
            public_at=historical(controls["public_at"].text().strip()),
        )
        for k in ("title", "lang", "author", "source", "edition"):
            out[k] = controls[k].text().strip() or None
        if not out["title"]:
            raise ValueError("标题不能为空")
        return out
    except (ValueError, TypeError) as e:
        page.msg(str(e), True)


class Library(Paged):
    def __init__(self, app, title=""):
        super().__init__(app, "数字图书馆")
        self.setup_grid(DOC_COLS, "libraryTable")
        self.grid.opened.connect(lambda d: app.reader(d["doc_id"]))
        self.grid.picked.connect(self.inspect)
        self.filters = {
            k: line(t, "library_" + k)
            for k, t in dict(
                title="书名", author="作者", lang="语言", as_of="公开截至 年-月-日"
            ).items()
        }
        self.filters["title"].setText(title)
        self.filters["level"] = box({"": "全部隐私", **LEVELS}, "library_level")
        for w in self.filters.values():
            if isinstance(w, QLineEdit):
                w.returnPressed.connect(self.reload)
        self.tree = named(QTreeWidget(), "libraryCategories")
        self.tree.setHeaderLabel("本页分类与标签")
        self.tree.itemClicked.connect(self.facet)
        self.side = panel(
            *self.filters.values(),
            btn("应用筛选", self.reload, "applyLibrary", "primary"),
            (self.tree, 1),
        )
        self.split = QSplitter()
        self.split.addWidget(self.side)
        self.split.addWidget(self.grid)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([175, 700])
        self.add(
            bar(
                btn("筛选栏", lambda: self.side.setVisible(self.side.isHidden())),
                btn("导入", lambda: app.route("import"), "openImport", "primary"),
                btn("阅读", self.read_doc, "openDocument"),
                btn("原件", self.original),
                btn("编辑书目", self.edit, "editMetadata"),
                btn("收藏切换", self.star),
                btn("其他版本", self.versions),
                btn("关联记录", self.linked),
            )
        )
        self.add(self.split, 1)
        self.add(self.footer)
        self.reload()

    def request(self):
        self.tree.clear()
        self.items = []
        super().request()

    def reload(self):
        f = {
            k: w.text().strip() if isinstance(w, QLineEdit) else w.currentData()
            for k, w in self.filters.items()
        }
        try:
            f["as_of"] = date3(f["as_of"])
        except ValueError as e:
            return self.msg(str(e), True)
        self.fetch("document.list", filters={k: v for k, v in f.items() if v})

    def present(self, items):
        self.items = items
        QTreeWidgetItem(self.tree, ["本页全部"])
        for k, t in [
            ("category", "分类"),
            ("tags", "标签"),
            ("type", "类型"),
            ("year", "年代"),
        ]:
            root = QTreeWidgetItem(self.tree, [t])
            for v in sorted({x for r in items for x in self.values(r, k)}):
                child = QTreeWidgetItem(root, [v])
                child.setData(0, Qt.ItemDataRole.UserRole, (k, v))
            root.setExpanded(True)
        super().present(items)

    @staticmethod
    def values(r, k):
        if k == "year":
            d = bound(r["meta"], "public_at")
            return [str(d[0])] if d else []
        v = (r["meta"].get("extra") or {}).get(k)
        return list(map(str, v)) if isinstance(v, list) else [str(v)] if v else []

    def facet(self, item, column):
        f = item.data(0, Qt.ItemDataRole.UserRole)
        rows = [r for r in self.items if not f or f[1] in self.values(r, f[0])]
        self.grid.fill(rows)
        self.msg(f"分类限当前页 · 显示 {len(rows)} 条")

    def inspect(self, d):
        self.app.inspect(d)
        if Path(d.get("path") or "").suffix.lower() in (
            ".pdf",
            ".png",
            ".jpg",
            ".jpeg",
            ".tiff",
        ):

            def got(data):
                if self.app.inspected is d:
                    self.app.cover.setPixmap(pixmap(data))

            self.jobs.start(self, "封面", render(d["path"], 1, 158), got, key="cover")

    def chosen(self):
        r = self.grid.item()
        if not r:
            self.msg("请先选择文献", True)
        return r

    def read_doc(self):
        if r := self.chosen():
            self.app.reader(r["doc_id"])

    def star(self):
        if r := self.chosen():
            self.app.favorite(r["doc_id"])

    def versions(self):
        if r := self.chosen():
            self.filters["title"].setText(r["meta"]["title"])
            self.reload()

    def linked(self):
        if r := self.chosen():
            self.app.reader(r["doc_id"], related=True)

    def original(self):
        if r := self.chosen():
            p = Path(r.get("path") or "")
            if (
                not p.is_absolute()
                or str(p).startswith(("//", "\\\\"))
                or p.suffix.lower()
                not in (
                    ".pdf",
                    ".png",
                    ".jpg",
                    ".jpeg",
                    ".txt",
                    ".tif",
                    ".tiff",
                    ".webp",
                    ".md",
                    ".epub",
                )
            ):
                return self.msg("仅允许打开受支持的本地资料格式", True)
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(p))):
                self.msg("没有可打开该原件的系统应用", True)

    def edit(self):
        if not self.app.has("document.update_meta"):
            return self.msg("需要 A 提供 document.update_meta。导入前可编辑。", True)
        if r := self.chosen():
            if m := meta_edit(self, r["meta"]):

                def error(e):
                    self.error(e)
                    if e["code"] == "CONFLICT":

                        def latest(d):
                            body = panel(
                                "左为草稿，右为最新。请复制所需字段，重载后手动合并。",
                                row(
                                    memo(pretty(m), "metadataDraft", True),
                                    memo(pretty(d["meta"]), "metadataCurrent", True),
                                ),
                            )
                            self.app.tab("metaDraft:" + uid(), "书目冲突", body)

                        self.call("document.get", dict(doc_id=r["doc_id"]), latest)

                self.call(
                    "document.update_meta",
                    dict(
                        request_id=uid(),
                        doc_id=r["doc_id"],
                        expected_rev=r["rev"],
                        meta=m,
                    ),
                    lambda d: (self.msg("书目已更新"), self.reload()),
                    fail=error,
                    retryable=False,
                )


class Search(Paged):
    def __init__(self, app, q=""):
        super().__init__(app, "全文检索")
        self.q = line("检索原文", "searchQuery", q)
        self.mode = box(
            dict(
                exact="精确短语",
                all="全部关键词",
                any="任意关键词",
                expanded="词形扩展",
            ),
            "searchMode",
        )
        self.q.returnPressed.connect(self.reload)
        self.add(
            row(
                (self.q, 1),
                self.mode,
                btn("高级", self.advanced, "advancedSearch"),
                btn("查询", self.reload, "runSearch", "primary"),
            )
        )
        self.filters = {}
        self.used = self.add(label("", "activeFilters", True))
        self.setup_grid(
            [
                ("文献", "title"),
                ("片段", "snippet"),
                ("物理页", "page"),
                ("印刷页", "label"),
                ("修订", "text_rev"),
                ("起点", "start"),
                ("终点", "end"),
            ],
            "searchResults",
        )
        self.grid.opened.connect(lambda r: app.resolve(r["anchor"]))
        self.grid.picked.connect(app.inspect)
        self.add(self.grid, 1)
        self.add(self.footer)
        self.add(
            bar(
                btn("定位原引文", self.open_hit, "openSearchHit"),
                btn("转为研究笔记", self.note),
            )
        )
        if q:
            self.reload()

    def advanced(self):
        labels = dict(
            title="书名",
            doc_id="文献 UUID",
            author="作者",
            lang="语言",
            level="隐私等级",
            as_of="公开截至",
            exclude="排除词",
            date_from="起始日期",
            date_to="结束日期",
            primary="仅原始资料",
            edition="版本",
            domain="领域",
        )
        ws = {}
        for k, t in labels.items():
            v = self.filters.get(k)
            if k in ("level", "domain", "primary"):
                mapping = {
                    "level": LEVELS,
                    "domain": DOMAINS,
                    "primary": {True: "仅原始资料"},
                }[k]
                w = box({"": "不限", **mapping}, "search_" + k, v)
            else:
                w = line(
                    "年-月-日" if k in ("as_of", "date_from", "date_to") else t,
                    "search_" + k,
                    "-".join(map(str, v)) if isinstance(v, list) else v,
                )
            if k in (
                "exclude",
                "date_from",
                "date_to",
                "primary",
                "edition",
                "domain",
            ) and not self.app.has("search." + k):
                w.setEnabled(False)
                labels[k] += " · 需 A 扩展"
            ws[k] = w
        if dialog(
            self, "高级搜索", form([(t, ws[k]) for k, t in labels.items()]), 530, 630
        ):
            try:
                f = {
                    k: w.currentData() if isinstance(w, QComboBox) else w.text().strip()
                    for k, w in ws.items()
                    if w.isEnabled()
                }
                for k in ("as_of", "date_from", "date_to"):
                    if f.get(k):
                        f[k] = date3(f[k])
                self.filters = {k: v for k, v in f.items() if v}
            except ValueError as e:
                return self.msg(str(e), True)
            self.used.setText(
                "  ".join(labels[k] + " " + show(v) for k, v in self.filters.items())
            )
            self.reload()

    def reload(self):
        if not self.q.text().strip():
            return self.msg("请输入检索词", True)
        filters = dict(self.filters)
        exclude = filters.pop("exclude", "").split()
        if self.mode.currentData() == "expanded":
            self.call(
                "text.normalize",
                dict(
                    query=self.q.text().strip(),
                    text=self.q.text(),
                    options={"expand": True},
                ),
                lambda d: self.fetch(
                    "search",
                    q=" ".join(d["variants"]),
                    mode="any",
                    filters=filters,
                    exclude=exclude,
                ),
                engine=True,
                key="expand",
            )
        else:
            self.fetch(
                "search",
                q=self.q.text().strip(),
                mode=self.mode.currentData(),
                filters=filters,
                exclude=exclude,
            )

    def open_hit(self):
        if r := self.grid.item():
            self.app.resolve(r["anchor"])

    def note(self):
        if r := self.grid.item():
            self.call(
                "citation.resolve",
                r["anchor"],
                lambda d: self.app.new(
                    "note",
                    "general",
                    dict(
                        type="excerpt",
                        body="> " + d["text"],
                        anchor=d["anchor"],
                        doc_id=r["doc_id"],
                    ),
                    d["title"],
                ),
            )


class Queue(Page):
    def __init__(self, app):
        super().__init__(app, "批量导入")
        self.setAcceptDrops(True)
        self.items = []
        self.running = False
        self.ocr = box(
            dict(auto="自动 OCR", never="不识别", always="强制识别"),
            "importOcr",
            app.setting("ocr", "auto"),
        )
        self.add(
            bar(
                btn("选择文件", self.files, "addFiles"),
                btn("选择文件夹", self.folder),
                self.ocr,
                btn("编辑书目", self.meta),
                btn("移除所选", self.remove),
                btn("开始导入", self.run, "startImport", "primary"),
            )
        )
        self.add(
            label(
                "拖入文件或文件夹。默认 L2，禁用外部推理。提交前请核对书目和路径。",
                "",
                True,
            )
        )
        self.grid = self.add(
            Grid(
                [
                    ("文件标题", "meta.title"),
                    ("处理状态", "state"),
                    ("说明", "message"),
                    ("隐私", "meta.level"),
                    ("作者", "meta.author"),
                    ("路径", "path"),
                ],
                "ingestQueue",
            ),
            1,
        )
        self.grid.picked.connect(app.inspect)
        self.add(
            bar(
                btn("取消所选", self.cancel),
                btn("重试失败项", self.retry),
                btn("任务中心", lambda: app.route("jobs")),
            )
        )

        path = QCoreApplication.instance().property("raQueue")
        self.journal = Path(path) if path else None
        if self.journal and self.journal.is_file():
            try:
                pending = json.loads(self.journal.read_bytes())
                if not isinstance(pending, list) or not all(
                    isinstance(r, dict) and {"request_id", "meta", "path"} <= r.keys()
                    for r in pending
                ):
                    raise ValueError
                self.items = [
                    dict(r, state="待导入", message="上次未完成，请核对后重新提交")
                    for r in pending
                ]
                self.grid.fill(self.items, select=False)
                self.msg("已恢复上次未完成的队列，请核对文件后开始导入。")
            except (OSError, ValueError):
                self.msg("队列文件损坏，已保留原文件。当前队列不会自动保存。", True)
                self.journal = None

    def checkpoint(self):
        if self.journal is None:
            return
        rows = [
            {k: r[k] for k in ("path", "request_id", "meta")}
            for r in self.items
            if r["state"] not in ("已导入", "已重复", "已取消")
        ]
        if not rows:
            self.journal.unlink(missing_ok=True)
            return
        f = QSaveFile(str(self.journal))
        data = json.dumps(rows, ensure_ascii=False).encode()
        if (
            not f.open(QIODevice.OpenModeFlag.WriteOnly)
            or f.write(data) != len(data)
            or not f.commit()
        ):
            raise OSError("队列保存失败")

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.enqueue([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])
        e.acceptProposedAction()

    def files(self):
        self.enqueue(QFileDialog.getOpenFileNames(self, "选择待导入资料")[0])

    def folder(self):
        if p := QFileDialog.getExistingDirectory(self, "选择文件夹"):
            self.enqueue([p])

    def enqueue(self, paths):
        if not paths:
            return

        def scan(progress, cancelled):
            found = []
            for name in paths:
                p = Path(name)
                for f in p.rglob("*") if p.is_dir() else [p]:
                    if cancelled():
                        return failure("CANCELLED", "停止扫描")
                    if f.is_file() and not f.is_symlink():
                        found.append(str(f))
            return success(paths=found)

        def done(d):
            seen = {x["path"] for x in self.items}
            count = len(self.items)
            for path in d["paths"]:
                if path in seen:
                    continue
                seen.add(path)
                m = dict(
                    title=Path(path).stem,
                    author=None,
                    edition=None,
                    lang="zh",
                    source=None,
                    public_at=None,
                    level="L2",
                    allow_remote=False,
                    labels={},
                    extra={},
                )
                self.items.append(
                    dict(
                        path=path, meta=m, state="待导入", request_id=uid(), message=""
                    )
                )
            self.refresh()
            self.msg(
                f"新增 {len(self.items) - count} 项，跳过重复路径 {len(d['paths']) - len(self.items) + count} 项"
            )

        self.jobs.start(self, "扫描导入路径", scan, done, self.error)

    def refresh(self):
        self.grid.fill(list(self.items), select=False)
        try:
            self.checkpoint()
        except OSError:
            self.app.notify("无法保存导入队列，请检查磁盘空间和权限。", True)

    def meta(self):
        r = self.grid.item()
        if r and r["state"] == "待导入":
            if m := meta_edit(self, r["meta"]):
                r["request_id"] = uid()
                r["meta"] = m
                self.refresh()
        else:
            self.msg("请先选择一项待导入文件", True)

    def remove(self):
        selected = self.grid.chosen()
        self.items = [
            r
            for r in self.items
            if r not in selected or r["state"] in ("排队", "导入中")
        ]
        self.refresh()

    def run(self):
        for r in self.items:
            if r["state"] == "待导入":
                r.update(state="排队", ocr=self.ocr.currentData())
        self.next_item()

    def next_item(self):
        if self.running or self.jobs.closing:
            return
        r = next((x for x in self.items if x["state"] == "排队"), None)
        if not r:
            self.app.refresh_lists()
            return self.msg("处理完毕，请核对重复、警告与失败项。")
        self.running = True
        r["state"] = "导入中"
        self.refresh()

        def finish(state, message):
            r.update(state=state, message=message)
            self.running = False
            self.refresh()
            self.next_item()

        def done(d):
            r["doc_id"] = d["doc_id"]
            finish(
                "已重复" if d["duplicate"] else "已导入",
                safe(show(d.get("warnings", []))),
            )

        def error(e):
            finish("已取消" if e["code"] == "CANCELLED" else "失败", safe(e["message"]))

        self.job = self.call(
            "document.ingest",
            {k: r[k] for k in ("path", "meta", "request_id", "ocr")},
            done,
            engine=True,
            fail=error,
            retryable=False,
        )

    def cancel(self):
        for r in self.grid.chosen():
            if r["state"] == "排队":
                r["state"] = "已取消"
            elif r["state"] == "导入中":
                self.job.stop()
        self.refresh()

    def retry(self):
        for r in self.items:
            if r["state"] in ("失败", "已取消"):
                r["state"] = "排队"
        self.next_item()
