# B、C、D 集成说明

## D 的启动顺序

1. 将 src/ra_core 与自己的 src 布局合并，保留 migrations 下的 001.sql 至 005.sql 和 UTF-8 编码。安装 requirements-A.txt。生产运行时可去掉 pytest。冻结打包要显式收集 ra_core/migrations/*.sql 和 opencc/dictionary/TSCharacters.txt。测试冻结后的进程能够访问这两类文件。
2. 选择可写的本机目录。打开时检测 SQLite 能力，至少要能使用 FTS5、JSON 函数、WAL、外键和 backup API。确认版本具备将 JSON 函数用于 trusted_schema=OFF 的能力。首次升级前预留副本空间。不在共享盘、云盘同步目录或程序安装目录直接读写活动数据库。
3. 在启动边界捕获 open_core 的初始化异常。目录或数据库不合法、缺少迁移资源、版本过新或 SQLite 能力不足时暂停使用该库，保留现场。成功后先读 system.info 核实 contract 和 features。只将 core.call 注入团队组件。
4. D 创建唯一 QApplication，注入 B、C 的接口，并在退出前等待后台工作结束。下面是接线片段，A 包没有最终程序入口。

```python
from functools import partial
from ra_core import open_core
from ra_engine import run
from ra_ui import create_window

core = open_core(data_dir)
engine_run = partial(run, core_call=core.call)
window = create_window(core_call=core.call, engine_run=engine_run, parent=None)
```

5. 在真实安装包和本地 NTFS 目录复跑统一样本。核对中文路径、只读文件、并发导入、断电恢复、路径迁移、旧版引用、备份容量不足和杀毒软件短暂锁定。A 的测试不需要引入 B、C 或 PySide6。
6. 所有写操作使用独立小写 UUID，重试同一逻辑请求保留同一请求号和完全相同的载荷。成功结果跨进程保存。用户修改参数时另发新请求。CONFLICT 时取最新数据供人工比较，禁止自动覆盖。底层占用或 IO 错误可能返回 UNAVAILABLE，稍后可以原请求重试。

## B 的导入与推理

- 文献解析、OCR、语言识别、采集及 AI 属 B。对工作副本解析，提交普通文件路径、从原始字节算出的 SHA-256、M 和 P 数组。A 复制时重新计算指纹。不得写入 document.get 指向的只读托管文件。
- 对同一原件先准备好全部页面再提交。若只登记空 pages，重复导入不会追加文本。已有页改字用 document.revise，先取 document.page 的 text_rev。避免使用规范化结果、PDF 字节下标或 UTF-16 单元生成偏移。
- public_at 表示首次公众可获得时间。日记写于 1911 年、1980 年公开时，将记录时间放在 extra.recorded_at，公开时间放在 public_at。1912 年历史现场检索仅向搜索传 as_of 即可排除它。后续生成答案也须沿依赖链检查公开时间和权限。
- 所有回答引用都携带具体 K。跨页引文按 anchors 顺序逐个 resolve。模型候选保存为 pending 并记录 origin=ai_inference、模型与人工核查信息，结论由人另建、另审。
- 外部推理默认关闭。每次发出前用 privacy.check 提交全部源文献 UUID，失败、缺失或 denied 非空时不得发送。未追溯的笔记、私有指令、人员身份和密钥不在文献授权范围。B 负责执行实际出站限制，A 不发起网络访问。商业 API 凭据放在库外的操作系统凭据管理器。

## C 的阅读器和研究模块

- 所有接口同步。检索、大文件、索引重建、迁移、备份和恢复放后台。A 的 call 不带进度和取消回调。B 在多次调用之间检查 cancelled 并更新 progress。不要从另一线程强制关闭正在写入的数据库。
- 页码从 1 开始，label 是印刷页码字符串，缺失显示物理页码。引文区间按 Python 字符串切片。Qt 文本光标通常使用 UTF-16 单元，原文未变形时可用下式转下标。

```python
def qt_offset(text, index):
    return len(text[:index].encode("utf-16-le")) // 2
```

- 若展示层调整换行、插入排版或生成 HTML，需要使用额外映射。高亮以 document.page 指定版本的 text 为准。渲染原文、片段和 Markdown 时按不可信输入处理，避免直接执行 HTML、链接或自动加载远程图片。
- 合并前展示 identity.candidates 的候选名、来源、两边记录版本和关系。人工选定后提交 identity.merge。对已合并的记录读取 identity.resolve，原 ID 仍有效。还原删除项时用 record.history 取得删除动作的 rev。
- 原始材料由 document 管理。引文由 K、citation.save 和 evidence 保存。建议在 fields.attrs.origin 显式声明 primary_source、quotation、factual_claim、author_view、interpretation、hypothesis、ai_inference 或 reviewed_conclusion。作者意见和研究者解释分别建档，不以同一个记录反复覆盖。正式结论单独使用 conclusion 和审核后的 verified 状态。K 与证据不是同一个对象，证据还需目标和角色。
- 图关联使用 fields.links 或 attrs.depends_on 数组，元素均为已存在记录的 ID。关系使用 from_id、predicate、to_id。事件 participants 支持 UUID 或含 id 和 role 的对象。claim.asserted_by 可存已有 UUID 或原文署名。专业扩展里的任意 UUID 不自动建边。图上应出现的记录还要写入 links。
- 属性时间使用契约历史日期。可按 when、born、died、start_at、end_at、recorded_at、published_at、public_at、acquired_at、verified_at、valid_from、valid_to、effective_from、effective_to、reported_at 建时间投影。日期未知用 null。历法和原始表达保留，lo、hi 仅填已核实公历范围。
- 标准姓名使用 title。aliases 为字符串数组。original_names、courtesy_names、art_names、pen_names、religious_names、transliterations、translations、variants 的字符串条目参与姓名索引。identifiers 为机构代号到字符串编号的对象。人物、组织、地点和概念在 11 个领域共用同一实体池。

## 领域字段落点

下表是互操作建议。专用字段放 fields.attrs，按完整 JSON 无损回读。A 校验公共类型、引用、证据、时间及指标精度，具体专业业务规则由相应领域模块检查。精确数值统一用十进制字符串，货币与单位另存。

| domain | 主要 kind 与可用 attrs |
|---|---|
| case | entity.type=case，number、jurisdiction、stage、parties、charges、defences、findings、effect、outcome，证据单建 evidence |
| person | entity.type=person，别名与生卒、nationality、historical_identity、birthplace、regions、education、occupations、positions、family、works、ideas，关联任职用 relation |
| enterprise | organization 实体加 organization_type、legal_history、equity、voting_rights、directors、executives、mergers、suppliers、products、patents、litigation。财报用 metric |
| history | event 保存 when、place_id、participants、background、process、outcome、sources、interpretations、time_conflicts，当代与后世解释分建 claim |
| news | event 加 versions、published_at、acquired_at、corrections、withdrawals、original_source。材料依赖用 source.link |
| tech | technology 或 product 实体加 prototype、papers、patent_family、versions、standards、companies、commercialization、successors |
| business | metric 保存 name、value、unit、currency、period、reported_at、basis、statistical_source、restates_id。价格、工资、销量和重述分条写入 |
| politics | event、relation、legal_instrument 存 appointments、policy、bill_versions、votes、appropriation、implementation、spending、effective_from、effective_to |
| religion | work、concept、event 存 manuscripts、variants、translations、commentaries、doctrine、councils、denominations、transmission |
| arts | artwork 实体存 creators、collection、sales、loans、ownership、patronage、attributions，归属变动建带日期的 event |
| thought | concept、school 实体存 original_names、translations、variants、definitions、senses、semantic_history、authors、schools、inheritance、debates |

财务重述每次披露新建一条 metric，period 保持同年，reported_at 和 basis 分开填写。通过 links 引用企业与被重述记录。只在校正录入错误时更新同一条记录，先前版本仍可从 record.history 取回。
