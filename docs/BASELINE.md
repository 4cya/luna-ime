# 基线冻结（2026-12-28 核对）

第一阶段底座版本锁定如下。升级须单独提交并用固定语料回归对比，下降则回退。

| 组件 | 冻结版本 | 发布日期 | 说明 |
|---|---|---|---|
| 小狼毫 Weasel | 0.18.0 | 2026-12-18 | Windows 前端，`%APPDATA%\Rime` |
| 同文 Trime | v3.3.13 | 2026-11-01 | Android 前端；外部存储同步模式用户目录 `/sdcard/Documents/rime`，旧模式为 `/sdcard/rime` |
| librime | 1.18.0（Weasel 0.18.0 内置）；上游最新 1.19.0 | 2026-12-19 | 双端共用拼音引擎，BSD-3-Clause |
| 白霜拼音 rime-frost | nightly bd804bd6bc95（2026-12-27）；上游稳定标签 1.0.6（2026-11-23）未部署 | 2026-12-27（nightly 提交日） | 默认词库底座，GPL-3.0；部署源为 master 当前提交 |

| 雾凇拼音 rime-ice | 滚动发布（nightly 以 2024-05-21 发布条目为准） | — | 备选词库，GPL-3.0；启用时记录当次拉取提交 |
| sherpa-onnx | 2.0.4（Python 包 sherpa-onnx / sherpa-onnx-core） | 本机安装（2026-12-28） | 本地 ASR 运行时，Apache-2.0；SenseVoice 模型位于 `models/sensevoice/`（不入 Git） |

默认分支最新提交（仅作漂移监测，不自动升级）：

| 仓库 | 分支 | 提交（前12位） | 日期 |
|---|---|---|---|
| rime/weasel | master | 3c7b5a5fbd08 | 2026-12-24 |
| osfans/trime | develop | ff80cc053dc8 | 2026-12-27 |
| gaboolic/rime-frost | master（nightly） | bd804bd6bc95 | 2026-12-27 |
| iDvel/rime-ice | main | 1b6b7d8f0288 | 2026-12-23 |

本机状态（2026-12-28 查）：小狼毫 0.18.0 已安装，数据目录 `%APPDATA%\Rime` 正常（内置 rime 1.18.0）；第一阶段配置已部署（`custom_phrase.txt`、`scenes/` 三表、`weasel.custom.yaml`），备份位于 `luna-backup-20261228104240`，`installation.yaml` 未覆盖。白霜底座已部署并设为默认首选方案（`default.custom.yaml` 中 `rime_frost` 第一位，朙月拼音保留第二位）：部署源为 rime-frost master `bd804bd6bc95`（nightly），备份位于 `luna-backup-frost-20261228105237`，本机 `custom_phrase.txt`、`installation.yaml`、`installation_id` 均未覆盖；`WeaselDeployer.exe /deploy` 成功，`build/default.yaml` 首项为 `rime_frost`，白霜主表/辅码表/英文表/拆字表产物齐全（`rime_frost.table.bin` 等）。`LUNA_WEBDAV_*` 环境变量未设置（同步用进程内环境变量执行，凭据不落盘），真实双向同步已通过 Koofr 验证（7 文件上传、二次 dry-run 全 skip），跨设备拉取待第二台设备验收。第二阶段真实识别已验收：本机 sherpa-onnx 2.0.4 与 SenseVoice 模型（`models/sensevoice/`，不入 Git）就绪，官方中文测试音频经 `python -m tools.voice.cli` 输出 `开饭时间早上九点至下午五点`（来源 `voice`）；豆包流式协议与 Android 语音接入仍未完成。

MuMu 模拟器验收（2026-12-28）：MuMu Player 12，Android 12，x86_64，1080x1920，adb 端口 5555（`adb connect 127.0.0.1:5555`）。Trime v3.3.13 x86_64 包已安装启用并设为默认输入法；首次向导选外部存储同步模式，授权目录为预建的 `/sdcard/Documents/rime`（DocumentsUI 向导内新建目录的文本输入无法写入，需先用 adb 建目录再在选择器中选中授权）。已推送白霜全套文件与 Luna `custom_phrase.txt`、三场景表；Trime 自动生成的 `default.custom.yaml` 会覆盖方案列表，须改写为 `rime_frost` 首选、`luna_pinyin` 次选后再触发部署，日志确认 6 方案构建成功，`build/default.yaml` 首项为 `rime_frost`，`rime_frost.table.bin` 约 63.7 MB。键盘验收须点击虚拟键盘按键：`input text` 与 `input keyevent` 绕过拼音组合，直接在编辑框写字；逐键点击验证 `nihao` 首选“你好”、`shiliyouxiang` 首选“示例邮箱”并上屏成功。

Android 语音接入验收（2026-12-28）：本机 Trime 源码副本 `D:\agent\.tmp\trime-src`（v3.3.13，子模块齐全）叠加 `android/trime/overlay/`，sherpa-onnx 2.0.4 AAR（`app/libs/sherpa-onnx-2.0.4.aar`，含 x86_64 `libsherpa-onnx-jni.so`、`libonnxruntime.so` 等）随 Debug APK 打包，产物 32 MB。`qwerty0` 等宽度 30 的空格键原本无长按语音，由构建脚本在内置 `trime.yaml` 中统一绑定 `long_click: VOICE_ASSIST`（设备 `files/shared/trime.yaml` 出现 7 处）。`shared/default.custom.yaml` 将方案列表收敛为仅 `rime_frost`，消除 `luna_pinyin` 无效方案导致的部署失败（3 tasks 0 failure）。MuMu 12 模拟器验收：`com.osfans.trime.debug` 安装并设为默认输入法，SenseVoice 模型经 `/sdcard/Documents/rime/voice/sensevoice/` 镜像到 `files/rime/voice/sensevoice/`；长按空格触发权限弹窗并授权，录音提示正常，结束录音后设备端 SenseVoice 解码出文本并经 `commitText` 上屏（模拟器麦克风为静音时输出幻觉“我。”）；加入静音门限（int16 峰值 < 500 判静音）后同一操作提示“未识别到内容”，输入框不变。模拟器无可用人声源，真实语音识别需真机验收；`force-stop` 后系统默认输入法会回落到搜狗，测试时需重新 `ime set`。

第三阶段首轮验收（2026-12-28）：Trime 调试包新增 `StatsRecorder` 与 `TrimeInputMethodService.commitText(text, source)` 钩子，测试输入中拼音上屏“你”后用户目录生成 `devices/<installation_id>/stats/2026-12-28.jsonl`（source=pinyin、chars=1、session_seq=1）。`shared/rime_frost.custom.yaml` 将 `chinese_english` 默认值置为“翻译开”，Trime 重新部署后 `build/rime_frost.schema.yaml` 出现 `reset: 1`，输入 `nihao` 首选“你好”候选注释显示 `(hello how are you)`。小狼毫侧补丁已写入 `%APPDATA%\Rime\rime_frost.custom.yaml`，因本机 WeaselServer 以管理员运行、非提权部署请求未触发重建，需在托盘菜单执行一次“重新部署”。

语音体验优化（2026-12-28）：`onStartInputView` 触发 `VoiceInputController.preload`，`SherpaOnnxLocalProvider.warmup()` 在单线程后台完成模型加载，模拟器日志 `voice: preloaded in 2216 ms`；录音循环加入能量端点（检测到 ≥500 峰值后连续 8 个 100 ms 块静音自动结束），模拟器静音时峰值 0 不触发自动结束，手动再按一次后立即提示“未识别到内容”（预加载后不再重复加载模型）。

场景切换验收（2026-12-29）：`shared/lua/luna_scene.lua` 以函数式 Lua 翻译器挂载到 `rime_frost`（`engine/translators/@after last: lua_translator@*luna_scene`），Trime 主题空格上滑 `swipe_up: LunaScene` 循环写 `luna_scene.txt`（默认→chat→work→code）。MuMu 实测连续两次上滑后 `luna_scene.txt=work`，输入 `xiangmu` 首选“项目进度”并带注释 `场景:work`。踩坑记录：Trime 的 librime-lua 模块在进程内缓存，修改 Lua 后需重新部署同步到内部目录并重启输入法进程；`rime_api` 用户目录为内部 `files/rime`。Lua 调试期间 `luna_scene` 组件对每个按键耗时约 0.1 ms，无性能问题；`en_gloss` 候选译文首次加载词典耗时约 555 ms（模拟器首次、后续缓存）。

Windows 设置界面（2026-12-29）：新增 `tools/windows_ui.py`（Tkinter，8 个标签页），纯逻辑抽为无 Tk 函数并由 `tests/test_windows_ui.py` 18 项覆盖；实例化窗口冒烟加载 36 套配色、1 条短语、1 条场景词条通过，实际启动标题为“Luna 输入法设置（Windows）”。修复 `parse_schema_list` 对内联 `{schema: x}` 写法漏解析、`format_scene_entries` 对 CRLF 词库头识别失败、`chinese_english_enabled` 跨开关误读 reset 值；保存操作改为只写仓库文件，由“部署配置”统一复制。`deploy/windows.ps1` 不再把 `windows/*.example` 去后缀部署（此前会覆盖本机 `weasel.custom.yaml`），实测临时目标目录不含该文件。

Windows 界面改版（2026-12-29）：`tools/windows_ui.py` 由标签页改为左侧固定深色导航（`#13232B`，月牙标识、Georgia 品牌名、设置/运行分组、激活金色指示条、底部状态灯）+ 浅色内容区（纸白 `#F3F6F6`、白面板、青绿强调色 `#256E65`），`ttk clam` 统一样式。逐页截图检查修正：概览行改纵向排列修复分隔线只覆盖数值列、方案页压缩列表与表格高度避免按钮溢出、统计表按列宽分配显示全部来源、场景/短语输入框缩短、日志改等宽字体面板。功能逻辑与 18 项纯逻辑测试保持不变。

Windows 独立安装包（2026-12-29）：Weasel 0.18.0 源码（`D:\agent\.tmp\weasel-src`）在 MSVC 14.44 + librime 1.19.0 预编译库下编译成功（Boost 1.84 静态库 x64/x32 自本地源码 b2 构建；ATL 头文件与 `atls.lib` 从 VS 官方 vsman 的 ATL 组件包提取到临时目录，`afxres.h` 以 `winres.h` 垫片替代；`render.js` 在 `cscript` 关联异常时改为手动渲染 `weasel.props`）。`RimeWithWeasel/RimeWithWeasel.cpp` 接入 `windows/weasel/LunaStats.h`：`AddSession` 调用 `luna::NewSession()`，`_Respond` 提交分支调用 `luna::RecordCommit(commit.text)`；头文件用独立 C++ 测试程序验证输出 `devices/test-dev-1/stats/2026-12-29.jsonl`，经 `tools/stats.py` 汇总为拼音 7 字、1 会话、1 设备。沙箱模拟全新安装（`%APPDATA%` 指向沙箱 Rime、临时改 `HKCU\Rime\Weasel\RimeUserDir` 后已恢复）：`WeaselServer` 首次启动完成 4 个方案部署（0 失败），`build/default.yaml` 方案列表仅 `rime_frost`，`build/rime_frost.schema.yaml` 含 `chinese_english reset: 1` 与 `lua_translator@*luna_scene`；`WeaselDeployer.exe /deploy` 需服务器先运行，实测同版本二进制下约 45 秒内退出。NSIS 3.10 便携版打包出 `dist/Luna-0.1.0-win-x64-setup.exe`（52,680,053 字节，291 个文件），PyInstaller 打包的 `Luna设置.exe` 以沙箱 `%APPDATA%` 启动标题为“Luna 输入法设置（Windows）”。安装包需管理员权限，本机未执行覆盖安装；Windows 语音常驻服务、场景自动匹配与 Android arm64 正式包仍未完成。
