package ua.stalkerpda

import android.app.Activity
import android.app.AlertDialog
import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.Process
import android.text.InputFilter
import android.text.InputType
import android.widget.EditText
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

/** Гра у списку: те, що каже комп'ютер, разом із тим, що збережено на телефоні. */
class Entry(
    val id: String,
    val name: String,
    val folder: String = "",
    val state: String = "ok",
    val note: String = "",
    val current: Boolean = false,
    val playable: Boolean = false,
    val running: Boolean = false,
    val saved: SavedGame? = null,
    val bookOnly: Boolean = false,
    val mod: Boolean = false,
    val base: String = "",
    val can: String = "",
    val broken: Boolean = false,
)

/** Стартовий екран: комп'ютер, список ігор, вигляд PDA і запуск. */
class MainActivity : Activity() {
    private lateinit var store: Store
    private lateinit var prefs: Prefs
    private lateinit var screen: LauncherScreen
    private val ui = Handler(Looper.getMainLooper())
    private val network = Executors.newSingleThreadExecutor()
    private val downloads = Executors.newSingleThreadExecutor()

    // Стан екрана. Міняється лише в головному потоці.
    private var listed = emptyList<Entry>()
    private var saved = emptyMap<String, SavedGame>()
    private var online = false
    private var searching = false
    private var missing = false
    private var forgotten = false
    private var message = ""
    private var progress = ""
    private var busy = false
    private var syncing = false
    private var broken = emptyList<String>()

    // Перевірка файлів: чиї перевіряються зараз, чиї перевірено і що з'ясувалося.
    private var checking: String? = null
    private var checked: Pair<String, Store.Check>? = null
    private var stopCheck = AtomicBoolean()

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        store = Store(filesDir)
        prefs = Prefs(this)
        screen = LauncherScreen(this)
        setContentView(screen.root)
        if (prefs.address == null) search()
    }

    override fun onStart() {
        super.onStart()
        reload()
        draw()
        tick.run()
    }

    override fun onStop() {
        stopCheck.set(true) // PDA не має ділити телефон із перевіркою
        ui.removeCallbacks(tick)
        super.onStop()
    }

    private fun reload() {
        saved = store.games().associateBy { it.install }
        broken = store.broken()
    }

    override fun onDestroy() {
        network.shutdownNow()
        downloads.shutdownNow()
        super.onDestroy()
    }

    private val tick = object : Runnable {
        override fun run() {
            refresh()
            ui.removeCallbacks(this)
            ui.postDelayed(this, REFRESH)
        }
    }

    // Зв'язок із комп'ютером

    /** Виконує [job] у мережевому потоці, а результат віддає головному. */
    private fun <T> ask(job: () -> T, failed: (IOException) -> Unit = {}, done: (T) -> Unit) {
        if (network.isShutdown) return
        network.execute {
            val action: () -> Unit = try {
                val result = job()
                ({ done(result) })
            } catch (error: IOException) {
                ({ failed(error) })
            } catch (error: InterruptedException) {
                return@execute // екран закрито
            }
            ui.post { if (!isDestroyed) action() }
        }
    }

    fun search() {
        if (searching) return
        searching = true
        missing = false
        draw()
        ask({ Finder.find() }) { found ->
            searching = false
            missing = found == null
            if (found != null) use(found) else draw()
        }
    }

    private fun use(address: String) {
        if (address != prefs.address) {
            // Ключ належить конкретному комп'ютеру.
            prefs.key = null
            prefs.address = address
            listed = emptyList()
        }
        online = false
        forgotten = false
        missing = false
        refresh()
        draw()
    }

    private fun refresh() {
        val pc = prefs.pc ?: return
        if (busy) return
        ask({
            val info = pc.info()
            Triple(info.optString("install"), info.optString("name"), games(pc))
        }, {
            if (pc.address == prefs.address) {
                online = false
                draw()
            }
        }) { (install, name, games) ->
            if (pc.address != prefs.address) return@ask
            online = true
            forgotten = games == null
            listed = games.orEmpty().ifEmpty { listOf(Entry(install, name, current = true, mod = saved[install]?.mod == true, base = saved[install]?.base.orEmpty())) }
            if (prefs.chosen == null) prefs.chosen = install
            draw()
            if (!forgotten) sync(pc)
        }
    }

    /** Усі ігри комп'ютера. Порожньо, доки телефон не сполучено; null, якщо комп'ютер його забув. */
    private fun games(pc: Pc): List<Entry>? {
        if (!pc.paired) return emptyList()
        return try {
            entries(pc.command("/app/games").optJSONArray("games"))
        } catch (error: PcError) {
            if (error.kind != PcError.Kind.OTHER_PC) throw error
            null
        }
    }

    private fun entries(list: JSONArray?) = (0 until (list?.length() ?: 0)).map { i ->
        val item = list!!.optJSONObject(i) ?: JSONObject()
        Entry(item.optString("id"), item.optString("name"), item.optString("folder"), item.optString("state"), item.optString("note"),
            item.optBoolean("current"), item.optBoolean("playable"), item.optBoolean("running"), bookOnly = item.optBoolean("book_only"),
            mod = item.optBoolean("mod"), base = item.optString("base"), can = item.optJSONArray("can")?.join(", ")?.replace("\"", "").orEmpty())
    }

    /** Зберігає поточну гру комп'ютера, якщо на телефоні її немає або вона застаріла. */
    private fun sync(pc: Pc) {
        if (syncing || downloads.isShutdown) return
        syncing = true
        downloads.execute {
            var text = ""
            try {
                val manifest = pc.manifest()
                if (!manifest.optBoolean("ready")) {
                    text = say("app.sync_preparing", manifest.optInt("done"), manifest.optInt("total"))
                } else {
                    val game = store.sync(manifest, pc::open) { done, total ->
                        if (total > 0) report(say("app.sync_loading", megabytes(done), megabytes(total)))
                    }
                    ui.post {
                        if (!isDestroyed && saved[game.install]?.let { it.version == game.version && it.sameMarks(game) } != true) {
                            reload()
                            draw()
                        }
                    }
                }
            } catch (error: IOException) {
                text = say("app.sync_failed", explain(error))
            }
            report(text)
            ui.post { syncing = false }
        }
    }

    // Перевірка збережених файлів

    fun check(entry: Entry) {
        val game = entry.saved ?: return
        if (checking != null || downloads.isShutdown) return
        val stop = begin(entry)
        downloads.execute {
            val found = quietly {
                store.check(store.game(game.install) ?: game, stop::get) { done, total -> report(say("app.check_running", megabytes(done), megabytes(total))) }
            }
            finish(entry, if (found == null) say("app.check_stopped") else if (found.good) say("app.check_good", found.total) else "", found)
        }
    }

    /** Докачує з комп'ютера лише те, що пошкоджено. */
    fun repair(entry: Entry) {
        val pc = prefs.pc
        if (checking != null || downloads.isShutdown) return
        if (pc == null || !online) return tell(say("app.check_connect"))
        if (!entry.current) return tell(say("app.check_other"))
        val stop = begin(entry)
        val before = checked
        report(say("app.repairing"))
        downloads.execute {
            try {
                val manifest = pc.manifest()
                if (manifest.optString("install") != entry.id) return@execute finish(entry, say("app.check_other"), before?.second)
                if (!manifest.optBoolean("ready")) {
                    return@execute finish(entry, say("app.sync_preparing", manifest.optInt("done"), manifest.optInt("total")), before?.second)
                }
                val game = quietly {
                    store.repair(manifest, pc::open, stop::get) { done, total ->
                        if (total > 0) report(say("app.sync_loading", megabytes(done), megabytes(total)))
                    }
                }
                finish(entry, say(if (game == null) "app.check_stopped" else "app.repaired"), if (game == null) before?.second else null)
            } catch (error: IOException) {
                finish(entry, say("app.repair_failed", explain(error)), before?.second)
            }
        }
    }

    fun stopChecking() = stopCheck.set(true)

    private fun begin(entry: Entry): AtomicBoolean {
        checking = entry.id
        message = ""
        stopCheck = AtomicBoolean()
        draw()
        return stopCheck
    }

    private fun finish(entry: Entry, text: String, found: Store.Check?) {
        report("")
        ui.post {
            checking = null
            checked = found?.let { entry.id to it }
            message = text
            if (isDestroyed) return@post
            reload()
            draw()
        }
    }

    private fun tell(text: String) {
        message = text
        draw()
    }

    /** Довга робота з файлами поступається всьому іншому на телефоні. */
    private fun <T> quietly(job: () -> T): T {
        val usual = Process.getThreadPriority(Process.myTid())
        Process.setThreadPriority(Process.THREAD_PRIORITY_BACKGROUND)
        try {
            return job()
        } finally {
            Process.setThreadPriority(usual)
        }
    }

    private fun report(text: String) {
        ui.post {
            if (isDestroyed || progress == text) return@post
            progress = text
            if (!screen.report(text)) draw()
        }
    }

    // Дії людини

    fun choose(entry: Entry) {
        if (entry.state == "bad" && entry.saved == null) return
        if (entry.id != prefs.chosen) checked = null
        prefs.chosen = entry.id
        message = ""
        draw()
        val pc = prefs.pc ?: return
        if (entry.current || entry.state == "bad" || !online || !pc.paired || busy) return
        command("app.switching", "app.switch_failed", { pc.command("/app/select", JSONObject().put("id", entry.id)) }) {
            waitFor(pc, entry.id)
        }
    }

    fun startGame(entry: Entry) {
        val pc = prefs.pc ?: return
        if (!pc.paired) return pairDialog()
        command("app.starting", "app.start_failed", { pc.command("/app/start", JSONObject().put("id", entry.id)) }) {
            message = say("app.started")
            draw()
            if (!entry.current) waitFor(pc, entry.id)
        }
    }

    private fun command(label: String, failure: String, job: () -> Unit, done: () -> Unit) {
        if (busy) return
        busy = true
        message = say(label)
        draw()
        ask(job, { error ->
            busy = false
            message = say(failure, explain(error))
            draw()
        }) {
            busy = false
            message = ""
            draw()
            done()
        }
    }

    /** Після вибору іншої гри клієнт на комп'ютері перезапускається, це кілька секунд. */
    private fun waitFor(pc: Pc, install: String) {
        busy = true
        message = message.ifEmpty { say("app.switching") }
        draw()
        ask({
            var there = false
            var tries = 0
            while (!there && tries < 30) {
                Thread.sleep(1000)
                there = try {
                    pc.info().optString("install") == install
                } catch (error: IOException) {
                    false
                }
                tries++
            }
            there
        }) { there ->
            busy = false
            message = if (there) "" else say("app.switch_failed", say("app.error_offline"))
            refresh()
            draw()
        }
    }

    fun languageDialog() {
        val names = Words.of(this).names.toList()
        val labels = listOf(say("app.language_auto")) + names.map { it.second }
        AlertDialog.Builder(this).setTitle(say("app.language"))
            .setSingleChoiceItems(labels.toTypedArray(), names.indexOfFirst { it.first == prefs.language } + 1) { dialog, i ->
                prefs.language = if (i == 0) null else names[i - 1].first
                dialog.dismiss()
                message = ""
                progress = ""
                refresh()
                draw()
            }
            .setNegativeButton(say("app.cancel"), null).show()
    }

    fun setMode(mode: String) {
        prefs.mode = mode
        draw()
    }

    fun open(entry: Entry, book: Boolean) {
        if (entry.saved == null) return
        if (book && !prefs.spoilersAccepted) {
            AlertDialog.Builder(this).setTitle(say("app.book_title")).setMessage(say("app.book_warning"))
                .setNegativeButton(say("app.cancel"), null)
                .setPositiveButton(say("app.ok")) { _, _ ->
                    prefs.spoilersAccepted = true
                    open(entry, true)
                }.show()
            return
        }
        startActivity(Intent(this, PdaActivity::class.java).putExtra(PdaActivity.INSTALL, entry.id).putExtra(PdaActivity.BOOK, book))
    }

    fun openPage(address: String) {
        try {
            startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(address)))
        } catch (error: ActivityNotFoundException) {
            message = say("app.game_page_failed")
            draw()
        }
    }

    fun share() {
        try {
            startActivity(ShareProvider.intent(this))
        } catch (error: ActivityNotFoundException) {
            message = say("app.share_failed")
            draw()
        }
    }

    fun addressDialog() = input("app.pc_address", null, prefs.address.orEmpty(), InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI, 40,
        "192.168.0.10:8765") { text ->
        val address = Pc.clean(text)
        if (address == null) {
            message = say("app.pc_address_bad")
            draw()
        } else {
            message = ""
            use(address)
        }
    }

    fun pairDialog() = input("app.pair_title", say("app.pair_text"), "", InputType.TYPE_CLASS_NUMBER, 7, "") { text ->
        val code = text.filter { it.isDigit() }
        val pc = prefs.pc
        if (pc != null) ask({ pc.pair(code, Build.MODEL.orEmpty()) }, { error ->
            message = say("app.pair_failed", explain(error))
            draw()
        }) { key ->
            if (pc.address != prefs.address) return@ask
            prefs.key = key
            message = say("app.paired")
            refresh()
            draw()
        }
    }

    private fun input(title: String, text: String?, value: String, type: Int, limit: Int, hint: String, done: (String) -> Unit) {
        val field = EditText(this).apply {
            inputType = type
            filters = arrayOf(InputFilter.LengthFilter(limit))
            this.hint = hint
            setText(value)
            setSelection(value.length)
        }
        AlertDialog.Builder(this).setTitle(say(title)).setMessage(text).setView(screen.padded(field))
            .setNegativeButton(say("app.cancel"), null)
            .setPositiveButton(say("app.ok")) { _, _ -> done(field.text.toString()) }
            .show()
        field.requestFocus()
    }

    // Екран

    private fun draw() {
        val known = listed.map {
            Entry(it.id, it.name, it.folder, it.state, it.note, it.current && online, it.playable && online, it.running && online, saved[it.id],
                it.bookOnly || saved[it.id]?.bookOnly == true, it.mod, it.base, it.can, it.id in broken)
        }
        val offline = saved.values.filter { game -> known.none { it.id == game.install } }.map { 
            Entry(it.install, it.name, saved = it, bookOnly = it.bookOnly, mod = it.mod, base = it.base)
        }
        // Назву такої гри знав лише пошкоджений перелік, тож без комп'ютера лишається її номер.
        val lost = broken.filter { id -> known.none { it.id == id } }.map { Entry(it, it, broken = true) }
        val entries = (known + offline + lost).sortedBy { it.mod }
        val chosen = entries.find { it.id == prefs.chosen } ?: entries.find { it.current } ?: entries.firstOrNull()
        val address = prefs.address
        val status = when {
            searching -> say("app.pc_searching")
            forgotten -> say("app.pc_changed")
            address != null -> say(if (online) "app.pc_online" else "app.pc_offline", address)
            missing -> say("app.pc_not_found")
            else -> say("app.pc_none")
        }
        screen.show(LauncherScreen.Model(status, online && !forgotten, prefs.key != null && !forgotten, address != null && online, searching,
            entries, chosen, prefs.mode, message, progress, busy, checking != null, checked?.takeIf { it.first == chosen?.id }?.second))
    }

    companion object {
        private const val REFRESH = 10000L
        const val GAME_PAGE = "https://store.steampowered.com/app/4500/"
        const val SOURCE = "https://github.com/VictorMolokanov/STALKER-PDA-CONNECT"
    }
}
