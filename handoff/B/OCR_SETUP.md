# 本机 OCR 部署与核验

引擎调用本地 Tesseract 5 可执行程序，读取 TSV 词框，Pillow 做影像预处理。无启动时自动下载，无外部图像服务。原生 PDF 与非图像路径不依赖 Pillow。

1. 安装 `requirements-B-ocr.txt`。按 [Tesseract 官方安装说明](https://tesseract-ocr.github.io/tessdoc/Installation.html) 选择可信 Windows 64 位构建，核验发布方签名或校验值。设置程序绝对路径，勿使用用户文献目录中的同名程序。
2. 模型源为 [tesseract-ocr/tessdata_fast 4.1.0](https://github.com/tesseract-ocr/tessdata_fast/tree/4.1.0)。授权见上游 LICENSE。工具内固定五个 SHA-256，不覆盖不匹配的已有文件。去掉 --download 只校验本地模型。其他版本应按对应发布摘要独立核对。
3. 重启宿主后运行诊断，检查 available、version、languages、tessdata、pillow。`RA_NO_OCR=1` 禁用识别。未设置 RA_TESSDATA 时用 Tesseract 默认目录。

~~~powershell
& $py -m pip install -r requirements-B-ocr.txt
$env:RA_TESSERACT = "C:\Program Files\Tesseract-OCR\tesseract.exe"
$env:RA_TESSDATA = "$env:LOCALAPPDATA\ResearchAtlas\models\b\tessdata"
& $py tools\b\tessdata.py $env:RA_TESSDATA eng chi_sim chi_tra chi_tra_vert jpn --download
& $py tools\b\tessdata.py $env:RA_TESSDATA eng chi_sim chi_tra chi_tra_vert jpn
& $py tools\b\diagnose.py
~~~

## 指定页和版面

~~~python
r = invoke("document.ocr", dict(path=str(path),pages=[2,5],lang="chi_tra+eng",
    options={"dpi":300,"rotate":-1.2,"psm":6}))
cells = invoke("document.ocr", dict(path=str(image),pages=[1],lang="eng",
    options={"regions":[{"rect":[0,0,200,120]},
                        {"rect":[200,0,500,120],"same_row":True}]}))
~~~

页码为不重复正整数，单次 1 至 200 页，累计至多 20 万框。`zh/zh-cn/zh-hans` 对应 chi_sim，`zh-tw/zh-hant` 对应 chi_tra。en、ja、fr、de、la、grc、he、ar 有短码映射。允许安装后直接指定语言码或用 + 组合。未指定元数据语言的导入按 eng 尝试。繁体竖排用 chi_tra_vert，默认 PSM 5，横排默认 3。PSM 此处支持 3 至 13，6 适合规则单块。

PDF dpi 在 100 至 500 之间，默认 300。影像先校正 EXIF 方向、转灰度，按 rotate 逆时针旋转、裁切并拉伸对比度。角度由人工指定。crop 是旋转后像素矩形，返回框相对裁切图。或给 regions 数组，1 至 48 个区域依次识别，每区可有 lang、psm。区域间默认换行，same_row=true 改为制表符。分区框已换回旋转后的全图坐标。可手工分栏、分格、指定夹注次序，未做自动表格重建。

`reports` 以页码字符串为键，含工具版本、语言、设置和 reviewed=false。`boxes` 包含像素 rect、半开字符区间、tool、quality。平均词置信度低于 0.7 发警告，它不等于正确率。候选 method=ocr，重识别只返回结果。人工确认后用 document.correct，保持旧 K 可解析。过程中可取消子进程。

未提供 PaddleOCR、自动倾斜角估计或古籍断句模型。私有文献在系统临时目录短暂生成渲染图和 TSV，正常路径自动清理。D 应为高敏材料配置有访问控制的加密临时目录。
