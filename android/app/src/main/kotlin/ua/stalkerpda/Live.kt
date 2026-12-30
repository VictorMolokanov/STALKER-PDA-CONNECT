package ua.stalkerpda

import org.json.JSONException
import org.json.JSONObject
import java.io.BufferedReader
import java.io.IOException
import java.net.HttpURLConnection

/** Збирає стан гри з потоку подій і пам'ятає останній, отриманий наживо. */
class Snapshot(private val install: String) {
    private var data = JSONObject()

    /** Приймає повідомлення. false означає, що комп'ютер працює з іншою грою. */
    fun accept(message: JSONObject, first: Boolean): Boolean {
        if (first) data = JSONObject()
        for (key in message.keys()) data.put(key, message.get(key))
        return ours()
    }

    /** Стан, вартий збереження: дані живої гри або хоча б файлу збереження. */
    fun worthKeeping(hasOlder: Boolean): JSONObject? {
        val source = data.optJSONObject("status")?.optString("source")
        val worth = source == "live" || source == "wait" || source == "save" && !hasOlder
        return data.takeIf { worth && ours() }
    }

    private fun ours() = data.optString("install") == install
}

/** Читає потік подій комп'ютера у власному потоці й сам відновлює зв'язок. */
class Live(
    private val pc: Pc,
    private val store: Store,
    private val install: String,
    private val screen: Triple<Int, Int, Float>,
    private val onData: (String, Boolean) -> Unit,
    private val onLink: (Boolean) -> Unit,
) {
    @Volatile
    private var active = true

    @Volatile
    private var link: HttpURLConnection? = null
    private val thread = Thread({ work() }, "live")

    fun start() = thread.start()

    fun stop() {
        active = false
        // disconnect() чекає на мережу, тому не з головного потоку.
        link?.let { Thread { it.disconnect() }.start() }
        thread.interrupt()
    }

    private fun work() {
        while (active) {
            val snapshot = Snapshot(install)
            try {
                val (width, height, density) = screen
                val open = pc.events(width, height, density)
                link = open
                open.inputStream.bufferedReader().use { listen(it, snapshot) }
            } catch (error: IOException) {
                // Зв'язку немає: пробуємо знову за дві секунди.
            } catch (error: JSONException) {
                // Те саме для зіпсованого повідомлення.
            } finally {
                link?.disconnect()
            }
            if (!active) return
            onLink(false)
            try {
                Thread.sleep(2000)
            } catch (error: InterruptedException) {
                return
            }
        }
    }

    private fun listen(reader: BufferedReader, snapshot: Snapshot) {
        var first = true
        var kept = 0L
        var event = ""
        try {
            while (active) {
                val line = reader.readLine() ?: return
                when {
                    line.isEmpty() -> event = ""
                    line.startsWith("event: ") -> event = line.substring(7)
                    line.startsWith("data: ") && event.isEmpty() -> {
                        // Далі йде лише розібране: сирий рядок із мережі став би кодом сторінки.
                        val message = JSONObject(line.substring(6))
                        if (!snapshot.accept(message, first)) return
                        if (!active) return
                        onData(message.toString(), first)
                        if (first) onLink(true)
                        first = false
                        val now = System.currentTimeMillis()
                        if (now - kept > KEEP_EVERY && keep(snapshot, now)) kept = now
                    }
                }
            }
        } finally {
            if (!first) keep(snapshot, System.currentTimeMillis())
        }
    }

    private fun keep(snapshot: Snapshot, now: Long): Boolean {
        val data = snapshot.worthKeeping(store.state(install) != null) ?: return false
        return try {
            store.saveState(install, now, data)
            true
        } catch (error: IOException) {
            false
        }
    }

    private companion object {
        const val KEEP_EVERY = 15000L
    }
}
