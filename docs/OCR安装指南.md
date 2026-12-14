# 可选 OCR

普通文字文献可直接入库。扫描件需 Tesseract 5 与对应 traineddata 文件。请从 Tesseract 官方文档认可的 Windows 分发渠道取得安装包，核验发布方与许可。在 PATH 中提供 tesseract.exe 或设置 RA_TESSERACT 为完整路径。RA_TESSDATA 指向直接包含语言文件的文件夹。重启后查看系统诊断的 languages。

开发环境可运行以下命令下载并验证固定版本的语言包。工具位于源码包，默认不下载。

```powershell
./.venv/Scripts/python.exe tools/b/tessdata.py ./tessdata eng chi_sim chi_tra chi_tra_vert jpn --download
$env:RA_TESSDATA = (Resolve-Path ./tessdata).Path
```

Tesseract 及 tessdata_fast 的许可请核对各自仓库的 Apache-2.0 声明和第三方文件。https://tesseract-ocr.github.io/tessdoc/Installation.html

导入时选自动、强制或关闭。单页识别先写入校订草稿，核对竖排、异体和标点后再提交。错误识别不构成原文证据。历史引文始终指向保存时的文字版本。
