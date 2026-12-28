# voice-input Specification

## Purpose
定义语音输入的统一行为契约：接口状态机、Provider 注册与切换、本地与云端可用性判定、隐私边界，保证前端只依赖接口、识别来源可追溯、云端默认不发送音频。

## Requirements

### Requirement: 统一 ASR 接口状态机

每个 Provider SHALL 提供 start、stop、cancel 与语言、热词设置；识别中 SHALL 通过部分结果回调报告中间文本，结束时 SHALL 通过最终结果回调报告文本且来源标记为 `voice`；cancel 后 MUST NOT 再触发最终结果回调。

#### Scenario: 完整识别一次

- **WHEN** 调用 start 后喂入音频并 stop
- **THEN** 依次收到部分结果（可为空次数）与恰好一次最终结果，最终结果来源为 `voice`

#### Scenario: 取消后不上屏

- **WHEN** 识别中调用 cancel
- **THEN** 不再收到最终结果回调，识别会话结束

### Requirement: Provider 注册与切换

Provider SHALL 按注册表按名取得，切换当前 Provider MUST NOT 要求重启进程；未注册的名称 SHALL 报错并列出可用名称，不静默回退到其他 Provider。

#### Scenario: 运行时切换 Provider

- **WHEN** 会话进行中请求切换到另一已注册 Provider
- **THEN** 后续识别由新 Provider 执行，旧 Provider 会话被取消

#### Scenario: 未注册名称报错

- **WHEN** 请求未注册的 Provider 名称
- **THEN** 报错指出该名称未知且列出已注册名称

### Requirement: 本地 Provider 可用性判定

本地 Provider 依赖缺失或模型文件缺失、校验不符时 SHALL 在 start 时明确报错并指出原因，MUST NOT 返回空文本冒充识别成功。

#### Scenario: 未安装本地运行时

- **WHEN** sherpa-onnx 未安装且调用本地 Provider 的 start
- **THEN** 报错说明运行时缺失及安装方式，不产生识别结果

#### Scenario: 模型文件缺失

- **WHEN** 模型目录不存在所需模型文件
- **THEN** 报错指出缺失文件，不产生识别结果

### Requirement: 云端默认关闭

云端（豆包）Provider SHALL 默认处于关闭状态；未显式启用时 start MUST 拒绝并报错，MUST NOT 建立网络连接、MUST NOT 发送音频。启用时凭据 SHALL 只从环境变量读取，缺失任一凭据 MUST 在建连前报错。

#### Scenario: 未启用时拒绝

- **WHEN** 豆包 Provider 未启用且调用 start
- **THEN** 报错说明云端未启用，网络连接次数为零

#### Scenario: 启用但凭据缺失

- **WHEN** 豆包 Provider 已启用但任一凭据环境变量未设置
- **THEN** 在建连前报错指出缺失的环境变量名，不发送任何音频

### Requirement: 热词注入

start 与 setHotwords SHALL 保存热词到当前会话；支持热词的 Provider SHALL 在请求中携带热词，不支持的 Provider SHALL 跳过并记录跳过原因，MUST NOT 报错中止识别。

#### Scenario: 不支持热词的本地 Provider

- **WHEN** 向 SenseVoice Provider 注入热词并识别
- **THEN** 识别正常完成，记录中标记热词被跳过

### Requirement: 空音频不产生结果

喂入为空或仅静音且无语音片段的音频时，Provider SHALL 以空最终结果或无回调结束，MUST NOT 编造文本上屏。

#### Scenario: 空音频结束

- **WHEN** stop 时音频为空
- **THEN** 最终结果为空文本，前端不上屏
