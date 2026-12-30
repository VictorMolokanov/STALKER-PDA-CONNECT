package ua.stalkerpda

import org.json.JSONException
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.security.DigestInputStream
import java.security.MessageDigest

/** Файли однієї гри, збережені на телефоні повністю. */
class SavedGame(
    val install: String,
    val name: String,
    val files: Map<String, Item>,
    val bookOnly: Boolean = false,
    val mod: Boolean = false,
    val base: String = "",
) {
    class Item(val hash: String, val size: Long)

    /** Рахується тут, а не береться з переліку: інакше підмінені файли могли б видати себе за справжні. */
    val version = Crypto.digest(files.entries.sortedBy { it.key }.joinToString("\n") { it.key + " " + it.value.hash }.toByteArray())

    val size = files.values.associate { it.hash to it.size }.values.sum()

    /** Чи збігається те, що показує список ігор. */
    fun sameMarks(other: SavedGame) = mod == other.mod && base == other.base && name == other.name

    companion object {
        private val INSTALL = Regex("[a-z0-9_-]{1,80}")
        private val HASH = Regex("[0-9a-f]{64}")

        /** Хеш стає назвою файлу, а номер гри назвою теки, тому формат перевіряється суворо. */
        fun parse(data: JSONObject): SavedGame = try {
            val list = data.getJSONArray("files")
            val files = (0 until list.length()).associate {
                val item = list.getJSONObject(it)
                item.getString("path") to Item(item.getString("hash"), item.getLong("size"))
            }
            val install = data.getString("install")
            require(INSTALL.matches(install) && files.values.all { HASH.matches(it.hash) && it.size in 0..MAX_FILE })
            require("/" in files && "/ui.json" in files && files.keys.all { it.startsWith("/") })
            SavedGame(install, data.getString("name"), files, data.optBoolean("book_only"),
                // Старі пакети про моди не знали, а лише енциклопедію тоді мав тільки мод.
                data.optBoolean("mod", data.optBoolean("book_only")), data.optString("base"))
        } catch (error: JSONException) {
            throw PcError(PcError.Kind.ANSWER)
        } catch (error: IllegalArgumentException) {
            throw PcError(PcError.Kind.ANSWER)
        }

        private const val MAX_FILE = 64L shl 20
    }
}

/**
 * Сховище апки. Файли лежать за хешем вмісту, тому докачується лише змінене, а нова версія гри
 * замінює стару однією дією, коли на місці вже все.
 */
class Store(root: File) {
    private val blobs = File(root, "blobs").apply { mkdirs() }
    private val games = File(root, "games").apply { mkdirs() }

    fun games(): List<SavedGame> = games.listFiles().orEmpty().sortedBy { it.name }.mapNotNull { game(it.name) }

    fun game(install: String): SavedGame? = try {
        SavedGame.parse(JSONObject(File(folder(install), "manifest.json").readText())).takeIf { it.install == install }
    } catch (error: IOException) {
        null
    } catch (error: JSONException) {
        null
    }

    fun file(game: SavedGame, path: String): File? = game.files[path]?.let { File(blobs, it.hash) }?.takeIf { it.isFile }

    /** Ігри, у яких пошкоджено сам перелік файлів. Їхні файли й стан лишаються на місці. */
    fun broken(): List<String> = games.listFiles().orEmpty().filter { it.isDirectory && game(it.name) == null }.map { it.name }.sorted()

    /** Підсумок перевірки. Однаковий вміст за кількома адресами це один файл. */
    class Check(val total: Int, val damaged: Set<String>, val missing: Set<String>) {
        val good get() = damaged.isEmpty() && missing.isEmpty()
    }

    /** Звіряє розмір і хеш кожного файлу з переліком. Нічого не змінює. null, якщо зупинено. */
    fun check(game: SavedGame, stopped: () -> Boolean = { false }, progress: (Long, Long) -> Unit = { _, _ -> }): Check? =
        synchronized(LOCK) { inspect(game, stopped, progress) }

    private fun inspect(game: SavedGame, stopped: () -> Boolean, progress: (Long, Long) -> Unit): Check? {
        val items = game.files.values.distinctBy { it.hash }
        val damaged = mutableSetOf<String>()
        val missing = mutableSetOf<String>()
        val buffer = ByteArray(64 * 1024)
        var done = 0L
        for (item in items) {
            if (stopped()) return null
            val file = File(blobs, item.hash)
            if (!file.isFile) missing += item.hash
            else if (file.length() != item.size || (hash(file, buffer, stopped) ?: return null) != item.hash) damaged += item.hash
            done += item.size
            progress(done, game.size)
        }
        return Check(items.size, damaged, missing)
    }

    /** Порожній рядок, якщо файл не читається; null, якщо зупинено. */
    private fun hash(file: File, buffer: ByteArray, stopped: () -> Boolean): String? = try {
        val hash = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { from ->
            while (true) {
                if (stopped()) return null
                val count = from.read(buffer)
                if (count < 0) break
                hash.update(buffer, 0, count)
            }
        }
        Crypto.hex(hash.digest())
    } catch (error: IOException) {
        ""
    }

    /**
     * Докачує лише пошкоджене й відсутнє. Старий файл замінюється, коли новий уже перевірено, тому обрив
     * зв'язку чи зупинка нічого не псує: уже докачане лишається. null, якщо зупинено.
     */
    fun repair(manifest: JSONObject, open: (String) -> InputStream, stopped: () -> Boolean = { false }, progress: (Long, Long) -> Unit): SavedGame? =
        synchronized(LOCK) {
            val game = SavedGame.parse(manifest)
            val found = inspect(game, stopped) { _, _ -> } ?: return null
            try {
                replaceGame(game, manifest, { path -> if (stopped()) throw Stopped() else open(path) }, progress, found.damaged)
            } catch (stop: Stopped) {
                null
            }
        }

    private class Stopped : RuntimeException()

    /** Завантажує все, чого бракує. Обірване завантаження продовжується з того самого місця. */
    fun sync(manifest: JSONObject, open: (String) -> InputStream, progress: (Long, Long) -> Unit): SavedGame =
        synchronized(LOCK) { replaceGame(SavedGame.parse(manifest), manifest, open, progress) }

    private fun replaceGame(game: SavedGame, manifest: JSONObject, open: (String) -> InputStream, progress: (Long, Long) -> Unit,
                            damaged: Set<String> = emptySet()): SavedGame {
        val missing = game.files.entries.distinctBy { it.value.hash }
            .filter { it.value.hash in damaged || File(blobs, it.value.hash).length() != it.value.size }
        val old = game(game.install)
        if (missing.isEmpty() && old != null && old.version == game.version && old.sameMarks(game)) return game
        val total = missing.sumOf { it.value.size }
        if (blobs.usableSpace < total + SPARE) throw PcError(PcError.Kind.SPACE)
        var done = 0L
        for ((path, item) in missing) {
            if (Thread.interrupted()) throw PcError(PcError.Kind.OFFLINE) // екран закрито
            progress(done, total)
            download(item) { open(path) }
            done += item.size
        }
        val folder = folder(game.install).apply { mkdirs() }
        replace(File(folder, "manifest.json"), manifest.toString().toByteArray())
        clean()
        progress(total, total)
        return game
    }

    private fun download(item: SavedGame.Item, open: () -> InputStream) {
        val part = File(blobs, item.hash + ".part")
        val hash = MessageDigest.getInstance("SHA-256")
        val size = try {
            DigestInputStream(open(), hash).use { from -> part.outputStream().use { to -> from.copyTo(to).also { to.fd.sync() } } }
        } catch (error: PcError) {
            throw error
        } catch (error: IOException) {
            throw PcError(if (blobs.usableSpace < SPARE) PcError.Kind.SPACE else PcError.Kind.OFFLINE)
        }
        if (size != item.size || Crypto.hex(hash.digest()) != item.hash || !part.renameTo(File(blobs, item.hash))) {
            part.delete()
            throw PcError(PcError.Kind.FILE)
        }
    }

    /** Прибирає файли, на які більше не посилається жодна гра. */
    private fun clean() {
        if (broken().isNotEmpty()) return // невідомо, які з файлів належать грі з пошкодженим переліком
        val used = games().flatMap { game -> game.files.values.map { it.hash } }.toSet()
        blobs.listFiles().orEmpty().filter { it.name !in used }.forEach { it.delete() }
    }

    // Картинки, що трапилися в живих даних, але не ввійшли до пакета

    fun extra(install: String, path: String): File? =
        File(folder(install), "extra/" + Crypto.digest(path.toByteArray())).takeIf { it.isFile }

    fun keepExtra(install: String, path: String, body: ByteArray) {
        val target = File(folder(install), "extra/" + Crypto.digest(path.toByteArray()))
        target.parentFile?.mkdirs()
        replace(target, body)
    }

    // Останній стан гри

    fun saveState(install: String, time: Long, data: JSONObject) {
        val folder = folder(install)
        if (folder.isDirectory) replace(File(folder, "state.json"), JSONObject().put("time", time).put("data", data).toString().toByteArray())
    }

    fun state(install: String): Pair<Long, JSONObject>? = try {
        JSONObject(File(folder(install), "state.json").readText()).let { it.getLong("time") to it.getJSONObject("data") }
    } catch (error: IOException) {
        null
    } catch (error: JSONException) {
        null
    }

    private fun folder(install: String) = File(games, install)

    private fun replace(target: File, body: ByteArray) {
        val part = File(target.path + ".part")
        part.outputStream().use {
            it.write(body)
            it.fd.sync()
        }
        if (!part.renameTo(target)) throw IOException("rename")
    }

    private companion object {
        const val SPARE = 20L shl 20

        // Екран може відкритися вдруге, поки перший ще докачує.
        val LOCK = Any()
    }
}
