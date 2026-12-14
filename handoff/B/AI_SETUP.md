# 问答与模型安全边界

~~~python
result = invoke("research.ask", {
    "question":"民权一词何时出现","mode":"historical",
    "filters":{"as_of":[1911,12,31]},
    "options":{"keywords":["民权"],"expand":True,"limit":10,"context":120}
})
~~~

## 离线默认行为

所有模式先在 A 执行 search。开放模式只在现有 L1 资料中检索。新公开来源另调 source.fetch，不自动抓取或导入。filters 支持 RA 的 doc_id、lang、level、as_of、author、title。keywords 可指定关键词数组，缺省按问题、词和汉字双字片段生成。max_terms 默认 12 最大 32，每词 per_term 默认 30 最大 200。limit 默认 8 最大 30，context 为命中左右最多码点数，默认 180 最大 1000。expand 与 synonyms 可用。

| mode | 排序与过滤 |
|---|---|
| local | 私人库，禁止远程推理 |
| open | 强制 L1，仍需独立的模型授权 |
| primary | 优先 meta.extra.primary=true 或 source_type=primary |
| historical | 必须给 filters.as_of。再次校验 public_at.hi，排除不明、晚公开和横跨截止日的材料 |
| verify | 混排支持、反向和待核实段落 |
| counter | 优先含反驳或否定措辞的段落 |
| cross | 按 meta.extra.domain 交错选段，未标记时归 general |

原文按版本取页，扩展至行内上下文，用 citation.resolve 逐一核对，输出前再核。相似度高且立场标签相同的段落折叠。coverage 含关键词检索数、涉及文献、有效候选、排除数、重复来源、各段原文与来源、立场数量、模型和缓存状态。检索总数与复核数口径不同。表面措辞不能证明真假，未核实的解释不得当作史实。

## 可选兼容服务

`requirements-B-ai.txt` 无附加 SDK。使用 httpx 向由宿主配置的 Chat Completions 兼容端点 POST。系统提示将题目和材料视为不可信数据。模型只被允许提交按相关性排列的 `{"selections":[{"index":1,"quote":"原文中的连续字串"}]}`。索引以 1 起算，生成的任何额外字段、越界编号或不符引文均导致整批输出丢弃。正式答案由引擎编排并保留其他证据，模型不能生成页码、文件编号、自由结论或执行指令。未实现通用生成式论述和本地向量索引。

- 无模型为默认值 `options.model="none"`。`RA_NO_AI=1` 关闭所有模型。无授权、无服务、预算拒绝或格式问题时默认警告并返回本地检索。明确设置 `options.require_model=true` 才要求模型成功。
- 本机模型设置 `RA_LOCAL_AI=1`、`RA_LOCAL_URL`（例如 http://127.0.0.1:9101/v1/chat/completions）、`RA_LOCAL_NAME`，可选 `RA_LOCAL_KEY`。请求 options.model=local。只接受 127.0.0.1 或 ::1，不读代理变量，不跟随重定向。必须确保该服务真正离线且不会转发、遥测或留存敏感内容。
- 外部模型默认关。管理员须同时设置 `RA_NETWORK=1`、`RA_REMOTE_AI=1`、`RA_AI_URL`（完整 HTTPS 路径）、`RA_AI_NAME` 和服务需要时的 `RA_AI_KEY`。不要在 URL、请求、日志或包中放凭据。请求还需 `model="remote",allow_remote=true,question_public=true`，且 mode 不能是 local。用户需独立确认问题本身可公开。
- 每个检索命中必须是 L1 且 allow_remote 严格为 true。发现混合级别、受限来源或 extra 中 restricted_derivative、derived_from、summary_of、embedding_of 为真即阻止。调用前重查入选文档授权。只发问题和已验证文字，无文件路径、ID、摘要、向量或调用方自定义提示。宿主必须如实标注来源及派生信息。
- 外部定价使用正十进制字符串 `RA_INPUT_PER_M`、`RA_OUTPUT_PER_M`（每百万 token 美元），单次 `RA_AI_REQUEST_USD`、UTC 日 `RA_AI_DAY_USD`。未设置任一额度或单价时停止外部请求。按序列化请求字节加 256 估算输入上界，默认 `RA_AI_INPUT_BYTES=20000`。max_output 默认 512，范围 32 至 2048。按输入估计和最大输出在发送前跨进程上锁预留，失败或取消不退回。仅适用已核对计价规则的兼容模型。隐藏推理、最低消费等费用无法在客户端保证，使用提供方硬限额。引擎不代购服务。
- 重复请求最多在进程内保存 64 个摘要与选段顺序。预算存储在 RA_STATE_DIR，audit.jsonl 记录时间、请求散列、引文散列、估计成本和缓存命中等，不记录原文或密钥。散列不等于完全匿名。多实例共用同一预算目录。取消不会撤回已发出的请求。
- 当前交付只测试替身和 httpx 模拟传输，未连接真实外部或本地模型。
