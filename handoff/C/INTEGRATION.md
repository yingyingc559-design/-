# D 集成说明

```python
import sys
from pathlib import Path
from functools import partial
from PySide6.QtWidgets import QApplication
from ra_core import open_core
from ra_engine import run
from ra_ui import create_window

def launch(data_dir: Path):
    app = QApplication(sys.argv)
    core = open_core(data_dir)
    try:
        win = create_window(core_call=core.call, engine_run=partial(run, core_call=core.call))
        win.show()
        return app.exec()
    finally:
        core.close()
```

此示例仅说明宿主接线。若已有 QApplication 则复用。把 src 加入模块搜索路径，只打包 src/ra_ui 与 resources，排除 tests、tools 和 fixtures。保留 PySide6 平台、图像、SVG 和 QtPdf 插件。不要将凭据放入设置、日志、诊断或截图。

## GUI 全部调用

core_call 共 15 项，分别为 backup.create、backup.restore、backup.verify、citation.resolve、document.get、document.list、document.page、document.revise、document.update_meta、record.get、record.history、record.list、record.save、search、system.info。

engine_run 共 8 项，分别为 document.ingest、document.ocr、engine.info、research.analyze、research.ask、research.compare、research.extract、source.fetch。

document.commit 仅在测试服务内部调用。正式 C 将导入交给 B。document.update_meta 与 record.history 需要 A 声明额外能力。

## 接线检查

1. 确认两个 info 的契约与 features。A、B 需支持在工作线程执行。若 Core 需要固定线程，D 应提供同步调度适配器。B 回调 A 时切勿持有不可重入锁。
2. 校验 q 是否覆盖别名和笔记正文、linked_id 是否支持反向检索。检查 request_id 去重、截止日、旧引文和修订号的语义。document.revise.expected_rev 暂按页 text_rev 使用，backup.create.dest 暂按目标目录处理。
3. A 与 B 负责实际隐私控制。确认 B 能强制仅本地执行，OCR、导入、对比和统计不将未授权资料发往外部。来源查询只提交确认过的词。
4. 先以合成数据完成导入、搜索、修订、备份校验和恢复。生产隔离验证时移除 tests/c 与 tools/c，重启回读依靠 A。使用窗口 close 流程等待任务结束，在 app.exec 返回后关闭 Core。
