# RA/1.0 的 B 扩展

所有调用仍通过 `run(op,payload,*,core_call,progress,cancelled)`。以下例子中的 `invoke` 已按 README 绑定三个回调，`doc_id` 为 A 返回的小写 UUID。所有请求可加顶层整数 `timeout_s`，范围 1 至 86400 秒，默认 600。超时返回 UNAVAILABLE，详情含 `reason=timeout`。取消返回 CANCELLED。保留公共接口内的必需字段。

## 五个附加操作

### document.correct

显式人工校订。仅 `confirmed=true` 时转发 `document.revise`，使用当前页修订号做乐观并发控制。返回 `doc_id,page,text_rev`。新意图用新 request_id，同一写操作重试沿用原值。

~~~python
from uuid import uuid4
revision = invoke("document.correct", dict(request_id=str(uuid4()),doc_id=doc_id,
    page=2,expected_rev=1,text="张三查阅《公法》。",confirmed=True))
~~~

### text.normalize

~~~python
r = invoke("text.normalize", {"text":"歷史與历史，Straße","query":"历史",
    "options":{"form":"NFKC","convert":"t2s","expand":True,
               "synonyms":{"历史":["史学"]},"vocabulary":["历史"]}})
~~~

`text` 必需，最多 50 万码点。`query` 可省。`options` 可选，含 `form`（NFC、NFD、NFKC 默认、NFKD、none）、`convert`（none 默认、t2s、s2t）、默认开启的 `casefold` 与 `punctuation`、默认关闭的 `expand`、自定义 `synonyms` 字典及 `vocabulary` 词组数组。扩展最多 64 个变体。内置为示例性历史词族、简繁、异体、译名和英语词形。纯英文字母查询有单词边界。

返回 `original,normalized,mapping,tokens,hits,variants,warnings`。映射第 i 项为第 i 个规范化码点对应的原文半开区间，一个组合字素或折叠后的多个字符可以共用同一区间。词元和命中直接携带原文 start/end。右至左文本按逻辑序，不按屏幕顺序计算。OpenCC 按字素变换以保留定位，整词检索变体另用词级转换。

### task.batch

~~~python
job = {"job_id":str(uuid4()),"items":[
    {"op":"text.normalize","payload":{"text":"民主與民權"}},
    {"op":"research.extract","payload":{"doc_id":doc_id,"pages":[2],"types":["entity"]}}
], "retries":1,"stop_on_error":False,"timeout_s":900}
first = invoke("task.batch", job)
resume = invoke("task.batch", job)
failed = invoke("task.batch", dict(job,failed_only=True,indices=[1]))
~~~

`job_id` 与有序 `items` 必需，1 至 5000 项。允许文献导入、OCR、资料预览、研究四项和文本规范化。禁止嵌套、无人确认的修订和重复写入 ID。请求远程模型的批次还需 `allow_cost=true`。`retries` 默认 0，最多 3，仅对暂不可用重试，限流与问答除外。`failed_only` 默认 false。`indices` 是从 0 起算的子任务索引数组。`stop_on_error` 默认 false。

返回 `job_id,digest,created,updated,state,done,items,results`。分别检查外层 ok 和 state。部分失败的批次返回 partial，每项含 state、attempts 和 error_code。取消后查询进度，重发 **同一 job_id 和完全相同的 items**，仅重做未完成项。索引、超时和重试设置可换。修正 payload、源文件内容改变、定期新一轮查询时创建新的批次和写入 ID。任务不会保存输入副本，宿主须安全保留原始清单。上次崩溃的 running 项可重入，A 须按 request_id 实现幂等。

results 只含本轮完成结果。非导入结果累计超过 16 MB 的项会标 `result_omitted`，可单独重跑。检查点不存研究正文、搜索条件、外部凭据。已完整提交的前序文献保留，取消点尚未提交的文献无半成品。批次不具备跨文献回滚。

### task.status

~~~python
snapshot = invoke("task.status", {"job_id":job["job_id"]})
~~~

只读上次落盘的状态和各项摘要。无记录时返回 NOT_FOUND。运行中可由其他线程读取，不含 results。

### task.scheduled

~~~python
due = invoke("task.scheduled", dict(job,job_id=str(uuid4()),
                                  due_at="2027-01-10T08:00:00Z"))
~~~

与 batch 相同，另需 UTC `due_at`。尚未到时返回 waiting 和 due_at，到时执行一次。D 的独立计划任务宿主负责打开核心、调用、关闭和安排下一次触发。无常驻线程。定时采集显式传 network 授权及上轮 seen，成功结果由宿主处理。

## 公共操作增加的可选字段

| 操作 | 细节 |
|---|---|
| engine.info | 除 contract、features 外含 version、parsers、ocr、providers、analysis、modes。工具 `tools/b/diagnose.py` 仅打印能力 |
| document.ingest | `ocr_options` 与 OCR options 同义，`meta.extra.encoding` 可覆盖编码推测。详见 PARSERS |
| document.ocr | options、按页 reports 详见 OCR_SETUP |
| source.fetch | provider 及 options 见 SOURCES |
| research.extract | 额外可给 domain。pages、types 的空数组分别表示全部页、全部规则。返回候选，不写记录 |
| research.ask | filters、options、coverage 详见 AI_SETUP |
| research.compare | diff 各项携带 op、原文、范围和左右子锚点，空侧为 null |
| research.analyze | 34 个 type，包括文献输入、时间和记录选择，见 ANALYSIS |
