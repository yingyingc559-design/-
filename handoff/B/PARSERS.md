# 文件解析与引文定位

注册函数 `@parser("后缀",...)` 接收 `(ctx,path,meta,warnings)`，逐一 yield 统一 P。用户指定元数据优先。`meta.extra` 内的解析诊断由引擎生成。扩展需同时说明逻辑分页和坐标单位，加入正例、损坏、取消测试。输入路径为宿主信任的本机普通文件。不要将不可信来源的 URL 或指令转为本地路径。

| 格式 | 提取与定位 |
|---|---|
| TXT | 字节解码，去编码 BOM，保留 CRLF、空行、标点和组合字符。真正的 U+000C 分隔页，空页保持顺序 |
| Markdown | 同 TXT，保留标记，从一级标题提取候选标题 |
| CSV | 严格读行检查，extra.columns 保存首行，原文保留分隔符 |
| JSON / XML | 先解析检查，再保留源文本。XML 拒绝 DTD 和外部实体 |
| HTML | 不执行脚本和网络加载。优先首个 article、main，再取 body。清除脚本、样式、导航和常见广告。提取 title、author、canonical/og:url、date_raw、最多 500 条 links。原始网页地址由调用方写入 source。日期需核准后另填 public_at |
| DOCX | 文档顺序处理标题、段落及表格，制表符隔列。heading_lines 从 1 开始。整篇一个逻辑单元，无法外推出纸张页码 |
| EPUB | 按容器内 OPF spine 顺序读取，取标题、作者、语言。每个 spine 项为一个逻辑单元，不解压到外部路径 |
| XLSX | 只读模式，每个工作表一个单元，extra.sheets 记录名称。公式保留字符串，不执行；不保证显示格式与 Excel 一致 |
| PDF | PyMuPDF 按物理页提取块。顶底 12% 标记候选页眉页脚，数字折叠后统计重复样式。无跨栏干扰时将左右两栏分别阅读。空页、图像无字层、乱码、加密均有提示。不会自动删除页眉页脚 |
| PNG / JPEG / TIFF | Pillow 读取，逐帧对应物理页。识别方式和坐标见 OCR_SETUP |

PDF `boxes` 的 rect 是未旋转页面的左上原点点数 `[x0,y0,x1,y1]`，unit 为 pt，start/end 对应块文字。逻辑单元为满足 P 使用序号 1 起算，C 应按 `extra.pagination`（logical、sheet、spine）展示为单元，勿伪称纸本页码。清洗、解析格式的 K 针对已提交的文字层，无法直接用于原始 HTML 字节。

## 导入过程

~~~python
result = invoke("document.ingest", {"request_id":str(uuid4()),"path":str(path),
    "meta":{"title":"某书","lang":"zh","extra":{"encoding":"gb18030"},
            "labels":{"2":"十二"},"level":"L2","allow_remote":False},
    "ocr":"never"})
~~~

默认 level=L2，allow_remote=false。非 L1 不得打开授权。空缺标题使用文件名。读文本优先 UTF-8、带 BOM 的 UTF-16，再在 GB18030、Big5、CP950 中启发式选择。短篇有歧义，核实 extra.encoding。可指定 utf-8、utf-8-sig、utf-16、gbk、gb18030、big5、cp950、shift_jis、cp1252。

文件校验后逐 1 MiB 计算小写 SHA-256。auto 仅在影像或疑似乱码页尝试 OCR，无法使用时留警告并保留原层。always 仅 PDF 和图像可用。never 跳过识别。所有页均无可用文字则拒绝提交，部分空页保留物理位置并写入 `extra.parse_warnings`。提交前再哈希，若变化返回 CONFLICT。最终只调用一次 `document.commit`。原文件归档、去重及幂等归 A。

## 资源边界

单文件 PDF/TIFF 512 MiB，其余 48 MiB。办公压缩包声明展开合计小于 96 MiB，条目少于一万。单次提交最多 2 万页、1200 万码点、20 万框、元数据小于 4 MiB。单工作表声明面积不超过百万格。影像约 4000 万像素上限。核心提交需完整 P 数组，解析库仍可能有瞬时内存峰值。超限应预分卷并保留卷序与页码对照。不会将部分页面标成一份完整文献。
