# Tasks

## 1. 基线冻结

- [x] 1.1 核对 Weasel、Trime、librime、白霜发布版本并写入 `docs/BASELINE.md`，验证文档可打开且四项版本齐全
- [x] 1.2 记录本机状态（无 `%APPDATA%\Rime`、无 `LUNA_WEBDAV_*` 环境变量）写入基线文档，验证与实际环境一致

## 2. 用户词频文本工具

- [x] 2.1 实现 `tools/userdb.py` 三列解析与逐行校验，验证 `tests/test_userdb.py` 解析用例通过
- [x] 2.2 实现最大值幂等合并与基线回退自检，验证重复合并结果一致、回退时拒绝写出
- [x] 2.3 对齐 `userdb-text-transfer` 规格中回退语义为基线次数比对，验证规格与实现一致

## 3. WebDAV 远端发现与合并

- [x] 3.1 `tools/sync.py` 增加 PROPFIND Depth:1 遍历与解析，验证 `test_parse_propfind_extracts_files` 通过
- [x] 3.2 增加远端专有文件清单合并与 download 计划，验证 `test_remote_only_plans_download` 通过
- [x] 3.3 本设备统计双边变化走 merge 去重合并，他设备统计仅下载不回传，验证对应集成用例通过
- [x] 3.4 上传与合并回传遇 412 时保留 `.bak`/`.remote` 副本并继续其余文件，验证退出码为 3 且后续文件已上传

## 4. 集成验证与文档

- [x] 4.1 用内存 Fake WebDAV 替身验证远端拉取、他设备统计、统计合并、412 继续四条路径，验证 `RunIntegrationTest` 4 项通过
- [x] 4.2 更新 README 目录结构与 userdb 工具说明，验证文档命令与实际参数一致
- [x] 4.3 全量运行 `test_sync.py`（13 项）与 `test_userdb.py`（7 项），验证全部 OK

## Workflow follow-up

- 合并功能分支到 `main` 并推送远程，归档本变更并更新主规格。
- 环境就绪后按 README 第 4 节执行真实 WebDAV 双向验收三步。
