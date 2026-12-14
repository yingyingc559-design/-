# Research Atlas 维护约定

先读 README、docs/系统架构说明.md、docs/operations.json 及与变更相关的实测记录。handoff 是上游快照，指纹只适用于原始包。以用户当前契约为准。

1. 将需求拆为可验证的输入、业务约束、受影响的界面、持久化变化与失败恢复。先增加可重现的回归。
2. 新增操作同时维护注册表、字段说明、权限、错误码和测试。所有写入必须验证 request_id、expected_rev 和回放。版本由 src/research_atlas/__init__.py 与 VERSION 双向检查。修改版本后执行 python tools/check.py --update。
3. 禁止在 src 引用测试服务、记录正文或密钥、未经授权外发。保持界面工作线程和单个 QApplication。数据库变更使用新编号迁移。
4. 在隔离库运行 python tools/test.py 和产品 --self-test，保留分组 XML、失败诊断及修复后证据。离线与实网结果分列。修改依赖后重新生成锁文件，在干净环境恢复。
5. 只有在授权 Windows 环境执行原生构建。发布前复验安装、可见窗口、升级、保留数据、便携隔离、截图、SHA-256、许可及签名状态。禁止自动公开发布或在真实资料库中跑测试。
