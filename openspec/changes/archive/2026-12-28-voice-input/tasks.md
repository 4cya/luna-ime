# Tasks

## 1. 统一接口与状态机

- [x] 1.1 实现 `tools/voice/asr.py` 接口与注册表，验证 `test_voice.py` 状态机用例通过
- [x] 1.2 实现本地 Provider 可用性判定（运行时/模型缺失报错），验证缺失用例通过
- [x] 1.3 实现豆包 Provider 默认关闭与凭据检查，验证零网络连接用例通过

## 2. Windows 本地服务与 Android 草案

- [x] 2.1 实现 `tools/voice/cli.py` 离线 WAV 识别入口，验证 `--help` 可运行且输出 JSON 契约
- [x] 2.2 编写 `android/voice/AsrProvider.kt` 接口草案与接入说明，验证文件存在且不改 Trime 源码

## 3. 验证与文档

- [x] 3.1 全量运行 `test_sync.py`、`test_userdb.py`、`test_voice.py`，验证全部 OK
- [x] 3.2 更新 README 第二阶段说明，验证命令与实际入口一致
- [x] 3.3 OpenSpec 严格校验通过后归档并推送，验证远程 main 更新

## Workflow follow-up

- 安装 sherpa-onnx 与 SenseVoice 模型后跑 Windows CLI 真实识别验收。
- 提供豆包凭据后实现真实流式协议并验收云端路径。
- 连接 Android 设备后接 Trime 工具栏语音键并做真机验收。
