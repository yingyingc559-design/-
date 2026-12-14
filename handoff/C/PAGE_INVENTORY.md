# 页面清单

全表独立 Qt 测试均未运行，所有页面都需要 D 集成验证。下表列出已编写代码，不能据此认定运行通过。统一失败反馈使用页面消息、状态栏与任务中心。

|页面|已编写功能|依赖|不可用行为|
|---|---|---|---|
|首页|文献速览、待核查主张、常用入口|document.list，record.list|保留入口，提示错误|
|最近与收藏|按 ID 回查、切换收藏|document.get|缺失项报告错误|
|专题、待核查、假说、追踪、结论|列表、编辑、关联和过滤|record.list/get/save|不模拟持久化|
|任务中心与日志|进度、数量、耗时、取消与重试|Jobs|不支持重试时提示|
|图书馆、原件和版本|书目表、分类、封面、检查栏、本地打开|document.list/get，document.update_meta|无图像仍可读正文，无更新能力时说明|
|批量导入|拖入文件或目录、核对、去重复路径、串行提交|document.ingest|复用原请求重试|
|全局与高级检索|原文、书目、知识对象及可选条件|search，record.list，document.list|未声明的扩展禁用|
|阅读器与校订|原页、选区、引文、笔记、主张、证据、并读、OCR 草稿|document.get/page/revise/ocr，citation.resolve，record.list|原件失败提示，不把旧引文指向新版|
|平行与多语言对照|两至四栏，首两栏差异|document.page，citation.resolve，research.compare|保留手动并读|
|对象列表与详情|人物、企业、地点、概念、作品、著作、法律、案件、技术、家族、学派、行业、产品、事件、关系和指标|record.list/get/save，record.history|保留草稿，历史退回会话版本|
|笔记、文章、问题|Markdown、预览、引文、标签、反向链接|record.list/get/save|草稿可导出|
|主张和证据|提出者、角色、独立性、审核、原始引文、同源组|record.list/get/save，citation.resolve|题名只查首 200 条主张，未知显示 ID|
|案件研究|程序记录、裁判效力、争议主张对照|记录接口，claim_conflicts|本页对照|
|人物研究|别名与同名候选、年谱和关系|记录接口，network|人工按 ID 比较|
|企业研究|沿革、任期、持股与表决权|记录接口，ownership_snapshot|按日期查看当前页|
|历史研究|发生、记录、公开时间与截止日|记录接口，event_overlap|专题对比排除未知公开日|
|时事研究|稿件和来源分组|记录接口，source_clusters|按人工来源标识统计|
|技术研究|技术资料、专利和专利族|记录接口，patent_families|按人工编号计算|
|商业研究|货币、披露日和口径|记录接口，financial_comparison|原值分列|
|政治研究|政策、财政阶段和执行|记录接口，financial_comparison|分行对比|
|宗教神学史|抄本、译文、教义阶段和逐段表|记录接口，document_variants|按人工段号对齐|
|文化艺术|产权、借展、创作、递藏空档|记录接口，timeline|未知日期不推断|
|思想史|义项、词形和词组|记录接口，concept_evolution|仅显式匹配|
|图谱、时间轴、地图|缩放、方向、拖动、路径、轨道、坐标、PNG|record.list/get|仅画已载入资料|
|统计分析|12 种请求、表格和五种图形|research.analyze|反馈 B 的错误|
|来源与提取|明确确认检索词、核对候选、另存|source.fetch，research.extract|缺本地保证停用提取|
|AI 助手|七种模式、引文、范围、笔记、导出|research.ask，citation.resolve|未声明本地执行时改用核心检索|
|研究报告|十段结构、预览、导出|文件系统，转笔记使用 record.save|缺 Excel 依赖提示|
|设置|主题字号、导航语言、OCR、隐私、来源|QSettings，system.info|未提供路径提示宿主管理|
|备份与恢复|创建、校验、目标确认|backup.create/verify/restore|无效归档不恢复|
|诊断与帮助|能力检测、操作帮助|system.info，engine.info|帮助离线可读|

记录接口指 record.list、record.get、record.save。专业研究页面共享 kind 切换、筛选、详情、文献与证据关联、专题对比与结果导出。各类专业字段与活动词表见 schema.py。
