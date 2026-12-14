# 数据库与检索实现

## 边界

资料目录包含 atlas.sqlite3、SQLite 的 WAL 文件、assets、pending，按需创建 quarantine 与 pre_upgrade。只有 ra_core 负责写入。库内以 SHA-256、后缀和相对目录定位原件，移动整库后重新计算绝对路径。应用不能直接改表、改只读属性或自行移动单个资产。

每次调用新建独立连接，开启外键和 FULL 同步，关闭 trusted_schema。只读调用使用 mode=ro 与读取事务。写入经实例 RLock 和 BEGIN IMMEDIATE 串行，跨实例由 SQLite 仲裁，忙等待上限 8 秒。调用结束关闭连接。成功写入同时提交业务数据、操作日志和幂等键。错误审计另用短等待，存储本身不可用时可能无法落盘。所有值参数绑定，动态列、表和排序仅由内部白名单生成。

## 数据布局

| 逻辑 | 表与约束 |
|---|---|
| 版本与审计 | schema_migrations 保存脚本摘要，PRAGMA user_version 为当前位置。operation_log 记录操作和结果码。idempotency_keys 保存规范化 JSON 的操作及载荷摘要、原结果与时间。backup_history 存动作和归档摘要 |
| 作品与文件 | works 表示作品，documents 的 edition 字段表示当前文件的版本。相同标题不同字节独立建档，可明确共享 work_id。assets 以指纹为主键。asset_sources 多来源，import_batches 保存成功请求与文献的映射。失败写入查 system.log |
| 页与索引 | pages 用稳定整数 row_id 关联 page_fts，并以 doc_id、page 唯一。当前 text_rev 通过延迟复合外键指向 page_text_versions。历史版本逐条保留 text、method、quality、boxes。passages 每个换行段存原文起止，行尾换行属于前段，段号从 1 开始。bookmarks 存独立 K |
| 对象与关联 | records 保存公共字段、当前 attrs 和软删除标记。record_history 按 id、rev 保存完整 fields、动作和状态。record_links 保存有角色和顺序的引用，正反向都有索引。entity_names 与 entity_identifiers 服务身份查重，identity_merges 记录人工归并 |
| 证据与来源 | citation_anchors 关联具体记录修订和页面版本，evidence_links 保存每一版目标和角色。source_dependencies 保存有效关系，source_retractions 保存撤销记录。review_queue 保留触发证据版本、复核结果和意见 |
| 专业研究 | 不同专业对象共享 records 的 kind、domain、status、entity_type。人物、组织、地点、概念不分域复制。historical_dates 投影当前日期，metric_observations 按记录和版本保存精确值、单位、币种及披露信息。无会计年度唯一约束 |
| 权限与词典 | privacy_history 保存文献授权历史。dictionary 保存词组及变体，支持反向扩展。未建立外部服务密钥表 |

专业字段放置见 INTEGRATION.md。事件参与者、关系端点、主张归属、证据目标和依赖投影到 record_links。原始 JSON 保存在版本表中，状态回看不依赖当前投影。历史日期可比较键按年乘 10000 加月乘 100 加日构造，支持负年和 0 年。上界未知按 SQL NULL 保存，现场过滤明确排除空上界。月份、日、闰年和顺序在入库前校验。

## FTS5

每页的字符及相邻字符对编码为 ASCII token，以 SQLite FTS5 倒排索引召回候选。页内去重并使用 detail=none。长查询最多抽取 16 个相邻对形成必要条件，用户输入不直接拼进 MATCH 语法。所有候选再做页内原文或规范化文本复核，保证短语的次序和位置。重建索引在单个写事务中进行，失败可回滚。

规范化按单个 Unicode 码点做 NFKC、casefold 与 OpenCC TSCharacters 字典首选映射。若大小写折叠或兼容字符展开，建立输出位置到原位置的映射。精确匹配只在原文中确认。命中排序取前 offset+limit 条并统计全部匹配。文献量、每页大小、高频词命中数和深分页都会影响延迟。跨页扩展只保留前页末尾必要的码点位置，逐页扫描相邻页面，支持短语跨越多页。

## 一致性及恢复

导入以 1 MiB 分块复制并计算摘要。匹配后先同步待提交标记，原子移动到 assets/指纹前两位/指纹.后缀，设为只读。数据库提交后清理标记。失败回滚时不发布记录。启动在写锁内核查未完成标记，已登记文件保留，未提交原件和半成品移到 quarantine。断点发生在原子移动前后均可通过原请求重试。系统不会自动删除用户原件。

备份在写锁内用第二个只读连接做 SQLite 快照，以快照中的资产清单逐个流式写入并核验指纹。仅包含 atlas.sqlite3、被引用的原件与 manifest.json。暂存和快照不进入归档。导出和备份先写目标同目录临时文件，成功校验后独占发布。恢复在同卷临时目录完成数据库和文件校验后再发布。pending 下的 receipt 在输出已发布但请求未提交时提供重试凭据。检测到内容变化返回 CONFLICT，保留目标供人工检查。

索引完整性、备份和恢复属于重操作。system.integrity 复算所有资产摘要与当前页索引内容，backup.verify 另做 FTS5 内部完整性检查。备份快照不包括该次备份调用自身成功之后的审计记录。
