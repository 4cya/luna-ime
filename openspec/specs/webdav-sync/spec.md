# webdav-sync Specification

## Purpose
定义 WebDAV 双向同步的可观察行为：同步范围、远端发现、ETag 条件写入、冲突保留与凭据边界，保证多设备数据可互相同步且不被静默覆盖。

## Requirements

### Requirement: 同步范围限定

同步 SHALL 只包含 `shared/`、本平台目录（`windows/` 或 `android/`）与本设备 `devices/<设备ID>/` 下的文件；其他设备目录中仅 `devices/<其他设备ID>/stats/*.jsonl` 可进入下载清单，其他平台目录与其他设备的私有目录 MUST NOT 进入本次同步清单。

#### Scenario: 跨平台拉取不覆盖对方平台目录

- **WHEN** Android 设备同步时远端存在 `windows/` 文件
- **THEN** 本机清单不包含 `windows/` 条目，本机 `windows/` 文件保持不变

#### Scenario: 拉取其他设备统计文件

- **WHEN** 远端存在其他设备 `devices/<其他设备ID>/stats/<日期>.jsonl` 且本地没有该文件
- **THEN** 本次计划包含该文件且动作为下载，下载后远端文件不被上传覆盖

#### Scenario: 备份与状态文件不入清单

- **WHEN** 同步目录中存在 `.bak.<时间戳>`、`.remote.<时间戳>` 或 `.sync-state.json`
- **THEN** 同步清单排除这些文件

### Requirement: 远端文件发现

同步 SHALL 在执行前通过 PROPFIND 读取远端目录树，把远端存在而本地清单没有的文件纳入计划，使一台设备新增的文件可被另一台设备拉取。

#### Scenario: 拉取另一台设备新增的共享文件

- **WHEN** 远端 `shared/` 新增一个本地不存在的文件
- **THEN** 本次计划包含该文件，动作为下载，本地落盘后内容与远端一致

#### Scenario: 远端发现失败时报错

- **WHEN** PROPFIND 请求返回非 207 且重试后仍失败
- **THEN** 同步直接报错退出，不执行任何上传或覆盖

### Requirement: ETag 条件写入

上传新文件时 SHALL 发送 `If-None-Match: *`，覆盖已有文件时 SHALL 发送 `If-Match: <ETag>`；请求超时为 30 秒，超时或失败 MUST NOT 阻塞后续无关文件之外的静默覆盖。

#### Scenario: 远端在同步期间被改动

- **WHEN** 上传时远端 ETag 已变化，服务器返回 412
- **THEN** 该文件判定为冲突并保留双份副本，其余文件处理不受影响

### Requirement: 冲突保留双份副本

本地与远端同时变化时 SHALL 保留本地文件为 `.bak.<时间戳>`、远端内容为 `.remote.<时间戳>`，MUST NOT 静默覆盖任一方；同步以退出码 3 结束以提示人工合并。

#### Scenario: 两端同改一文件

- **WHEN** 本地与远端对同一文件均有未同步改动
- **THEN** 生成 `.bak` 与 `.remote` 两份副本，原文件保持本机版本，进程退出码为 3

### Requirement: 凭据只经环境变量

WebDAV 地址、用户名与密码 SHALL 只从环境变量 `LUNA_WEBDAV_URL`、`LUNA_WEBDAV_USER`、`LUNA_WEBDAV_PASSWORD` 读取；任一缺失时同步 MUST 报错退出，凭据 MUST NOT 写入仓库、同步目录或日志。

#### Scenario: 缺少任一凭据环境变量

- **WHEN** 三个环境变量中任意一个未设置
- **THEN** 同步在任何网络请求前报错退出，退出码为 2

### Requirement: 统计文件按键去重合并

本设备统计文件在本地与远端均变化时 SHALL 按 `event_id` 去重合并，重复条目只保留一条，合并结果按时间戳排序后写回本地并上传；其他设备统计文件 SHALL 只下载并覆盖本机副本，MUST NOT 合并后回传。

#### Scenario: 本设备同日统计合并

- **WHEN** 本设备同日统计文件的本地与远端版本均相对上次同步有新增且含重叠事件
- **THEN** 合并结果中每个 `event_id` 只出现一次，总字数按去重后事件求和，合并结果上传回远端

#### Scenario: 拉取其他设备统计不回传

- **WHEN** 本次同步拉取其他设备统计文件
- **THEN** 本地落盘内容与远端一致，且本次执行不向该远端路径上传任何内容
