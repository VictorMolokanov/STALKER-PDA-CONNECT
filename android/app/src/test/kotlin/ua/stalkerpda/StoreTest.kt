package ua.stalkerpda

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class StoreTest {
    @get:Rule
    val folder = TemporaryFolder()
    private val store by lazy { Store(folder.root) }
    private val asked = mutableListOf<String>()

    private fun manifest(files: Map<String, String>, install: String = "soc-1") = JSONObject()
        .put("install", install).put("name", "ТЧ").put("version", files.hashCode().toString())
        .put("files", JSONArray(files.map { (path, body) ->
            JSONObject().put("path", path).put("hash", Crypto.digest(body.toByteArray())).put("size", body.toByteArray().size)
        }))

    private fun sync(files: Map<String, String>, install: String = "soc-1", served: Map<String, String> = files) =
        store.sync(manifest(files, install), { path ->
            asked += path
            (served[path] ?: throw PcError(PcError.Kind.OFFLINE)).byteInputStream()
        }, { _, _ -> })

    private fun read(path: String) = store.game("soc-1")?.let { store.file(it, path)?.readText() }

    private val old = mapOf("/" to "сторінка", "/ui.json" to "{}", "/a" to "спільне", "/b" to "спільне")

    @Test
    fun onlyChangedIsDownloaded() {
        sync(old)
        assertEquals(3, asked.size) // однаковий вміст завантажується один раз
        asked.clear()
        sync(old + ("/" to "нова"))
        assertEquals(listOf("/"), asked)
        assertEquals("нова", read("/"))
        assertEquals("спільне", read("/b"))
        assertEquals(3, File(folder.root, "blobs").list()?.size) // старе прибрано
    }

    @Test
    fun brokenDownloadKeepsOldVersion() {
        sync(old)
        val new = old + mapOf("/" to "нова", "/ui.json" to "{1}", "/z" to "z")
        assertThrows(PcError::class.java) { sync(new, served = new - "/z") }
        assertEquals("сторінка", read("/"))
        assertEquals("{}", read("/ui.json"))
        asked.clear()
        sync(new)
        assertEquals(listOf("/z"), asked) // решта вже на місці
        assertEquals("нова", read("/"))
    }

    @Test
    fun damagedFileIsRefused() {
        val error = assertThrows(PcError::class.java) { sync(old, served = old + ("/a" to "підміна!") + ("/b" to "підміна!")) }
        assertEquals(PcError.Kind.FILE, error.kind)
        assertNull(store.game("soc-1"))
    }

    @Test
    fun emptyFileIsDownloadedAgain() {
        sync(old)
        store.file(store.game("soc-1")!!, "/ui.json")!!.writeText("")
        asked.clear()
        sync(old)
        assertEquals(listOf("/ui.json"), asked)
        assertEquals("{}", read("/ui.json"))
    }

    @Test
    fun versionFollowsFiles() {
        sync(old)
        val before = store.game("soc-1")!!.version
        // Той самий напис version у переліку, але інший вміст
        store.sync(manifest(old + ("/" to "нова")).put("version", manifest(old).getString("version")), { "нова".byteInputStream() }, { _, _ -> })
        assertEquals("нова", read("/"))
        assertFalse(before == store.game("soc-1")!!.version)
    }

    @Test
    fun gamesShareFilesSafely() {
        sync(old)
        sync(old + ("/c" to "c"), "mod-2")
        sync(old + ("/" to "нова"))
        assertEquals(listOf("mod-2", "soc-1"), store.games().map { it.install })
        val mod = store.game("mod-2")!!
        assertTrue(mod.files.keys.all { store.file(mod, it) != null })
    }

    @Test
    fun strangeManifestIsRefused() {
        val good = manifest(old)
        val item = JSONObject().put("path", "/x").put("hash", "../../evil").put("size", 1)
        for (bad in listOf(manifest(old, "../up"), manifest(old - "/"), JSONObject(),
            manifest(old + ("@example.com/x" to "x")),
            JSONObject(good.toString()).also { it.getJSONArray("files").put(item) })) {
            assertThrows(PcError::class.java) { store.sync(bad, { "".byteInputStream() }, { _, _ -> }) }
        }
    }

    @Test
    fun lastState() {
        store.saveState("soc-1", 5, JSONObject())
        assertNull(store.state("soc-1")) // гру ще не збережено
        sync(old)
        store.saveState("soc-1", 5, JSONObject().put("clock", "10:00"))
        assertEquals(5L, store.state("soc-1")?.first)
        assertEquals("10:00", store.state("soc-1")?.second?.getString("clock"))
        store.keepExtra("soc-1", "/tex?n=x", byteArrayOf(1))
        assertNotNull(store.extra("soc-1", "/tex?n=x"))
        assertNull(store.extra("soc-1", "/tex?n=y"))
    }

    @Test
    fun snapshotKeepsOnlyRealData() {
        val shot = Snapshot("soc-1")
        assertTrue(shot.accept(JSONObject("""{"install":"soc-1","status":{"source":"live"},"tasks":[1]}"""), true))
        assertTrue(shot.accept(JSONObject("""{"clock":"10:00"}"""), false))
        assertEquals("10:00", shot.worthKeeping(true)?.getString("clock"))
        shot.accept(JSONObject("""{"status":{"source":"save"},"tasks":null}"""), false)
        assertNull(shot.worthKeeping(true)) // дані живої гри не затираються
        assertNotNull(shot.worthKeeping(false))
        assertFalse(shot.accept(JSONObject("""{"install":"mod-2"}"""), true))
    }

    @Test
    fun modMarkIsUpdatedWithoutDownloading() {
        sync(old)
        assertFalse(store.game("soc-1")!!.mod)
        asked.clear()
        store.sync(manifest(old).put("mod", true).put("base", "Гра"), { throw PcError(PcError.Kind.OFFLINE) }, { _, _ -> })
        assertTrue(store.game("soc-1")!!.mod)
        assertEquals("Гра", store.game("soc-1")!!.base)
    }

    @Test
    fun oldPackageWithBookOnlyIsMod() {
        assertTrue(SavedGame.parse(manifest(old).put("book_only", true)).mod)
        assertFalse(SavedGame.parse(manifest(old).put("book_only", true).put("mod", false)).mod)
    }

    // Перевірка й виправлення

    private fun blob(path: String) = store.game("soc-1")!!.let { store.file(it, path)!! }

    private fun check(stopped: () -> Boolean = { false }) = store.check(store.game("soc-1")!!, stopped)

    private fun repair(served: Map<String, String> = old) = store.repair(manifest(old), { path ->
        asked += path
        (served[path] ?: throw PcError(PcError.Kind.OFFLINE)).byteInputStream()
    }) { _, _ -> }

    private fun prepare() {
        sync(old)
        store.saveState("soc-1", 5, JSONObject().put("clock", "10:00"))
        asked.clear()
    }

    private fun assertStateKept() = assertEquals("10:00", store.state("soc-1")?.second?.getString("clock"))

    @Test
    fun wholeGameIsGood() {
        prepare()
        val steps = mutableListOf<Pair<Long, Long>>()
        val found = store.check(store.game("soc-1")!!) { done, total -> steps += done to total }!!
        assertTrue(found.good)
        assertEquals(3, found.total) // однаковий вміст рахується один раз
        assertEquals(steps.last().first, steps.last().second)
        assertTrue(asked.isEmpty())
    }

    @Test
    fun shortFileIsFoundAndRepaired() {
        prepare()
        blob("/ui.json").writeText("{")
        assertEquals(1 to 0, check()!!.let { it.damaged.size to it.missing.size })
        repair()
        assertEquals(listOf("/ui.json"), asked)
        assertTrue(check()!!.good)
        assertStateKept()
    }

    @Test
    fun changedFileOfSameSizeIsFoundAndRepaired() {
        prepare()
        blob("/ui.json").writeText("[]")
        assertEquals(1 to 0, check()!!.let { it.damaged.size to it.missing.size })
        repair()
        assertEquals(listOf("/ui.json"), asked)
        assertEquals("{}", read("/ui.json"))
        assertStateKept()
    }

    @Test
    fun missingFileIsFoundAndRepaired() {
        prepare()
        blob("/a").delete()
        assertEquals(0 to 1, check()!!.let { it.damaged.size to it.missing.size })
        repair()
        assertEquals(1, asked.size)
        assertEquals("спільне", read("/b"))
        assertStateKept()
    }

    @Test
    fun brokenListKeepsEverythingUntilDownloadedAgain() {
        prepare()
        File(folder.root, "games/soc-1/manifest.json").writeText("{\"files\":[")
        assertNull(store.game("soc-1"))
        assertEquals(listOf("soc-1"), store.broken())
        sync(old + ("/c" to "c"), "mod-2") // інша гра не має прибрати її файлів
        asked.clear()
        assertStateKept()
        repair()
        assertTrue(asked.isEmpty()) // усе вже було на телефоні, бракувало лише переліку
        assertTrue(store.broken().isEmpty())
        assertTrue(check()!!.good)
        assertStateKept()
    }

    @Test
    fun lostConnectionDuringRepairLosesNothing() {
        prepare()
        blob("/").writeText("x")
        blob("/ui.json").delete()
        assertThrows(PcError::class.java) { repair(old - "/ui.json") }
        assertNotNull(store.game("soc-1"))
        assertEquals("спільне", read("/a"))
        assertStateKept()
        val left = check()!!
        assertEquals(1, left.damaged.size + left.missing.size)
        asked.clear()
        repair()
        assertEquals(listOf("/ui.json"), asked) // виправлене раніше вдруге не завантажується
        assertTrue(check()!!.good)
    }

    @Test
    fun checkCanBeStopped() {
        prepare()
        var asks = 0
        assertNull(check { ++asks > 2 })
        assertNull(store.repair(manifest(old), { throw PcError(PcError.Kind.OFFLINE) }, { true }) { _, _ -> })
        assertTrue(check()!!.good)
    }

    @Test
    fun repairCanBeStoppedHalfway() {
        prepare()
        blob("/").writeText("x")
        blob("/ui.json").writeText("x")
        val open = { path: String -> asked += path; old.getValue(path).byteInputStream() }
        assertNull(store.repair(manifest(old), open, { asked.isNotEmpty() }) { _, _ -> })
        assertEquals(1, asked.size)
        assertEquals(1, check()!!.damaged.size)
        assertNotNull(store.repair(manifest(old), open) { _, _ -> })
        assertEquals(2, asked.size)
        assertTrue(check()!!.good)
        assertStateKept()
    }

    @Test
    fun renamedGameIsSavedWithoutDownloading() {
        prepare()
        store.sync(manifest(old).put("name", "SoC"), { throw PcError(PcError.Kind.OFFLINE) }, { _, _ -> })
        assertEquals("SoC", store.game("soc-1")!!.name)
    }
}
