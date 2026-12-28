# Android 语音接口草案

`AsrProvider.kt` 与 Python 侧 `tools/voice/asr.py` 共用同一状态机语义。本阶段只交付接口草案，不改 Trime 源码。

接入顺序：

1. 将 sherpa-onnx AAR 加入 Trime 构建，工具栏语音键调用 `ProviderRegistry.switch(...)`。
2. 模型按 manifest 校验（长度 + SHA-256，只校验不自动下载）：`sensevoice` 需 `model.int8.onnx`、`tokens.txt`；`paraformer` 需 `encoder/decoder/joiner.int8.onnx`、`tokens.txt`。缺失时 `start` 抛 `VoiceException`。
3. 录音经 `feed(FloatArray)` 送入，`stop` 的最终结果来源恒为 `voice`；`cancel` 后不再回调。
4. 豆包保持默认关闭，凭据从本机安全存储读取，不进仓库、不随 WebDAV 同步。

真机验收需设备连接后另行执行；当前无设备时不宣称 Android 通过。
