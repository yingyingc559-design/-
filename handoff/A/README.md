# Research Atlas · RA-Core

Account A · RA/1.0 · 组件 1.0.0 · 数据库版本 5

本包提供同步、无 GUI 的 Python 核心。运行时只需 CPython 3.12 x64、带 FTS5 和 JSON 的 SQLite，以及 requirements-A.txt 中的 OpenCC 字典包。pytest 供测试使用。运行时没有网络请求。不要把开发环境、测试资料或外部服务凭证放进资料库。

## 在解压根目录启动验证

Windows PowerShell 可按以下步骤执行。虚拟环境放在解压目录的同级，避免打包时带入。

```powershell
py -3.12 -m venv ..\.venv-A
$python = "..\.venv-A\Scripts\python.exe"
& $python -m pip install -r requirements-A.txt
& $python tools/a/verify_delivery.py
$env:PYTHONPATH = (Resolve-Path src).Path
& $python -c "from ra_core import open_core; print(open_core.__module__)"
& $python -m pytest -q tests/a
& $python tools/a/benchmark.py
```

Linux 下可在全新目录执行以下命令。

```sh
python3.12 -m venv ../venv-A
../venv-A/bin/python -m pip install -r requirements-A.txt
../venv-A/bin/python tools/a/verify_delivery.py
PYTHONPATH=src ../venv-A/bin/python -m pytest -q tests/a
../venv-A/bin/python tools/a/benchmark.py
```

## 最小调用

```python
from pathlib import Path
from ra_core import open_core

core = open_core(Path("local-library"))
try:
    reply = core.call("system.info", {})
    if not reply["ok"]:
        raise RuntimeError(reply["error"]["message"])
    print(reply["data"]["features"])
finally:
    core.close()
```

由 D 选择用户可写的独立本地目录。首次打开会建库，旧版打开前先做迁移副本。生产环境不要用相对工作目录保存资料。程序退出时先等待工作线程结束，随后调用 close。重复 close 安全。

## 路线图

| 使用场景 | 参考文件 |
|---|---|
| 核对三方签名、字段、错误和样本 | [CONTRACT.md](CONTRACT.md) |
| 调用 30 项扩展，理解过滤和计数 | [EXTENSIONS.md](EXTENSIONS.md) |
| 适配各领域、B/C/D 接线和 Windows 打包 | [INTEGRATION.md](INTEGRATION.md) |
| 理解表结构、索引、文件一致性 | [DATABASE.md](DATABASE.md) |
| 升级、回退、隔离、备份与恢复 | [MIGRATIONS.md](MIGRATIONS.md) |
| 查看实测和复现方式 | [TEST_REPORT.md](TEST_REPORT.md) 与 [benchmark.json](benchmark.json) |
| 核对运行边界与后续任务 | [KNOWN_ISSUES.md](KNOWN_ISSUES.md)、[NEXT_STEPS.md](NEXT_STEPS.md)、[PROGRESS.md](PROGRESS.md) |

源码交付包与用户数据备份采用不同格式。前者用 tools/a/verify_delivery.py 校验，后者通过 backup.verify 校验。manifest.json 记录每个交付文件的 SHA-256，清单自身由外层 ZIP 的校验值覆盖。
