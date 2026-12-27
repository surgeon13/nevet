package farm.nevet.app

import android.app.Application
import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import android.net.Uri
import org.json.JSONException
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.Inet4Address
import java.net.NetworkInterface
import java.net.URL

class App : Application() {
    override fun onCreate() {
        super.onCreate()
        if (android.os.Build.VERSION.SDK_INT < 28 || getProcessName() == packageName) Updater.plan(this)
    }
}

/** What the screens and the service share: the settings, what Python says it's doing, and how to talk to it. */
object Nevet {
    const val APK = "https://github.com/surgeon13/nevet/releases/download/android/nevet.apk"

    fun prefs(c: Context): SharedPreferences = c.getSharedPreferences("nevet", Context.MODE_PRIVATE)

    // The settings (App settings on the screen)
    fun other(c: Context): String = prefs(c).getString("other", "") ?: ""        // another Nevet's address, or "" for this phone's own
    fun boot(c: Context) = prefs(c).getBoolean("boot", true)
    fun wifi(c: Context) = prefs(c).getBoolean("wifi", true)
    fun awake(c: Context) = prefs(c).getBoolean("awake", true)
    fun updates(c: Context) = prefs(c).getBoolean("updates", true)
    fun stopped(c: Context) = prefs(c).getBoolean("stopped", false)              // stopped by hand: stays off until opened

    fun version(c: Context): String {
        val p = c.packageManager.getPackageInfo(c.packageName, 0)
        @Suppress("DEPRECATION")
        return "${p.versionName} (${p.versionCode})"
    }

    // Python's side (nevet_main.py) keeps everything under this folder and says how it's doing in state/status.json
    fun root(c: Context) = File(c.filesDir, "nevet")
    private fun statusFile(c: Context) = File(root(c), "state/status.json")

    fun status(c: Context): JSONObject = try {
        JSONObject(statusFile(c).readText())
    } catch (e: IOException) {
        JSONObject()
    } catch (e: JSONException) {
        JSONObject()
    }

    fun say(c: Context, state: String) {
        val s = status(c).put("state", state).put("port", JSONObject.NULL).put("error", "")
        val f = statusFile(c)
        f.parentFile?.mkdirs()
        val tmp = File(f.path + ".app")
        tmp.writeText(s.toString())
        tmp.renameTo(f)
    }

    /** The port Nevet answers on, or 0 when it isn't up. */
    fun port(c: Context): Int = status(c).let { if (it.optString("state") == "running") it.optInt("port", 0) else 0 }

    fun ask(c: Context, what: String, post: Boolean = false, timeout: Int = 15000): HttpURLConnection {
        val port = port(c)
        if (port == 0) throw IOException("Nevet isn't running on this phone")
        val con = URL("http://127.0.0.1:$port/_app/$what").openConnection() as HttpURLConnection
        con.connectTimeout = 5000
        con.readTimeout = timeout
        con.setRequestProperty("X-Nevet-App", File(root(c), "state/key").readText().trim())
        if (post) {
            con.requestMethod = "POST"
            con.doOutput = true
            con.outputStream.close()
        }
        if (con.responseCode != 200) throw IOException("Nevet answered ${con.responseCode}")
        return con
    }

    fun json(c: Context, what: String, post: Boolean = false, timeout: Int = 15000): JSONObject =
        JSONObject(ask(c, what, post, timeout).inputStream.use { it.readBytes().toString(Charsets.UTF_8) })

    /** Is there a Nevet at this address? */
    fun answers(address: String): Boolean = try {
        val con = URL("$address/healthz").openConnection() as HttpURLConnection
        con.connectTimeout = 6000
        con.readTimeout = 6000
        con.responseCode == 200 && con.inputStream.use { it.readBytes().toString(Charsets.UTF_8).trim() } == "ok"
    } catch (e: Exception) {
        false
    }

    /** "192.168.1.20:8000" -> "http://192.168.1.20:8000"; "" if it can't be an address. */
    fun clean(typed: String): String {
        var a = typed.trim()
        if (a.isEmpty()) return ""
        if (!a.contains("://")) a = "http://$a"
        val u = Uri.parse(a)
        val host = u.host ?: return ""
        if (u.scheme != "http" && u.scheme != "https") return ""
        return "${u.scheme}://$host" + if (u.port > 0) ":${u.port}" else ""
    }

    /** This phone's address on the Wi-Fi, for the others there. */
    fun lan(): String? = try {
        NetworkInterface.getNetworkInterfaces().toList()
            .filter { it.isUp && !it.isLoopback }
            .sortedBy { if (it.name.startsWith("wlan")) 0 else if (it.name.startsWith("ap") || it.name.startsWith("swlan")) 1 else 2 }
            .flatMap { it.inetAddresses.toList() }
            .firstOrNull { it is Inet4Address && it.isSiteLocalAddress }?.hostAddress
    } catch (e: Exception) {
        null
    }

    fun start(c: Context) {
        prefs(c).edit().putBoolean("stopped", false).apply()
        val i = Intent(c, NevetService::class.java)
        if (android.os.Build.VERSION.SDK_INT >= 26) c.startForegroundService(i) else c.startService(i)
    }

    fun command(c: Context, action: String) {
        c.startService(Intent(c, NevetService::class.java).setAction(action))
    }
}
