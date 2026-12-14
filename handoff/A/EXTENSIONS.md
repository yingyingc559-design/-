# RA-Core 1.0.0 操作补充

统一操作和字段以 [CONTRACT.md](CONTRACT.md) 为准。下文给出全部新增操作以及 A 的具体约定。所有操作都经 core.call 调用，表中的输出是成功信封里的 data。标为“写”的每个操作都要另传 request_id。表中 ? 表示可省略。L 接收可选 offset、limit，默认 0、50，最大 limit 为 200。输入仅使用 JSON 值，不能传 Path、元组、NaN 或 Python 对象。

## 统一操作的具体语义

- system.info 的 features 是所有可调用操作的名称列表。还返回 schema 和 entity_types。
- record.save 创建时明确传入两个 null。更新提交完整 fields，不能只发差异。缺省 domain、status、links、attrs 分别补 general、pending、空数组、空对象。保持 id 和 kind 不变。引用目标必须先存在。历史记录永远保存原始 ID。
- record.list 支持 kind 省略及 domain、status、entity_type、linked_id、q、when。linked_id 查双向相邻记录并折叠已合并身份。q 查标题、attrs 序列化文本和规范化姓名。when 为 [Y,M,D]，要求事件 when 的已知闭区间覆盖查询日。按 updated_at 和 id 升序。
- document.commit 以真实文件内容去重。路径指普通文件，可放在库外，或库内非保留路径。pages 可以是空数组，此时仅登记文件。页码为正整数且不可重复。labels 中的页必须存在。首次导入缺失 level 时采用 L3，allow_remote 默认为 false。额外信息放 meta.extra。work_id 可选，传相同 UUID 明确归组。doc_type 默认取不带点的扩展名。版权可放 copyright、license。
- 重复导入复用 doc_id，增加不同来源，保留首份描述和页文本。隐私取较严级别，外发仅在两次均允许时继续允许。收紧权限增加文献 rev。改页增加文献 rev 及该页 text_rev。document.revise 的 expected_rev 只比较该页的 text_rev。人工校订不套用旧框和旧质量值。
- document.list 和 search 的 filters 可用 doc_id、lang、level、as_of、author、title、edition、doc_type、work_id、source。author、title 为子串，SQLite lower 主要处理 ASCII 大小写，source 在所有来源中查子串，其他分类精确匹配。as_of 只看 public_at.hi，公开时间上界未知或晚于当日均排除。列表按创建时间和 UUID 排序。
- search 的 exact 按原文逐码点匹配，保留大小写、空白和标点。all、any 按空白分词，在同一物理页内判断，每个不同的原文命中区间返回一项，可重叠。total 是区间数。仅索引最新版。可选顶层参数 exclude 为排除词字符串数组，任一命中即排除整页。aliases 默认 false，dictionary 默认 true，两者仅对 all、any 生效。最多 32 个查询词，含扩展最多 256 个候选。sort 为 relevance、time 或 source，默认按命中词组数和区间数降序。时间以公开上界升序，来源按首个来源升序，未知排后。再按 doc_id、page、start、end 排序。snippet 在两侧各取至多 40 个码点。原文显示从 document.page 的指定版本截取。
- backup.create 的 dest 为新 .zip 文件或目录，目录模式生成 atlas-请求UUID.zip。backup.verify、backup.restore 可多传 sha256 比对已知外层摘要。归档内容错误经 verify 返回 valid=false 与中文 issues，文件不存在返回 NOT_FOUND。restore 仅在目标不存在或已有空目录时执行。所有导出目的地和恢复目录须位于资料库外，不覆盖同名文件。

## 资料、索引与运维

| 操作 | 读写 | 输入 | 输出 |
|---|---|---|---|
| system.log | 读 | request_id? | L，倒序列出 seq、request_id、op、code、at |
| system.integrity | 读 | 空对象 | valid、issues、quarantined，校验数据库、外键、索引文本和每个原件 |
| document.sources | 读 | doc_id | work_id、doc_type、items，含 source 和 first_seen |
| document.history | 读 | doc_id、page | L，按版本倒序返回 text_rev、method、quality、characters、created_at |
| citation.save | 写 | anchor 为 K、memo? | id、anchor，添加独立书签 |
| citation.list | 读 | doc_id? | L，含 id、memo、created_at、anchor |
| dictionary.set | 写 | term、variants 字符串数组 | term、variants，取规范化形式并整组替换，空数组清除此组 |
| dictionary.list | 读 | 空对象 | L，每项为 term、variant |
| search.rebuild | 写 | 空对象 | indexed 为重建的当前页数 |
| search.cross_page | 读 | q、filters? | L，每项含 doc_id、title、text、anchors。仅返回跨越连续物理页的精确短语，按文献、页和偏移排序。多个 K 顺序拼接等于 q，不插入分隔符。至少两个码点，逐页扫描 |

## 记录与身份

| 操作 | 读写 | 输入 | 输出 |
|---|---|---|---|
| record.delete | 写 | kind、id、expected_rev | record。软删除，增加 rev，常规 get 和 list 隐藏 |
| record.restore | 写 | kind、id、expected_rev | record。传删除后的 rev 恢复，引用目标须可用 |
| record.history | 读 | id | L，含 record、action、at，保留删除记录和状态历史 |
| record.related | 读 | id | L，返回双向相邻 R，含显式链接、事件角色及结构化引用 |
| identity.candidates | 读 | id | L，同类型实体的规范化姓名、别名或同一权威编号命中。仅提示 |
| identity.merge | 写 | source_id、target_id、source_rev、target_rev、reason | merge_id、canonical_id |
| identity.undo | 写 | merge_id | merge_id、undone |
| identity.resolve | 读 | id | canonical_id、members、history，含原版本、原因和撤销时间 |

合并只接受不同 ID 的同类型 entity，支持多条来源指向一个主实体。禁止嵌套、循环和合并期间删除成员。源实体暂停编辑，record.get 仍可按原 ID 调阅。列表隐藏来源，邻接查询合并两侧链接，撤销即可分离。主记录继续保留自身字段。如需统一显示，请按 members 读取各自的名字与描述。

## 证据、依赖与复核

| 操作 | 读写 | 输入 | 输出 |
|---|---|---|---|
| evidence.trace | 读 | id、rev? | citation 为解析后的 K 和原文信息，另含 author、edition、source、paragraphs、fields、rev、action。rev 指证据记录版本 |
| evidence.summary | 读 | target_id | evidence、roles、document_count、source_count、same_source_count、independent_count、unconfirmed_count、groups |
| evidence.impact | 读 | id | L，列出依赖该证据或其历版目标的当前结论 R |
| source.link | 写 | doc_id、parent_id?、relation | id，前者为派生文献，后者为上游文献 |
| source.unlink | 写 | id、reason | id、retracted，撤销关系并保留审计 |
| source.list | 读 | doc_id、include_retracted? | L，同时列出入边和出边，可附带历史撤销项 |
| review.list | 读 | target_id?、include_resolved? | L，含 id、target_id、trigger_id、trigger_rev、reason、created_at、resolved_at、comment，默认只列待复核 |
| review.resolve | 写 | id、comment | id、resolved，填写意见并结束该提示 |

来源 relation 为 original 原始来源、reprint 转载、citation 引用、transcription 抄录、common_source 共同源头、translation 翻译、paraphrase 转述或 unknown。original 不传 parent_id，unknown 可留空，其余须指向其他文献。只有研究者明示的 original 才能确认来源。撤销错误判断后可建立新关系。

统计取当前未删除、未驳回、未归档的证据，evidence 同时展示未删除的失效项。文献按 doc_id 去重，来源按非空来源描述去重。已知依赖连成无向组，允许经过没有引文的中间文献。每组第一份以外的文献计入 same_source_count。包含 original 且无 unknown 标记的组各贡献一份独立证据。其他组的文献计入 unconfirmed_count。组内 origins 给出判定依据。该统计依赖人工登记，无法自行证明某两份材料独立。

新增直接或间接反证、修改或撤销已有证据时产生复核项。研究结论通过 fields.links 或 attrs.depends_on 指向主张、证据或中间假说，影响查询向引用方递归，去重并防环。改换目标会检查前后两条链。核查操作不更改结论，变更结论需另行 record.save。

## 授权与导出

| 操作 | 读写 | 输入 | 输出 |
|---|---|---|---|
| privacy.check | 读 | doc_ids 非空数组 | allowed、denied。只有每份文献均为 L1 且 allow_remote 为 true 才通过 |
| privacy.update | 写 | doc_id、expected_rev、level、allow_remote、reason | doc_id、rev、level、allow_remote，比较文献 rev |
| privacy.history | 读 | doc_id | L，含前后权限、原因、版本和时间 |
| export.create | 写 | dest、format、scope?、allow_private? | path、sha256、count。archive 返回 archive、sha256 |

format 支持 json、csv、markdown、archive。scope 支持 documents、notes、records、citations、evidence、all。Markdown 仅支持 notes 并以此为默认，其余默认 all。archive 只支持 all，保留数据库、历史记录和原件，可直接恢复。其他格式是当前可读视图。citations 包括书签和当前证据引文。CSV 使用 kind、id、title、data_json 四列，危险公式标题前加单引号。JSON 按条输出 kind、id、data。路径扩展名依次为 .json、.csv、.md、.zip。

仅全库文献均为 L1 时，documents 元数据可直接本地导出。其余情况要求调用方取得用户本次明确授权并传 allow_private=true。该授权与外部 AI 授权相互独立。backup.create 是本地整库灾备，始终包含各级资料。外部 AI 禁止接收整库备份或默认导出。
