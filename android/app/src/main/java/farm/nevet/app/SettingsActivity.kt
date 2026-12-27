package farm.nevet.app

import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.content.ActivityNotFoundException
import android.content.Intent
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.provider.Settings
import android.text.InputType
import android.view.MenuItem
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.RadioButton
import android.widget.RadioGroup
import android.widget.ScrollView
import android.widget.Switch
import android.widget.TextView
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** The app's own settings: which Nevet it shows, how it runs, backups and moving a farm in. */
@SuppressLint("SetTextI18n", "UseSwitchCompatOrMaterialCode")
class SettingsActivity : Activity() {
    private val main = Handler(Looper.getMainLooper())
    private lateinit var page: LinearLayout
    private lateinit var now: TextView
    private lateinit var newer: Button
    private lateinit var battery: Button
    private lateinit var allow: Button
    private lateinit var own: LinearLayout
    private var busy: AlertDialog? = null

    private fun px(n: Int) = (n * resources.displayMetrics.density).toInt()
    private fun color(id: Int) = resources.getColor(id, theme)

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        actionBar?.setDisplayHomeAsUpEnabled(true)
        page = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(px(14), px(8), px(14), px(28)) }
        setContentView(ScrollView(this).apply { addView(page) })

        val status = card("Nevet")
        now = words(status, "")
        newer = button(status, "Update the app") { appUpdate() }

        which()

        val up = card("Updates")
        switch(up, "Update by itself", "New tested versions of Nevet and of this app, when nobody is using it. The app itself only on Wi-Fi.", "updates", true, restart = true) { Updater.plan(this) }
        allow = button(up, "Let the app install its updates") { allowInstalls() }
        button(up, "Look for an update now") { update() }

        own = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        page.addView(own)
        val run = card("Running", own)
        switch(run, "Start with the phone", "Nevet comes up by itself when the phone does.", "boot", true)
        switch(run, "Others on the Wi-Fi can join", "Heroes with an account can open it from their own phones.", "wifi", true, restart = true)
        switch(run, "Stay awake", "Keeps answering while the screen is off. Best with the charger in.", "awake", true, restart = true)
        battery = button(run, "Let it run without battery limits") {
            view(Uri.parse("package:$packageName"), Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS)
        }
        button(run, "Restart Nevet") { Nevet.command(this, NevetService.RESTART) }
        button(run, "Stop Nevet") {
            ask("Stop Nevet?", "Nobody can open it until you open this app again.", "Stop") {
                Nevet.command(this, NevetService.STOP)
                finishAffinity()
            }
        }

        val data = card("The farm on this phone", own)
        words(data, "Uninstalling the app deletes its farm, so save a backup now and then. It holds everything, with passwords and settings: keep it to yourself.")
        button(data, "Save a backup") {
            val day = SimpleDateFormat("yyyy-MM-dd", Locale.US).format(Date())
            choose(Intent(Intent.ACTION_CREATE_DOCUMENT).setType("application/zip").putExtra(Intent.EXTRA_TITLE, "nevet-backup-$day.zip"), SAVE)
        }
        words(data, "From Termux: run  nevet update  and then  nevet backup  there, and choose the file it makes in the phone's Nevet folder.")
        button(data, "Bring a farm in") { choose(Intent(Intent.ACTION_OPEN_DOCUMENT).setType("*/*"), LOAD) }
    }

    override fun onStart() {
        super.onStart()
        Updater.visible++
        main.post(tick)
    }

    override fun onStop() {
        super.onStop()
        Updater.visible--
        main.removeCallbacks(tick)
    }

    override fun onDestroy() {
        busy?.dismiss()
        super.onDestroy()
    }

    override fun onOptionsItemSelected(item: MenuItem): Boolean {
        if (item.itemId == android.R.id.home) finish()
        return true
    }

    // ------------------------------------------------ how it's doing
    private val tick = object : Runnable {
        override fun run() {
            val c = this@SettingsActivity
            val s = Nevet.status(c)
            val other = Nevet.other(c)
            val lan = Nevet.lan()
            now.text = when {
                other.isNotEmpty() -> "Showing the Nevet at $other"
                s.optString("state") == "running" -> {
                    val port = s.optInt("port")
                    "Running on this phone" + if (Nevet.wifi(c) && lan != null) "\nOthers on the Wi-Fi open  http://$lan:$port" else ""
                }
                s.optString("state") == "failed" -> "It couldn't start:\n${s.optString("error")}"
                s.optString("state") == "stopped" -> "Stopped"
                else -> "Starting..."
            } + "\nVersion ${s.optString("commit").ifEmpty { "-" }}, app ${Nevet.version(c)}"
            newer.visibility = if (!Updater.store(c) && (s.optBoolean("new_app") || Updater.known(c))) View.VISIBLE else View.GONE
            allow.visibility = if (Updater.allowed(c) || Updater.store(c)) View.GONE else View.VISIBLE
            own.visibility = if (other.isEmpty()) View.VISIBLE else View.GONE
            val power = getSystemService(POWER_SERVICE) as PowerManager
            battery.visibility = if (power.isIgnoringBatteryOptimizations(packageName)) View.GONE else View.VISIBLE
            main.postDelayed(this, 1500)
        }
    }

    // ------------------------------------------------ this phone's Nevet, or another one
    private fun which() {
        val box = card("Which Nevet")
        val here = RadioButton(this).apply { id = View.generateViewId(); text = "This phone's own"; textSize = 16f; minHeight = px(48) }
        val there = RadioButton(this).apply { id = View.generateViewId(); text = "Another one (a Raspberry Pi, another phone)"; textSize = 16f; minHeight = px(48) }
        val group = RadioGroup(this).apply { addView(here); addView(there) }
        val address = EditText(this).apply {
            hint = "192.168.1.20:8000"
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
            setText(Nevet.other(this@SettingsActivity).ifEmpty { Nevet.prefs(this@SettingsActivity).getString("last", "") })
        }
        val open = Button(this).apply { text = "Open it" }
        val more = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; addView(address); addView(open) }
        fun extra(on: Boolean) { more.visibility = if (on) View.VISIBLE else View.GONE }
        val other = Nevet.other(this).isNotEmpty()
        group.check(if (other) there.id else here.id)
        extra(other)
        group.setOnCheckedChangeListener { _, id ->
            extra(id == there.id)
            if (id == here.id && Nevet.other(this).isNotEmpty()) {
                Nevet.prefs(this).edit().putString("other", "").apply()
                Nevet.start(this)
            }
        }
        open.setOnClickListener {
            val a = Nevet.clean(address.text.toString())
            if (a.isEmpty()) {
                tell("That isn't an address", "Type it the way the other Nevet shows it, like 192.168.1.20:8000")
                return@setOnClickListener
            }
            working("Looking for it...") {
                val there2 = Nevet.answers(a)
                main.post {
                    if (there2) {
                        val mine = Nevet.other(this).isEmpty()
                        Nevet.prefs(this).edit().putString("other", a).putString("last", a).apply()
                        if (mine) Nevet.command(this, NevetService.STOP)
                        finish()
                    } else tell("No Nevet there", "$a doesn't answer. Is it on, and is this phone on the same Wi-Fi?")
                }
            }
        }
        box.addView(group)
        box.addView(more)
    }

    // ------------------------------------------------ updates, backups, bringing a farm in
    private fun update() = working("Looking for an update...") {
        val app = if (Updater.store(this)) null else Updater.look(this)
        val said = if (Nevet.other(this).isNotEmpty() || Nevet.port(this) == 0) "" else {
            val r = Nevet.json(this, "update", post = true, timeout = 180_000)
            when (r.optString("update")) {
                "ready" -> "There's a new version of Nevet. It's starting again with it."
                "current" -> "Nevet is the newest version."
                "needs_app" -> "The new Nevet needs the newer app."
                else -> "Couldn't look for a new Nevet: ${r.optString("error")}"
            }
        }
        main.post {
            if (app == null) tell("Update", (said + if (Updater.store(this)) "\nThe app itself gets its updates from the store it came from." else "\nThe app is the newest one.").trim())
            else ask("There's a newer app", "$said\nVersion ${app.optString("name")}. The farm stays as it is.".trim(), "Update the app") { appUpdate() }
        }
    }

    private fun allowInstalls() {
        ask("Let Nevet update itself?", "Android asks once: on the next screen, switch on \"Allow from this source\" for Nevet. It's only used for the app's own updates.", "Open it") {
            view(Uri.parse("package:$packageName"), Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES)
        }
    }

    private fun appUpdate() {
        if (!Updater.allowed(this)) return allowInstalls()
        Nevet.prefs(this).edit().putString("app_error", "").apply()
        working("Getting the newer app...") {
            val o = Updater.look(this)
            if (o == null) main.post { tell("Update", "The app is the newest one.") }
            else {
                Updater.install(this, Updater.fetch(this, o))
                for (i in 0 until 20) {                                  // (it's replaced and closes; or something is wrong)
                    Thread.sleep(500)
                    val wrong = Nevet.prefs(this).getString("app_error", "") ?: ""
                    if (wrong.isNotEmpty()) throw java.io.IOException(wrong)
                }
            }
        }
    }

    private fun choose(i: Intent, code: Int) {
        try {
            startActivityForResult(i.addCategory(Intent.CATEGORY_OPENABLE), code)
        } catch (e: ActivityNotFoundException) {
            tell("Can't open files", "This phone has no file picker.")
        }
    }

    override fun onActivityResult(code: Int, result: Int, data: Intent?) {
        super.onActivityResult(code, result, data)
        val uri = data?.data ?: return
        if (result != RESULT_OK) return
        if (code == SAVE) {
            working("Saving the farm...") {
                contentResolver.openOutputStream(uri, "wt")!!.use { out ->
                    Nevet.ask(this, "backup", timeout = 600_000).inputStream.use { it.copyTo(out) }
                }
                main.post { tell("Saved", "The whole farm is in that file. To put it on another phone, use \"Bring a farm in\" there.") }
            }
        } else if (code == LOAD) {
            ask("Bring this farm in?", "It takes the place of the farm on this phone now, which is kept aside in the app.", "Bring it in") { load(uri) }
        }
    }

    private fun load(uri: Uri) = working("Bringing the farm in...") {
        val root = Nevet.root(this)
        root.mkdirs()
        val part = File(root, "import.part")
        contentResolver.openInputStream(uri)!!.use { i -> part.outputStream().use { i.copyTo(it) } }
        val before = Nevet.status(this).optJSONObject("imported")?.optDouble("at") ?: 0.0
        if (!part.renameTo(File(root, "import.zip"))) throw java.io.IOException("no room for it")
        Nevet.command(this, NevetService.RESTART)
        var said = "It's taking long. Look at the farm in a minute."
        for (i in 0 until 240) {
            Thread.sleep(500)
            val r = Nevet.status(this).optJSONObject("imported") ?: continue
            if (r.optDouble("at") <= before) continue
            said = if (r.optBoolean("ok")) {
                "${r.optInt("heroes")} heroes and ${r.optInt("photos")} photos moved in. Everyone logs in with the password they had."
            } else "Nothing changed: ${r.optString("error")}"
            break
        }
        main.post { tell("The farm", said) }
    }

    // ------------------------------------------------ the small parts of the page
    private fun card(title: String, into: LinearLayout = page): LinearLayout {
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(px(16), px(12), px(16), px(12))
            background = GradientDrawable().apply { cornerRadius = px(14).toFloat(); setColor(color(R.color.card)) }
        }
        box.addView(TextView(this).apply { text = title; textSize = 18f; setTextColor(color(R.color.ink)); setPadding(0, 0, 0, px(4)) })
        into.addView(box, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = px(12) })
        return box
    }

    private fun words(box: LinearLayout, t: String) = TextView(this).apply {
        text = t
        textSize = 14f
        setTextColor(color(R.color.soft))
        setTextIsSelectable(true)
        setPadding(0, px(4), 0, px(6))
        box.addView(this)
    }

    private fun button(box: LinearLayout, t: String, then: () -> Unit) = Button(this).apply {
        text = t
        isAllCaps = false
        textSize = 15f
        setOnClickListener { then() }
        box.addView(this, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
    }

    private fun switch(box: LinearLayout, t: String, about: String, key: String, start: Boolean, restart: Boolean = false, then: () -> Unit = {}) {
        box.addView(Switch(this).apply {
            text = t
            textSize = 16f
            minHeight = px(44)
            setTextColor(color(R.color.ink))
            isChecked = Nevet.prefs(context).getBoolean(key, start)
            setOnCheckedChangeListener { _, on ->
                Nevet.prefs(context).edit().putBoolean(key, on).commit()       // (written now: Python's process reads it)
                if (restart && Nevet.other(context).isEmpty()) Nevet.command(context, NevetService.RESTART)
                then()
            }
        }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        box.addView(TextView(this).apply { text = about; textSize = 13f; setTextColor(color(R.color.soft)); setPadding(0, 0, px(56), px(8)) })
    }

    private fun view(u: Uri, action: String = Intent.ACTION_VIEW) {
        try {
            startActivity(Intent(action, u))
        } catch (e: ActivityNotFoundException) {
            tell("Can't open it here", u.toString())
        }
    }

    private fun tell(title: String, t: String) {
        if (!isFinishing && !isDestroyed) AlertDialog.Builder(this).setTitle(title).setMessage(t).setPositiveButton("OK", null).show()
    }

    private fun ask(title: String, t: String, yes: String, then: () -> Unit) {
        AlertDialog.Builder(this).setTitle(title).setMessage(t).setPositiveButton(yes) { _, _ -> then() }
            .setNegativeButton("Cancel", null).show()
    }

    /** Something slow, off the screen's own thread, with a note that it's going on. */
    private fun working(t: String, what: () -> Unit) {
        busy?.dismiss()
        busy = AlertDialog.Builder(this).setMessage(t).setCancelable(false).show()
        Thread {
            var wrong: String? = null
            try { what() } catch (e: Exception) { wrong = e.message ?: e.toString() }
            main.post {
                busy?.dismiss()
                busy = null
                wrong?.let { tell("That didn't work", it) }
            }
        }.start()
    }

    companion object {
        private const val SAVE = 11
        private const val LOAD = 12
    }
}
