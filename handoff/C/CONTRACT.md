# RA/1.0 统一公共接口

## 注入

```python
from pathlib import Path
from functools import partial
from ra_core import open_core
from ra_engine import run
from ra_ui import create_window

core = open_core(data_dir)  # pathlib.Path
# core.call(op: str, payload: dict) -> dict
# core.close() -> None
# run(op: str, payload: dict, *, core_call, progress, cancelled) -> dict
engine_run = partial(run, core_call=core.call)
# engine_run(op, payload, *, progress, cancelled)
# create_window(*, core_call, engine_run, parent=None) -> QMainWindow
window = create_window(core_call=core.call, engine_run=engine_run)
```

D 创建唯一 QApplication 并注入依赖。同步调用交给工作线程，主线程只做界面工作。progress 接收 {"done":1,"total":10,"message":"正在处理"}，total 可为 null。cancelled() 返回 bool。公共数据均需 JSON 可序列化。

成功返回 {"ok":true,"data":{},"error":null}。失败返回 {"ok":false,"data":null,"error":{"code":"INVALID","message":"中文错误信息","details":{}}}。统一错误码为 INVALID、NOT_FOUND、CONFLICT、DENIED、CANCELLED、UNAVAILABLE、INTERNAL。

## 约定

- ID 为小写带连字符 UUID，文件哈希为小写 SHA-256。系统时间为以 Z 结尾的 UTC ISO 8601。未知值为 null，字段用 snake_case。
- 金钱及精确数值为十进制字符串，货币和单位独立保存。物理页从 1 开始，印刷页用字符串。文本偏移以 Python Unicode 码点计算，左闭右开。
- 历史日期如 {"raw":"约1900年","calendar":"gregorian","lo":[1898,1,1],"hi":[1902,12,31],"precision":"approx"}。保留原始历法和日期，lo、hi 为公历包含端点的日期或 null。使用天文纪年，公元前 1 年为 0。
- 领域代码 case、person、enterprise、history、news、tech、business、politics、religion、arts、thought、general。
- L1 可公开处理，L2 为获许可的个人研究资料，L3 为私人资料，L4 为高敏感资料。默认禁止外发。只允许 L1 且明确授权的资料进行外部推理。C 此版只请求本地推理。
- 写操作携带 UUID request_id。新建记录 id 与 expected_rev 均为 null。更新传当前 rev。冲突时保留草稿，提供对比与重载，不直接覆盖。

## 结构

```json
{
  "R":{"kind":"entity","id":"UUID","rev":1,"fields":{"title":"标题","domain":"history","status":"pending","links":[],"attrs":{}}},
  "K":{"doc_id":"UUID","page":2,"text_rev":1,"start":5,"end":7},
  "M":{"title":"书名","author":"作者","edition":"版本","lang":"zh","source":"来源说明或网址","public_at":null,"level":"L2","allow_remote":false,"labels":{"2":"十二"},"extra":{}},
  "P":{"page":1,"text":"原始文字","method":"native","quality":null,"boxes":[]},
  "L":{"items":[],"total":0,"offset":0,"limit":50}
}
```

R.fields.title 为必填字符串，domain 使用领域代码，status 为 pending、verified、disputed、rejected 或 archived，links 为关联 UUID 数组，attrs 为专业扩展。

|kind|attrs|
|---|---|
|entity|type, aliases|
|event|type, when, participants, place_id|
|relation|from_id, predicate, to_id, when|
|claim|statement, asserted_by|
|evidence|target_id, role, anchor|
|note|type, body|
|metric|name, value, unit, currency, period, reported_at, basis|
|project、watch、hypothesis、conclusion|专业扩展|

entity.type 包含 person、organization、place、work、concept、technology、artwork、legal_instrument、case、family、school、industry、product。证据角色 direct_support、indirect_support、direct_refute、indirect_refute、partial、background、dependent、uncertain。M.public_at 为历史日期或 null，labels 从物理页映射到印刷页。L 默认 offset 0，limit 50，上限 200。

## A

|操作|输入|成功 data|
|---|---|---|
|system.info|{}|contract, version, features|
|record.save|request_id, kind, id, expected_rev, fields|record R|
|record.get|kind, id|record R|
|record.list|kind, filters, offset, limit|L，items 为 R 数组|
|document.commit|request_id, path, sha256, meta M, pages P[]|doc_id, duplicate, rev|
|document.get|doc_id|doc_id, meta, path, sha256, page_count, rev|
|document.list|filters, offset, limit|L，items 同 document.get|
|document.page|doc_id, page, text_rev|doc_id, page, label, text, text_rev, method, quality, boxes|
|document.revise|request_id, doc_id, page, expected_rev, text|doc_id, page, text_rev|
|search|q, mode, filters, offset, limit|L，items 含 doc_id, title, page, label, text_rev, start, end, snippet, anchor|
|citation.resolve|K 本身|anchor, text, title, label, path, sha256|
|backup.create|request_id, dest|archive, sha256|
|backup.verify|archive|valid, issues|
|backup.restore|request_id, archive, new_dir|restored, data_dir|

document.page 在 text_rev 为 null 时取最新文本，旧引文需指定原版本。search.mode 为 exact、all、any。record.list 至少支持 domain、status、entity_type、linked_id、q。document.list 和 search 至少支持 doc_id、lang、level、as_of、author、title。as_of 为 [Y,M,D]。

## B

|操作|输入|成功 data|
|---|---|---|
|engine.info|{}|contract, features|
|document.ingest|request_id, path, meta, ocr|doc_id, duplicate, warnings|
|document.ocr|path, pages, lang|pages, warnings|
|source.fetch|provider, query, options|items, warnings，每项含 title, url, source_id, meta|
|research.extract|doc_id, pages, types|candidates, warnings，候选含 kind, fields, anchors|
|research.ask|question, mode, filters, options|answer, citations K[], warnings, coverage|
|research.compare|left K, right K|diff, summary, warnings|
|research.analyze|type, record_ids, options|columns 字符串数组, rows 对象数组, summary, warnings|

ocr 允许 auto、always、never。问答模式 local、open、primary、historical、verify、counter、cross。分析类型 word_frequency、cooccurrence、timeline、network、source_clusters、claim_conflicts、financial_comparison、document_variants、concept_evolution、event_overlap、patent_families、ownership_snapshot。新增操作记录在 EXTENSIONS.md，缺少能力时明确说明。

## 跨模块样本

fixtures/c/contract_sample.txt 为 UTF-8 无 BOM。甲方与乙方 和 张三查阅《公法》。两个字符串之间仅一个真正的 U+000C，末尾无换行。meta.labels 为 {"2":"十二"}。检索“公法”应唯一命中第 2 页，start 5，end 7。citation.resolve 返回“公法”。修订后原 K 仍应指向旧文本。
