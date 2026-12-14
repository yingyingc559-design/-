# 升级与灾备手册

## 升级路径

| 版本 | 脚本 | 增量 |
|---|---|---|
| 1 | 001.sql | 审计、幂等、作品、原件、文献、文本版本、段落和 FTS5 |
| 2 | 002.sql | 知识对象与修订、别名、关系、历史日期、指标、证据、来源、复核和身份审计 |
| 3 | 003.sql | 自定义词典与追踪索引 |
| 4 | 004.sql | 独立引文书签 |
| 5 | 005.sql | 授权历史与来源关系撤销审计 |

脚本存放于 src/ra_core/migrations。部署后不可修改已发布脚本。新增编号连续的 SQL 文件，按完整 SQLite 语句逐条执行。不要在脚本内提交事务，不要使用会改变提交边界的 executescript。同步更新数据库版本、清单和回归测试。若新版本改变索引语义，要提供兼容旧归档的验证和重建路径。

open_core 核对 user_version 与 schema_migrations。脚本的 SHA-256 按 UTF-8 文本和 LF 计算。遇到更新的版本、错乱的历史或未知非空库会停止。每次升级前在 pre_upgrade 留下含原版本号和随机 UUID 的一致性 SQLite 副本。备份失败则不继续升级。升级在同一事务内更新迁移记录、执行完整性及外键检查，失败由 SQLite 回滚。

## 例行升级和回退

1. 暂停写入，通过旧组件 backup.create 在资料库外生成完整备份。将返回的 sha256 存到独立可信位置。backup.verify 同时传入 archive 与 sha256，核对 valid 和 issues。
2. 退出其他进程，升级组件。检查 system.info.schema、system.integrity、已知原件和固定引文，确认后再恢复写入。
3. 迁移前的 pre_upgrade 只含数据库快照。当前各迁移都保留原件。如必须退回旧组件，在新目录复制原 assets 树，复制与旧组件匹配的 pre_upgrade 副本并命名为 atlas.sqlite3。不要带入原库的 wal 或 shm 文件。用旧组件打开新目录，完整性检查成功后再切换。优先使用完整归档恢复。保留原资料库和升级后的新增资料。
4. 不直接改 user_version、不覆盖活动数据库、不删除不明文件。若异常发生在升级后，另存新库副本，再判断是否需要迁移期间新写入的数据。

## 备份和恢复接口

```python
from uuid import uuid4

def checked(core, op, **payload):
    reply = core.call(op, payload)
    if not reply["ok"]:
        raise RuntimeError(reply["error"])
    return reply["data"]

def copy_library(core, destination, new_dir):
    archive = checked(core, "backup.create",
                      request_id=str(uuid4()), dest=str(destination))
    report = checked(core, "backup.verify", **archive)
    if not report["valid"]:
        raise RuntimeError(report["issues"])
    return checked(core, "backup.restore", request_id=str(uuid4()),
                   new_dir=str(new_dir), **archive)
```

在无活动资料库的机器上，可以先用新建的临时空库获得 core.call，再恢复到另一个全新目录。恢复不会切换现有 core。退出临时库，显式打开返回的 data_dir，再做 system.integrity、document.get 和 citation.resolve 抽查。恢复时检查危险路径、重复项、特殊文件、数据库结构、版本、外键、FTS5、清单、文件大小和 SHA-256。外层摘要必须来自可信来源。备份文件与同目录摘要同时被改写的情形不提供真实性保证。

## 处理中断与损坏

- 在应用停止后保留整个库及 SQLite 伴随文件。重开时 SQLite 先恢复已提交事务，核心随后在写锁内核对 pending。system.integrity 返回 quarantine 的文件名。人工核验前请勿清空隔离目录。确认半成品可丢弃后由资料所有者自行移到库外留存或清理。
- 同一输出动作中断，重开原库并重发原 request_id 和完整载荷。已发布结果若与 receipt 描述的指纹不符，核心保留目标并返回 CONFLICT。目录外的临时文件不自动清理，应关闭所有写入程序后核查。
- 若只有索引失配，可先保留库副本，再调用 search.rebuild 并复验。若原件缺失且能找回同指纹原件，可以重新提交相同文件修复缺失副本。现存文件指纹不符时不覆盖，改用已验证备份恢复到新库。
- 对明显损坏的数据库，停止持续写入，在另一个空库执行备份校验和恢复。不要对损坏原库运行清理或压缩。
