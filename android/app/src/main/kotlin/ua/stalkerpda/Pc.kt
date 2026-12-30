package ua.stalkerpda

import org.json.JSONException
import org.json.JSONObject
import java.io.IOException
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.Proxy
import java.net.URL

/** Чому не вийшло. Пояснення від самого комп'ютера лежить у [message]. */
class PcError(val kind: Kind, message: String = "") : IOException(message) {
    enum class Kind { OFFLINE, ANSWER, OTHER_PC, CODE, FILE, SPACE, NOT_PAIRED, SAID }
}

/** Ключ, який телефон отримав під час сполучення. */
class Key(val id: String, val key: ByteArray)

/** Клієнт на комп'ютері. [address] завжди локальна, тому нешифрований http не виходить за межі дому. */
class Pc(val address: String, private val key: Key? = null, private val language: String = "") {
    init {
        require(isLocal(address))
    }

    val paired get() = key != null

    fun info(timeout: Int = 3000): JSONObject {
        val data = json(read(connect("/app/info", timeout)))
        if (data.optString("app") != "stalker-pda") throw PcError(PcError.Kind.ANSWER)
        return data
    }

    /** Перелік файлів. Якщо телефон сполучено, відповідь має бути підписана нашим ключем. */
    fun manifest(): JSONObject {
        val nonce = Crypto.nonce()
        val link = connect("/app/manifest")
        if (key != null) {
            link.setRequestProperty("X-Pda-Id", key.id)
            link.setRequestProperty("X-Pda-Nonce", nonce)
        }
        return json(read(link, nonce.takeIf { key != null }))
    }

    /** Файл за адресою з переліку. Закрити має той, хто читає. */
    fun open(path: String): InputStream {
        val link = connect(path)
        return attempt {
            if (link.responseCode != 200) throw PcError(PcError.Kind.ANSWER)
            link.inputStream
        }
    }

    /** Потік подій: перше повідомлення містить увесь стан, далі лише зміни. */
    fun events(width: Int, height: Int, density: Float): HttpURLConnection =
        connect("/events?w=$width&h=$height&d=$density", 10000)

    fun command(path: String, data: JSONObject = JSONObject()): JSONObject {
        val key = key ?: throw PcError(PcError.Kind.NOT_PAIRED)
        val nonce = json(read(connect("/app/nonce"))).optString("nonce")
        val body = data.toString().toByteArray()
        val link = connect(path, 20000)
        link.setRequestProperty("X-Pda-Id", key.id)
        link.setRequestProperty("X-Pda-Nonce", nonce)
        link.setRequestProperty("X-Pda-Sign", Crypto.mac(key.key, "command", nonce, path, Crypto.digest(body)))
        return json(read(link, nonce, body))
    }

    fun pair(code: String, name: String): Key {
        val secret = Crypto.secret()
        val a = Crypto.public(code, secret)
        val first = json(read(connect("/app/pair"), body = JSONObject().put("a", a.toString(16)).put("name", name).toString().toByteArray()))
        val shared = try {
            val b = first.getString("b").toBigInteger(16)
            Crypto.sharedKey(b, secret, a, b)
        } catch (error: RuntimeException) {
            throw PcError(PcError.Kind.ANSWER)
        } catch (error: JSONException) {
            throw PcError(PcError.Kind.ANSWER)
        }
        val proof = JSONObject().put("session", first.optString("session")).put("proof", Crypto.mac(shared, "phone"))
        val second = json(read(connect("/app/paired"), body = proof.toString().toByteArray()))
        // Комп'ютер теж має довести, що знає код.
        if (!Crypto.same(second.optString("proof"), Crypto.mac(shared, "computer"))) throw PcError(PcError.Kind.CODE)
        return Key(second.optString("id"), Crypto.unhex(Crypto.mac(shared, "commands")))
    }

    private fun connect(path: String, timeout: Int = 8000): HttpURLConnection {
        val link = URL("http://$address$path").openConnection(Proxy.NO_PROXY) as HttpURLConnection
        link.connectTimeout = minOf(timeout, 4000)
        link.readTimeout = timeout
        link.instanceFollowRedirects = false
        link.useCaches = false
        if (language.isNotEmpty()) link.setRequestProperty("X-Pda-Lang", language)
        return link
    }

    private fun read(link: HttpURLConnection, nonce: String? = null, body: ByteArray? = null): ByteArray = attempt {
        if (body != null) {
            link.doOutput = true
            link.setRequestProperty("Content-Type", "application/json")
            link.setFixedLengthStreamingMode(body.size)
            link.outputStream.use { it.write(body) }
        }
        val code = link.responseCode
        val answer = (if (code < 400) link.inputStream else link.errorStream)?.use { it.readBytes() } ?: ByteArray(0)
        if (code == 401) throw PcError(PcError.Kind.OTHER_PC)
        if (nonce != null && key != null) {
            val proof = link.getHeaderField("X-Pda-Proof") ?: ""
            if (!Crypto.same(proof, Crypto.mac(key.key, "answer", nonce, Crypto.digest(answer)))) throw PcError(PcError.Kind.OTHER_PC)
        }
        if (code != 200) {
            val text = json(answer).optString("problem")
            throw if (text.isEmpty()) PcError(PcError.Kind.ANSWER) else PcError(PcError.Kind.SAID, text)
        }
        answer
    }

    private fun json(body: ByteArray) = try {
        JSONObject(String(body))
    } catch (error: JSONException) {
        throw PcError(PcError.Kind.ANSWER)
    }

    private fun <T> attempt(action: () -> T): T = try {
        action()
    } catch (error: PcError) {
        throw error
    } catch (error: IOException) {
        throw PcError(PcError.Kind.OFFLINE)
    }

    companion object {
        const val PORT = 8765
        private val ADDRESS = Regex("""(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3}):(\d{1,5})""")

        /** Доповнює введене портом і прибирає http://. Повертає null, якщо це не адреса домашньої мережі. */
        fun clean(text: String): String? {
            val bare = text.trim().removePrefix("http://").trimEnd('/')
            val full = if (':' in bare) bare else "$bare:$PORT"
            return full.takeIf(::isLocal)
        }

        fun isLocal(address: String): Boolean {
            val parts = ADDRESS.matchEntire(address)?.groupValues?.drop(1)?.map { it.toInt() } ?: return false
            val (a, b) = parts
            if (parts.take(4).any { it > 255 } || parts[4] !in 1..65535) return false
            return a == 10 || a == 127 || a == 192 && b == 168 || a == 172 && b in 16..31 || a == 169 && b == 254
        }
    }
}
