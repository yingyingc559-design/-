# Research Atlas 1.0.0b1

个人跨学科知识与历史研究平台。当前为源码预发布版，Windows 安装包和便携包仍需原生构建。功能验收边界见交付包 Reports。

## 从全新环境启动

Windows 开发环境使用 CPython 3.12 x64 和 PowerShell 7，将 python 指向该版本。在解压后的项目根目录运行以下命令。安装依赖时需要访问 PyPI，日常离线检索无需网络。

```powershell
./scripts/setup-dev.ps1
./.venv/Scripts/python.exe -m research_atlas --self-test --data-dir "$PWD/临时验证" --report "$PWD/self.json"
./.venv/Scripts/python.exe -m research_atlas
```

Linux 测试环境可在图形会话执行以下命令。无桌面时仅在测试命令前设置 QT_QPA_PLATFORM=offscreen。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
python -m pip install --no-build-isolation --no-deps -e .
python -m research_atlas --demo
```

## 资料库与诊断

- 默认启动时可建立空库、选取含 atlas.sqlite3 的目录，或进入独立演示库。在资料库菜单可打开新窗口。使用 --choose 重选。
- --data-dir 指向资料库本身。--portable 在程序旁建立 AtlasData。源码运行时使用当前目录。--demo 使用独立的合成资料。
- --version 显示版本。--diagnostics 检查 SQLite、索引、资源和可选组件。--report 指定输出 JSON。无控制台的 Windows 程序需指定报告路径。
- --safe-mode 禁用网络、OCR 和模型并隔离界面设置。--sync-due 只运行本机预先定义且到期的导入或来源查询。--self-test 使用独立临时库，失败返回非零。--screenshots 指定自检截图位置。
- 备份请选当前库外的目录，恢复后选新库，核对数量、指纹和引文。恢复不是原地替换。普通备份未加密。

## 开发与发布

`python tools/test.py` 分组执行真实组件和独立组件测试。原生 Windows 构建使用 `./scripts/release.ps1`。依赖 Inno Setup 6（含 ChineseSimplified.isl）。请在授权私有环境执行。仅 Windows 构建成功后才会有可安装产物。详见 docs/后续Codex开发指南.md。

全量的接收审查、验收矩阵、各平台状态与上游摘要位于随附 Reports。编码统一 UTF-8。远程仓库不得同时保存用户资料库、日志正文、缓存、密钥或构建虚拟环境。脚本说明与扩展契约在 docs。
