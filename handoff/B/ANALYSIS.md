# 研究提取、对照与 34 项分析

所有操作同步返回，候选不写入知识库。`invoke` 的绑定方式见 README。时间用 RA 日期对象，`lo` 与 `hi` 含端点。金额与需要精确的值用十进制字符串，和单位、币种分开。缺值不能用 0 替代。

## 候选与原文

~~~python
c = invoke("research.extract",dict(doc_id=doc_id,pages=[2],
           types=["entity","event","claim","reference"],domain="history"))
d = invoke("research.compare",dict(left=left_anchor,right=right_anchor))
~~~

extract 的 types 接受 person、organization、place、work、event、claim、reference。entity 展开四类实体，date 对应 event，note 对应 reference。主要使用中英文规则。候选含 kind、fields、anchors，status=pending。可提取称谓、别名、职务片段、书名、DOI、参考序号、直接引语和转引线索。日期覆盖数字年、年月日、ISO、约年、公元前和部分中日年号。约年默认 ±2 年，公元前 1 年按 0 年保存。无法换算的年号保留 raw，边界置空。连续起止表达可能同时输出区间和终点。每次最多 5000 条。

compare 先按保留换行的段落对齐，再在较短替换段内逐码点比较。op 为 equal、insert、delete、replace。左右范围使用各自页内绝对码点位置。空侧只有零宽 range。锚点均交给 A 复核。suspect 标出差异中的替代字符供查错。每段最多 20 万码点、5000 个差异单元。大段或跨语种场景应先由研究者分句。

## 统一入口与输入约定

~~~python
def analyze(t, ids, **options):
    return invoke("research.analyze",dict(type=t,record_ids=ids,options=options))

freq = analyze("word_frequency", [], doc_ids=docs, vocabulary=["公法","民权"], lemma=True)
periods = analyze("concept_evolution",docs,query="democracy",decades=True,expand=True)
diff = analyze("document_variants",[],anchors=[left_anchor,right_anchor])
graph = analyze("network",relations,kind="relation",source=a,target=b,predicates=["通信"])
reports = analyze("financial_comparison",metrics,kind="metric",factors={metrics[0]:"0.25"})
~~~

`columns` 是行键的并集，`rows` 为对象数组，无命中时二者可为空。另有中文 summary、warnings。除语料操作外 record_ids 为 A 的知识记录 UUID，最多 5000 个且不重复。可用 `options.kind` 统一指定类型，或 `kinds` 提供 UUID 到 kind 的映射。缺省按契约顺序调用 record.get，仅遇 NOT_FOUND 尝试下一类。专业字段读自 fields.attrs，id、title、kind、domain、links、status 以公共记录为准。建议精确传 kind 以免探测开销。

文本类以 `options.doc_ids` 为准，省略时将 record_ids 解释为文献 UUID。`pages` 限定每份相同的页序，`as_of` 只保留公开日期上界已知且不晚于该日的文献。一次语料合计至多 300 万码点，最多 150 万词元。标准化搜索每页上限 50 万码点。词元为汉字单字、字母词或数字。`vocabulary` 最长优先匹配词组，`lemma=true` 做有限英语复数归并，不合并形容词。`limit` 默认 100，范围 1 至 5000，约束排行、上下文和相似段落返回行数。

| type | 计算和参数 |
|---|---|
| word_frequency | 词元频次、总分母、相对频率 |
| cooccurrence | 页内滑窗不计自身，统计无向词对。window 默认 5 词元，最大 100 |
| ngram | 页内连续 n 个词元，n 默认 2，范围 1 至 10 |
| kwic、phrase_search | query 必需，返回原文匹配、K、前后 window 个码点。支持 text.normalize 的 expand、convert、synonyms |
| concept_evolution | 按 public_at 下界年份或 decades=true 的十年分组，未知另列。每百万词元命中数，分母和上下文示例。按年排序找到首个 count>0 的有年组。例句总数受 limit 限制 |
| key_passages | 原文行中语料词频之和除以词数平方根，返回高分段和 K |
| similar_passages、duplicate_text | 非空行两两比，至多 1200 行。分别为字符片段相似度和逐字相等，threshold 默认 0.8 |
| source_clusters | 至多 600 份。去标点、折叠大小写，用长度 shingle 默认 5 的字符集合计算交并比。threshold 默认 0.72，连通分组。保留成员、边和公开日期下界最早记录。extra.event_id 用来另计已标注事件。也支持 kind=note，读取 attrs.body、public_at |
| document_variants、statement_comparison、policy_diff、translation_alignment、version_history | 共用对齐器。anchors 按输入顺序相邻比较 2 至 100 段，也可用 left/right。直接给文献时按文献和页展开后逐段相邻比较，跨多页版次宜明确给成对 K |

## 记录分析

| type | 字段与结果 |
|---|---|
| timeline | 按 when、period、public_at、reported_at 的首个可用时间下界排序。未知排尾。也可传 doc_ids。传 as_of 时严格按 public_at 上界过滤 |
| event_overlap、shared_tenures | 成对区间求交，后者要求同一 from_id 或 participants 交集。include_disjoint 显示不交。端点不全时跳过。最多 2000 条 |
| alias_candidates | 比对 title、aliases 的折叠文本，显示 birth、death、region、occupation、place_id、type 逐项一致性和冲突，未知为 null |
| network | NetworkX 有向边来自 relation 的 from_id、predicate、to_id 和事件 participants。度和中介默认使用无向投影，directed 可开启方向。弱连通分量、source 至 target 的 path_index、outgoing 和证据 ID。可用 predicates、as_of 有效日或 start/end 交叠筛选。1500 节点上限，超过 200 个节点固定种子抽样估算中介 |
| citation_network、shared_sources | 前者以 cites、quotes、secondary、引用、转引为默认谓词找循环强连通组。后者列出多个入边的共同目标，应传 predicates 限定引用。证据记录按 target_id 连接，anchor 交 A 核验 |
| claim_conflicts | 按 issue_id、target_id、subject_id 或标题的首个可用值和 predicate 分组，标注支持与反驳并存、statement/value 差异、时间互斥 |
| ownership_snapshot | 必传 as_of。有效期 when 覆盖该日的直接股权 direct_share 或 stake 与 voting_rights 分列，缺结束视为开放。保留 holder、company、unit |
| related_transactions | predicate 为 transaction 或交易的边，检查共同前驱和同向其他关系。提示可能关联交易 |
| provenance | 依时间保留 predicate 或 type 作为 role，区分所有、借展、展览和资助 |
| corrections | 按 correction、retracted 或 disputed/rejected 筛选。可直接传 doc_ids 读 extra 中的标记 |
| policy_process、technology_stages | 依据 stage 或 type 和日期保留流程。阶段由调用者标记，例如 proposal、trial、implementation、commercialization |
| patent_families | 依 family_id、priority_id、记录 ID 逐层回退分组。保留 publications、links 和 paper_ids |
| financial_comparison | 按 company_id、name、period 两端、unit、currency 对齐。同一组逐次保留 value、basis、reported_at 和 stage，缺期间单列。factors 为记录 ID 到乘数的映射，换算值单列 |
| statistics、market_concentration | group_by 可用 year、month、period、region、source、category、domain、occupation、stage、status、type。再按 name、currency、unit、basis 隔离。返回行数、总样本分母、相对频率、缺值、覆盖、均值、增长、异常、退出和 HHI。后者另列份额与合计 |
| sensitivity | scenarios 为名称到十进制乘数的映射，逐记录保留原值和各情景结果 |

增长率为相邻已观测组合计差除以前期绝对值，前期为 0 时留空。异常阈值 change_threshold 默认为 "0.5"。退出依 sample_id 比较。HHI 采用 0 至 1 的份额平方和，出现负数或合计非正时留空。统计与市场集中度只接收调用者已排除重复披露的可加样本。不要将拆股前后 EPS 传入合计分析。未提供自动汇率或物价序列。

## 十一个领域如何组合

| 领域 | 可复用路径 |
|---|---|
| case | statement_comparison → claim_conflicts → timeline，程序、裁判和后续状态写入 type/status |
| person | alias_candidates → timeline → shared_tenures → network；群体统计按 occupation 分组 |
| enterprise | ownership_snapshot、董事关系按日 network、related_transactions、financial_comparison、年报章节 K 对齐 |
| history | historical 问答与公开日筛选 → event_overlap → 叙事对照 |
| news | source_clusters 区分报道数和显式事件号，配合 version_history、corrections |
| tech | patent_families 关联论文，配合版本对齐和 technology_stages |
| business | 财务期间与价格换算、market_concentration 和 sensitivity |
| politics | policy_diff 对照草案、policy_process 排序、按 stage 保留预算拨款和实支 |
| religion | 抄本异文与 translation_alignment，reference 候选和 citation_network |
| arts | 作品版本、provenance、按参与人和资助谓词筛选的 network |
| thought | concept_evolution 与 kwic 查变体及不同义项，引用网络路径只作传播线索 |

上述分类共用分析算法。原始性、主体同一性、语义变化、因果或转引方向都需要研究者另行论证。
