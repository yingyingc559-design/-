"""Typed RA fields plus domain-specific keys in fields.attrs."""

import calendar
import json
import re
from decimal import Decimal, InvalidOperation

DOMAINS = dict(
    case="案件研究",
    person="人物研究",
    enterprise="企业研究",
    history="历史研究",
    news="时事研究",
    tech="技术研究",
    business="商业研究",
    politics="政治研究",
    religion="宗教神学史",
    arts="文化艺术",
    thought="思想史",
    general="综合",
)
KINDS = dict(
    entity="知识对象",
    event="事件",
    relation="关系",
    project="研究专题",
    claim="事实主张",
    evidence="证据",
    note="研究笔记",
    metric="指标",
    watch="追踪规则",
    hypothesis="假说",
    conclusion="结论",
)
TYPES = dict(
    person="人物",
    organization="组织与企业",
    place="地点",
    work="著作",
    concept="思想概念",
    technology="技术",
    artwork="艺术作品",
    legal_instrument="法律文书",
    case="案件",
    family="家族",
    school="学派",
    industry="行业",
    product="产品",
)
STATUS = dict(
    pending="待核查",
    verified="已核实",
    disputed="有争议",
    rejected="已否定",
    archived="归档",
)
ROLES = dict(
    direct_support="直接支持",
    indirect_support="间接支持",
    direct_refute="直接反驳",
    indirect_refute="间接反驳",
    partial="部分支持",
    background="背景",
    dependent="依赖来源",
    uncertain="不确定",
)
NOTES = dict(
    excerpt="原始摘录",
    reading="文献笔记",
    knowledge="知识笔记",
    research="专题研究",
    hypothesis="研究假说",
    conclusion="阶段性结论",
    article="知识文章",
    question="研究问题",
    translation="译文",
)
LEVELS = dict(L1="L1 公开", L2="L2 许可", L3="L3 私人", L4="L4 高敏感")
ANALYSES = dict(
    word_frequency="词频",
    cooccurrence="共现",
    timeline="时间轴",
    network="网络",
    source_clusters="同源聚类",
    claim_conflicts="主张冲突",
    financial_comparison="财务对比",
    document_variants="版本异文",
    concept_evolution="概念演变",
    event_overlap="事件重叠",
    patent_families="专利族",
    ownership_snapshot="股权快照",
)
# kind, subtype, engine analysis, specialist fields and category vocabulary
PROFILES = {
    "case": (
        "claim",
        "case",
        "claim_conflicts",
        "fact=争议事实 stage=程序阶段 effect=裁判效力 speaker=当事人 law=法律依据 grounds=裁判理由 outcome=结果",
        "案件档案 当事人 司法程序 诉讼请求 指控 否认 原审认定 裁判撤销 最终裁判 上诉 再审 后续事件 关联案件",
    ),
    "person": (
        "entity",
        "person",
        "network",
        "born=出生 died=去世 family=家庭 school=教育 mentor=师承 office=任职 organization=机构 works=著作 view=观点",
        "生平 家庭 教育 师承 任职 组织参与 通信 著作 主要观点 活动",
    ),
    "enterprise": (
        "entity",
        "organization",
        "ownership_snapshot",
        "company=企业标识 legal_name=法定名称 holder=股东 stake=持股比例 vote=表决权 office=职务 capital=资本 report=年报",
        "法人沿革 更名 股权 董事 高管 资本变化 财务报表 投资并购 关联交易 产品 技术专利 供应商 商业合作 重大诉讼 年报",
    ),
    "history": (
        "event",
        "place",
        "event_overlap",
        "recorded_at=记录日期 public_at=公开日期 region=历史地区 interpretation=历史解释 born=出生 office=任职",
        "历史事件 同期事件 年谱 地区沿革 任职 史料记载 解释",
    ),
    "news": (
        "event",
        "work",
        "source_clusters",
        "source_group=原始来源标识 publisher=媒体 version=版本 correction=更正或撤回 prediction=预测 verification=验证 updated_at=更新时间",
        "事件档案 初始报道 转载 更正 撤回 官方声明 媒体叙事 预测 新增事项 追踪规则",
    ),
    "tech": (
        "entity",
        "technology",
        "patent_families",
        "principle=技术原理 theory=理论基础 patent=专利号 family_id=专利族 inventor=发明人 lab=研发机构 version=版本 standard=标准",
        "技术 论文 专利 原型 产品 商业化 版本 标准 失败路线",
    ),
    "business": (
        "metric",
        "industry",
        "financial_comparison",
        "firm=企业 industry=行业 purchasing_power=购买力 channel=渠道 model=商业模式",
        "价格 工资 购买力 市场份额 财务数据 每股收益 成本 渠道 贸易 商业模式 经济危机 行业兴衰",
    ),
    "politics": (
        "metric",
        "organization",
        "financial_comparison",
        "agency=机构 policy=政策 phase=财政阶段 vote_result=表决结果 execution=执行情况 impact=政策效果",
        "制度 政治机构 政策 法案 修正案 表决 任命 预算 拨款 实际支出 执行 政策效果 外交文本 政治思想",
    ),
    "religion": (
        "entity",
        "work",
        "document_variants",
        "passage=段落编号 witness=抄本或译本 language=语言 reading=段落文本 commentary=注释 term=神学术语 stage=教义阶段",
        "经典 抄本 异文 注释 原文 译文 早期表达 正式教义定式 后世接受 会议 宗派 人物 传播 制度 争论",
    ),
    "arts": (
        "event",
        "artwork",
        "timeline",
        "work=作品 artist=创作者 genre=流派 patron=资助者 owner=所有者 venue=展览或收藏地 attribution=归属 price=交易额",
        "创作 文学 建筑 音乐 电影 资助 递藏 所有权转移 收藏 交易 借展 展览 归属变化 批评",
    ),
    "thought": (
        "entity",
        "concept",
        "concept_evolution",
        "thinker=思想家 school=学派 term=词形 lemma=关联词组 language=语言 sense=义项 definition=原始定义 translation=译名 works=相关著作",
        "思想家 学派 概念 术语 义项 定义 译名变化 引用 争论 演变 传播",
    ),
    "general": ("entity", "person", "word_frequency", "", "综合"),
}
BASE = {
    "entity": "type=对象类型 aliases=别名",
    "event": "type=事件类型 when=发生日期 participants=参与者 place_id=地点ID",
    "relation": "from_id=起点ID predicate=关系 to_id=终点ID when=关系日期",
    "claim": "statement=主张原文 asserted_by=提出者",
    "evidence": "target_id=目标主张ID role=证据角色 anchor=引文K source_group=同源组 independent=独立性 review=复核意见",
    "note": "type=笔记类型 body=Markdown",
    "metric": "name=指标名 value=原始数值 unit=单位 currency=货币 period=期间 reported_at=披露日 basis=披露口径",
    "watch": "query=追踪条件 frequency=复查周期",
    "project": "scope=范围 question=研究问题",
    "hypothesis": "statement=假说 alternative=替代解释",
    "conclusion": "statement=结论 limitations=限制",
}
EXTRA = "category=专题分类 when=发生时间 until=截至日期 public_at=公开日期 track=轨道 source=来源 doc_id=文献ID tags=标签 todo=待办"
GEO = "lat=纬度 lon=经度 radius_km=不确定半径公里 modern=现代地名"
DATES = {
    "when",
    "until",
    "public_at",
    "recorded_at",
    "born",
    "died",
    "reported_at",
    "period",
}


def pairs(s):
    return dict(x.split("=", 1) for x in s.split())


def spec(domain, kind):
    return {
        **pairs(BASE[kind]),
        **pairs(PROFILES[domain][3]),
        **pairs(EXTRA),
        **(pairs(GEO) if kind in ("entity", "event") else {}),
    }


def attrs(r):
    return r["fields"]["attrs"]


def date3(s):
    if not s:
        return None
    m = re.fullmatch(r"(-?\d+)-(\d{1,2})-(\d{1,2})", s.strip())
    if not m:
        raise ValueError("请输入 年-月-日，如 0-01-01")
    y, mo, d = map(int, m.groups())
    if not 1 <= mo <= 12 or not 1 <= d <= calendar.monthrange(y, mo)[1]:
        raise ValueError("日期越界")
    return [y, mo, d]


def historical(s):
    if not s:
        return None
    if s.startswith("{"):
        h = json.loads(s)
        if not {"raw", "calendar", "lo", "hi", "precision"} <= h.keys():
            raise ValueError("缺少历史日期字段")
        for k in ("lo", "hi"):
            if h[k] is not None and date3("-".join(map(str, h[k]))) != h[k]:
                raise ValueError("日期端点无效")
        if h["lo"] and h["hi"] and h["lo"] > h["hi"]:
            raise ValueError("时间端点颠倒")
        return h
    if re.fullmatch(r"-?\d+", s):
        lo, hi, precision = [int(s), 1, 1], [int(s), 12, 31], "year"
    else:
        lo = hi = date3(s)
        precision = "day"
    return dict(raw=s, calendar="gregorian", lo=lo, hi=hi, precision=precision)


def number(s):
    try:
        if not Decimal(s).is_finite():
            raise ValueError
    except (InvalidOperation, ValueError):
        raise ValueError("数值需为有限十进制字符串")
    return s


def bound(a, key="when", edge="lo"):
    v = a.get(key)
    return v.get(edge) if isinstance(v, dict) else None


def snapshot(records, domain, cutoff=None, term="", related=False):
    """Explicit dates only. Never combine different fiscal bases or infer title."""
    rows = []
    for r in records:
        a = attrs(r)
        start = bound(a) or bound(a, "reported_at")
        end = bound(a, "until", "hi")
        public = bound(a, "public_at", "hi")
        if cutoff and domain == "history" and (not public or public > cutoff):
            continue
        if cutoff and ((start and start > cutoff) or (end and end < cutoff)):
            continue
        if term and a.get("lemma" if related else "term") != term:
            continue
        state = a.get("category") or "未分类"
        if domain == "case":
            if a.get("effect") in ("已撤销", "撤销", "失效") or state == "裁判撤销":
                state += " · 无效力"
            elif (
                state == "最终裁判"
                and a.get("effect") == "生效"
                and r["fields"]["status"] == "verified"
            ):
                state += " · 标注生效"
            else:
                state += " · 非已核实终局"
        if domain == "arts" and state == "借展":
            state += " · 不变更产权"
        item = dict(a, title=r["fields"]["title"], state=state, record=r, id=r["id"])
        if domain == "history" and cutoff and bound(a, "born", "hi"):
            b = bound(a, "born", "hi")
            item["min_age"] = cutoff[0] - b[0] - int(cutoff[1:] < b[1:])
        rows.append(item)
    rows.sort(key=lambda v: bound(v) or bound(v, "reported_at") or [10**8, 1, 1])
    msg = f"本页 {len(rows)} 条 · 披露时间和口径单列，不累计"

    def distinct(k):
        return len({v[k] for v in rows if v.get(k)})

    if domain == "news":
        for row in rows:
            row.setdefault("source_group", row.get("origin"))
        msg = f"{len(rows)} 份资料 · 已标明的原始来源 {distinct('source_group')} 组，未知来源不推定独立"
    if domain == "tech":
        msg = f"按编号去重 · 专利 {distinct('patent')} 件 · 专利族 {distinct('family_id')} 组"
    if domain == "politics":
        allocations = [r for r in rows if r.get("phase") == "拨款"]
        paid = [r for r in rows if r.get("phase") == "实际支出"]
        if len(allocations) == len(paid) == 1:
            a, b = allocations[0], paid[0]
            if (
                all(
                    a.get(k) == b.get(k)
                    for k in ("policy", "currency", "unit", "period", "basis")
                )
                and a.get("policy")
                and a.get("period")
                and a.get("value")
                and b.get("value")
                and Decimal(a["value"]) > 0
            ):
                msg = f"拨款 {a['value']} · 实际支出 {b['value']} · 执行率 {Decimal(b['value']) * 100 / Decimal(a['value']):.2f}% · 本页同口径"
    if domain == "thought":
        msg = "区分词形或匹配人工关联词组，最早检得不代表首创"
    if domain == "history":
        msg = "填写截止日仅查看当时已确定公开的记录，留空回溯全部"
    if domain == "religion":
        msg = "逐段对照依据段落编号与见证本对齐"
    if domain == "arts":
        import datetime

        last = {}
        for a in rows:
            work = a.get("work")
            if not work or a.get("category") not in ("递藏", "所有权转移", "收藏"):
                continue
            if work in last and bound(a):
                prev, cur = last[work], bound(a)
                try:
                    gap = (datetime.date(*cur) - datetime.date(*prev)).days > 1
                except (ValueError, OverflowError):
                    gap = prev < cur
                if gap:
                    a["state"] += " · 前有递藏空档"
            if e := bound(a, "until", "hi"):
                last[work] = max(last.get(work, e), e)
        msg = "仅比较本页同作品已标注期限的递藏，借展和归属意见单列"
    return rows, msg
