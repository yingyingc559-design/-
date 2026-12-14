"""Navigation for saved quotations, review triggers and identity history."""

from .widgets import Paged, Page, bar, btn, line, uid, pretty, memo, valid_id


class Bookmarks(Paged):
    def __init__(self, app):
        super().__init__(app, "引文簿")
        self.setup_grid(
            [
                ("文献标识", "anchor.doc_id"),
                ("物理页", "anchor.page"),
                ("文本版本", "anchor.text_rev"),
                ("起点", "anchor.start"),
                ("终点", "anchor.end"),
                ("备注", "memo"),
            ],
            "bookmarks",
        )
        self.grid.opened.connect(lambda row: app.resolve(row["anchor"]))
        self.add(bar(btn("刷新", self.reload), btn("定位原文", self.jump)))
        self.add(self.grid, 1)
        self.add(self.footer)
        self.reload()

    def jump(self):
        if r := self.grid.item():
            self.app.resolve(r["anchor"])

    def reload(self):
        self.fetch("citation.list")


class Reviews(Paged):
    def __init__(self, app):
        super().__init__(app, "证据变动与结论复核")
        self.setup_grid(
            [
                ("触发时间", "created_at"),
                ("原因", "reason"),
                ("待复核对象", "target_id"),
                ("证据", "trigger_id"),
            ],
            "reviews",
        )
        self.comment = line("写下核查依据，不改变原结论", "reviewComment")
        self.add(
            bar(
                btn("刷新", self.reload),
                btn("查看证据", self.trace),
                btn("打开研究对象", self.open_target),
            )
        )
        self.add(self.grid, 1)
        self.add(self.footer)
        self.add(bar(self.comment, btn("完成复核", self.complete)))
        self.reload()

    def reload(self):
        self.fetch("review.list")

    def trace(self):
        if r := self.grid.item():
            self.call(
                "evidence.trace",
                dict(id=r["trigger_id"], rev=r["trigger_rev"]),
                lambda d: self.app.resolve(d["citation"]["anchor"]),
            )

    def open_target(self):
        if r := self.grid.item():
            self.call(
                "record.identify",
                dict(id=r["target_id"]),
                lambda d: self.app.record(d["record"]),
            )

    def complete(self):
        if (r := self.grid.item()) and self.comment.text().strip():
            self.call(
                "review.resolve",
                dict(id=r["id"], comment=self.comment.text(), request_id=uid()),
                lambda d: (self.comment.clear(), self.reload()),
                retryable=False,
            )


class Identity(Page):
    def __init__(self, app):
        super().__init__(app, "身份核对与撤销")
        self.a = line("待合并对象 UUID")
        self.b = line("保留对象 UUID")
        self.reason = line("合并依据")
        self.mid = line("需要撤销的合并 UUID")
        self.add(
            bar(
                self.a,
                btn("选择对象", lambda: self.pick(self.a)),
                btn("核对身份及合并历史", self.lookup),
            )
        )
        self.add(
            bar(
                self.b,
                btn("选择保留对象", lambda: self.pick(self.b)),
                self.reason,
                btn("合并", self.merge),
            )
        )
        self.add(bar(self.mid, btn("撤销合并", self.undo)))
        self.output = self.add(memo(read=True), 1)

    def pick(self, field):
        self.app.choose_record(lambda r: field.setText(r["id"]), "entity")

    def lookup(self):
        self.call(
            "identity.resolve",
            dict(id=self.a.text()),
            lambda d: self.output.setPlainText(pretty(d)),
        )

    def merge(self):
        reason = self.reason.text().strip()
        if not reason:
            return self.msg("请先说明身份依据", True)
        source, target = self.a.text(), self.b.text()

        def first(x):
            def second(y):
                a, b = x["record"], y["record"]
                self.output.setPlainText(pretty([a, b]))
                if self.app.confirm(
                    "已核对两个身份及来源？合并后以第二个对象为准，原记录保留。"
                ):
                    self.call(
                        "identity.merge",
                        dict(
                            request_id=uid(),
                            source_id=source,
                            target_id=target,
                            source_rev=a["rev"],
                            target_rev=b["rev"],
                            reason=reason,
                        ),
                        lambda d: (
                            self.mid.setText(d["merge_id"]),
                            self.lookup(),
                            self.app.refresh_lists(),
                        ),
                        retryable=False,
                    )

            self.call("record.get", dict(kind="entity", id=target), second)

        self.call("record.get", dict(kind="entity", id=source), first)

    def undo(self):
        if self.app.confirm("确认撤销指定的身份合并？"):
            self.call(
                "identity.undo",
                dict(request_id=uid(), merge_id=self.mid.text()),
                lambda d: (
                    self.output.setPlainText(pretty(d)),
                    self.app.refresh_lists(),
                ),
                retryable=False,
            )


class Templates(Page):
    def __init__(self, app):
        from .widgets import Grid, label

        super().__init__(app, "模板导入")
        self.add(bar(btn("读取工作簿", self.read_file), btn("打开所选草稿", self.use)))
        self.add(
            label(
                "逐行核对后保存，文献将加入待导入队列。重复打开同一行会生成新草稿。",
                wrap=True,
            )
        )
        self.grid = self.add(
            Grid(
                [("行", "row"), ("标题", "title"), ("类别", "kind"), ("详情", "attrs")],
                "templateRows",
            ),
            1,
        )
        self.grid.opened.connect(self.open)

    def read_file(self):
        from .widgets import QFileDialog

        if path := QFileDialog.getOpenFileName(
            self, "选择配套模板", "", "Excel (*.xlsx)"
        )[0]:
            self.grid.fill([])
            self.call(
                "template.read",
                dict(path=path),
                self.loaded,
                engine=True,
                key="template",
            )

    def loaded(self, d):
        self.grid.fill(d["items"])
        self.msg(f"读取 {len(d['items'])} 条，等待核对。")

    def use(self):
        if r := self.grid.item():
            self.open(r)

    def open(self, r):
        if r["kind"] == "document":
            page = self.app.route("import")
            if any(i["path"] == r["path"] for i in page.items):
                return page.msg("此路径已在当前队列中", True)
            page.items.append(
                dict(
                    path=r["path"],
                    meta=r["meta"],
                    request_id=uid(),
                    state="待导入",
                    message="来自模板",
                )
            )
            page.refresh()
        else:
            editor = self.app.new(r["kind"], r["domain"], r["attrs"], r["title"])
            editor.status.setCurrentIndex(editor.status.findData(r["status"]))
