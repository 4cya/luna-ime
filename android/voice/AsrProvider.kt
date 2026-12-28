package ime.luna.voice

/** Luna 统一 ASR 接口（Android 草案，与 Python 侧 tools/voice 状态机一致）。 */
interface AsrProvider {
    val supportsHotwords: Boolean
    val running: Boolean

    fun start(
        language: String = "zh",
        hotwords: List<String> = emptyList(),
        onPartial: ((RecognitionResult) -> Unit)? = null,
        onFinal: ((RecognitionResult) -> Unit)? = null,
    )

    fun feed(samples: FloatArray)
    fun stop(): RecognitionResult?
    fun cancel()
    fun setLanguage(language: String)
    fun setHotwords(words: List<String>)
}

data class RecognitionResult(
    val text: String,
    val source: String = "voice",
)

class VoiceException(message: String) : RuntimeException(message)

/** Provider 注册表：按名创建，switch 先取消旧会话，不要求重启进程。 */
class ProviderRegistry {
    private val factories = mutableMapOf<String, () -> AsrProvider>()
    var current: AsrProvider? = null
        private set
    var currentName: String? = null
        private set

    fun register(name: String, factory: () -> AsrProvider) {
        factories[name] = factory
    }

    fun available(): List<String> = factories.keys.sorted()

    fun create(name: String): AsrProvider {
        val factory = factories[name]
            ?: throw VoiceException("未知 Provider '$name'，可用：${available().joinToString()}（空则无）")
        return factory()
    }

    fun switch(name: String): AsrProvider {
        val next = create(name)
        current?.cancel()
        current = next
        currentName = name
        return next
    }
}

/**
 * sherpa-onnx 本地 Provider 接入点（第二阶段后续接 AAR 后补全）。
 * 模型文件按 manifest 校验（长度 + SHA-256）导入，不解压、不入 Git。
 */
class SherpaOnnxLocalProvider(
    private val modelName: String = "sensevoice",
) : AsrProvider {
    override val supportsHotwords: Boolean = modelName == "paraformer"
    override var running: Boolean = false
        private set

    private var language: String = "zh"
    private var hotwords: List<String> = emptyList()
    private var onFinalCallback: ((RecognitionResult) -> Unit)? = null

    override fun start(
        language: String,
        hotwords: List<String>,
        onPartial: ((RecognitionResult) -> Unit)?,
        onFinal: ((RecognitionResult) -> Unit)?,
    ) {
        setLanguage(language)
        setHotwords(hotwords)
        // TODO(phase2): 初始化 sherpa-onnx AAR + 模型目录校验；缺失时抛 VoiceException。
        throw VoiceException("sherpa-onnx AAR 接入未完成：请先集成运行时并导入模型文件")
    }

    override fun feed(samples: FloatArray) = Unit

    override fun stop(): RecognitionResult? {
        running = false
        return null
    }

    override fun cancel() {
        running = false
    }

    override fun setLanguage(language: String) {
        this.language = language
    }

    override fun setHotwords(words: List<String>) {
        hotwords = words
    }
}

/** 豆包云端 Provider：默认关闭，未启用时拒绝 start 且零网络连接。 */
class DoubaoProvider : AsrProvider {
    override val supportsHotwords: Boolean = true
    override var running: Boolean = false
        private set

    var enabled: Boolean = false
    var apiKey: String? = null
    var appId: String? = null
    var accessToken: String? = null

    override fun start(
        language: String,
        hotwords: List<String>,
        onPartial: ((RecognitionResult) -> Unit)?,
        onFinal: ((RecognitionResult) -> Unit)?,
    ) {
        if (!enabled) {
            throw VoiceException("云端未启用：请显式启用豆包 ASR 后再使用")
        }
        val hasKey = !apiKey.isNullOrBlank()
        val hasLegacy = !appId.isNullOrBlank() && !accessToken.isNullOrBlank()
        if (!hasKey && !hasLegacy) {
            throw VoiceException("缺少豆包凭据：请填写 API Key，或 App ID 与 Access Token")
        }
        throw VoiceException("豆包流式协议尚未实现：未建立任何网络连接")
    }

    override fun feed(samples: FloatArray) = Unit

    override fun stop(): RecognitionResult? {
        running = false
        return null
    }

    override fun cancel() {
        running = false
    }

    override fun setLanguage(language: String) = Unit

    override fun setHotwords(words: List<String>) = Unit
}
