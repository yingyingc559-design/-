"""Read the supplied workbooks into a review list. No automatic writes."""

from contextlib import closing
from zipfile import BadZipFile
from .documents import validate
from .base import check, uid, anchor, Error

SCHEMAS = {
    "人物研究": (
        "person",
        "entity",
        "姓名 别名 任职 起始年份 截至年份 来源 核查状态",
        "title aliases office when until source status",
    ),
    "企业研究": (
        "enterprise",
        "entity",
        "企业名称 股东 持股比例 表决权 起始年份 截至年份 来源 核查状态",
        "title holder stake vote when until source status",
    ),
    "案件研究": (
        "case",
        "claim",
        "主张标题 原始陈述 程序阶段 效力 提出人 发生年份 来源 核查状态",
        "title statement category effect asserted_by when source status",
    ),
    "历史事件": (
        "history",
        "event",
        "事件标题 发生年份 记录年份 公开年份 原始纪年 地区 来源 核查状态",
        "title when recorded_at public_at raw region source status",
    ),
    "研究证据": (
        "general",
        "evidence",
        "证据标题 主张UUID 角色 文献UUID 物理页 文本版本 起点 终点 来源 核查状态",
        "title target_id role doc_id page text_rev start end source status",
    ),
    "思想概念": (
        "thought",
        "entity",
        "概念标题 词形 关联词组 义项 定义 语言 用例年份 资料范围 核查状态",
        "title term lemma sense definition language when scope status",
    ),
    "文献导入": (
        "general",
        "document",
        "书名 同目录文件名 作者 版本 语言 公开年份 来源 隐私",
        "title file author edition lang public_at source level",
    ),
}
STATUSES = "pending verified disputed rejected archived".split()
ROLES = "direct_support indirect_support direct_refute indirect_refute partial background dependent uncertain".split()


def candidate(ctx, sheet, data, path, row):
    domain, kind, _, _ = SCHEMAS[sheet]
    title = data.pop("title")
    for k in ("when", "reported_at", "public_at", "recorded_at", "until"):
        if k in data:
            y = int(data[k])
            data[k] = dict(
                lo=[y, 1, 1],
                hi=[y, 12, 31],
                calendar="gregorian",
                precision="year",
                raw=data.pop("raw", str(y)) if k == "when" else str(y),
            )
    if kind == "document":
        name = data.pop("file")
        check(
            "/" not in name
            and "\\" not in name
            and ":" not in name
            and name not in (".", ".."),
            "仅允许同目录文件名",
        )
        file = (path.parent / name).resolve(strict=True)
        check(
            file.parent == path.parent and file.is_file() and file != path,
            "原件必须位于模板目录",
        )
        data.setdefault("level", "L3")
        check(data["level"] in ["L1", "L2", "L3", "L4"])
        return dict(
            row=row,
            title=title,
            kind=kind,
            path=str(file),
            meta=dict(data, title=title, allow_remote=False, extra={}, labels={}),
        )
    if kind == "entity":
        data["type"] = {
            "person": "person",
            "enterprise": "organization",
            "thought": "concept",
        }[domain]
    if "aliases" in data:
        data["aliases"] = [
            x.strip()
            for x in data["aliases"].replace("，", ",").split(",")
            if x.strip()
        ]
    if kind == "claim":
        check(data.get("statement"), "请填写原始陈述")
    if kind == "evidence":
        check(data["role"] in ROLES)
        ctx.call("record.get", id=uid(data["target_id"]), kind="claim")
        a = anchor(
            dict(
                doc_id=data["doc_id"],
                **{k: int(data.pop(k)) for k in ("page", "text_rev", "start", "end")},
            )
        )
        ctx.resolve(a)
        data["anchor"] = a
    status = data.pop("status", "pending")
    check(status in STATUSES)
    return dict(
        row=row, title=title, kind=kind, domain=domain, status=status, attrs=data
    )


def read(ctx, p):
    from openpyxl import load_workbook

    try:
        path, ext = validate(p)
        check(ext == "xlsx", "请选择配套 xlsx 模板")
        with closing(
            load_workbook(path, read_only=True, keep_links=False, data_only=False)
        ) as book:
            s = book.worksheets[0]
            check(s.title in SCHEMAS, "不支持的模板名称")
            _, _, headers, fields = SCHEMAS[s.title]
            check((s.max_row or 0) <= 5000 and (s.max_column or 0) <= 20, "请分批处理")
            rows = s.iter_rows(min_row=4, max_row=5000, max_col=len(headers.split()))
            check([c.value for c in next(rows)] == headers.split(), "模板列头有变化")
            items = []
            for i, cells in enumerate(rows, 5):
                ctx.tick()
                check(
                    not any(c.data_type in ("f", "e") for c in cells),
                    "不能导入公式或错误值",
                    row=i,
                )
                data = {
                    k: str(c.value).strip()
                    for k, c in zip(fields.split(), cells)
                    if c.value is not None and str(c.value).strip()
                }
                if data:
                    try:
                        items.append(candidate(ctx, s.title, data, path, i))
                    except (KeyError, ValueError, FileNotFoundError, Error) as e:
                        raise Error(
                            "INVALID",
                            f"请检查模板第 {i} 行的必填值、年份、路径或关联标识",
                        ) from e
            return {"items": items, "sheet": s.title}
    except (BadZipFile, IndexError, StopIteration) as e:
        raise Error("INVALID", "工作簿损坏或缺少表头") from e
