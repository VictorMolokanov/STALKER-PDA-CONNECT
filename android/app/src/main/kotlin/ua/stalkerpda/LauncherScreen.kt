package ua.stalkerpda

import android.content.res.ColorStateList
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.Button
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView

/** Малює стартовий екран. Нічого не вирішує: усі дії віддає [activity]. */
class LauncherScreen(private val activity: MainActivity) {
    class Model(
        val status: String,
        val online: Boolean,
        val paired: Boolean,
        val reachable: Boolean,
        val searching: Boolean,
        val entries: List<Entry>,
        val chosen: Entry?,
        val mode: String,
        val message: String,
        val progress: String,
        val busy: Boolean,
        val checking: Boolean,
        val checked: Store.Check?,
    )

    private val column = LinearLayout(activity).apply {
        orientation = LinearLayout.VERTICAL
        setPadding(dp(20), dp(16), dp(20), dp(24))
    }
    val root = ScrollView(activity).apply {
        isFillViewport = true
        addView(column, MATCH_PARENT, WRAP_CONTENT)
    }

    private var progress: TextView? = null

    /** Поступ міняється часто, тому оновлюється лише один рядок, а не весь екран. */
    fun report(text: String): Boolean {
        val line = progress ?: return false
        line.text = text
        return text.isNotEmpty()
    }

    private fun dp(value: Int) = (value * activity.resources.displayMetrics.density).toInt()
    private fun tint(id: Int) = activity.getColor(id)
    private fun string(key: String, vararg values: Any) = activity.say(key, *values)

    fun padded(view: View) = FrameLayout(activity).apply {
        setPadding(dp(20), dp(8), dp(20), 0)
        addView(view)
    }

    fun show(model: Model) {
        column.removeAllViews()
        text(column, activity.getString(R.string.app_name) + " " + activity.packageManager.getPackageInfo(activity.packageName, 0).versionName, 24f, R.color.bright, bold = true)
        text(column, string("app.fan_notice"), 13f, R.color.dim)
        text(column, model.status, 14f, if (model.online) R.color.good else R.color.dim)
        val links = row(column)
        button(links, string("app.pc_find"), enabled = !model.searching) { activity.search() }
        button(links, string("app.pc_address")) { activity.addressDialog() }
        if (model.reachable && !model.paired) button(links, string("app.pair"), strong = true) { activity.pairDialog() }

        if (model.entries.isEmpty()) {
            heading("app.first_title")
            firstSteps()
        } else {
            val (mods, games) = model.entries.partition { it.mod }
            heading("app.games")
            if (games.isEmpty()) text(column, string("app.games_none"), 13f, R.color.dim)
            for (entry in games) card(entry, entry === model.chosen)
            heading("app.mods")
            if (mods.isEmpty()) text(column, string("app.mods_none"), 13f, R.color.dim)
            for (entry in mods) card(entry, entry === model.chosen)
        }
        if (model.reachable && !model.paired) text(column, string("app.games_pair"), 13f, R.color.dim)
        progress = if (model.progress.isEmpty()) null else text(column, model.progress, 14f, R.color.amber)
        if (model.message.isNotEmpty()) text(column, model.message, 14f, R.color.amber)
        if (model.checking) button(column, string("app.check_stop")) { activity.stopChecking() }

        model.chosen?.let { actions(model, it) }

        space(20)
        button(column, string("app.language") + ": " + Words.of(activity).names[activity.language]) { activity.languageDialog() }
        button(column, string("app.share_app")) { activity.share() }
        text(column, string("app.share_about"), 13f, R.color.dim)
        button(column, string("app.game_page")) { activity.openPage(MainActivity.GAME_PAGE) }
        button(column, string("app.source")) { activity.openPage(MainActivity.SOURCE) }
    }

    /** Для людини, якій прислали лише апку. */
    private fun firstSteps() {
        text(column, string("app.first_about"), 15f, R.color.text)
        for (step in listOf("app.first_1", "app.first_2", "app.first_3", "app.first_4")) text(column, string(step), 15f, R.color.text)
    }

    private fun actions(model: Model, chosen: Entry) {
        heading("app.look")
        val looks = row(column)
        toggle(looks, string("app.look_case"), model.mode == "case") { activity.setMode("case") }
        toggle(looks, string("app.look_clean"), model.mode == "clean") { activity.setMode("clean") }

        space(16)
        val saved = chosen.saved != null
        // Без живих даних звичайного PDA немає, тож єдина й головна кнопка веде в енциклопедію.
        val open = button(column, string(if (chosen.bookOnly) "app.open_book" else "app.open_pda"), strong = true, enabled = saved) {
            activity.open(chosen, chosen.bookOnly)
        }
        open.textSize = 18f
        open.minHeight = dp(60)
        if (!chosen.bookOnly) button(column, string("app.open_book"), enabled = saved) { activity.open(chosen, true) }
        if (chosen.playable && !chosen.running) button(column, string("app.start_game"), enabled = !model.busy) { activity.startGame(chosen) }
        files(model, chosen)
    }

    /** Перевірка збережених файлів і те, що вона знайшла. */
    private fun files(model: Model, chosen: Entry) {
        if (chosen.broken) {
            text(column, string("app.check_list"), 14f, R.color.bad)
            if (!model.online) text(column, string("app.check_connect"), 14f, R.color.amber)
            else button(column, string("app.repair_again"), enabled = !model.checking) { activity.repair(chosen) }
            return
        }
        if (chosen.saved == null) return
        button(column, string("app.check"), enabled = !model.checking) { activity.check(chosen) }
        val found = model.checked ?: return
        if (found.good) return
        text(column, string("app.check_bad", found.damaged.size, found.missing.size, found.total), 14f, R.color.bad)
        if (!model.reachable) text(column, string("app.check_connect"), 14f, R.color.amber)
        else button(column, string("app.repair"), strong = true, enabled = !model.checking) { activity.repair(chosen) }
    }

    private fun card(entry: Entry, chosen: Boolean) {
        val usable = entry.state != "bad" || entry.saved != null
        val box = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(14), dp(12), dp(14), dp(12))
            background = shape(if (chosen) R.color.amber_dark else R.color.panel, if (chosen) R.color.amber else R.color.edge)
            isEnabled = usable
            alpha = if (usable) 1f else 0.6f
            isSelected = chosen
            if (usable) setOnClickListener { activity.choose(entry) }
        }
        text(box, entry.name, 17f, R.color.bright, bold = true)
        if (entry.base.isNotEmpty()) text(box, string("app.mod_base", entry.base), 13f, R.color.text)
        if (entry.can.isNotEmpty() && !entry.bookOnly) text(box, string("app.game_can", entry.can), 13f, R.color.text)
        if (entry.folder.isNotEmpty()) text(box, entry.folder, 12f, R.color.dim)
        if (entry.bookOnly) text(box, string("app.game_book_only"), 14f, R.color.amber)
        if (entry.running) text(box, string("app.game_running"), 14f, R.color.good)
        val saved = entry.saved
        if (saved != null) text(box, string("app.game_saved", megabytes(saved.size)), 14f, R.color.text)
        else if (entry.broken) text(box, string("app.game_list_bad"), 14f, R.color.bad)
        else if (usable) text(box, string("app.game_not_saved"), 14f, R.color.dim)
        if (entry.state == "bad") text(box, string("app.game_bad", entry.note), 13f, R.color.bad)
        if (entry.state == "unknown") text(box, string("app.game_unknown", entry.note), 13f, R.color.amber)
        column.addView(box, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(8) })
    }

    // Складові

    private fun heading(key: String) {
        space(20)
        text(column, string(key), 13f, R.color.dim)
    }

    private fun space(height: Int) = column.addView(View(activity), MATCH_PARENT, dp(height))

    private fun row(parent: LinearLayout) = LinearLayout(activity).also { parent.addView(it, MATCH_PARENT, WRAP_CONTENT) }

    private fun text(parent: LinearLayout, value: String, size: Float, color: Int, bold: Boolean = false): TextView {
        val view = TextView(activity).apply {
            text = value
            textSize = size
            setTextColor(tint(color))
            if (bold) typeface = Typeface.DEFAULT_BOLD
            setPadding(0, dp(3), 0, dp(3))
        }
        parent.addView(view, MATCH_PARENT, WRAP_CONTENT)
        return view
    }

    private fun button(parent: LinearLayout, label: String, strong: Boolean = false, enabled: Boolean = true, action: () -> Unit): Button {
        val view = Button(activity).apply {
            text = label
            isAllCaps = false
            isEnabled = enabled
            alpha = if (enabled) 1f else 0.5f
            textSize = 15f
            gravity = Gravity.CENTER
            minHeight = dp(48)
            stateListAnimator = null
            setTextColor(tint(if (strong) R.color.amber_text else R.color.text))
            background = RippleDrawable(ColorStateList.valueOf(tint(R.color.edge)),
                shape(if (strong) R.color.amber_dark else R.color.panel, if (strong) R.color.amber else R.color.edge), null)
            setOnClickListener { action() }
        }
        val across = parent.orientation == LinearLayout.HORIZONTAL
        val params = LinearLayout.LayoutParams(if (across) 0 else MATCH_PARENT, WRAP_CONTENT, if (across) 1f else 0f)
        params.topMargin = dp(8)
        if (across && parent.childCount > 0) params.marginStart = dp(8)
        parent.addView(view, params)
        return view
    }

    private fun toggle(parent: LinearLayout, label: String, on: Boolean, action: () -> Unit) {
        button(parent, label, strong = on, action = action).isSelected = on
    }

    private fun shape(fill: Int, edge: Int) = GradientDrawable().apply {
        setColor(tint(fill))
        setStroke(dp(1), tint(edge))
        cornerRadius = dp(4).toFloat()
    }
}
