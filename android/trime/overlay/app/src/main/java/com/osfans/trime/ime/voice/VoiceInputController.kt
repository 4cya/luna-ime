package com.osfans.trime.ime.voice

import android.Manifest
import android.annotation.SuppressLint
import android.content.Intent
import android.content.pm.PackageManager
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.widget.Toast
import androidx.core.content.ContextCompat
import androidx.lifecycle.lifecycleScope
import com.osfans.trime.core.data.UserDataManager
import com.osfans.trime.ime.core.TrimeInputMethodService
import ime.luna.voice.SherpaOnnxLocalProvider
import ime.luna.voice.VoiceException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import timber.log.Timber
import java.io.File

/** 本地离线语音输入：VOICE_ASSIST 键切换开始/结束，录音经 sherpa-onnx SenseVoice 识别后上屏。 */
object VoiceInputController {
    private const val CHUNK_SIZE = 1600
    private const val SILENCE_PEAK = 500

    private val modelDir = File(UserDataManager.userDataDir, "voice/sensevoice")
    private val provider by lazy { SherpaOnnxLocalProvider(modelDir) }
    private var recording = false
    private var readerJob: Job? = null

    @SuppressLint("MissingPermission")
    fun toggle(service: TrimeInputMethodService) {
        if (recording) {
            recording = false
            return
        }
        if (ContextCompat.checkSelfPermission(service, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            service.startActivity(
                Intent(service, VoicePermissionActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            )
            return
        }
        try {
            provider.start()
        } catch (e: VoiceException) {
            toast(service, e.message ?: "语音初始化失败")
            return
        }
        val minBuffer = AudioRecord.getMinBufferSize(
            SherpaOnnxLocalProvider.SAMPLE_RATE,
            AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT,
        )
        val record = AudioRecord(
            MediaRecorder.AudioSource.VOICE_RECOGNITION,
            SherpaOnnxLocalProvider.SAMPLE_RATE,
            AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT,
            maxOf(minBuffer, CHUNK_SIZE * 2),
        )
        if (record.state != AudioRecord.STATE_INITIALIZED) {
            record.release()
            provider.cancel()
            toast(service, "麦克风初始化失败")
            return
        }
        record.startRecording()
        recording = true
        toast(service, "语音输入：录音中，再按一次结束")
        readerJob = service.lifecycleScope.launch(Dispatchers.IO) {
            val buffer = ShortArray(CHUNK_SIZE)
            var readFailed = false
            var samples = 0
            var peak = 0
            while (recording) {
                val read = record.read(buffer, 0, buffer.size)
                if (read <= 0) {
                    readFailed = true
                    break
                }
                samples += read
                for (i in 0 until read) {
                    val v = kotlin.math.abs(buffer[i].toInt())
                    if (v > peak) peak = v
                }
                provider.feed(FloatArray(read) { buffer[it] / 32768f })
            }
            record.stop()
            record.release()
            recording = false
            Timber.d("voice: samples=%d peak=%d readFailed=%s", samples, peak, readFailed)
            if (readFailed) {
                provider.cancel()
                withContext(Dispatchers.Main) { toast(service, "录音失败") }
                return@launch
            }
            // 静音送入 SenseVoice 会产生幻觉文本（如“我。”），低于阈值的输入直接丢弃。
            if (peak < SILENCE_PEAK) {
                provider.cancel()
                withContext(Dispatchers.Main) { toast(service, "未识别到内容") }
                return@launch
            }
            val result = try {
                provider.stop()
            } catch (e: Exception) {
                Timber.e(e, "voice recognize failed")
                withContext(Dispatchers.Main) { toast(service, "语音识别失败：${e.message}") }
                return@launch
            }
            Timber.d("voice: result=%s", result?.text)
            if (result == null) {
                withContext(Dispatchers.Main) { toast(service, "未识别到内容") }
                return@launch
            }
            withContext(Dispatchers.Main) { service.commitText(result.text, "voice") }
        }
    }

    private fun toast(service: TrimeInputMethodService, message: String) {
        Toast.makeText(service, message, Toast.LENGTH_SHORT).show()
    }
}
