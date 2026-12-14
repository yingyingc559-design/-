# C 扩展提案

这些能力需与 A、B 协商。features 支持字符串数组或布尔映射，仅 RA/1.0 且明示能力时使用。

|标识|行为|缺失时|
|---|---|---|
|A · document.update_meta|同名操作输入 request_id, doc_id, expected_rev, meta，建议返回 document.get 结构|仅允许导入前编辑|
|A · record.history|同名操作输入 kind, id, offset, limit，返回按 rev 倒序的 L，items 为 R|只看本次打开期间记录的版本和冲突草稿|
|A · record_doc_id|允许 record.list 的 filters.doc_id 反查关联记录|在阅读器提示依赖|
|A · search.exclude、search.date_from、search.date_to、search.primary、search.edition、search.domain|search 的附加筛选，依次为字符串、两个日期三元组、布尔、字符串、领域代码|禁用未声明条件|
|B · local_only|承诺 research.ask 与 research.extract 强制本地执行。ask.options 传 local_only=true、allow_remote=false、budget="0"，extract 使用原契约|阻止推理和提取，保留全文检索|
|B · 回答补充字段|support、counter、questions、model、cost|显示服务未提供|

## 字段约定

领域字段保存在 R.fields.attrs 中。src/ra_ui/schema.py 的 BASE、PROFILES、EXTRA 与 GEO 给出逐字段映射。未提供专用输入框的键在扩展 JSON 中保留。

|用途|字段|
|---|---|
|通用、地点|category, when, until, public_at, track, source, doc_id, tags, todo, lat, lon, radius_km, modern|
|证据与笔记|anchor, anchors, origin, independent, review|
|案件|fact, stage, effect, speaker, law, grounds, outcome|
|人物|born, died, family, school, mentor, office, organization, works, view|
|企业|company, legal_name, holder, stake, vote, office, capital, report|
|历史|recorded_at, public_at, region, interpretation, born, office|
|时事|origin, publisher, version, correction, prediction, verification, updated_at|
|技术|principle, theory, patent, family_id, inventor, lab, version, standard|
|商业|firm, industry, purchasing_power, channel, model|
|政治|agency, policy, phase, vote_result, execution, impact|
|宗教|passage, witness, language, reading, commentary, term, stage|
|艺术|work, artist, genre, patron, owner, venue, attribution, price|
|思想史|thinker, school, term, lemma, language, sense, definition, translation, works|

书目 M.extra 使用 category、tags、type、review、ocr_status、imported_at。笔记 type 可取 excerpt、reading、knowledge、research、hypothesis、conclusion、article、question、translation。
