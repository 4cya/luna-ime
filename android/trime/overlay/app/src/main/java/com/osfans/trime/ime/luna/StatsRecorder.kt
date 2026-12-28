package com.osfans.trime.ime.luna

import com.osfans.trime.core.data.UserDataManager
import timber.log.Timber
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID
import java.util.concurrent.Executors

/** 上屏统计：事件写入用户目录 devices/<device_id>/stats/<date>.jsonl，字段与 tools/stats.py 校验规则一致。 */
object StatsRecorder {
    private val executor = Executors.newSingleThreadExecutor()
    private val dateFormat = SimpleDateFormat("yyyy-MM-dd", Locale.US)
    private var sessionDate = ""
    private var sessionSeq = 0
    private var cachedDeviceId: String? = null

    fun newSession() {
        val today = dateFormat.format(Date())
        if (today != sessionDate) {
            sessionDate = today
            sessionSeq = 0
        }
        sessionSeq += 1
    }

    fun record(text: String, source: String) {
        if (text.isEmpty()) return
        val chars = text.codePointCount(0, text.length)
        val date = dateFormat.format(Date())
        val seconds = System.currentTimeMillis() / 1000
        val seq = if (sessionDate == date) sessionSeq else 0
        executor.execute {
            try {
                val id = deviceId()
                val file = File(UserDataManager.userDataDir, "devices/$id/stats/$date.jsonl")
                file.parentFile?.mkdirs()
                val event = "{\"event_id\":\"${UUID.randomUUID()}\",\"date\":\"$date\",\"device_id\":\"$id\"," +
                    "\"ts\":$seconds,\"source\":\"$source\",\"chars\":$chars,\"session_seq\":$seq,\"scene\":\"default\"}"
                file.appendText(event + "\n")
            } catch (e: Exception) {
                Timber.w(e, "luna stats write failed")
            }
        }
    }

    private fun deviceId(): String {
        cachedDeviceId?.let { return it }
        val file = File(UserDataManager.userDataDir, "installation.yaml")
        val id = Regex("installation_id:\\s*\"?([^\"\\s]+)")
            .find(file.readText())
            ?.groupValues
            ?.get(1)
            ?: "android-unknown"
        cachedDeviceId = id
        return id
    }
}
