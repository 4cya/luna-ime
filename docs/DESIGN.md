# luna-ime 详细设计

基于 RIME（librime）+ 白霜拼音（rime-frost），双端前端为小狼毫 Weasel（Windows）与同文 Trime（Android）。拼音核心逻辑保持在 librime 内，语音、统计、翻译、场景匹配放在前端层与配套服务中。

## 1. 选型结论与许可证核对

| 决策项 | 结论 | 备选与不选原因 |
|---|---|---|
| Android 前端 | 同文 Trime（GPL-3.0） | Fcitx5 Android（LGPL-2.1）界面完成度高，但虚拟键盘布局尚不可定制，语音键与统计面板需要独立插件 APK，`sync_dir` 受 SAF 限制。Trime 的键盘布局、手势、Lua 按钮均可通过 YAML 定制，用户目录 `/sdcard/rime` 与 `sync_dir` 原生支持，接入成本低。 |
| Windows 前端 | 小狼毫 Weasel（GPL-3.0） | 无备选。配置目录 `%APPDATA%\Rime`，修改配置后需重新部署。 |
| 词库方案 | 白霜拼音 rime-frost 为默认底座（GPL-3.0） | 雾凇拼音 rime-ice（GPL-3.0）为备选。白霜在雾凇基础上删除废词与低频条目，用约 7.45 亿字语料重算字频、词频并归一化，且自带分类词库 `cn_dicts_cell/`（计算机、文学、行业等）和 `zh-moqi.gram`，可直接映射场景词库。雾凇生态更大、方案更全（9 键、智能 ABC 等），切换成本仅为更换词库目录并重新部署。白霜官方评测为项目自测，未作独立结论，选型后以实际命中率验证。 |
| Android 本地 ASR | sherpa-onnx（Apache-2.0）+ SenseVoice-Small int8 为主，Paraformer 流式双语为低延迟备选 | SenseVoice-Small 非流式，识别质量稳定，配合 VAD 分段；Paraformer 流式双语（普通话+英语）延迟低，适合短句。两者模型文件均为 sherpa-onnx 发布包，导入时按长度与 SHA-256 校验，不解压。 |
| Windows 本地 ASR | 独立本地服务封装 sherpa-onnx（SenseVoice/Paraformer，与 Android 共用模型文件）为默认；Qwen3-ASR-0.6B int8 为高精度可选 | Qwen3-ASR 官方权重约 1.79 GiB（0.6B）、4.38 GiB（1.7B），Apache-2.0；在 sherpa-onnx 中为离线非流式识别，Android 实测 RTF 约 0.30（天玑 9300，30 秒音频约 9 秒），流式支持未完成。Windows CPU 余量较大，可作整句高精度模式；1.7B 仅在精度实测不足时选用。 |
| 云端 ASR | 火山引擎豆包流式 ASR（2.0） | WebSocket 流式接口，含 ITN、标点预测、二遍识别与热词。默认关闭，显式启用后才发送音频；接入前以火山引擎控制台文档复核 endpoint、Resource ID 与鉴权字段。 |
| 离线翻译词典 | ECDICT（skywind3000/ECDICT）构建本地 SQLite | ECDICT 仓库 LICENSE 为 MIT，基础版 `ecdict.csv` 约 76 万词条。英汉方向直接使用 `translation`、`pos`、`frq` 字段；汉英方向在构建阶段从中文释义首项生成反向表。入库时仅保留高频与考试标签词条控制体积。 |
| 云端翻译兜底 | 用户自备的 DeepLX 兼容接口（可配置地址与密钥） | 离线词典未命中时才请求；超时 300 ms，失败静默跳过。接口与密钥只存本机，不同步。 |

引擎授权：librime 为 BSD-3-Clause；Weasel、Trime、白霜、雾凇均为 GPL-3.0。结论：修改版前端对外分发时须以 GPL-3.0 提供对应源码；仅自用不触发分发义务。词库数据再分发时保留来源声明，其中白霜笔画码表上游为 LGPL-3.0，须保留其声明。

## 2. 总体架构

```text
                 ┌──────────────────────────────┐
                 │  librime（拼音引擎，双端共用） │
                 │  白霜方案 + 场景词库 + 短语表  │
                 └──────────────┬───────────────┘
        ┌───────────────────────┴───────────────────────┐
        ▼                                               ▼
  Windows：Weasel 前端                        Android：Trime 前端
  TSF 宿主、候选窗（含翻译第二行）              键盘宿主、工具栏语音键
  上屏事件钩子 → stats.jsonl                    上屏事件钩子 → stats.jsonl
        │                                               │
        └──────────────► WebDAV 同步层 ◄────────────────┘
                        shared/ windows/ android/
                        devices/<设备ID>/
        ┌───────────────┬──────────────────┬───────────────┐
        ▼               ▼                  ▼               ▼
   ASR Provider    翻译模块（前端异步）   统计汇总脚本    场景匹配
   本地/云端可插拔  离线词典优先          按日合并        窗口/包名规则
```

业务增强全部位于前端层与配套服务，不修改 librime 核心。第一阶段仅使用原版前端与配置，第二、三阶段按模块改造前端。

## 3. WebDAV 同步设计

### 3.1 目录结构

```text
luna-ime/
  shared/      白霜方案补丁、场景词库、custom_phrase.txt、installation.yaml 模板、Lua 脚本
  windows/     Weasel 专用补丁（外观、快捷键、翻译开关）
  android/     Trime 专用配置（键盘布局、主题、按键手势）
  devices/<设备ID>/
    stats/<YYYY-MM-DD>.jsonl
    userdb-export.txt
```

### 3.2 同步规则

- 同步范围：`shared/`、`windows/` 或 `android/`（按本机平台）、本设备 `devices/<设备ID>/` 下的统计文件与 userdb 导出文件。
- 双向同步：本地与远端以 ETag 比较版本。远端未变化时上传本机改动；本机未变化时下载远端改动；两端均变化时判定冲突，保留本机文件为 `.bak.<时间戳>`、远端内容另存 `.remote.<时间戳>`，不在云端或本地静默覆盖，冲突文件退出码提示并由用户合并。
- 上传写入使用条件请求：新文件 `If-None-Match: *`，已存在文件 `If-Match: <ETag>`。请求超时 30 秒。
- 不做删除同步：本地删除文件只在本地状态中清除记录，不向远端删除，避免误删扩散。确需删除时手工在 WebDAV 端操作。
- librime 用户词频库为二进制数据库，禁止多设备直接同步。各设备在本机用 `rime_dict_manager` 导出文本（`词语<Tab>编码<Tab>次数`）为 `userdb-export.txt` 后同步；恢复时先检查导出文件存在，再导入本机。导出文件按设备分目录存放，互不覆盖。
- 统计文件为追加写入的 JSONL，按设备分文件，天然无合并冲突；冲突时用合并工具按 `event_id` 去重合并，不合并二进制或覆盖文件。

### 3.3 密钥管理

- WebDAV 地址、用户名、应用密码只从环境变量读取（`LUNA_WEBDAV_URL`、`LUNA_WEBDAV_USER`、`LUNA_WEBDAV_PASSWORD`），不写入同步目录与仓库。
- ASR、翻译 API Key 只存本机前端配置与系统凭据，不进入 `shared/`，不参与同步。
- 同步范围内只放非敏感配置。配置示例一律使用占位符。

### 3.4 installation.yaml

每台设备生成独立 `installation_id`，`sync_dir` 指向本项目同步根目录下的 `devices/<设备ID>` 对应位置（Trime 为 `/sdcard/rime` 内目录，Weasel 为 `%APPDATA%\Rime` 内目录）。一份模板多设备复用时，必须修改 `installation_id`，否则多设备会写同一目录。

## 4. ASR Provider 接口（第二阶段实现）

统一接口，前端只依赖该接口，Provider 按场景注册与切换，切换不需要重启应用。

| 方法 | 说明 |
|---|---|
| `start(lang, hotwords)` | 开始录音并注入语言与热词，热词来源于当前场景词库 |
| `stop()` | 停止录音并请求最终结果 |
| `cancel()` | 取消本次识别，不上屏 |
| `onPartial(text)` | 部分结果回调，前端以 inline 预编辑显示 |
| `onFinal(text, source)` | 最终结果回调，来源标记 `voice`，前端上屏并计入语音字数 |
| `setLanguage(lang)` | 设置普通话、粤语、英语、普通话+英语 |
| `setHotwords(list)` | 仅支持热词的 Provider 随请求下发，如豆包与 Paraformer 流式；不支持的 Provider 跳过并记录日志 |

Provider 清单：

| Provider | 平台 | 方式 | 备注 |
|---|---|---|---|
| sherpa-onnx SenseVoice-Small int8 | Android、Windows | 本地整句，VAD 分段 | 默认本地实现，双端共用模型文件 |
| sherpa-onnx Paraformer 流式双语 | Android、Windows | 本地流式 | 低延迟模式，短句优先 |
| Qwen3-ASR-0.6B int8（可选） | Windows 为主，Android 可选 | 本地整句 | 高精度模式；体积与 RTF 见第 1 节，1.7B 仅作实验项 |
| 豆包流式 ASR | 双端 | WebSocket 云端 | 默认关闭；显式启用后分包发送音频，支持 ITN、标点、二遍识别；超时与断线静默结束，不阻塞打字 |

隐私要求：云端 Provider 默认关闭；录音期间界面须有明确状态指示；识别结果作为前端候选上屏，不进入拼音词库学习。

## 5. 统计设计（第三阶段实现前端钩子，第一阶段先定格式）

事件为 JSONL，一行一个事件，先校验字段再写入，校验失败直接报错并丢弃该事件，不静默修正。

```json
{"event_id":"<uuid>","date":"2026-12-28","device_id":"phone-01","ts":1798400000,"source":"pinyin","chars":12,"session_seq":41,"scene":"chat"}
```

| 字段 | 说明 |
|---|---|
| `event_id` | UUID，合并去重键 |
| `date` | 本地日期 `YYYY-MM-DD` |
| `device_id` | 与同步目录一致的设备标识 |
| `ts` | Unix 秒时间戳 |
| `source` | `pinyin`、`voice`、`phrase`、`translation`。短语上屏记 `phrase`；提交译文上屏记 `translation` |
| `chars` | 实际上屏文本的字符数（Unicode 码点计数），按日汇总 |
| `session_seq` | 会话序号，每次新起输入会话加一，用于统计会话数 |
| `scene` | 当前场景标识，无匹配时为 `default` |

默认只记字数与来源，不记原文。是否记录原文为可选配置，默认关闭。汇总规则：按日期分别累加 `pinyin`、`voice`、`phrase`、`translation` 四项与总计；多设备按文件分目录累加，不产生写入冲突。重复事件用 `event_id` 去重，重复汇总结果不变。

展示入口：Windows 与 Android 各提供统计面板，读取本机 `devices/<设备ID>/stats/` 并合并已同步的同设备文件；跨设备汇总读取远端已下载的全部 `devices/*/stats/`。

## 6. 场景词库与自定义短语

- 场景文件：`shared/scenes/scene_chat.dict.yaml`、`scene_work.dict.yaml`、`scene_code.dict.yaml`，每个为独立 Rime 词库表，在方案补丁中以开关引用，未启用不加载。
- 自定义短语：`shared/custom_phrase.txt`，格式为 Rime tabledb（`文本<Tab>编码<Tab>权重`），同步后重新部署生效；短语上屏单列统计。
- 场景匹配：
  - Windows：按前台窗口进程名与标题规则匹配，规则写在 `windows/scenes.yaml`（进程名 → 场景）。
  - Android：按前台应用包名匹配，规则写在 `android/scenes.yaml`。Trime 前端需在第二阶段接入前台包名获取；受限时由用户在工具栏手动切换场景，作为兜底。
  - 无命中时默认 `chat` 场景；匹配失败不影响拼音输入主流程。

## 7. Windows 候选自动翻译（第三阶段实现）

- 触发：候选在候选区显示后异步查询，与打字线程隔离，单次超时 300 ms，失败或超时静默跳过，界面不弹错误。
- 数据源顺序：本地 ECDICT SQLite（英汉正向表 + 汉英反向表）优先，未命中才请求用户自备的翻译接口；结果按词条缓存。
- 方向：英文候选显示中文释义，中文候选显示英文译词，目标语言可配置。
- 缓存结构（双端共用）：

```sql
CREATE TABLE IF NOT EXISTS gloss_cache (
  word TEXT NOT NULL,
  target_lang TEXT NOT NULL,
  gloss TEXT NOT NULL,
  source TEXT NOT NULL,   -- local | cloud
  updated_at INTEGER NOT NULL,
  PRIMARY KEY (word, target_lang)
);
```

- 展示位置：候选第二行。横排与竖排候选窗均适用，开关位于 `windows/` 专用补丁。

## 8. 双端改造点清单

| 平台 | 改造点 | 阶段 |
|---|---|---|
| Windows | 不改源码：`%APPDATA%\Rime` 配置部署、场景与短语补丁 | 第一阶段 |
| Windows | Weasel 前端：上屏事件钩子（统计）、候选窗第二行译文渲染与异步翻译、工具栏语音键、托盘统计面板 | 第二、三阶段 |
| Android | 不改源码：`/sdcard/rime` 配置与 `sync_dir`、方案同步 | 第一阶段 |
| Android | Trime 前端：工具栏语音键、sherpa-onnx AAR 接入、上屏统计钩子、统计页面、场景包名匹配与手动切换 | 第二、三阶段 |

## 9. 实施阶段与验收标准

第一阶段在本轮交付：仓库骨架、配置模板、WebDAV 同步工具、部署脚本与单元测试。第二阶段接入 ASR Provider 与双端语音键。第三阶段接入统计钩子与面板、候选翻译、场景自动匹配。每阶段验收见仓库 README 的验证步骤，实际输出记录在交付消息中。
