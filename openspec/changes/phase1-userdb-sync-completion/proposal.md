# Proposal

## Why

第一阶段骨架已提交，但上游基线未冻结、用户词频只有设计约定没有可运行工具、WebDAV 同步只能发现本地文件清单，无法拉取另一台设备新增的远端文件。在进入第二阶段语音改造前，必须先补齐这三项，使双端同步形成可验证的闭环。

## What Changes

- 冻结基线：记录 Weasel 0.18.0、Trime v3.3.13、librime 1.19.0、白霜 1.0.6 的发布版本与默认分支提交，写入 `docs/BASELINE.md`。
- 新增用户词频文本工具 `tools/userdb.py`：解析 `rime_dict_manager` 导出的三列文本、校验后合并到 `devices/<设备ID>/userdb-export.txt`，并生成可导入 RIME 的合并文本；非法行直接报错，不静默修正。
- 扩展 WebDAV 同步：通过 PROPFIND 发现远端文件并入清单，支持拉取另一台设备新增的 `shared/`、平台目录与统计文件；统计文件按 `event_id` 合并，冲突规则不变。
- 更新 README 的验证步骤与本机实际状态说明。

## Capabilities

### New Capabilities

- `webdav-sync`: WebDAV 双向同步行为，含本地清单、远端发现、ETag 条件写入与冲突保留规则。
- `userdb-text-transfer`: 用户词频文本导出文件的解析、合并与导入规范，保证多设备合并幂等，基线次数回退时拒绝写出。

### Modified Capabilities

（无既有规范，本次全部为新建。）

## Impact

- 代码：`tools/sync.py`（远端发现）、新增 `tools/userdb.py`。
- 测试：新增 `tests/test_userdb.py`，扩展 `tests/test_sync.py` 的远端发现解析用例。
- 文档：新增 `docs/BASELINE.md`，更新 `README.md`。
- 非目标：不修改 librime、Weasel、Trime 源码；不实现语音、统计钩子与翻译（第二、三阶段）。真实 WebDAV 双向验收需用户提供凭据后另行执行，本次只完成本地可运行实现与模拟验证。
