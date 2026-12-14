# 给 Account D 的集成说明

## 边界和注入

只合并 `src/ra_engine/`、`tests/b/`、`handoff/B/`、`fixtures/b/`、`tools/b/` 和四个 requirements-B 文件。组件 B 不导入 A 或 C，无 Qt 依赖。在 D 的入口将 src 加入包搜索路径。Python 3.12 x64 与各原生轮子必须使用同一架构。

~~~python
from functools import partial
from ra_engine import run

def bind(core):
    status = core.call("system.info", {})
    if not status["ok"] or status["data"]["contract"] != "RA/1.0":
        raise RuntimeError("核心契约不匹配")
    engine_run = partial(run, core_call=core.call)
    caps = engine_run("engine.info", {}, progress=lambda e: None, cancelled=lambda: False)
    if not caps["ok"] or caps["data"]["contract"] != "RA/1.0":
        raise RuntimeError("引擎契约不匹配")
    return engine_run
~~~

D 在唯一 QApplication 生命周期中打开 A。把 `create_window(core_call=core.call,engine_run=bind(core),parent=None)` 交给 C。D 负责最终关闭 A。测试的 FakeCore 仅在 tests/b/conftest.py，打包 GUI 时排除 tests 和 fixtures。

B 的所有调用均同步。C 应在后台线程调用，progress 只传递 `done,total,message`，total 可为空，阶段切换可重新计数。用线程安全的队列或 Qt 信号通知 GUI。将 `threading.Event.is_set` 作为 cancelled。若 A 要求同一线程，D 需提供同步转发或专用核心工作队列。不要在回调中阻塞等待该工作线程。先取消并等待任务，再关闭 core。PyMuPDF 在本进程通过可重入锁串行访问，避免从其他模块同时直接操作该库。

## 对 A 的请求

| 操作 | 依赖 |
|---|---|
| document.commit | 单文献一次性提交。A 须复核路径及 SHA、以 request_id 幂等，重复资料返回原 doc_id 与 duplicate |
| document.get、document.page | 读取元数据和指定版本的原文。text_rev=null 表示最新版 |
| document.revise | 仅经人工确认调用。expected_rev 按当前页版本传入，发生冲突先刷新页面 |
| search | 逐词 exact，使用 A 的 filters。B 再检查级别和公开时间 |
| citation.resolve | 核验 K 与原文，旧版本应可复现。返回文本必须按 Python 码点切取 |
| record.get | 按指定或探测的 kind 读取。对不匹配的类别应返回 NOT_FOUND。建议 C 传 kinds |

B 不自动保存知识发现。C 若需保存候选，先让研究者核对，再由 A 提供的 record.save 流程完成。禁止自动把共现改成关系或将 OCR 设为人工核准。核心返回的错误码、消息和详情透传。接到迟到的取消时，已被 A 确认的写入仍视为完成，禁止自行再提交不同 request_id。

## Windows 打包核对

1. 基础安装和可选项见 README。合并依赖后执行 `python -m pip check`。用干净 3.12 x64 虚拟环境锁定联合依赖。不要连带打包缓存、试验状态、环境变量、.env 或测试资料。
2. 分派使用动态导入。若采用 PyInstaller，使用 `--collect-submodules ra_engine`，纳入 `opencc` 的 config 和 dictionary 数据、python-docx 模板、certifi 证书、PyMuPDF 的原生库和依赖、regex、lxml、可选 Pillow 的图像解码器。在离线机器上检查繁简转换与 PDF 加载。PyMuPDF 属 AGPL/商业双许可，部署或再分发须由 D 核查各上游授权；本包不含其二进制或付费许可。
3. Tesseract 作为独立可选程序，通过绝对路径配置，模型路径指向含 traineddata 的目录。见 OCR_SETUP。程序安装目录可只读，模型和状态目录分离。环境变量应在首次调用前设置，更换语言包后重启以刷新诊断缓存。
4. 状态默认在 `%LOCALAPPDATA%\ResearchAtlas\engine`，非 Windows 回退到用户状态目录，可设置 `RA_STATE_DIR` 指向专用本地可写目录。只保存任务状态、公开来源预览缓存、robots 规则与限流等待、预算及审计摘要。它们不属于核心数据库。不要把状态目录放在同步盘或共享网络盘。配置用户 ACL、加密、日志轮换与保留期。清理缓存不可误删预算或未完成任务。
5. 设 `RA_NO_AI=1`、`RA_NO_OCR=1` 或不启用 RA_NETWORK 可分别禁用能力。真实模型密钥只在宿主运行环境中提供，避免写入命令行、预览 URL 和日志。来源鉴权与模型鉴权分离。
6. 计划任务由 D 的无界面进程用同一用户和数据根目录独立打开核心，触发 task.scheduled 后关闭。用不同 job_id 调度新周期。Windows 上 msvcrt 锁与临时文件原子替换需在目标卷验证。
7. 目标机检查中文路径、空格、长路径、非管理员权限、缺语言包、只读文献、退出取消、任务恢复、同时运行的调度器、断网和代理。UTF-16 界面的光标偏移不可直接作 K，尤其注意扩展汉字和 emoji。

## 联调验收

先用独立空核心目录执行统一样本，确保页 2 的 labels 为“十二”，原文 start=5、end=7、text_rev=1。搜索、解析、人工改页、再解析旧引文。复测同一 request_id 重试和不同 request_id 重复哈希。接着使用 L3 拒绝外发、跨版本 diff、历史截止、拆股披露和第二份文献中途取消。最后在断网断模型状态启动 GUI。当前独立测试不能代替以上 A/C/D 联调。
