package ua.stalkerpda

import android.content.Context

/** Вибір людини й ключ сполучення. Лежать у внутрішньому сховищі апки й не потрапляють у резервні копії. */
class Prefs(private val context: Context) {
    private val file = context.getSharedPreferences("settings", Context.MODE_PRIVATE)

    var address: String?
        get() = file.getString("address", null)?.takeIf(Pc::isLocal)
        set(value) = put("address", value)

    var chosen: String?
        get() = file.getString("chosen", null)
        set(value) = put("chosen", value)

    /** Вигляд PDA: case або clean. */
    var mode: String
        get() = file.getString("mode", null) ?: "case"
        set(value) = put("mode", value)

    /** Мова апки. null: як у системі. */
    var language: String?
        get() = file.getString("language", null)
        set(value) = put("language", value)

    var spoilersAccepted: Boolean
        get() = file.getBoolean("spoilers", false)
        set(value) = file.edit().putBoolean("spoilers", value).apply()

    var key: Key?
        get() {
            val id = file.getString("phone", null) ?: return null
            return Key(id, Crypto.unhex(file.getString("key", null) ?: return null))
        }
        set(value) = file.edit().putString("phone", value?.id).putString("key", value?.key?.let(Crypto::hex)).apply()

    val pc get() = address?.let { Pc(it, key, context.language) }

    private fun put(name: String, value: String?) = file.edit().putString(name, value).apply()
}
