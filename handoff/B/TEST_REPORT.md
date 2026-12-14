# Research Atlas · B 验收报告

2026-12-14 UTC　|　RA/1.0　|　RA-Engine 1.0.0

## 结果与复现口径

| 条件 | 通过 | 失败 | 跳过 | 说明 |
|---|---:|---:|---:|---|
| 标准解包验收 | 129 | 0 | 1 | 已安装 Pillow、Tesseract 和五个语言包。唯一跳过的是主动联网测试 |
| 无 Pillow 的独立环境 | 120 | 0 | 10 | 只装基础依赖与 pytest。跳过 9 项影像测试及联网测试 |
| 同一精简环境并启用 RA_NO_OCR=1 | 120 | 0 | 10 | 验证禁用开关 |
| 单独启用 Crossref 真实请求，最后一次 | 1 | 0 | 0 | 仅选择 test_live，另 23 项未选。此前一次被限流，详见下文 |

manifest 使用标准解包验收口径，不把重复执行相加。129 项标准测试与单独启用的 1 项联网测试覆盖 130 个不同测试用例。可选服务离线时不把真实请求替换为模拟成功。

**测试环境**　Debian GNU/Linux 13，x86_64，CPython 3.12.14，pytest 9.2.0，Tesseract 5.5.0，Pillow 13.0.0，PyMuPDF 1.28.2，python-docx 1.2.0，openpyxl 3.1.5，lxml 6.2.1，NetworkX 3.7，httpx 0.29.0，regex 2026.12.10，OpenCC Python 0.1.7。CJK 测试用本机 Noto Sans/Serif 字体。完整版本清单在 manifest 的 tested_packages。

**验证步骤**　安装 requirements-B.txt、requirements-B-extra.txt 和可选 requirements-B-ocr.txt 至独立虚拟环境。构建 ZIP 后在新的临时目录解压，核对 ZIP CRC、外部 SHA-256、manifest 内逐文件 SHA 和根目录白名单。仅将解压后的 src 放入包搜索路径，检查独立 import 的实际路径与 run 签名。运行 `python tools/b/verify.py`、`python -m pip check` 和 `python -m pytest -q tests/b`。无需 A、GUI、模型或本地服务器。源码另经 Ruff 的 E9、F、I 检查和 100 列格式检查。Windows 复现命令见包内 handoff/B/README.md。缺字体和语言包时相应测试将跳过。

## 关键断言

| 项目 | 结果 |
|---|---|
| RA/1.0 样本 | UTF-8 内容精确为两页文本，中间单个 0x0C，无 BOM 和尾换行。搜索“公法”唯一命中第 2 页，印刷页“十二”，start=5、end=7。校订产生 rev 2 后旧 K 仍解析为“公法”，过期修订返回 CONFLICT |
| 词形回归 | democracy 精确模式 1 条，扩展模式覆盖 democracies、democratic 共 3 条，警告语义不等同。英语复数归并后形容词仍单列 |
| 每股收益 | 同一财年 11.89 与 2.97 分行保留，按披露时间排序。可选乘数 0.25 产生单独值 2.9725，未相加、未改原值 |
| 转载 | 4 份近似文本构成 1 个可能同源组，保留最早已知日期和全部成员。正反立场相异的近似段落不折叠 |
| 隐私 | 含 L2、L3、L4、未授权 L1 或派生限制时，远程模型替身接收 0 次请求。覆盖问题授权、预算上限、缓存、非法编号、伪造引文及额外命令字段拒绝 |
| 取消 | 3 份两页文献在第 2 份的第 2 页取消，库中仅保留第 1 份完整文献。恢复后一共 3 次完整提交。单项失败可修复后重试 |
| 解析 | 原生、混合空页、加密及扫描 PDF，TXT 多编码与原换行，HTML 清理、DOCX 表格、EPUB、Markdown、CSV、JSON、XML、XLSX，PNG/JPEG/TIFF，文件变更、哈希、损坏及重复资料 |
| 真实 OCR | 用程序现场生成影像。英语、简体、繁体、日文、繁体竖排、指定 TIFF 帧、扫描 PDF、多区域、低质空白和子进程取消。验证有内容、词框、质量与版本。非标准字准率基准 |
| 多语言与历史 | 组合字符、希腊文、阿拉伯文、希伯来文、日文、德文、简繁映射，公元前、约年、任期、年号待考和公开截止日过滤 |
| 研究 | 34 个分析 type 均有调用测试。含网络路径、证据关联、循环引用、异文重建、同名冲突、日期交叠、持股与表决权、统计和敏感性分析 |
| 问答 | 7 种模式、无密钥本地返回、引文失效及内容篡改、隐私、费用与模拟 HTTP 传输。未运行真实生成式模型 |
| 接口 | JSON 封装、无效参数、错误透传、进度取消、无网络、来源去重、缓存、Retry-After、robots、定时触发和断点恢复 |

## 来源实测与限制

全部 16 个 provider 接受本地固定响应解析测试。以下另列 2026-12-14 的小规模公开检索。每个请求只取一页预览并将返回数量限定为 1；部分上游在服务器端仍返回原生整页。未下载馆藏、论文或图书全文。未注册任何服务。

| 来源 | 真实观察 |
|---|---|
| Crossref | history 返回 DOI `10.5949/liverpool/9780986497339.003.0001`。复测曾返回 HTTP 429，对应联网断言当次失败，等待超过 60 秒后单项重跑通过 |
| World Bank | SP.POP.TOTL 返回 Africa Eastern and Southern 的 2025 年指标记录 |
| Internet Archive | history 返回一条 Archive-It 馆藏元数据记录 |
| NASA RSS | https://www.nasa.gov/feed/ 返回 2026-12-14 的 APOD 条目 |
| Project Gutenberg 经 Gutendex | 两次 ReadTimeout，未获可解析的真实结果 |
| OpenAlex | HTTP 429，返回等待秒数，未继续请求 |
| Wikidata、arXiv、Library of Congress | robots 规则阻止查询，未继续访问受限路径 |
| The Met、Art Institute of Chicago | 分别收到 HTTP 410、403，未验证实时检索成功 |
| SEC、Europeana、CourtListener | 未配置真实联系邮箱或访问凭据，只验证固定响应 |
| Atom、custom | 仅验证固定 XML/JSON 响应，未用真实端点 |

可选联网测试需在已授权环境设置 `RA_LIVE_TEST=1`，再运行 `python -m pytest -q tests/b/test_sources.py -k live`。此选择会通过测试夹具启用单次网络许可，依赖实时服务状态。日常验收不要设置该开关。

**范围边界**　所有正式研究库行为由测试目录内的 FakeCore 模拟。未在 Windows 真机上验证，未与真实 A/C/D 联调，未向外部或本机真实模型发送文本。没有以固定结果替代来源在线可用性或历史准确性。
