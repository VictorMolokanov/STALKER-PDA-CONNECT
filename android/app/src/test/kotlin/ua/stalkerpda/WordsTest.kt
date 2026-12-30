package ua.stalkerpda

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class WordsTest {
    private val words = Words.parse(mapOf(
        "en" to """{"_name":"English","app.a":"All","app.b":"{0} of {1}","page.x":"no"}""",
        "uk" to """{"_name":"Українська","app.a":"Усе"}""",
        "xx" to "{",
    ))

    @Test
    fun missingIsEnglish() {
        assertEquals("Усе", words.say("uk", "app.a"))
        assertEquals("1 of {1}", words.say("uk", "app.b", 1, "{1}"))
        assertEquals("app.z", words.say("uk", "app.z"))
        assertEquals("page.x", words.say("en", "page.x")) // чужі підписи не завантажуються
        assertEquals(mapOf("en" to "English", "uk" to "Українська"), words.names)
    }

    @Test
    fun languageFollowsSystem() {
        assertEquals("uk", words.pick(null, "uk"))
        assertEquals("en", words.pick(null, "fr"))
        assertEquals("en", words.pick("en", "uk"))
        assertEquals("uk", words.pick("gone", "uk"))
    }

    @Test
    fun realFilesHaveEveryKeyFromCode() {
        val root = generateSequence(File("").absoluteFile) { it.parentFile }.first { File(it, "lang/en.json").isFile }
        val real = Words.parse(File(root, "lang").listFiles()!!.associate { it.nameWithoutExtension to it.readText() })
        val used = File(root, "android/app/src/main/kotlin").walk().filter { it.extension == "kt" }
            .flatMap { Regex("\"(app\\.\\w+)\"").findAll(it.readText()).map { found -> found.groupValues[1] } }.toSet()
        assertTrue(used.size > 50)
        for (language in listOf("uk", "en")) for (key in used) assertTrue(key, real.say(language, key) != key)
    }
}
