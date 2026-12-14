import time
from datetime import datetime, timezone
from PySide6.QtCore import QTimer, QCoreApplication
from PySide6.QtWidgets import QFontComboBox
from .widgets import *
from .schema import *

MODES = dict(
    local="私人资料库",
    open="开放研究",
    primary="原始资料优先",
    historical="历史现场",
    verify="事实核查",
    counter="反方研究",
    cross="跨学科整合",
)


class Assistant(Page):
    def __init__(self, app, doc_id=""):
        super().__init__(app, "AI 研究助手")
        self.job = None
        self.mode = box(MODES, "askMode")
        self.doc = line("留空使用本地库", "askDocument", doc_id)
        self.date = line("公开截至 年-月-日", "askCutoff")
        self.level = box({"": "全部级别", **LEVELS}, "askLevel")
        self.add(
            bar(
                self.mode,
                self.doc,
                btn(
                    "选书",
                    lambda: app.choose_doc(lambda d: self.doc.setText(d["doc_id"])),
                ),
                self.date,
                self.level,
            )
        )
        self.use_model = QCheckBox("请求已配置的本机模型辅助选段（默认使用离线检索）")
        self.add(self.use_model)
        self.question = self.add(memo("", "askQuestion"))
        self.question.setPlaceholderText("输入研究问题。结合原始引文独立核实回答。")
        self.question.setMaximumHeight(98)
        self.add(
            bar(
                btn("提问", self.ask, "submitQuestion", "primary"),
                btn("停止", self.stop, "cancelQuestion"),
                btn(
                    "本地全文搜索",
                    lambda: app.search(self.question.toPlainText().strip()),
                ),
                btn("保存笔记", self.save),
                btn("导出 Markdown", self.export_answer),
            )
        )
        self.scope = self.add(
            label(
                "仅本地推理 · 不授予外发权限。无本地模型时可使用全文检索。",
                "askScope",
                True,
            )
        )
        split = self.add(QSplitter(), 1)
        self.answer = named(Preview(), "askAnswer")
        split.addWidget(self.answer)
        self.sources = Grid(
            [
                ("原始引文", "quote"),
                ("来源", "title"),
                ("页", "page"),
                ("版本", "text_rev"),
            ],
            "askSources",
        )
        self.sources.opened.connect(lambda d: app.resolve(d["anchor"]))
        self.sources.picked.connect(app.inspect)
        split.addWidget(self.sources)
        split.setSizes([490, 300])
        self.body, self.anchors, self.seq = "", [], 0

    def stop(self):
        if self.job and not self.job.ended:
            self.job.stop()
            self.msg("已请求停止，等待引擎响应")

    def ask(self):
        question = self.question.toPlainText().strip()
        if not question:
            return self.msg("请输入问题", True)
        if not self.app.has("local_only", True):
            return self.msg(
                "B 未声明可强制本地执行，已阻止推理。请使用本地全文搜索。", True
            )
        filters = {}
        try:
            if self.date.text():
                filters["as_of"] = date3(self.date.text())
            if self.mode.currentData() == "historical" and not filters.get("as_of"):
                raise ValueError("历史现场需要公开截止日期")
            if self.doc.text().strip():
                filters["doc_id"] = valid_id(self.doc.text().strip())
            if self.level.currentData():
                filters["level"] = self.level.currentData()
        except ValueError as e:
            return self.msg(str(e), True)
        self.seq += 1
        self.body, self.anchors = "", []
        self.sources.fill([])
        self.answer.setPlainText("正在查询本地服务…")
        self.prompt, self.mode_title = question, self.mode.currentText()
        self.scope.setText(
            "仅本地处理 · " + (show(filters) if filters else "本地全库") + " · 不外发"
        )
        payload = dict(
            question=question,
            mode=self.mode.currentData(),
            filters=filters,
            options={
                "model": "local" if self.use_model.isChecked() else "none",
                "local_only": True,
                "allow_remote": False,
                "budget": "0",
            },
        )

        def error(e):
            self.answer.setPlainText("未生成回答，可选择本地全文搜索。")
            self.error(e)

        self.job = self.call(
            "research.ask",
            payload,
            self.finished,
            engine=True,
            fail=error,
            key="ask",
            retryable=False,
        )

    def finished(self, d):
        self.anchors = d["citations"]
        stamp = (
            datetime.now(timezone.utc)
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z")
        )
        self.body = (
            "# "
            + self.prompt
            + "\n\n**研究线索 · 待核实**  "
            + self.mode_title
            + "\n\n"
            + show(d["answer"])
        )
        for key, t in [
            ("support", "支持证据"),
            ("counter", "反面证据"),
            ("questions", "未决问题"),
            ("coverage", "资料覆盖范围"),
            ("model", "模型"),
            ("cost", "费用"),
            ("warnings", "警告"),
        ]:
            v = d.get(key)
            self.body += (
                "\n\n## " + t + "\n\n" + (show(v) if v is not None else "服务未提供")
            )
        self.body += (
            "\n\n生成时间（收到回答） "
            + stamp
            + "\n\n## 引文定位\n\n"
            + pretty(self.anchors)
        )
        self.answer.setPlainText(self.body)
        self.rows = [
            dict(anchor=a, page=a["page"], text_rev=a["text_rev"], quote="双击核对原文")
            for a in self.anchors
        ]
        self.sources.fill(self.rows)
        seq = self.seq
        for r in self.rows[:12]:

            def show_quote(data, r=r):
                if seq == self.seq:
                    r.update(quote=data["text"], title=data["title"])
                    self.sources.fill(self.rows, select=False)

            self.call("citation.resolve", r["anchor"], show_quote, retryable=False)
        self.msg("回答已生成，自动解析前 12 项引文，其余可双击查阅。")

    def save(self):
        if self.body:
            self.app.new(
                "note",
                "general",
                dict(type="research", body=self.body, anchors=self.anchors),
                self.prompt[:100],
            )
        else:
            self.msg("没有回答可保存", True)

    def export_answer(self):
        if self.body:
            self.app.export_text(self.body)
        else:
            self.msg("没有回答可导出", True)


class Report(Page):
    def __init__(self, app):
        super().__init__(app, "研究报告")
        sections = [
            "研究问题",
            "范围",
            "核心结论",
            "原始资料",
            "支持证据",
            "反对证据",
            "其他解释",
            "跨学科联系",
            "仍未解决的问题",
            "参考文献",
        ]
        self.text = memo(
            "# 研究报告\n\n" + "\n\n".join("## " + x + "\n" for x in sections),
            "reportBody",
        )
        self.preview = Preview()
        self.text.textChanged.connect(self.update_preview)
        self.update_preview(False)
        self.add(
            bar(
                btn("插入最近引文", self.insert),
                btn(
                    "转为笔记",
                    lambda: app.new(
                        "note",
                        "general",
                        dict(type="research", body=self.text.toPlainText()),
                        "研究报告",
                    ),
                ),
                btn(
                    "导出",
                    lambda: app.export_text(self.text.toPlainText()),
                    "exportReport",
                    "primary",
                ),
            )
        )
        split = self.add(QSplitter(), 1)
        split.addWidget(self.text)
        split.addWidget(self.preview)

    def update_preview(self, dirty=True):
        self.dirty = dirty
        self.preview.setMarkdown(self.text.toPlainText())

    def insert(self):
        if self.app.clip:
            self.text.insertPlainText(
                "\n> "
                + self.app.clip["text"]
                + "\n\n"
                + pretty(self.app.clip["anchor"])
                + "\n"
            )
        else:
            self.msg("请先创建引文", True)


class Tasks(Page):
    def __init__(self, app):
        super().__init__(app, "任务中心与会话日志")
        self.grid = self.add(
            Grid(
                [
                    ("任务", "op"),
                    ("状态", "state"),
                    ("处理数量", "done"),
                    ("总数", "total"),
                    ("耗时", "elapsed"),
                    ("进度或原因", "message"),
                ],
                "taskTable",
            ),
            1,
        )
        self.add(
            bar(
                btn("取消所选", self.cancel, "cancelTask"),
                btn("重试", self.retry, "retryTask"),
                btn("导出日志", lambda: app.export_grid(self.grid)),
            )
        )
        self.add(
            label(
                "同步 Core 调用开始后无法中断。取消后请等待结果，已提交的写入不会自动回滚。导入重试请前往导入队列。",
                "",
                True,
            )
        )
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(600)
        self.refresh()

    def refresh(self):
        selected = (self.grid.item() or {}).get("job")
        rows = [
            dict(
                op=j.op,
                state=j.state,
                done=j.count,
                total=j.total,
                elapsed=f"{(j.ended or time.monotonic()) - j.started:.1f} s",
                message=j.message,
                job=j,
            )
            for j in self.jobs.items
        ]
        self.grid.fill(rows, select=False)
        for n, r in enumerate(rows):
            if r["job"] is selected:
                self.grid.selectRow(
                    self.grid.proxy.mapFromSource(self.grid.source.index(n, 0)).row()
                )
                break

    def cancel(self):
        if r := self.grid.item():
            r["job"].stop()
            self.refresh()

    def retry(self):
        if r := self.grid.item():
            self.jobs.retry(r["job"])


class Settings(Page):
    def __init__(self, app):
        super().__init__(app, "设置中心")
        self.theme = box(
            {"light": "浅色", "dark": "深色"},
            "themeSelector",
            app.setting("theme", "light"),
        )
        self.size_box = QSpinBox()
        self.size_box.setRange(9, 18)
        self.size_box.setValue(int(app.setting("size", 10)))
        self.font_box = QFontComboBox()
        self.font_box.setCurrentFont(
            QFont(app.setting("readingFont", "Microsoft YaHei UI"))
        )
        self.reader_size = QSpinBox()
        self.reader_size.setRange(8, 40)
        self.reader_size.setValue(int(app.setting("readingSize", 13)))
        self.lang = box(
            {"zh": "简体中文", "en": "English · 导航与菜单"},
            "language",
            app.setting("language", "zh"),
        )
        self.ocr_lang = line("zh", "ocrLang", app.setting("ocrLang", "zh"))
        self.ocr = box(
            {"auto": "自动", "never": "关闭", "always": "强制"},
            "ocrMode",
            app.setting("ocr", "auto"),
        )
        self.provider = line(
            "由 B 声明的提供方简称", "provider", app.setting("provider", "")
        )
        self.provider.setMaxLength(48)
        self.config = QCoreApplication.instance().property("raConfig")
        self.allow_sources = QCheckBox("授权公开来源查询，提交前仍需确认检索词")
        self.allow_model = QCheckBox("允许本机模型选段，需要配置回环地址和模型名")
        for ctrl, k in (
            (self.allow_sources, "network"),
            (self.allow_model, "local_model"),
        ):
            ctrl.setEnabled(bool(self.config))
            if self.config:
                ctrl.setChecked(
                    json.loads(Path(self.config).read_bytes()).get(k) is True
                )
        self.remember = QCheckBox("本机保存文献 ID、页码、布局及标签")
        self.remember.setChecked(app.setting("remember", "yes") == "yes")
        self.add(
            scroll(
                panel(
                    form(
                        [
                            ("主题", self.theme),
                            ("界面字号", self.size_box),
                            ("导航语言", self.lang),
                            ("正文字体", self.font_box),
                            ("正文字号", self.reader_size),
                            ("导入 OCR", self.ocr),
                            ("OCR 语言", self.ocr_lang),
                            ("来源提供方", self.provider),
                            ("隐私", self.remember),
                            ("公开来源", self.allow_sources),
                            ("本机模型", self.allow_model),
                            ("AI 服务", "只用本地，外部预算 0。模型与密钥由宿主管理。"),
                            (
                                "资料目录",
                                str(
                                    app.core_info.get("data_dir")
                                    or "由宿主管理，服务未提供路径"
                                ),
                            ),
                        ]
                    ),
                    bar(
                        btn("应用设置", self.apply, "applySettings", "primary"),
                        btn("备份", lambda: app.route("backup")),
                        btn("导出报告", lambda: app.route("report")),
                        btn("诊断", lambda: app.route("diagnostics")),
                    ),
                    label(
                        "关闭记忆后清除阅读记录与窗口状态。收藏夹单独保留。正文字体和 OCR 默认值将在新开页面生效。",
                        "",
                        True,
                    ),
                    None,
                )
            ),
            1,
        )

    def apply(self):
        a = self.app
        if not re.fullmatch(r"[A-Za-z0-9_.-]{0,48}", self.provider.text()) or re.search(
            r"(?i)^(sk-|ghp_|AKIA)", self.provider.text()
        ):
            return self.msg("请填写提供方简称，禁止填写密钥", True)
        if not re.fullmatch(r"[A-Za-z_+-]{1,24}", self.ocr_lang.text()):
            return self.msg("请填写 OCR 语言代码", True)
        for k, v in dict(
            theme=self.theme.currentData(),
            size=self.size_box.value(),
            readingFont=self.font_box.currentFont().family(),
            readingSize=self.reader_size.value(),
            language=self.lang.currentData(),
            ocr=self.ocr.currentData(),
            ocrLang=self.ocr_lang.text(),
            provider=self.provider.text(),
            remember="yes" if self.remember.isChecked() else "no",
        ).items():
            a.settings.setValue(k, v)
        if not self.remember.isChecked():
            for key in ("recent", "tabs", "page", "state", "geometry"):
                a.settings.remove(key)
        if self.config:
            import os
            from PySide6.QtCore import QSaveFile, QIODevice

            cfg = dict(
                network=self.allow_sources.isChecked(),
                local_model=self.allow_model.isChecked(),
            )
            f = QSaveFile(self.config)
            b = json.dumps(cfg).encode()
            if (
                not f.open(QIODevice.OpenModeFlag.WriteOnly)
                or f.write(b) != len(b)
                or not f.commit()
            ):
                return self.msg("保存授权配置失败", True)
            os.environ.update(
                RA_NETWORK=str(int(cfg["network"])),
                RA_LOCAL_AI=str(int(cfg["local_model"])),
            )
        a.settings.sync()
        a.theme()
        a.navigation()
        self.msg("设置已应用")


class Backup(Page):
    def __init__(self, app):
        super().__init__(app, "备份与恢复")
        self.archive = line("选择备份文件", "backupPath")
        self.result = memo("", "backupResult", True)
        self.add(
            bar(
                btn("创建备份", self.create, "backupCreate", "primary"),
                btn("选择归档", self.pick),
                btn("校验", self.verify, "backupVerify"),
                btn("恢复到新目录", self.restore, "backupRestore", "danger"),
            )
        )
        self.add(self.archive)
        self.add(
            label(
                "恢复不会切换或覆盖当前资料库。验证通过后才允许恢复至不存在的新目录。",
                "",
                True,
            )
        )
        self.add(self.result, 1)

    def pick(self):
        if p := QFileDialog.getOpenFileName(self, "选择归档")[0]:
            self.archive.setText(p)

    def create(self):
        if path := QFileDialog.getExistingDirectory(self, "选择备份目的目录"):
            self.call(
                "backup.create",
                dict(request_id=uid(), dest=path),
                lambda d: (
                    self.archive.setText(d["archive"]),
                    self.result.setPlainText(pretty(d)),
                    self.msg("备份已生成"),
                ),
                retryable=False,
            )

    def verify(self):
        if self.archive.text():
            self.call(
                "backup.verify",
                dict(archive=self.archive.text()),
                lambda d: self.result.setPlainText(pretty(d)),
            )
        else:
            self.msg("请先选择归档", True)

    def restore(self):
        archive = self.archive.text()
        if not archive:
            return self.msg("请先选择归档", True)

        def checked(d):
            self.result.setPlainText(pretty(d))
            if not d["valid"]:
                return self.msg("归档校验失败", True)
            if parent := QFileDialog.getExistingDirectory(self, "选择恢复父目录"):
                dest = str(Path(parent) / ("RA-restored-" + uid()[:8]))
                if self.app.confirm("将创建新的恢复目录 " + dest):
                    self.call(
                        "backup.restore",
                        dict(request_id=uid(), archive=archive, new_dir=dest),
                        lambda data: self.result.setPlainText(pretty(data)),
                        retryable=False,
                    )

        self.call("backup.verify", dict(archive=archive), checked, retryable=False)


class Sources(Page):
    def __init__(self, app):
        super().__init__(app, "来源查询与候选提取")
        self.provider = line("提供方", "sourceProvider", app.setting("provider", ""))
        self.q = line("只提交手动输入的检索词", "sourceQuery")
        self.doc = line("文献 UUID", "extractDocument")
        self.pages = line("物理页，逗号分隔", "extractPages", "1")
        self.add(
            row(self.provider, self.q, btn("查询来源", self.fetch, "fetchSources"))
        )
        self.add(
            bar(
                self.doc,
                btn(
                    "选书",
                    lambda: app.choose_doc(lambda d: self.doc.setText(d["doc_id"])),
                ),
                self.pages,
                btn("提取候选", self.extract, "extractCandidates"),
            )
        )
        self.grid = self.add(Grid([], "sourceResults"), 1)
        self.grid.picked.connect(app.inspect)
        self.grid.opened.connect(self.use)

    def fetch(self):
        p, q = self.provider.text().strip(), self.q.text().strip()
        if not re.fullmatch(r"[\w.-]+", p) or not q:
            return self.msg("请输入提供方标识和查询词", True)
        if self.app.confirm(f"仅向 {p} 提交以下检索词，请确认未包含私人信息。\n{q}"):
            self.call(
                "source.fetch",
                dict(provider=p, query=q, options={"network": True}),
                lambda d: self.loaded(d, False),
                engine=True,
                key="sources",
                retryable=False,
            )

    def extract(self):
        if not self.app.has("local_only", True):
            return self.msg("B 未声明可强制本地执行，提取已停用", True)
        try:
            pages = [int(p) for p in self.pages.text().split(",")]
            if min(pages) < 1:
                raise ValueError("页码从 1 开始")
            doc = valid_id(self.doc.text())
        except ValueError as e:
            return self.msg(str(e), True)
        self.call(
            "research.extract",
            dict(doc_id=doc, pages=pages, types=["entity", "event", "claim"]),
            lambda d: self.loaded(d, True),
            engine=True,
            key="sources",
            retryable=False,
        )

    def loaded(self, d, candidates):
        self.grid.fill(
            d["candidates" if candidates else "items"],
            [("候选", "fields.title"), ("类型", "kind"), ("原引文", "anchors")]
            if candidates
            else [("标题", "title"), ("来源", "source_id"), ("链接", "url")],
        )
        self.msg("双击候选可核对后另存，来源网址仅展示。" + safe(show(d["warnings"])))

    def use(self, r):
        if "fields" in r:
            f = r["fields"]
            self.app.new(
                r["kind"],
                f["domain"],
                {**f["attrs"], "anchors": r["anchors"]},
                f["title"],
                f["links"],
            )
        else:
            self.app.inspect(r)
            self.app.dock.show()
