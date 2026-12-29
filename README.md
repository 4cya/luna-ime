# luna-ime

基于 RIME + 白霜拼音的自研中文输入法项目。Windows 使用小狼毫 Weasel，Android 使用同文 Trime，共同步一套配置、短语、词库与统计数据。架构与底座选型见 `docs/ARCHITECTURE.md`，开发计划见 `docs/PLAN.md`，冻结基线见 `docs/BASELINE.md`，模块细则见 `docs/DESIGN.md`。

## 目录结构

```text
luna-ime/
  shared/       方案补丁、场景词库、custom_phrase.txt、installation.yaml 模板
  windows/      Weasel 专用补丁
  android/      Trime 专用配置片段（合并进 trime.yaml）
  devices/      按设备分目录：stats/<日期>.jsonl、userdb-export.txt
  tools/        sync.py（WebDAV 同步）、userdb.py（词频合并）、stats.py（统计汇总）、voice/（ASR 接口与 CLI）、windows_ui.py（Windows 设置界面）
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
python -I tests/test_windows_ui.py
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

## Windows 设置界面（Tkinter）

```powershell
python tools/windows_ui.py
```

仅用标准库（tkinter），深色左侧导航（Luna 月牙标识、设置/运行两组入口）+ 浅色内容区的现代简约布局；顶部右侧固定「部署到小狼毫」「重新部署」，侧栏底部显示运行状态。8 个页面：

- 概览：环境键值表（仓库/Rime 目录、WeaselDeployer、方案文件、场景状态、WebDAV、本地语音模型）与刷新/打开目录
- 外观：配色方案（读取本机 36 套预设并预览）、字体/字号、横排候选、内嵌预编辑，保存到 `windows/weasel.custom.yaml`（本机生成，已加入 `.gitignore`，不再由 `deploy/windows.ps1` 用模板覆盖）
- 方案与短语：启用方案顺序、`chinese_english` 译文开关、自定义短语增删改
- 场景：切换 `luna_scene.txt`、编辑 `shared/scenes/*.dict.yaml`
- 统计：按日与按来源汇总 `devices/*/stats/*.jsonl`
- 同步：输入 WebDAV 地址/用户/密码与设备 ID，后台调用 `tools/sync.py`（支持 dry-run，凭据只传子进程不落盘）
- 语音：选择 WAV 调用 `tools/voice/cli.py` 的 SenseVoice 识别
- 日志：操作与后台任务输出

外观/方案/短语/场景保存到仓库文件；点击「部署到小狼毫」执行 `deploy/windows.ps1`，点击「重新部署」调用 `WeaselDeployer.exe /deploy`（受本机权限影响时按提示在托盘菜单手动执行）。

## Windows 独立安装包

产物：`dist/Luna-0.1.0-win-x64-setup.exe`（约 51 MB，NSIS，基于 Weasel 0.18.0 源码 + librime 1.19.0 构建）。仓库内相关源码为 `windows/weasel/LunaStats.h`（Weasel 上屏统计钩子）与 `windows/installer/luna.nsi`（NSIS 安装脚本）；Weasel 二进制由上游 0.18.0 源码叠加该钩子后编译，白霜文件取自本机已部署的 `%APPDATA%\Rime`。

安装内容与行为：

- 程序目录默认 `C:\Program Files\Rime\weasel-0.18.0`：x64 与 Win32 两套 `WeaselServer.exe`、`WeaselDeployer.exe`、`weaselx64.dll`、`weasel.dll`、`rime.dll`、`WeaselSetup.exe`、`Luna设置.exe`（PyInstaller 打包的设置界面）与基础 `data\`。
- 用户目录 `%APPDATA%\Rime`：白霜拼音方案与词库（`cn_dicts`、`cn_dicts_cell`、`en_dicts`、`lua`、`opencc`、`zh-moqi.gram`）、Luna 补丁（`default.custom.yaml`、`rime_frost.custom.yaml`、`custom_phrase.txt`、`scenes/`、`lua/luna_scene.lua`、`weasel.custom.yaml`）以及工作副本（`shared/`、`deploy/`、`tools/`、`windows/`），设置界面安装形态下以 `%APPDATA%\Rime` 为根目录。
- 安装流程：复制文件 → `WeaselSetup.exe /s` 注册 TSF → 启动 `WeaselServer.exe` 并在后台完成首次白霜部署 → `WeaselDeployer.exe /deploy` 应用 Luna 补丁。安装完成后托盘出现小狼毫/Weasel 图标，输入法列表中出现“小狼毫”；开始菜单“Luna 输入法”下有“Luna 设置”“重新部署”“用户配置文件夹”“卸载”。
- 上屏统计：`WeaselServer` 在每次候选上屏时向 `%APPDATA%\Rime\devices\<installation_id>\stats\<YYYY-MM-DD>.jsonl` 追加 `source=pinyin` 事件，字段与 `tools/stats.py` 一致；`installation_id` 取自 Rime 的 `installation.yaml`。
- 卸载：开始菜单“卸载”调用 `WeaselSetup.exe /u` 注销 TSF 并删除程序目录与注册表项；`%APPDATA%\Rime` 下的用户配置、词库与统计保留，需手动删除。

安装包确认事项：安装程序需要管理员权限（写 `Program Files` 与注册 TSF）；重装或升级时直接覆盖 `%APPDATA%\Rime` 下的同名 Luna 配置，不保留旧文件备份；Windows 语音常驻服务尚未包含在安装包中，设置界面“语音”页仍为 WAV 文件识别入口。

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

场景自动匹配（前台包名/窗口规则）、Windows 语音常驻服务（Rust + sherpa-onnx C API）、豆包流式、Android 统计/设置界面；Windows 上屏统计钩子已编入 Weasel 安装包，安装后需做一次实际上屏验收。
