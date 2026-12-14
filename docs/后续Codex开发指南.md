# 交接与恢复

工作基线是 ResearchAtlas-Source.zip。打开后以 VERSION、AGENTS.md、docs/operations.json 和交付包 Reports 为准。handoff/A、B、C 只说明上游交付时的状态。上游原始包在独立的接收归档中，使用接收 SHA-256 复核。

## 每次变更

1. 建立需求编号，写明操作、数据影响、期望、异常和验收样本。为缺陷先写失败回归，按数据库、引擎、界面、验收分步提交，保留前后证据。
2. 记录开发环境、数据库版本和原始输入摘要。修改已发布协议时保留旧读路径。新操作使用 docs/新模块模板.md。改版本时同步 VERSION 和 src/research_atlas/__init__.py，并运行 python tools/check.py --update。
3. 使用 CPython 3.12 x64。依赖范围在 requirements.in，开发测试额外依赖在 dev.in。通过 uv pip compile --universal --python-version 3.12 dev.in -o requirements.lock 重新锁定，先核对许可证和 Windows wheel。Tesseract、语言包和大模型独立安装。
4. 运行 python tools/check.py、python tools/test.py、python -m research_atlas --self-test --report reports/self.json。Linux 无桌面时设 QT_QPA_PLATFORM=offscreen。实网 Crossref 需显式 RA_LIVE_TEST=1，查询只发公共词 history。使用 RA_TESSDATA 指定已验证语言目录。性能基准需在项目根目录并设置 PYTHONPATH=src 后运行 python tools/performance.py。记录硬件、语料、耗时和峰值内存，不能以空库替代。
5. 检查 UI 信号与取消时序。同步工作放在线程池；回调只在窗口仍存在且请求仍为当前版本时更新。选择原页使用 Python 码点与 Qt UTF-16 映射。遇到权限或版本冲突要显示真实失败并保留草稿。
6. 发布前确认 SHA、签名标志、数据迁移、安装与卸载、用户目录隔离、合法许可和可复现构建。始终使用授权的私有构建渠道。

## 从当前阻塞处恢复

需要 Windows x64 交互式测试机，或有源代码和工作流写权限、Actions 运行和产物读取权限的指定私有仓库。当前绑定的公开仓库不适用。不得把源码或用户库推到公开仓库。

原生机安装 CPython 3.12 AMD64、PowerShell 7、含简体中文语言文件的 Inno Setup 6。项目根目录运行以下命令。

```powershell
./scripts/release.ps1
```

上述脚本自动建虚拟环境、运行分组测试、PyInstaller、冻结自检和 ISCC，再用同一目录生成便携包与校验清单。将整个 release 文件夹交给另一个从未安装过本软件的 Windows 测试账户。不要携带 .venv 或源码目录。执行以下命令。

```powershell
./release/smoke-test.ps1 -Artifacts ./release -Results "$env:TEMP/AtlasResults"
```

在授权的私有 GitHub 仓库中，推送 main 或版本标签会运行 windows-build.yml，也可手动选择 Windows build。独立作业调用 windows-smoke-test.yml，不检出源码。检查 windows-build-tests、windows-x64、native-smoke 三项私有产物。非交互式 runner 若无法看到窗口，请切换有交互式会话的授权 Windows 测试机。恢复时先诊断失败步骤，补回归再重新构建。只可将已经验收的同一构建转交，不得将 workflow 配置视为成功凭证。

## 采集任务

可在当前配置目录的 settings/scheduled 放置本地编写的 JSON 文件。每份为一个到期批次，包含 job_id、due_at 和 items。job_id 必须为新 UUID，due_at 使用 UTC Z。子操作限 document.ingest 或 source.fetch，载荷见 handoff/B/EXTENSIONS.md。启动 --sync-due 运行到期项，完成项不重复执行，结果在 cache。来源查询还需本机设置及 options.network 显式授权。未配置常驻服务。追踪规则为研究记录，不能自动授予联网权限。
