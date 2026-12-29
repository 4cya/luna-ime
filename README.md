# luna-ime

基于 RIME + 白霜拼音的自研中文输入法项目。Windows 使用小狼毫 Weasel，Android 使用同文 Trime，共同步一套配置、短语、词库与统计数据。架构与底座选型见 `docs/ARCHITECTURE.md`，开发计划见 `docs/PLAN.md`，冻结基线见 `docs/BASELINE.md`，模块细则见 `docs/DESIGN.md`。

## 目录结构

```text
luna-ime/
  shared/       方案补丁、场景词库、custom_phrase.txt、installation.yaml 模板
  windows/      Weasel 专用补丁
  android/      Trime 专用配置片段（合并进 trime.yaml）
  devices/      按设备分目录：stats/<日期>.jsonl、userdb-export.txt
  tools/        sync.py（WebDAV 双向同步）、userdb.py（词频文本合并）、voice/（统一 ASR 接口与本地 CLI，仅标准库）
  deploy/       windows.ps1、android.sh
  tests/        同步逻辑单元测试
  docs/DESIGN.md
```

## 第一阶段使用方法

前置条件：Windows 已安装小狼毫或 Android 已安装同文 Trime，并完成白霜拼音（rime-frost）部署；WebDAV 服务可用（自建或第三方托管，地址形如 `https://dav.example.com/dav/`）。

### 1. 准备本机配置

复制 `shared/installation.yaml.example` 为 `installation.yaml`，把 `installation_id` 改为本机唯一标识（例如 `win-home`、`phone-01`），`sync_dir` 改为本机同步目录（见设计第 3.4 节）。

### 2. 部署到本机

Windows（先演练，再实际执行）：

```powershell
pwsh -File deploy/windows.ps1 -WhatIf:$true
pwsh -File deploy/windows.ps1
```

脚本把 `shared/` 与 `windows/` 复制到 `%APPDATA%\Rime`，覆盖前先把被覆盖文件备份到 `%APPDATA%\Rime\luna-backup-<时间戳>`。执行后在小狼毫菜单中重新部署。

Android（连接已开启 USB 调试的手机）：

```bash
bash deploy/android.sh
```

脚本用 `adb push` 把 `shared/` 与场景词库推送到 `/sdcard/Documents/rime`（Trime 向导选外部存储同步模式时的用户目录，MuMu 12 实测；旧模式为 `/sdcard/rime`，需改脚本 `REMOTE`），并提示重启 Trime 后重新部署。`android/trime_snippet.yaml` 为片段，需合并进手机上的 `trime.yaml` 对应节点后生效。MuMu 部署与键盘验收细节见 `docs/BASELINE.md` 本机状态段。

### 3. WebDAV 同步

凭据只经环境变量传入，不写入仓库：

```powershell
$env:LUNA_WEBDAV_URL = "https://dav.example.com/dav/"
$env:LUNA_WEBDAV_USER = "your-user"
$env:LUNA_WEBDAV_PASSWORD = "your-app-password"
python tools/sync.py --platform windows --device-id win-home
```

未设置环境变量时脚本直接报错退出。`--dry-run` 只打印计划不执行写入。同步执行前以 PROPFIND 发现远端文件，可拉取另一台设备新增内容；本设备统计双边变化时按 `event_id` 合并回传，其他设备统计只下载不回传。冲突文件生成 `.bak.<时间戳>` 与 `.remote.<时间戳>`，脚本退出码为 3 以提示人工合并。

用户词频库不直接同步：在本机用 `rime_dict_manager` 导出 `*.userdb` 为三列文本后合并，保存为 `devices/<设备ID>/userdb-export.txt` 再同步；恢复端导入合并文本后重新部署。

```powershell
python tools/userdb.py devices/win-home/export-a.txt devices/win-home/export-b.txt --base devices/win-home/userdb-export.txt --out devices/win-home/userdb-export.txt
```

指定 `--base` 时逐条比对基线词条次数，任一降低则以退出码 3 拒绝写出。

### 4. 验证

```powershell
python -I tests/test_sync.py
python -I tests/test_userdb.py
python -I tests/test_voice.py
python -I tests/test_stats.py
pwsh -File deploy/windows.ps1 -TargetRoot "$env:TEMP\LUNA-rime-test" -WhatIf:$true
```

预期：`test_sync.py` 14 项、`test_userdb.py` 7 项、`test_voice.py` 12 项全部通过（输出以 `OK` 结尾，其中真模型用例在模型缺失时自动跳过）；部署演练只打印计划复制的文件清单，不写入真实 `%APPDATA%\Rime`。本机小狼毫 0.18.0 与白霜底座已部署并重新部署成功（`LUNA_WEBDAV_*` 未持久化设置，同步用进程内环境变量执行），真实跨设备拉取按下方步骤在第二台设备验收。

真实环境验收（需 WebDAV 与双端设备）：

1. 在一台设备修改 `shared/custom_phrase.txt` 一条短语并同步，另一台设备拉取后重新部署，输入触发码确认短语上屏。
2. 两台 Windows 同步后 `windows/` 配置一致；跨平台拉取时不覆盖对方的 `windows/` 或 `android/` 目录。
3. 同一文件两端同时修改后同步，预期出现 `.bak` 与 `.remote` 文件且原文件不被静默覆盖。

## 第二阶段：语音输入

统一接口在 `tools/voice/`，前端只依赖接口，不直接调用具体识别库。Windows 本地服务用 sherpa-onnx 离线识别 WAV（SenseVoice-Small 为主，Paraformer 为备选）：

```powershell
pip install sherpa-onnx
python -m tools.voice.cli --wav sample.wav --model-dir models/sensevoice --lang zh
```

输出一行 JSON：`{"text": "...", "source": "voice"}`。模型文件不入 Git，`start` 时校验齐全，缺失直接报错。豆包 Provider 默认关闭，凭据只从环境变量读取（`LUNA_DOUBAO_ENABLED=1` 与 `LUNA_DOUBAO_API_KEY`，或旧版 `LUNA_DOUBAO_APP_ID` + `LUNA_DOUBAO_ACCESS_TOKEN`）；未启用或凭据缺失时零网络连接，协议实现前明确报错。

Android 端以 overlay 方式扩展同文 Trime v3.3.13：`android/trime/overlay/` 覆盖到 Trime 源码副本，`deploy/trime-android.ps1` 完成覆盖、主题空格长按绑定与 AAR 放置并构建 Debug APK。接入细节、模型放置与验收记录见 `android/voice/README.md`。 键盘展示时后台预加载 SenseVoice 模型（MuMu 实测加载约 2.2 s，首句识别无需再等待初始化）；检测到说话后连续约 800 ms 静音自动结束录音并识别，静音输入直接提示“未识别到内容”。

验收状态（2026-12-28）：Windows 侧本机 sherpa-onnx 2.0.4 与 SenseVoice 模型（`models/sensevoice/`，不入 Git）已就绪，官方中文测试音频真实识别输出 `开饭时间早上九点至下午五点`，来源 `voice`。Android 侧在 MuMu 12（x86_64）安装自构建 Trime 调试包，长按空格触发本地语音：权限申请、录音、sherpa-onnx SenseVoice 解码与 `commitText` 上屏全链路已跑通；模拟器麦克风输入为静音，静音门限生效提示“未识别到内容”，真实人声识别需真机验收。豆包流式协议仍未实现。

## 第三阶段（进行中）

### 统计

Android 端 `StatsRecorder` 已接入 Trime `commitText` 与 `onStartInputView`：每次上屏向用户目录 `devices/<installation_id>/stats/<YYYY-MM-DD>.jsonl` 追加事件（`event_id`、`date`、`device_id`、`ts`、`source`、`chars`、`session_seq`、`scene`），语音上屏来源记 `voice`，拼音及其它上屏记 `pinyin`。Trime 外部存储同步会把文件镜像到 `/sdcard/Documents/rime/devices/`，可 `adb pull /sdcard/Documents/rime/devices devices/` 收集后由同步工具上传。

汇总查看（跨设备按 `event_id` 去重，非法行报文件与行号并以退出码 2 拒绝）：

```powershell
python tools/stats.py --root .
python tools/stats.py --root . --date 2026-12-28
```

### 候选译文

白霜方案自带 `en_gloss` Lua 过滤器（OpenCC 中英/英中词表写入候选注释），`shared/rime_frost.custom.yaml` 将 `chinese_english` 默认置为“翻译开”。部署脚本会把该补丁分发到两端；Trime 重新部署后候选注释直接可见（实测输入 `nihao` 首选“你好”附 `(hello how are you)`）。小狼毫侧应用补丁后需在托盘菜单执行“重新部署”。

### 场景切换（手动粗界面）

`shared/lua/luna_scene.lua` 作为 Rime Lua 翻译器读取用户目录 `luna_scene.txt` 决定当前场景（`default`/`chat`/`work`/`code`），按编码前缀匹配 `scenes/scene_<场景>.dict.yaml` 并产出带 `场景:<名称>` 注释的候选；`shared/rime_frost.custom.yaml` 通过 `engine/translators/@after last` 挂载 `lua_translator@*luna_scene`。Trime 端空格键上滑循环切换场景（`LunaScene.cycle` 写状态文件并提示 toast，空格预设键 `LunaScene` 由 `deploy/trime-android.ps1` 写入内置主题）；场景词库改动无需重新部署，Lua 模块改动需重启输入法进程加载。实测：切到 `work` 后输入 `xiangmu` 首选“项目进度”注释 `场景:work`。

### 待完成

场景自动匹配（前台包名/窗口规则）、Windows 语音常驻服务（Rust + sherpa-onnx C API）、豆包流式、统计面板 UI。
