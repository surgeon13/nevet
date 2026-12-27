package farm.nevet.app

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.ContentValues
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.os.Handler
import android.os.Looper
import android.provider.MediaStore
import android.util.Base64
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.webkit.CookieManager
import android.webkit.JavascriptInterface
import android.webkit.RenderProcessGoneDetail
import android.webkit.URLUtil
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.SecureRandom

/** Nevet's pages, full screen. */
class MainActivity : Activity() {
    private val main = Handler(Looper.getMainLooper())
    private lateinit var frame: FrameLayout
    private lateinit var web: WebView
    private lateinit var wait: LinearLayout
    private lateinit var words: TextView
    private lateinit var small: TextView
    private lateinit var spinner: ProgressBar
    private lateinit var retry: Button
    private var home = ""                         // the address on screen ("http://127.0.0.1:8000")
    private var pick: ValueCallback<Array<Uri>>? = null
    private var full: View? = null
    private var fullDone: WebChromeClient.CustomViewCallback? = null
    private var looking = false
    private var broke = false

    // the page gets this word and must say it back, so frames from elsewhere (music players) can't use the bridge
    private val word = ByteArray(24).also { SecureRandom().nextBytes(it) }.joinToString("") { "%02x".format(it) }

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        frame = FrameLayout(this)
        setContentView(frame)
        waiting()
        webView()
        Nevet.prefs(this).edit().putBoolean("opened", true).apply()
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
        }
    }

    override fun onStart() {
        super.onStart()
        Updater.visible++
        begin()
    }

    override fun onStop() {
        super.onStop()
        Updater.visible--
        main.removeCallbacks(look)
        looking = false
        CookieManager.getInstance().flush()       // (so nobody has to log in again)
    }

    override fun onDestroy() {
        main.removeCallbacksAndMessages(null)
        frame.removeAllViews()
        web.destroy()
        super.onDestroy()
    }

    // ------------------------------------------------ waiting for Nevet
    private fun begin() {
        if (Nevet.other(this).isEmpty()) Nevet.start(this)
        if (!looking) {
            looking = true
            main.post(look)
        }
    }

    private val look = object : Runnable {
        override fun run() {
            val other = Nevet.other(this@MainActivity)
            if (other.isNotEmpty()) {
                if (home != other || broke) open(other)
                looking = false
                return
            }
            val s = Nevet.status(this@MainActivity)
            val port = Nevet.port(this@MainActivity)
            if (port > 0) {
                val mine = "http://127.0.0.1:$port"
                if (home != mine || broke) open(mine)
            } else if (web.visibility != View.VISIBLE || home != "" && s.optString("state") == "failed") {
                show(s)
            }
            main.postDelayed(this, if (port > 0) 5000 else 700)
        }
    }

    private fun open(address: String) {
        val same = home == address
        home = address
        broke = false
        if (same && web.url?.startsWith(address) == true) web.reload() else web.loadUrl("$address/")
    }

    private fun show(s: JSONObject) {
        val failed = s.optString("state") == "failed"
        web.visibility = View.INVISIBLE
        wait.visibility = View.VISIBLE
        spinner.visibility = if (failed) View.GONE else View.VISIBLE
        retry.visibility = if (failed) View.VISIBLE else View.GONE
        words.text = if (failed) "Nevet couldn't start" else "Waking up the farm..."
        small.text = if (failed) s.optString("error") else "The first time takes up to a minute."
    }

    private fun lost() {                          // the page can't be reached
        broke = true
        web.visibility = View.INVISIBLE
        wait.visibility = View.VISIBLE
        val other = Nevet.other(this)
        if (other.isEmpty()) {
            show(JSONObject())
            begin()
        } else {
            spinner.visibility = View.GONE
            retry.visibility = View.VISIBLE
            words.text = "Can't reach that Nevet"
            small.text = "$other\n\nIs it on, and is this phone on the same Wi-Fi?"
        }
    }

    private fun waiting() {
        val dp = resources.displayMetrics.density
        fun px(n: Int) = (n * dp).toInt()
        val ink = color(R.color.ink)
        spinner = ProgressBar(this)
        words = TextView(this).apply { textSize = 20f; setTextColor(ink); gravity = Gravity.CENTER; setPadding(0, px(18), 0, px(6)) }
        small = TextView(this).apply { textSize = 14f; setTextColor(color(R.color.soft)); gravity = Gravity.CENTER; setTextIsSelectable(true) }
        retry = Button(this).apply {
            text = "Try again"
            visibility = View.GONE
            setOnClickListener {
                visibility = View.GONE
                spinner.visibility = View.VISIBLE
                words.text = "Trying again..."
                small.text = ""
                if (Nevet.other(this@MainActivity).isEmpty()) Nevet.command(this@MainActivity, NevetService.RESTART)
                broke = true
                main.postDelayed({ begin() }, 800)
            }
        }
        wait = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(px(32), px(32), px(32), px(32))
            addView(ImageView(context).apply { setImageResource(R.drawable.ic_sprout) }, LinearLayout.LayoutParams(px(110), px(110)))
            addView(words, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
            addView(small, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
            addView(spinner, LinearLayout.LayoutParams(px(40), px(40)).apply { topMargin = px(22) })
            addView(retry, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { topMargin = px(22) })
            addView(Button(context, null, android.R.attr.borderlessButtonStyle).apply {
                text = "App settings"
                setOnClickListener { settings() }
            }, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { topMargin = px(8) })
        }
        frame.addView(wait, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        words.text = "Waking up the farm..."
        small.text = "The first time takes up to a minute."
        bars(color(R.color.page))
    }

    private fun color(id: Int) = resources.getColor(id, theme)

    private fun settings() = startActivity(Intent(this, SettingsActivity::class.java))

    // ------------------------------------------------ the pages
    @SuppressLint("SetJavaScriptEnabled")
    private fun webView() {
        web = WebView(this)
        web.visibility = View.INVISIBLE
        web.setBackgroundColor(color(R.color.page))
        frame.addView(web, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        web.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            mediaPlaybackRequiresUserGesture = false          // (the music starts by itself in party mode)
            allowFileAccess = false
            allowContentAccess = false
            textZoom = 100
            userAgentString = "$userAgentString NevetApp/${Nevet.version(this@MainActivity).substringBefore(' ')}"
        }
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, true)       // (the music players' own)
        web.addJavascriptInterface(Bridge(), "NevetPhone")
        web.setDownloadListener { url, _, disposition, mime, _ ->
            when {
                url.startsWith("blob:") || url.startsWith("data:") ->
                    web.evaluateJavascript("window.__nevetSave && __nevetSave(${JSONObject.quote(url)}, '')", null)
                url.startsWith(home) -> download(url, URLUtil.guessFileName(url, disposition, mime), mime)
                else -> outside(Uri.parse(url))
            }
        }
        web.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, r: WebResourceRequest): Boolean {
                val u = r.url
                if (u.scheme == "nevet-app") {
                    if (r.isForMainFrame) settings()
                    return true
                }
                if (!r.isForMainFrame) return u.scheme != "http" && u.scheme != "https"
                if (u.host == Uri.parse(home).host && (u.scheme == "http" || u.scheme == "https")) return false
                outside(u)
                return true
            }

            override fun onPageStarted(view: WebView, url: String, icon: Bitmap?) = helpers()

            override fun onPageFinished(view: WebView, url: String) {
                helpers()
                if (!broke && url.startsWith(home) && home.isNotEmpty()) {
                    web.visibility = View.VISIBLE
                    wait.visibility = View.GONE
                }
            }

            override fun onReceivedError(view: WebView, r: WebResourceRequest, e: WebResourceError) {
                if (r.isForMainFrame) lost()
            }

            override fun onRenderProcessGone(view: WebView, d: RenderProcessGoneDetail): Boolean {
                recreate()                                    // (the phone ran out of memory: start the page again)
                return true
            }
        }
        web.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(v: WebView, done: ValueCallback<Array<Uri>>, p: FileChooserParams): Boolean {
                pick?.onReceiveValue(null)
                pick = done
                return try {
                    // (any file: phones often don't know what a .json or a .mid is)
                    val any = Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*")
                    startActivityForResult(Intent.createChooser(any, "Choose a file"), PICK)
                    true
                } catch (e: ActivityNotFoundException) {
                    pick = null
                    false
                }
            }

            override fun onShowCustomView(view: View, done: CustomViewCallback) {
                if (full != null) { done.onCustomViewHidden(); return }
                full = view
                fullDone = done
                view.setBackgroundColor(Color.BLACK)
                frame.addView(view, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
                hideBars(true)
            }

            override fun onHideCustomView() {
                full?.let { frame.removeView(it) }
                full = null
                fullDone = null
                hideBars(false)
            }
        }
    }

    /** What a page in a browser has and one in a WebView doesn't: saving files, sharing, the bar's colour. */
    private fun helpers() = web.evaluateJavascript("""(function () {
  if (window.__nevetSave) return;
  var word = '$word';
  window.__nevetSave = function (url, name) {
    fetch(url).then(function (r) { return r.blob(); }).then(function (b) {
      var f = new FileReader();
      f.onload = function () { NevetPhone.save(word, name || 'nevet', b.type || '', String(f.result).split(',')[1] || ''); };
      f.readAsDataURL(b);
    });
  };
  var ours = function (a) { return a && a.hasAttribute && a.hasAttribute('download') && /^(blob|data):/.test(a.href || ''); };
  var click = HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click = function () { if (ours(this)) __nevetSave(this.href, this.download); else click.call(this); };
  document.addEventListener('click', function (e) {
    var a = e.target && e.target.closest && e.target.closest('a[download]');
    if (ours(a)) { e.preventDefault(); __nevetSave(a.href, a.download); }
  }, true);
  if (!navigator.share) navigator.share = function (d) {
    d = d || {};
    NevetPhone.share(word, d.title || '', [d.text, d.url].filter(Boolean).join('\n'));
    return Promise.resolve();
  };
  var bar = function () {
    var m = document.querySelector('meta[name="theme-color"]');
    if (m && m.content) NevetPhone.bar(word, m.content);
  };
  var go = function () {
    bar();
    if (window.MutationObserver && document.head) new MutationObserver(bar).observe(document.head, { subtree: true, attributes: true, attributeFilter: ['content'] });
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', go); else go();
})();""", null)

    private inner class Bridge {
        @JavascriptInterface
        fun save(w: String, name: String, mime: String, data: String) {
            if (w != word) return
            val bytes = Base64.decode(data, Base64.DEFAULT)
            keep(name, mime) { bytes.inputStream() }
        }

        @JavascriptInterface
        fun share(w: String, title: String, text: String) {
            if (w != word) return
            main.post {
                startActivity(Intent.createChooser(Intent(Intent.ACTION_SEND).setType("text/plain")
                    .putExtra(Intent.EXTRA_SUBJECT, title).putExtra(Intent.EXTRA_TEXT, text), title.ifEmpty { "Share" }))
            }
        }

        @JavascriptInterface
        fun bar(w: String, c: String) {
            if (w != word) return
            main.post { try { bars(Color.parseColor(c)) } catch (e: IllegalArgumentException) { } }
        }
    }

    private fun outside(u: Uri) {
        if (u.scheme !in listOf("http", "https", "mailto", "tel", "geo", "sms", "whatsapp")) return
        try {
            startActivity(Intent(Intent.ACTION_VIEW, u).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } catch (e: ActivityNotFoundException) {
            toast("There's no app here that opens this.")
        }
    }

    // ------------------------------------------------ files
    private fun download(url: String, name: String, mime: String?) {
        val cookies = CookieManager.getInstance().getCookie(url)
        Thread {
            keep(name, mime ?: "") {
                val con = URL(url).openConnection() as HttpURLConnection
                if (cookies != null) con.setRequestProperty("Cookie", cookies)
                if (con.responseCode != 200) throw IOException("answer ${con.responseCode}")
                con.inputStream
            }
        }.start()
    }

    /** Into the phone's Downloads folder. */
    private fun keep(asked: String, mime: String, from: () -> InputStream) {
        val name = asked.replace(Regex("[\\\\/:*?\"<>|\\p{Cntrl}]"), "_").take(120).ifEmpty { "nevet" }
        try {
            if (Build.VERSION.SDK_INT >= 29) {
                val v = ContentValues().apply {
                    put(MediaStore.Downloads.DISPLAY_NAME, name)
                    if (mime.isNotEmpty()) put(MediaStore.Downloads.MIME_TYPE, mime.substringBefore(';'))
                }
                val uri = contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v) ?: throw IOException("no Downloads folder")
                contentResolver.openOutputStream(uri)!!.use { out -> from().use { it.copyTo(out) } }
                toast("Saved to Downloads: $name")
            } else {
                val dir = getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS) ?: throw IOException("no storage")
                File(dir, name).outputStream().use { out -> from().use { it.copyTo(out) } }
                toast("Saved: ${File(dir, name).path}")
            }
        } catch (e: Exception) {
            toast("Couldn't save it: ${e.message}")
        }
    }

    private fun toast(t: String) = main.post { Toast.makeText(this, t, Toast.LENGTH_LONG).show() }

    override fun onActivityResult(code: Int, result: Int, data: Intent?) {
        super.onActivityResult(code, result, data)
        if (code == PICK) {
            val u = data?.data
            pick?.onReceiveValue(if (result == RESULT_OK && u != null) arrayOf(u) else null)
            pick = null
        }
    }

    // ------------------------------------------------ the phone's own bars and Back
    @Suppress("DEPRECATION")
    private fun bars(c: Int) {
        window.statusBarColor = c
        val light = Color.red(c) * 0.3 + Color.green(c) * 0.59 + Color.blue(c) * 0.11 > 150
        var dark = View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR           // (dark icons on a light bar)
        if (Build.VERSION.SDK_INT >= 26) {
            window.navigationBarColor = c
            dark = dark or View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR
        }
        val v = window.decorView
        v.systemUiVisibility = if (light) v.systemUiVisibility or dark else v.systemUiVisibility and dark.inv()
    }

    @Suppress("DEPRECATION")
    private fun hideBars(hide: Boolean) {
        val all = View.SYSTEM_UI_FLAG_FULLSCREEN or View.SYSTEM_UI_FLAG_HIDE_NAVIGATION or View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
        val v = window.decorView
        v.systemUiVisibility = if (hide) v.systemUiVisibility or all else v.systemUiVisibility and all.inv()
    }

    @Deprecated("Back is handled here: out of full screen, then the page before, then out of the app")
    override fun onBackPressed() {
        when {
            full != null -> fullDone?.onCustomViewHidden()
            web.visibility == View.VISIBLE && web.canGoBack() -> web.goBack()
            else -> moveTaskToBack(true)
        }
    }

    companion object {
        private const val PICK = 7
    }
}
