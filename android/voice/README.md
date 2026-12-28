# Android 语音输入（Trime overlay）

基于同文 Trime v3.3.13 源码以 overlay 方式集成，不修改上游仓库：
`android/trime/overlay/` 按 Trime 仓库相对路径存放覆盖文件，`deploy/trime-android.ps1` 负责覆盖、给内置主题的空格键绑定 `VOICE_ASSIST` 长按并构建 Debug APK。

## 覆盖内容

- `ime/luna/voice/AsrProvider.kt`：`AsrProvider` 接口、`ProviderRegistry`、`SherpaOnnxLocalProvider`（sherpa-onnx 2.0.4 AAR，SenseVoice 非流式，`model.int8.onnx` + `tokens.txt`）、`DoubaoProvider`（默认关闭）。
- `com/osfans/trime/ime/voice/VoiceInputController.kt`：`VOICE_ASSIST` 键切换录音；`AudioRecord` 16 kHz 单声道 16-bit 采集送入 Provider，结果经 `service.commitText` 上屏；静音输入（峰值低于 500）直接提示“未识别到内容”，不送入模型。
- `com/osfans/trime/ime/voice/VoicePermissionActivity.kt`：透明页申请 `RECORD_AUDIO` 运行时权限。
- `com/osfans/trime/ime/keyboard/CommonKeyboardActionListener.kt`：`KEYCODE_VOICE_ASSIST` 改为调用 `VoiceInputController.toggle`，替换上游切换到外部语音输入法的行为。
- `AndroidManifest.xml`、`build.gradle.kts`：声明录音权限与权限页，引入 `app/libs/sherpa-onnx-2.0.4.aar`。

## 构建

前置：Trime v3.3.13 源码副本且已执行 `git submodule update --init --recursive`；JDK 17；Android SDK 含 NDK 30.0.16248370、CMake 4.1.2、build-tools 37.0.0；PATH 中有 `python3`。Windows 上 CMake 无法创建符号链接，需在 `app/src/main/jni` 下手工建立联接：`librime/plugins/librime-lua` → `librime-lua`、`librime/plugins/librime-octagram` → `librime-octagram`、`librime/plugins/librime-predict` → `librime-predict`、`librime/plugins/librime-lua/thirdparty` → `librime-lua-deps`。

```powershell
pwsh -File deploy/trime-android.ps1 -TrimeSrc D:\agent\.tmp\trime-src -Abi x86_64
```

脚本在 `app/libs/` 缺失 `sherpa-onnx-2.0.4.aar` 时从 sherpa-onnx v2.0.4 release 下载（遵循 `http_proxy`/`https_proxy`）。产物为 `app/build/outputs/apk/debug/com.osfans.trime-v3.3.13-*-x86_64-debug.apk`。

## 模型放置

SenseVoice 模型（`model.int8.onnx`、`tokens.txt`）放入 Trime 用户数据目录下的 `voice/sensevoice/`。外部存储同步模式把模型放到共享目录 `/sdcard/Documents/rime/voice/sensevoice/`，Trime 部署/同步时镜像到内部 `files/rime/voice/sensevoice/`，Provider 从内部目录读取。

## 验收（MuMu 12，Android 12，x86_64）

1. `adb install -r` 调试包，`ime enable` + `ime set com.osfans.trime.debug/com.osfans.trime.ime.core.TrimeInputMethodService`，完成向导并授权 `/sdcard/Documents/rime`，部署成功（`rime_frost` 构建，3 tasks 0 failure）。
2. 打开 Trime 主界面右上角“测试输入”，长按空格：无录音权限时弹出系统权限对话框；授权后提示“语音输入：录音中，再按一次结束”，再按一次结束。
3. 模拟器麦克风返回静音（`peak=0`）：加入静音门限前 SenseVoice 对静音输出“我。”并上屏；加入门限后提示“未识别到内容”，输入框不变。
4. 解码链路在设备上已验证可用（曾真实产出“我。”并经 `commitText` 上屏）；模拟器无可用人声输入，真实语音识别率与延迟需真机验收。

豆包流式协议保持默认关闭与零假成功，按用户要求暂不测试。
