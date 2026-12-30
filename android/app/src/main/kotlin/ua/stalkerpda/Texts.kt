package ua.stalkerpda

import android.content.Context
import org.json.JSONException
import org.json.JSONObject
import java.io.IOException
import java.util.Locale

/**
 * Підписи апки. Лежать у lang/<мова>.json, спільних із програмою на комп'ютері: щоб додати мову, досить одного файлу.
 * Чого немає в мові, береться з англійської.
 */
class Words(private val tables: Map<String, Map<String, String>>) {
    /** Назви мов ними самими. */
    val names get() = tables.mapValues { it.value["_name"] ?: it.key }

    /** Вибрана мова, інакше мова системи, інакше англійська. */
    fun pick(chosen: String?, system: String) = listOf(chosen, system).firstOrNull { it != null && it in tables } ?: SPARE

    fun say(language: String, key: String, vararg values: Any): String {
        val text = tables[language]?.get(key) ?: tables[SPARE]?.get(key) ?: key
        return PLACE.replace(text) { values.getOrNull(it.groupValues[1].toInt())?.toString().orEmpty() }
    }

    companion object {
        const val SPARE = "en"
        private val PLACE = Regex("\\{(\\d)\\}")

        /** Зіпсований файл однієї мови не заважає решті. */
        fun parse(files: Map<String, String>) = Words(files.mapNotNull { (code, text) ->
            try {
                val data = JSONObject(text)
                code to data.keys().asSequence().filter { it.startsWith("app.") || it == "_name" }.associateWith { data.getString(it) }
            } catch (error: JSONException) {
                null
            }
        }.toMap())

        @Volatile
        private var loaded: Words? = null

        fun of(context: Context): Words = loaded ?: parse(context.assets.list(FOLDER).orEmpty().filter { it.endsWith(".json") }.associate { name ->
            name.removeSuffix(".json") to context.assets.open("$FOLDER/$name").use { String(it.readBytes()) }
        }).also { loaded = it }

        private const val FOLDER = "lang"
    }
}

/** Код мови апки, наприклад uk. */
val Context.language get() = Words.of(this).pick(Prefs(this).language, Locale.getDefault().language)

fun Context.say(key: String, vararg values: Any) = Words.of(this).say(language, key, *values)

/** Пояснення помилки для людини. */
fun Context.explain(error: IOException): String = when ((error as? PcError)?.kind) {
    PcError.Kind.SAID -> error.message.orEmpty()
    PcError.Kind.ANSWER -> say("app.error_answer")
    PcError.Kind.OTHER_PC -> say("app.error_other_pc")
    PcError.Kind.CODE -> say("app.error_code")
    PcError.Kind.FILE -> say("app.error_file")
    PcError.Kind.SPACE -> say("app.error_space")
    PcError.Kind.NOT_PAIRED -> say("app.error_not_paired")
    PcError.Kind.OFFLINE, null -> say("app.error_offline")
}

fun megabytes(bytes: Long): String = String.format(Locale.ROOT, "%.1f", bytes / 1e6)
