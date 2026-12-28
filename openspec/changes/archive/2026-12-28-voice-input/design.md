# Design

## Context

见 proposal.md。仓库现有工具均为仅标准库的 Python 脚本（同步、词频），本机 Python 3.11 未安装 sherpa-onnx，Android SDK 存在但无真机连接，豆包凭据未提供。因此本轮交付可运行的接口状态机、Windows 本地 CLI 服务入口与 Android 接口草案，真实识别在模型与凭据就绪后验收。

## Goals / Non-Goals

**Goals:**
- 统一接口与注册表，状态机行为（partial/final/cancel/switch）全部可单元测试。
- 本地 Provider 在依赖或模型缺失时明确报错，空音频不编造文本。
- 豆包 Provider 默认关闭，凭据缺失或未启用时零网络连接；协议未完成前明确报错。

**Non-Goals:**
- 不改 Trime/Weasel 源码，不做真机与真实云端验收。
- 不实现统计钩子（第三阶段），识别结果只通过回调交付。

## Decisions

- 接口落点：`tools/voice/` Python 包，双端共用接口语义；Android 用 Kotlin 接口草案镜像同一状态机，避免状态机在两端各写一份。
- Provider 注册表：按名工厂创建，switch 时先 cancel 旧会话再创建新实例；未知名称报错并列出可用名，不静默回退。
- 本地实现：SenseVoice-Small（非流式整句）为默认，Paraformer 流式为备选；两者经可注入的 engine_factory 解耦，真实 sherpa-onnx 仅作默认工厂，测试用假引擎覆盖状态机。
- 模型校验：start 时检查模型目录文件齐全（sense-voice 需 model.int8.onnx + tokens.txt；paraformer 需 encoder/decoder/joiner/tokens），缺失直接报错；文件本身不入 Git。
- 豆包骨架：enabled 默认 false（可由环境变量 `LUNA_DOUBAO_ENABLED=1` 或构造参数开启），凭据只从 `LUNA_DOUBAO_API_KEY` 或 `LUNA_DOUBAO_APP_ID` + `LUNA_DOUBAO_ACCESS_TOKEN` 读取；通过凭据检查后仍因协议未实现而报错，保证零假成功。
- 备选已放弃：在两端前端各写识别逻辑（重复状态机）；把 Provider 做成配置项驱动的动态加载（现阶段只有两个本地实现加一个云端骨架，注册表足够）。

## Risks / Trade-offs

- [sherpa-onnx Python API 漂移] 默认工厂按当前公开 API 编写，未实测本机安装 → 用 engine_factory 注入隔离，真实安装后先跑 CLI 自检再接入前端。
- [Android 未编译验证] Kotlin 草案无 Gradle 工程 → 只交付接口与接入说明，不宣称可编译。
- [豆包协议未完成] 启用后当前只报错 → 明确报错并保持网络零连接，避免误以为云端可用。

## Migration Plan

1. 合并本分支到 main 并推送，归档变更。
2. 环境就绪后按顺序验收：安装 sherpa-onnx 与 SenseVoice 模型跑 Windows CLI；提供豆包凭据后实现真实流式协议；最后接 Android 前端。
3. 回滚：删除 `tools/voice/` 与 `android/voice/` 即可，第一阶段同步与词频工具不受影响。
