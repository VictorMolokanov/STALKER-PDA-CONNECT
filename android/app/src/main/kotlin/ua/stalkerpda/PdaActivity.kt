package ua.stalkerpda

import android.annotation.SuppressLint
import android.app.Activity
import android.graphics.Color
import android.os.Build
import android.os.Bundle
import android.view.View
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.view.WindowManager
import android.webkit.JavascriptInterface
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.io.IOException
import java.io.InputStream
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.Executors

/**
 * PDA або енциклопедія. Сторінка та сама, що й у браузері, але всі її файли віддає апка,
 * тому вона не має жодного доступу до мережі.
 */
class PdaActivity : Activity() {
    private lateinit var store: Store
    private lateinit var prefs: Prefs
    private lateinit var game: SavedGame
    private var web: WebView? = null
    private var live: Live? = null
    private var ready = false
    private var visible = false
    private var savedAt = 0L

    /** Чи комп'ютер зараз працює саме з цією грою. */
    @Volatile
    private var linked = false
    private val commands = Executors.newSingleThreadExecutor()
    private val book get() = intent.getBooleanExtra(BOOK, false)

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        store = Store(filesDir)
        prefs = Prefs(this)
        game = intent.getStringExtra(INSTALL)?.let(store::game) ?: return finish()
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        web = WebView(this).apply {
            setBackgroundColor(Color.BLACK)
            settings.javaScriptEnabled = true
            settings.allowFileAccess = false
            settings.allowContentAccess = false
            settings.textZoom = 100
            isVerticalScrollBarEnabled = false
            isHorizontalScrollBarEnabled = false
            webViewClient = Client()
            addJavascriptInterface(Bridge(), "PdaApp")
            setContentView(this)
            loadUrl("https://$HOST/")
        }
    }

    override fun onStart() {
        super.onStart()
        visible = true
        web?.onResume()
        connect()
    }

    override fun onStop() {
        visible = false
        live?.stop()
        live = null
        linked = false
        if (ready && !book) call(link(false))
        web?.onPause()
        super.onStop()
    }

    override fun onDestroy() {
        commands.shutdownNow()
        web?.destroy()
        web = null
        super.onDestroy()
    }

    override fun onWindowFocusChanged(focused: Boolean) {
        super.onWindowFocusChanged(focused)
        if (focused) hideBars()
    }

    @Suppress("DEPRECATION")
    private fun hideBars() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            window.setDecorFitsSystemWindows(false)
            window.insetsController?.apply {
                systemBarsBehavior = WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
                hide(WindowInsets.Type.systemBars())
            }
        } else {
            window.decorView.systemUiVisibility = View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY or View.SYSTEM_UI_FLAG_FULLSCREEN or
                View.SYSTEM_UI_FLAG_HIDE_NAVIGATION or View.SYSTEM_UI_FLAG_LAYOUT_STABLE or
                View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN or View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
        }
    }

    /** «Назад» спершу закриває відкритий запис, а тоді виходить із PDA. */
    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        val page = web
        if (page == null || !ready) return finish()
        page.evaluateJavascript("pdaApp.back()") { if (it != "true") finish() }
    }

    // Зв'язок зі сторінкою

    private fun connect() {
        if (!ready || !visible || book || live != null) return
        val pc = prefs.pc ?: return
        val metrics = resources.displayMetrics
        val screen = Triple((metrics.widthPixels / metrics.density).toInt(), (metrics.heightPixels / metrics.density).toInt(), metrics.density)
        var own: Live? = null
        own = Live(pc, store, game.install, screen, { data, first ->
            savedAt = System.currentTimeMillis()
            call("receive(${script(data)},$first)")
        }, { on ->
            runOnUiThread {
                if (live === own) {
                    linked = on
                    call(link(on))
                }
            }
        })
        live = own
        own.start()
    }

    private fun link(on: Boolean): String {
        val time = if (savedAt == 0L) "" else SimpleDateFormat("dd.MM HH:mm", Locale.ROOT).format(Date(savedAt))
        return "link($on,${JSONObject.quote(time)})"
    }

    private fun call(action: String) = runOnUiThread { if (ready) web?.evaluateJavascript("pdaApp.$action", null) }

    /** JSON стає кодом сторінки, а ці два символи в старих рушіях обривають рядок. */
    private fun script(json: String) = json.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")

    /** Методи, які бачить сторінка. Запуску гри тут навмисно немає. */
    private inner class Bridge {
        @JavascriptInterface
        fun setup(): String = JSONObject().put("mode", prefs.mode).put("book", book).put("language", language).toString()

        @JavascriptInterface
        fun ready() {
            val saved = if (book) null else store.state(game.install)
            runOnUiThread {
                ready = true
                if (book) return@runOnUiThread
                if (saved != null) {
                    savedAt = saved.first
                    call("receive(${script(saved.second.toString())},true)")
                }
                call(link(false))
                connect()
            }
        }

        @JavascriptInterface
        fun order(task: String, step: Int) {
            if (isDestroyed) return
            commands.execute {
                val problem = try {
                    val pc = prefs.pc
                    if (pc == null || !linked) throw PcError(PcError.Kind.OFFLINE)
                    val order = JSONObject().put("install", game.install).put("task", task).put("step", step)
                    val answer = pc.command("/app/active", order)
                    if (answer.isNull("problem")) "" else answer.optString("problem")
                } catch (error: IOException) {
                    explain(error)
                }
                call("answered(${script(JSONObject.quote(problem))})")
            }
        }
    }

    private inner class Client : WebViewClient() {
        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = true

        override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse {
            val url = request.url
            if (url.scheme != "https" || url.host != HOST) return answer(403, "text/plain", ByteArrayInputStream(ByteArray(0)))
            val path = (url.encodedPath ?: "/") + (url.encodedQuery?.let { "?$it" } ?: "")
            val body = body(path) ?: return answer(404, "text/plain", ByteArrayInputStream(ByteArray(0)))
            return answer(200, type(url.path ?: "/"), body)
        }

        override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
            ready = false
            finish()
            return true
        }

        private fun body(path: String): InputStream? {
            try {
                (saved(path) ?: store.extra(game.install, path))?.let { return it.inputStream() }
                if (!path.startsWith("/tex?") || !linked) return null
                // Картинка з живих даних, якої в пакеті немає: беремо з комп'ютера й лишаємо собі.
                val bytes = prefs.pc?.open(path)?.use { it.readBytes() } ?: return null
                store.keepExtra(game.install, path, bytes)
                return ByteArrayInputStream(bytes)
            } catch (error: IOException) {
                return null
            }
        }

        /** Поки PDA відкрито, гра могла оновитися, і старі файли вже прибрано. */
        private fun saved(path: String) = store.file(game, path) ?: store.game(game.install)?.let {
            game = it
            store.file(it, path)
        }

        private fun type(path: String) = when {
            path == "/" -> "text/html"
            path.endsWith(".css") -> "text/css"
            path.endsWith(".js") -> "text/javascript"
            path.endsWith(".json") -> "application/json"
            path == "/font" -> "font/ttf"
            else -> "image/png"
        }

        private fun answer(code: Int, type: String, body: InputStream): WebResourceResponse {
            val reason = if (code == 200) "OK" else "Not available"
            val charset = if (type.startsWith("text/") || type == "application/json") "utf-8" else null
            return WebResourceResponse(type, charset, code, reason, mapOf("Content-Security-Policy" to POLICY), body)
        }
    }

    companion object {
        const val INSTALL = "install"
        const val BOOK = "book"

        // Домен .invalid ніколи не існує, тож повз апку сторінка нічого не завантажить.
        private const val HOST = "pda.invalid"
        private const val POLICY = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'"
    }
}
