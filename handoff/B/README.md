# Research Atlas · RA-Engine

Account B　|　RA/1.0　|　v1.0.0　|　Python 3.12 x64

本包提供同步 Python 研究引擎，供 D 注入 A 的 `core.call` 后由 C 调用。无主程序、图形库、常驻服务或正式数据库。默认关闭联网和模型调用。模型、私有资料及账号凭据均未随包分发。

## 在 Windows 上检查交付

在解压根目录运行 PowerShell。校验压缩包本身时，将 `Get-FileHash .\RA-B-Engine.zip -Algorithm SHA256` 结果与旁边的 `.sha256` 比较。

~~~powershell
py -3.12 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py tools\b\verify.py
& $py -m pip install -r requirements-B.txt -r requirements-B-extra.txt
$env:PYTHONPATH = (Resolve-Path .\src).Path
& $py tools\b\diagnose.py
& $py -m pytest -q tests\b
~~~

基础依赖支持原生 PDF、文本和办公格式、离线语言处理、分析、受控问答和来源适配。图像读取和 OCR 加装 `requirements-B-ocr.txt`，按 [OCR_SETUP](OCR_SETUP.md) 部署 Tesseract。无语言包、字体或网络授权时，对应集成测试会标为跳过。只需运行第一个跨模块样本时用 `& $py -m pytest -q tests\b\test_documents.py -k contract`。

## 在已打开的核心会话中运行

~~~python
from functools import partial
from pathlib import Path
from uuid import uuid4
from ra_engine import run

def example(core):
    invoke = partial(run, core_call=core.call, progress=print, cancelled=lambda: False)
    info = invoke("engine.info", {})
    if not info["ok"] or info["data"]["contract"] != "RA/1.0":
        return info
    # 此调用会向当前核心正式提交一份文献，请使用测试数据目录。
    result = invoke("document.ingest", {
        "request_id": str(uuid4()),
        "path": str(Path("fixtures/b/contract_sample.txt").resolve()),
        "meta": {"title":"统一样本","lang":"zh","level":"L2",
                 "allow_remote":False,"labels":{"2":"十二"}},
        "ocr":"never",
    })
    if not result["ok"]:
        return result
    return invoke("research.ask", {
        "question":"公法","mode":"local",
        "filters":{"doc_id":result["data"]["doc_id"]},"options":{},
    })
~~~

精确检索的命中是 `[5,7)`。研究问答默认将命中扩展为已复核的上下文，引文区间可能更长。

## 阅读顺序

- D 集成先读 [公共契约](CONTRACT.md)、[依赖注入与打包](INTEGRATION.md)、[扩展](EXTENSIONS.md)。
- C 对照 [解析](PARSERS.md)、[分析](ANALYSIS.md)、[模型](AI_SETUP.md) 和 [来源](SOURCES.md) 配置表单与提示。
- 验收查看 [测试报告](TEST_REPORT.md)、[已知限制](KNOWN_ISSUES.md)、[进度](PROGRESS.md)、[后续工作](NEXT_STEPS.md) 和 `manifest.json`。

研究者必须核对版本、年代、语境和材料独立性。引文通过校验仅表示能定位到原文。
