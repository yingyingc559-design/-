# Research Atlas · RA-Desktop

Account C，版本 0.8.1，RA/1.0 原生 Qt Widgets 前端。当前为重建的集成候选源码。正式入口仅有 ra_ui.create_window。D 持有唯一的 QApplication，负责注入与关闭服务。

## Windows 独立验证

使用 Python 3.12 x64。从解压后的根目录执行。若使用其他解压路径，调整最后一行的 ZIP 路径。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-C.txt
.\.venv\Scripts\python.exe tools/c/preview.py
.\.venv\Scripts\python.exe -m pytest tests/c -q
.\.venv\Scripts\python.exe tools/c/verify.py ..\RA-C-Desktop.zip --all-dpi
```

Linux 开发环境需有 Qt 平台插件及中文字体。

```sh
QT_QPA_PLATFORM=offscreen python -m pytest tests/c -q
python tools/c/preview.py --offscreen --shots qa-c/linux
python tools/c/verify.py ../RA-C-Desktop.zip
```

verify.py 读取同目录 ZIP 与 .sha256，校验并解压到新临时目录，核对 manifest 的文件集合和散列，用独立进程启动测试及离屏截图，结果写入 qa-c。验包脚本不联网或安装依赖。

## 首次检查

全局搜索“公法”，双击唯一命中，检查印刷页“十二”与两个字的原选区。在阅读器中点击“支持”，选定主张并保存。按 F7 查看检查栏。在企业研究的专题对比中输入 1911-01-01。宗教神学史提供四个见证本的逐段对照。

预览仅使用合成资料与临时偏好。每次启动重新建立内存数据。测试导入只解析 UTF-8 文本，OCR 和 AI 是无外网的模拟响应。所有运行验收待执行。参见 TEST_REPORT.md 与 KNOWN_ISSUES.md。
