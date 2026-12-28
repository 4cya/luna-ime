package ime.luna.voice

import com.k2fsa.sherpa.onnx.FeatureConfig
import com.k2fsa.sherpa.onnx.OfflineModelConfig
import com.k2fsa.sherpa.onnx.OfflineRecognizer
import com.k2fsa.sherpa.onnx.OfflineRecognizerConfig
import com.k2fsa.sherpa.onnx.OfflineSenseVoiceModelConfig
import java.io.File

/** Luna 统一 ASR 接口（与 Python 侧 tools/voice/asr.py 状态机一致）。 */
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
 * sherpa-onnx 本地 Provider（SenseVoice 非流式）。
 * 模型目录须包含 model.int8.onnx 与 tokens.txt，缺失时 start 直接抛 VoiceException。
 */
class SherpaOnnxLocalProvider(
    private val modelDir: File,
) : AsrProvider {
    override val supportsHotwords: Boolean = false
    override var running: Boolean = false
        private set

    private var language: String = "zh"
    private var chunks = ArrayList<FloatArray>()
    private var recognizer: OfflineRecognizer? = null

    override fun start(
        language: String,
        hotwords: List<String>,
        onPartial: ((RecognitionResult) -> Unit)?,
        onFinal: ((RecognitionResult) -> Unit)?,
    ) {
        setLanguage(language)
        setHotwords(hotwords)
        requireFile("model.int8.onnx")
        requireFile("tokens.txt")
        chunks = ArrayList()
        running = true
    }

    private fun requireFile(name: String) {
        val file = File(modelDir, name)
        if (!file.isFile) throw VoiceException("语音模型缺失：${file.path}")
    }

    override fun feed(samples: FloatArray) {
        if (running) chunks.add(samples)
    }

    override fun stop(): RecognitionResult? {
        if (!running) return null
        running = false
        val total = chunks.sumOf { it.size }
        val audio = FloatArray(total)
        var offset = 0
        for (chunk in chunks) {
            chunk.copyInto(audio, offset)
            offset += chunk.size
        }
        chunks = ArrayList()
        if (total == 0) return null
        val engine = engine()
        val stream = engine.createStream()
        try {
            stream.acceptWaveform(audio, SAMPLE_RATE)
            engine.decode(stream)
            val text = engine.getResult(stream).text.trim()
            if (text.isEmpty()) return null
            return RecognitionResult(text, "voice")
        } finally {
            stream.release()
        }
    }

    @Synchronized
    private fun engine(): OfflineRecognizer = recognizer ?: createRecognizer().also { recognizer = it }

    /** 提前加载模型，降低第一句识别延迟；缺模型时抛 VoiceException。 */
    @Synchronized
    fun warmup() {
        requireFile("model.int8.onnx")
        requireFile("tokens.txt")
        engine()
    }

    private fun createRecognizer(): OfflineRecognizer {
        val config = OfflineRecognizerConfig(
            featConfig = FeatureConfig(sampleRate = SAMPLE_RATE, featureDim = 80),
            modelConfig = OfflineModelConfig(
                senseVoice = OfflineSenseVoiceModelConfig(
                    model = File(modelDir, "model.int8.onnx").path,
                    language = language,
                    useInverseTextNormalization = true,
                ),
                tokens = File(modelDir, "tokens.txt").path,
                numThreads = 2,
                provider = "cpu",
                debug = false,
            ),
        )
        return OfflineRecognizer(assetManager = null, config = config)
    }

    override fun cancel() {
        running = false
        chunks = ArrayList()
    }

    override fun setLanguage(language: String) {
        this.language = language
    }

    override fun setHotwords(words: List<String>) = Unit

    companion object {
        const val SAMPLE_RATE = 16000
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
