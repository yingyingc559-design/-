from copy import deepcopy
from .widgets import *
from .schema import *

REC_COLS = [
    ("标题", "fields.title"),
    ("类型", lambda r: KINDS.get(r["kind"])),
    ("分类", "fields.attrs.category"),
    ("状态", lambda r: STATUS.get(r["fields"]["status"])),
    ("领域", lambda r: DOMAINS.get(r["fields"]["domain"])),
    ("版本", "rev"),
    ("ID", "id"),
]


class Records(Paged):
    def __init__(
        self,
        app,
        domain=None,
        kind=None,
        subtype=None,
        query="",
        status="",
        note_type="",
    ):
        super().__init__(
            app,
            DOMAINS.get(domain) or TYPES.get(subtype) or KINDS.get(kind, "知识对象"),
        )
        self.domain = box({"": "全部领域", **DOMAINS}, "recordDomain", domain)
        self.kind = box(KINDS, "recordKind", kind or PROFILES[domain or "general"][0])
        self.subtype = box({"": "全部对象", **TYPES}, "entityType", subtype)
        self.status = box({"": "全部状态", **STATUS}, "recordStatus", status)
        self.q = line("标题、别名、正文", "recordQuery", query)
        self.linked = line("关联 UUID", "recordLinked")
        self.note_type = box({"": "全部笔记", **NOTES}, "noteType", note_type)
        self.q.returnPressed.connect(self.reload)
        self.add(
            row(
                (self.q, 1),
                btn("筛选", self.reload, "recordFilter"),
                btn("新增", self.create, "newRecord", "primary"),
            )
        )
        self.add(
            bar(
                self.domain,
                self.kind,
                self.subtype,
                self.status,
                self.note_type,
                self.linked,
            )
        )
        self.setup_grid(REC_COLS, "recordsTable")
        self.grid.picked.connect(app.inspect)
        self.grid.opened.connect(app.record)
        self.tabs = self.add(QTabWidget(), 1)
        self.tabs.addTab(self.grid, "记录")
        self.compare = Grid([], "profileComparison")
        self.compare.opened.connect(lambda r: app.record(r["record"]))
        self.cutoff = line("年-月-日", "profileDate")
        self.term = line("词形或词组", "termFilter")
        self.related = QCheckBox("关联词组")
        self.summary = label("", "profileSummary", True)
        self.tabs.addTab(
            panel(
                bar(
                    "截至",
                    self.cutoff,
                    self.term,
                    self.related,
                    btn("更新对比", self.refresh_compare, "compareProfile"),
                    btn("导出对比", lambda: app.export_grid(self.compare)),
                ),
                self.summary,
                (self.compare, 1),
            ),
            "专题对比 · 当前页",
        )
        self.pivot = Grid([], "parallelPassages")
        self.tabs.addTab(
            panel(btn("导出逐段表", lambda: app.export_grid(self.pivot)), self.pivot),
            "逐段对照",
        )
        self.tabs.setTabVisible(2, False)
        self.add(self.footer)
        self.add(
            bar(
                btn("打开详情", self.open_item),
                btn("关联文献", self.document),
                btn("证据矩阵", self.matrix),
                btn("时间轴", lambda: app.visual("timeline", self.grid.source.rows)),
                btn("关系网", lambda: app.visual("network", self.grid.source.rows)),
                btn("分析所选", self.analysis, "analyzeRecords"),
            )
        )
        self.kind.currentIndexChanged.connect(self.set_filters)
        self.set_filters()
        self.reload()

    def set_filters(self):
        self.subtype.setVisible(self.kind.currentData() == "entity")
        self.note_type.setVisible(self.kind.currentData() == "note")

    def create(self):
        d, k = self.domain.currentData() or "general", self.kind.currentData()
        a = {}
        if k == "entity":
            a["type"] = self.subtype.currentData() or PROFILES[d][1]
        if k == "note":
            a["type"] = self.note_type.currentData() or "reading"
        self.app.new(k, d, a)

    def open_item(self):
        if r := self.grid.item():
            self.app.record(r)
        else:
            self.msg("请先选择记录", True)

    def document(self):
        doc = attrs(self.grid.item()).get("doc_id") if self.grid.item() else None
        if doc:
            self.app.reader(doc)
        else:
            self.msg("请在详情中关联文献", True)

    def matrix(self):
        r = self.grid.item()
        self.app.matrix(r["id"] if r and r["kind"] == "claim" else "")

    def analysis(self):
        chosen = self.grid.chosen() or self.grid.source.rows
        typ = PROFILES[self.applied[0]][2]
        ids = [r["id"] for r in chosen]
        if typ in (
            "word_frequency",
            "concept_evolution",
            "document_variants",
            "source_clusters",
            "cooccurrence",
        ):
            ids = list(
                dict.fromkeys(
                    attrs(r).get("doc_id") for r in chosen if attrs(r).get("doc_id")
                )
            )
            if not ids:
                return self.msg("文本分析需要先关联文献。", True)
        page = self.app.analysis(ids, typ)
        if typ == "ownership_snapshot" and self.cutoff.text():
            try:
                page.options.setText(json.dumps({"as_of": date3(self.cutoff.text())}))
            except ValueError as e:
                self.msg(str(e), True)

    def reload(self):
        k = self.kind.currentData()
        f = dict(
            domain=self.domain.currentData(),
            status=self.status.currentData(),
            q=self.q.text().strip(),
            linked_id=self.linked.text().strip(),
        )
        if k == "entity":
            f["entity_type"] = self.subtype.currentData()
        self.applied = f["domain"] or "general", k, self.note_type.currentData()
        self.fetch("record.list", kind=k, filters={k: v for k, v in f.items() if v})

    def request(self):
        self.compare.fill([])
        self.pivot.fill([])
        super().request()

    def present(self, items):
        d, k, n = self.applied
        if k == "note" and n:
            items = [r for r in items if attrs(r).get("type") == n]
            self.position.setText(self.position.text() + " · 笔记类型限本页")
        super().present(items)
        self.refresh_compare()

    def refresh_compare(self):
        d, k, n = self.applied
        try:
            records, msg = snapshot(
                self.grid.source.rows,
                d,
                date3(self.cutoff.text()),
                self.term.text() if d == "thought" else "",
                self.related.isChecked(),
            )
        except ValueError as e:
            self.compare.fill([])
            self.pivot.fill([])
            return self.msg(str(e), True)
        self.term.setVisible(d == "thought")
        self.related.setVisible(d == "thought")
        self.tabs.setTabVisible(2, d == "religion")
        if d == "religion":
            witnesses, lines = [], {}
            for a in records:
                if a.get("passage"):
                    name = a.get("witness") or a["title"]
                    if name not in witnesses:
                        witnesses.append(name)
                    lines.setdefault(a["passage"], {}).setdefault(name, []).append(
                        a.get("reading") or "—"
                    )
            self.pivot.fill(
                [dict(key=key, text=v) for key, v in lines.items()],
                [("段落", "key")]
                + [(name, lambda r, n=name: r["text"].get(n)) for name in witnesses],
            )
        self.summary.setText(msg)
        keys = {
            **pairs(PROFILES[d][3]),
            **pairs(BASE[k]),
            "until": "截至日期",
            "source": "来源",
        }
        if d == "history":
            keys["min_age"] = "最小年龄"
        self.compare.fill(
            records,
            [("标题", "title"), ("类别及效力", "state"), ("日期", "when")]
            + [(v, key) for key, v in keys.items() if key != "when"],
        )


def check_anchor(a):
    valid_id(a["doc_id"])
    if (
        not all(type(a[k]) is int for k in ("page", "text_rev", "start", "end"))
        or min(a["page"], a["text_rev"]) < 1
        or not 0 <= a["start"] < a["end"]
    ):
        raise ValueError("引文范围无效")
    return a


class Editor(Page):
    def __init__(self, app, r):
        super().__init__(app, "")
        self.title = line("必填标题", "recordTitle")
        self.domain = box(DOMAINS, "editDomain")
        self.status = box(STATUS, "editStatus")
        self.links = line("关联 UUID 逗号分隔", "recordLinks")
        self.add(row((self.title, 1), btn("保存", self.save, "saveRecord", "primary")))
        self.add(
            bar(
                self.domain,
                self.status,
                btn("选择对象", self.pick_link),
                btn("关联文献", self.pick_doc),
                btn("查看原引文", self.resolve),
                btn("证据", self.evidence),
                btn("导出", self.export_record),
            )
        )
        self.add(row("双向关联", (self.links, 1)))
        self.tabs = self.add(QTabWidget(), 1)
        self.extra = memo("{}", "extraAttributes")
        self.relations = Grid(REC_COLS, "relatedRecords")
        self.relations.opened.connect(app.record)
        self.rel_kind = box(KINDS, "relatedKind")
        self.related_tab = panel(
            bar(
                self.rel_kind,
                btn("反向链接", self.backlinks),
                btn("比较同名对象", self.namesakes),
                btn("打开关联文献", self.open_doc),
            ),
            self.relations,
        )
        self.history = memo("", "sessionHistory", True)
        self.hist_tab = panel(
            bar(
                btn("查询服务端历史", self.remote_history, "fetchHistory"),
                btn("导出版本", lambda: app.export_text(self.history.toPlainText())),
            ),
            self.history,
        )
        self.domain.currentIndexChanged.connect(self.reprofile)
        self.load(r)
        for w in (self.title, self.links, self.extra, self.status):
            self.track(w)

    def track(self, w):
        if isinstance(w, QComboBox):
            w.currentIndexChanged.connect(self.changed)
        else:
            w.textChanged.connect(self.changed)

    def changed(self, *args):
        self.dirty = True

    def load(self, r):
        self.loading = True
        self.record = deepcopy(r)
        self.kind = r["kind"]
        f = r["fields"]
        self.heading.setText(
            KINDS[r["kind"]]
            + "   /   "
            + ("修订 " + str(r["rev"]) if r["id"] else "新建")
        )
        self.title.setText(f["title"])
        self.domain.setCurrentIndex(self.domain.findData(f["domain"]))
        self.status.setCurrentIndex(self.status.findData(f["status"]))
        self.links.setText(", ".join(f.get("links", [])))
        self.build(f["attrs"])
        self.history.appendPlainText(pretty(r))
        self.dirty = not bool(r["id"])
        self.loading = False

    def build(self, a):
        while self.tabs.count():
            old = self.tabs.widget(0)
            self.tabs.removeTab(0)
            if old not in (self.extra, self.related_tab, self.hist_tab):
                old.deleteLater()
        self.inputs, self.original, self.repr = {}, deepcopy(a), {}
        rows = []
        d = self.form_domain = self.domain.currentData()
        choices = {
            "role": ROLES,
            "category": {"": "未分类", **{s: s for s in PROFILES[d][4].split()}},
        }
        if self.kind == "entity":
            choices["type"] = TYPES
        if self.kind == "note":
            choices["type"] = NOTES
        for key, title in spec(d, self.kind).items():
            v = a.get(key)
            name = "attr_" + key
            if key in choices:
                vals = dict(choices[key])
                if isinstance(v, str) and v and v not in vals:
                    vals[v] = v
                w = box(vals, name, v)
            elif key == "body":
                w = memo(v or "", "noteMarkdown")
                preview = Preview()

                def update(editor=w):
                    preview.setMarkdown(editor.toPlainText())

                update()
                w.textChanged.connect(update)
                split = QSplitter()
                split.addWidget(w)
                split.addWidget(preview)
                self.tabs.addTab(
                    panel(
                        bar(
                            btn("插入最近引文", self.insert_citation),
                            btn(
                                "导出 Markdown",
                                lambda ed=w: self.app.export_text(ed.toPlainText()),
                            ),
                        ),
                        split,
                    ),
                    "Markdown 与预览",
                )
            elif key in (
                "statement",
                "reading",
                "commentary",
                "definition",
                "grounds",
                "anchor",
            ):
                w = memo(pretty(v) if isinstance(v, dict) else str(v or ""), name)
                w.setMaximumHeight(120)
            else:
                hint = (
                    "年份、年-月-日或日期 JSON"
                    if key in DATES
                    else (
                        "逗号分隔"
                        if key in ("aliases", "participants", "tags")
                        else title
                    )
                )
                w = line(
                    hint,
                    name,
                    json.dumps(v, ensure_ascii=False)
                    if isinstance(v, dict)
                    else ", ".join(map(str, v))
                    if isinstance(v, list)
                    else str(v)
                    if v is not None
                    else "",
                )
            self.inputs[key] = w
            self.repr[key] = self.read(w)
            self.track(w)
            if key in ("target_id", "from_id", "to_id", "place_id"):

                def pick(ed=w, field=key):
                    self.app.choose_record(
                        lambda r: ed.setText(r["id"]),
                        "claim" if field == "target_id" else "entity",
                    )

                rows.append((title, row((w, 1), btn("选择", pick, "pick_" + key))))
            elif key != "body":
                rows.append((title, w))
        self.extra.setPlainText(
            pretty({k: v for k, v in a.items() if k not in self.inputs})
        )
        self.tabs.addTab(scroll(panel(form(rows), None)), "专业属性")
        self.tabs.addTab(self.related_tab, "关联与同名")
        self.tabs.addTab(self.extra, "扩展 JSON")
        self.tabs.addTab(self.hist_tab, "修订与草稿")
        self.tabs.setCurrentIndex(0)

    @staticmethod
    def read(w):
        if isinstance(w, QComboBox):
            return w.currentData()
        return w.toPlainText() if isinstance(w, QPlainTextEdit) else w.text().strip()

    def reprofile(self, *args):
        if self.loading:
            return
        try:
            a = self.values(False)
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            self.domain.blockSignals(True)
            self.domain.setCurrentIndex(self.domain.findData(self.form_domain))
            self.domain.blockSignals(False)
            return self.msg(str(e), True)
        self.build(a)
        self.changed()

    def values(self, validate=True):
        out = json.loads(self.extra.toPlainText())
        if not isinstance(out, dict):
            raise ValueError("扩展字段应为 JSON 对象")
        for k, w in self.inputs.items():
            x = self.read(w)
            if k in self.original and x == self.repr[k]:
                x = self.original[k]
            elif k in DATES:
                x = historical(x)
            elif k == "anchor":
                x = check_anchor(json.loads(x)) if x else None
            elif k in ("tags", "aliases", "participants"):
                x = [v.strip() for v in re.split("[,，]", x) if v.strip()]
            elif k in ("from_id", "to_id", "place_id", "target_id", "doc_id") and x:
                valid_id(x)
            elif (
                k
                in (
                    "value",
                    "stake",
                    "vote",
                    "capital",
                    "price",
                    "lat",
                    "lon",
                    "radius_km",
                )
                and x
            ):
                number(x)
            elif not x and k != "body":
                x = None
            if x is not None or k in pairs(BASE[self.kind]) or k in self.original:
                out[k] = x
        if validate:
            for k in {
                "relation": ["from_id", "predicate", "to_id"],
                "claim": ["statement"],
                "evidence": ["target_id", "role", "anchor"],
                "metric": ["name", "value"],
            }.get(self.kind, []):
                if not out.get(k):
                    raise ValueError(
                        "请填写 " + spec(self.domain.currentData(), self.kind)[k]
                    )
            if (
                bound(out)
                and bound(out, "until", "hi")
                and bound(out) > bound(out, "until", "hi")
            ):
                raise ValueError("时间范围颠倒")
            if self.kind == "evidence":
                check_anchor(out["anchor"])
        return out

    def fields(self):
        title = self.title.text().strip()
        if not title:
            raise ValueError("标题不能为空")
        a = self.values()
        links = [
            valid_id(s.strip())
            for s in re.split("[,，]", self.links.text())
            if s.strip()
        ]
        for k in ("target_id", "from_id", "to_id", "place_id"):
            if a.get(k):
                links.append(valid_id(a[k]))
        return dict(
            self.record["fields"],
            title=title,
            domain=self.domain.currentData(),
            status=self.status.currentData(),
            links=list(dict.fromkeys(links)),
            attrs=a,
        )

    def save(self):
        if self.saving:
            return
        try:
            fields = self.fields()
            json.dumps(fields, allow_nan=False)
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            return self.msg("未保存 · " + str(e), True)
        self.saving = True
        self.setEnabled(False)
        self.msg("正在保存…")
        r = self.record
        self.call(
            "record.save",
            dict(
                kind=self.kind,
                id=r["id"],
                expected_rev=r["rev"],
                request_id=uid(),
                fields=fields,
            ),
            self.saved,
            fail=self.problem,
            retryable=False,
        )

    def saved(self, d):
        self.saving = False
        self.setEnabled(True)
        self.load(d["record"])
        self.app.rekey(self, d["record"])
        self.app.refresh_lists()
        self.msg("已保存 · 修订 " + str(self.record["rev"]))

    def problem(self, e):
        self.saving = False
        self.setEnabled(True)
        self.error(e)
        if e["code"] == "CONFLICT" and self.record["id"]:
            self.call(
                "record.get", dict(kind=self.kind, id=self.record["id"]), self.conflict
            )

    def conflict(self, d):
        latest = d["record"]
        try:
            mine = self.fields()
        except Exception:
            return self.msg("草稿已保留，请修正字段再对比", True)
        if dialog(
            self,
            "版本冲突",
            panel(
                "左为草稿，右为最新。确定会将草稿保留在本次修订记录中并加载最新版本。取消继续编辑。",
                row(
                    memo(pretty(mine), "localDraft", True),
                    memo(pretty(latest["fields"]), "serverRevision", True),
                ),
            ),
            840,
            530,
        ):
            self.history.appendPlainText("冲突草稿\n" + pretty(mine))
            self.load(latest)
            self.msg("已加载最新版本。冲突草稿保留至关闭本页。")

    def remote_history(self):
        if not self.record["id"] or not self.app.has("record.history"):
            return self.msg(
                "需保存记录并由 A 提供 record.history。现仅显示本次打开的版本。", True
            )
        self.call(
            "record.history",
            dict(kind=self.kind, id=self.record["id"], offset=0, limit=50),
            lambda d: self.history.appendPlainText(
                "最近 50 个版本\n" + pretty(d["items"])
            ),
            key="hist",
        )

    def export_record(self):
        try:
            self.app.export_text(
                pretty(dict(self.record, fields=self.fields())), "json"
            )
        except Exception as e:
            self.msg(str(e), True)

    def pick_link(self):
        self.app.choose_record(
            lambda r: self.links.setText(
                ", ".join(filter(None, [self.links.text(), r["id"]]))
            )
        )

    def pick_doc(self):
        self.app.choose_doc(lambda r: self.inputs["doc_id"].setText(r["doc_id"]))

    def open_doc(self):
        if i := self.inputs["doc_id"].text().strip():
            self.app.reader(i)
        else:
            self.msg("请先关联文献", True)

    def evidence(self):
        if self.record["id"]:
            self.app.matrix(self.record["id"])
        else:
            self.msg("请先保存记录", True)

    def insert_citation(self):
        c = self.app.clip
        if not c:
            return self.msg("请先在阅读器创建引文", True)
        try:
            extra = json.loads(self.extra.toPlainText())
            extra.setdefault("anchors", []).append(c["anchor"])
            self.extra.setPlainText(pretty(extra))
        except Exception:
            return self.msg("请检查扩展 JSON", True)
        self.inputs["body"].insertPlainText(
            "\n> " + c["text"] + "\n\n" + show(c["anchor"]) + "\n"
        )
        self.inputs["doc_id"].setText(c["anchor"]["doc_id"])

    def resolve(self):
        try:
            a = self.values(False)
            self.app.show_citations(
                ([a["anchor"]] if a.get("anchor") else []) + (a.get("anchors") or [])
            )
        except Exception as e:
            self.msg(str(e), True)

    def backlinks(self):
        if self.record["id"]:
            self.query(self.rel_kind.currentData(), dict(linked_id=self.record["id"]))
        else:
            self.msg("请先保存记录", True)

    def namesakes(self):
        self.query("entity", dict(q=self.title.text()))

    def query(self, kind, f):
        def done(d):
            self.relations.fill(d["items"])
            self.msg(f"候选 {d['total']} 条，显示前 200 条，按 ID 区分")

        self.call(
            "record.list",
            dict(kind=kind, filters=f, offset=0, limit=200),
            done,
            key="related",
        )


class Matrix(Paged):
    def __init__(self, app, target=""):
        super().__init__(app, "主张与证据矩阵")
        self.claims = {}
        self.target = line("目标 UUID，留空浏览全部", "evidenceTarget", target)
        self.status = box({"": "全部状态", **STATUS}, "evidenceStatus")
        self.add(
            row(
                (self.target, 1),
                btn("选择主张", self.choose),
                self.status,
                btn("查询", self.reload, "filterEvidence"),
            )
        )
        self.add(
            bar(
                btn("新主张", lambda: app.new("claim", "case")),
                btn("新证据", self.create, "addEvidence", "primary"),
                btn("打开引文", self.open_anchor),
                btn("编辑证据", self.edit),
            )
        )
        self.setup_grid(
            [
                ("证据", "fields.title"),
                ("主张", lambda r: self.target_attr(r, "statement")),
                ("提出者", lambda r: self.target_attr(r, "asserted_by")),
                ("角色", lambda r: ROLES.get(attrs(r).get("role"))),
                ("审核", lambda r: STATUS.get(r["fields"]["status"])),
                ("复核", "fields.attrs.review"),
                ("独立性", "fields.attrs.independent"),
                ("同源组", "fields.attrs.source_group"),
                ("主张 ID", "fields.attrs.target_id"),
                ("来源", "fields.attrs.source"),
                ("定位", "fields.attrs.anchor"),
            ],
            "evidenceMatrix",
        )
        self.grid.picked.connect(app.inspect)
        self.grid.opened.connect(app.record)
        self.counts = self.add(label("", "matrixCounts", True))
        self.add(self.grid, 1)
        self.add(self.footer)
        self.reload()

    def target_attr(self, r, k):
        claim = self.claims.get(attrs(r).get("target_id"))
        return attrs(claim).get(k) if claim else None

    def present(self, items):
        self.claims = {}
        super().present(items)

        def cache(d):
            self.claims = {r["id"]: r for r in d["items"]}
            m = self.grid.source
            if m.rows:
                m.dataChanged.emit(m.index(0, 1), m.index(len(m.rows) - 1, 2))

        if self.app.has("record.identify"):
            ids = list(dict.fromkeys(attrs(r).get("target_id") for r in items))
            if ids:
                self.call(
                    "record.list",
                    dict(kind="claim", filters={"ids": ids}, offset=0, limit=200),
                    cache,
                    key="claims",
                )
        else:
            self.call(
                "record.list",
                dict(kind="claim", filters={}, offset=0, limit=200),
                cache,
                key="claims",
            )
        roles = [attrs(r).get("role") for r in items]
        self.counts.setText(
            "本页   "
            + "    ".join(f"{ROLES[k]} {roles.count(k)}" for k in ROLES if k in roles)
            + " · 件数不代表独立来源数"
        )

    def reload(self):
        f = dict(linked_id=self.target.text().strip(), status=self.status.currentData())
        self.fetch(
            "record.list", kind="evidence", filters={k: v for k, v in f.items() if v}
        )

    def choose(self):
        self.app.choose_record(
            lambda r: (self.target.setText(r["id"]), self.reload()), "claim"
        )

    def edit(self):
        if r := self.grid.item():
            self.app.record(r)

    def create(self):
        a = dict(target_id=self.target.text().strip())
        if self.app.clip:
            a["anchor"] = self.app.clip["anchor"]
        self.app.new("evidence", "case", a)

    def open_anchor(self):
        if self.grid.item() and attrs(self.grid.item()).get("anchor"):
            self.app.resolve(attrs(self.grid.item())["anchor"])
        else:
            self.msg("所选证据没有原引文", True)
