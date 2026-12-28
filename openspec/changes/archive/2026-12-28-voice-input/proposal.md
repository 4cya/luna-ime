# Proposal

## Why

第二阶段目标是双端语音输入：拼音与语音并存，本地与云端可插拔切换。当前仓库只有第一阶段的同步与词频工具，没有统一 ASR 接口。先落地接口与 Windows 本地可运行服务，再接 Android 前端，避免两端重复实现识别状态机。

## What Changes

- 新增统一 ASR 接口（`tools/voice/`）：开始/停止/取消、部分结果回调、最终结果回调（来源 `voice`）、语言设置、热词注入；Provider 注册与切换不需要重启进程。
- 新增 Windows 本地服务入口：用 sherpa-onnx 离线识别 wav 文件（SenseVoice-Small 为主，Paraformer 流式为备选接口），供 Weasel 前端与命令行共用同一实现。
- 新增豆包云端 Provider 骨架：默认关闭，凭据只从环境变量读取，未显式启用时拒绝建连；启用状态下协议未完成前明确报错，不假装成功。
- 新增 Android 接口草案（Kotlin）与接入说明，不改 Trime 源码、不提交大模型文件。

## Capabilities

### New Capabilities

- `voice-input`: 语音识别行为契约，含接口状态机、Provider 切换、本地/云端可用性判定、隐私边界与错误处理。

### Modified Capabilities

（无既有规范修改；同步与词频规范不变。）

## Impact

- 代码：新增 `tools/voice/`（接口、本地 Provider、云端骨架、CLI 服务入口）、`android/voice/`（Kotlin 草案）、测试 `tests/test_voice.py`。
- 依赖：Python 侧 `sherpa-onnx` 为可选依赖，未安装时本地 Provider 明确报错；模型文件按 SHA-256 校验导入，不入 Git。
- 非目标：不修改 librime 与两端前端源码；不实现统计钩子（第三阶段）；不做真实豆包识别验收（需用户控制台凭据）。
- 验收边界：无 Android 设备时不宣称真机通过；无凭据时不宣称云端通过。
