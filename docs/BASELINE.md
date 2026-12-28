# 基线冻结（2026-12-28 核对）

第一阶段底座版本锁定如下。升级须单独提交并用固定语料回归对比，下降则回退。

| 组件 | 冻结版本 | 发布日期 | 说明 |
|---|---|---|---|
| 小狼毫 Weasel | 0.18.0 | 2026-12-18 | Windows 前端，`%APPDATA%\Rime` |
| 同文 Trime | v3.3.13 | 2026-11-01 | Android 前端，用户目录 `/sdcard/rime` |
| librime | 1.18.0（Weasel 0.18.0 内置）；上游最新 1.19.0 | 2026-12-19 | 双端共用拼音引擎，BSD-3-Clause |
| 白霜拼音 rime-frost | 1.0.6（十四键） | 2026-11-23 | 默认词库底座，GPL-3.0 |
| 雾凇拼音 rime-ice | 滚动发布（nightly 以 2024-05-21 发布条目为准） | — | 备选词库，GPL-3.0；启用时记录当次拉取提交 |

默认分支最新提交（仅作漂移监测，不自动升级）：

| 仓库 | 分支 | 提交（前12位） | 日期 |
|---|---|---|---|
| rime/weasel | master | 3c7b5a5fbd08 | 2026-12-24 |
| osfans/trime | develop | ff80cc053dc8 | 2026-12-27 |
| gaboolic/rime-frost | master | bd804bd6bc95 | 2026-12-27 |
| iDvel/rime-ice | main | 1b6b7d8f0288 | 2026-12-23 |

本机状态（2026-12-28 查）：小狼毫 0.18.0 已安装，数据目录 `%APPDATA%\Rime` 正常（内置 rime 1.18.0）；第一阶段配置已部署（`custom_phrase.txt`、`scenes/` 三表、`weasel.custom.yaml`），备份位于 `luna-backup-20261228104240`，`installation.yaml` 未被覆盖；`WeaselDeployer.exe /deploy` 重新部署成功（`user.yaml:last_build_time` 已刷新，build 产物已更新）。`LUNA_WEBDAV_*` 环境变量未设置（同步用进程内环境变量执行，凭据不落盘），真实双向同步已通过 Koofr 验证（7 文件上传、二次 dry-run 全 skip），跨设备拉取待第二台设备验收。
