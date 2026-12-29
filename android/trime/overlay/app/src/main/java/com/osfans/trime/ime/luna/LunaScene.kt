package com.osfans.trime.ime.luna

import android.widget.Toast
import com.osfans.trime.core.data.UserDataManager
import com.osfans.trime.ime.core.TrimeInputMethodService
import java.io.File

/** 场景手动切换：轮换 luna_scene.txt，由 Lua 翻译器 luna_scene 读取并加载对应场景词表。 */
object LunaScene {
    private val SCENES = listOf("default", "chat", "work", "code")
    private val file get() = File(UserDataManager.userDataDir, "luna_scene.txt")

    fun current(): String {
        val text = file.takeIf { it.isFile }?.readText()?.trim() ?: ""
        return if (text in SCENES) text else "default"
    }

    fun cycle(service: TrimeInputMethodService) {
        val next = SCENES[(SCENES.indexOf(current()) + 1) % SCENES.size]
        file.writeText(next)
        Toast.makeText(service, "场景：$next", Toast.LENGTH_SHORT).show()
    }
}
