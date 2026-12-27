package farm.nevet.app

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Notification
import android.app.PendingIntent
import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.os.Build
import android.util.Log
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/**
 * The app updates itself: nevet-app.json beside the APK on GitHub says which build is the newest. It's fetched, checked
 * (its SHA-256, its name, that it's newer) and given to Android, which only takes it if it's signed with this app's key.
 * (Nevet's own code, the pages and the server, is updated separately by nevet_main.py, and far more often.)
 */
object Updater {
    private const val FROM = "https://github.com/surgeon13/nevet/releases/download/android"
    private const val JOB = 77
    private const val IDLE = 600                 // seconds since anyone used Nevet, before the app restarts to update
    private const val MOST = 300L * 1024 * 1024
    const val RESULT = "farm.nevet.app.INSTALLED"

    @Volatile var visible = 0                    // screens of this app being looked at

    /** The emulator test (android/smoke.py) puts another address in this file; only the app and root can write here. */
    private fun other(c: Context) = File(Nevet.root(c), "update_from").let { if (it.isFile) it.readText().trim() else "" }

    fun mine(c: Context): Long {
        val p = c.packageManager.getPackageInfo(c.packageName, 0)
        @Suppress("DEPRECATION")
        return if (Build.VERSION.SDK_INT >= 28) p.longVersionCode else p.versionCode.toLong()
    }

    /** Installed by F-Droid or an app like it? Then the app's updates come from there. */
    fun store(c: Context): Boolean {
        val by = try {
            if (Build.VERSION.SDK_INT >= 30) c.packageManager.getInstallSourceInfo(c.packageName).installingPackageName
            else @Suppress("DEPRECATION") c.packageManager.getInstallerPackageName(c.packageName)
        } catch (e: Exception) { null } ?: return false
        return by.contains("fdroid") || by.contains("droidify")
    }

    /** A newer build we've heard of. */
    fun known(c: Context) = !store(c) && Nevet.prefs(c).getLong("app_new", 0) > mine(c)

    /** Has the phone's owner let this app install updates? */
    fun allowed(c: Context) = Build.VERSION.SDK_INT < 26 || c.packageManager.canRequestPackageInstalls()

    private fun get(url: String): HttpURLConnection {
        val con = URL(url).openConnection() as HttpURLConnection
        con.connectTimeout = 15_000
        con.readTimeout = 60_000
        con.setRequestProperty("User-Agent", "Nevet-Android")
        if (con.responseCode != 200) throw IOException("the download page answered ${con.responseCode}")
        return con
    }

    /** What the newest build is, or null when this is it. */
    fun look(c: Context): JSONObject? {
        val o = JSONObject(get("${other(c).ifEmpty { FROM }}/nevet-app.json").inputStream.use { it.readBytes().toString(Charsets.UTF_8) })
        val code = o.getLong("code")
        Nevet.prefs(c).edit().putLong("app_new", code).apply()
        return if (code > mine(c)) o else null
    }

    /** The new APK, fetched (once) and checked. */
    fun fetch(c: Context, o: JSONObject): File {
        val f = File(c.cacheDir, "nevet-${o.getLong("code")}.apk")
        val want = o.getString("sha256").lowercase()
        c.cacheDir.listFiles()?.forEach { if (it.name.startsWith("nevet-") && it != f) it.delete() }
        if (!f.isFile || sha(f) != want) {
            val part = File(f.path + ".part")
            var n = 0L
            get("${other(c).ifEmpty { FROM }}/nevet.apk").inputStream.use { i ->
                part.outputStream().use { out ->
                    val b = ByteArray(256 * 1024)
                    while (true) {
                        val k = i.read(b)
                        if (k < 0) break
                        n += k
                        if (n > MOST) throw IOException("the download is far too big")
                        out.write(b, 0, k)
                    }
                }
            }
            if (sha(part) != want) {
                part.delete()
                throw IOException("the download didn't arrive whole. Try again in a few minutes.")
            }
            if (!part.renameTo(f)) throw IOException("no room for the download")
        }
        val p = c.packageManager.getPackageArchiveInfo(f.path, 0)
        if (p == null || p.packageName != c.packageName) {
            f.delete()
            throw IOException("that isn't the Nevet app")
        }
        return f
    }

    private fun sha(f: File): String {
        val d = MessageDigest.getInstance("SHA-256")
        f.inputStream().use { i ->
            val b = ByteArray(256 * 1024)
            while (true) {
                val k = i.read(b)
                if (k < 0) break
                d.update(b, 0, k)
            }
        }
        return d.digest().joinToString("") { "%02x".format(it) }
    }

    /** Hands it to Android. It installs without a question where it may (Android 12 and newer), or InstallReceiver asks. */
    fun install(c: Context, f: File) {
        val installer = c.packageManager.packageInstaller
        installer.mySessions.forEach { try { installer.abandonSession(it.sessionId) } catch (e: RuntimeException) { } }
        val p = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL)
        p.setAppPackageName(c.packageName)
        p.setSize(f.length())
        if (Build.VERSION.SDK_INT >= 31) p.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
        val id = installer.createSession(p)
        installer.openSession(id).use { s ->
            s.openWrite("nevet.apk", 0, f.length()).use { out ->
                f.inputStream().use { it.copyTo(out, 256 * 1024) }
                s.fsync(out)
            }
            val flags = PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0)
            s.commit(PendingIntent.getBroadcast(c, id, Intent(c, InstallReceiver::class.java).setAction(RESULT), flags).intentSender)
        }
    }

    // ------------------------------------------------ by itself, twice a day
    fun plan(c: Context) {
        val jobs = c.getSystemService(Context.JOB_SCHEDULER_SERVICE) as JobScheduler
        if (!Nevet.updates(c) || store(c)) { jobs.cancel(JOB); return }
        if (jobs.allPendingJobs.any { it.id == JOB }) return
        jobs.schedule(JobInfo.Builder(JOB, ComponentName(c, UpdateJob::class.java))
            .setPeriodic(12 * 3600_000L).setPersisted(true)
            .setRequiredNetworkType(JobInfo.NETWORK_TYPE_UNMETERED)               // (40 MB: not on the phone's data)
            .build())
    }

    /** One look, from the job. False: somebody is using Nevet, so later. */
    fun byItself(c: Context): Boolean {
        val o = look(c) ?: return true
        val code = o.getLong("code")
        if (!allowed(c)) {
            tell(c, code, "Tap to let it update itself.", Intent(c, SettingsActivity::class.java))
            return true
        }
        if (Nevet.prefs(c).getLong("app_asked", 0) == code) return true           // (it's waiting for a tap already)
        val f = fetch(c, o)
        if (visible > 0) return false
        if (Nevet.port(c) > 0 && other(c).isEmpty()) {
            val idle = try { Nevet.json(c, "status").optDouble("idle", 0.0) } catch (e: IOException) { 1e9 }
            if (idle < IDLE) return false
        }
        install(c, f)
        return true
    }

    /** Once for each new build. */
    fun tell(c: Context, code: Long, text: String, open: Intent) {
        if (Nevet.prefs(c).getLong("app_told", 0) == code) return
        Nevet.prefs(c).edit().putLong("app_told", code).apply()
        val notes = c.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if (Build.VERSION.SDK_INT >= 26) notes.createNotificationChannel(NotificationChannel("updates", "App updates", NotificationManager.IMPORTANCE_DEFAULT))
        @Suppress("DEPRECATION")
        val b = if (Build.VERSION.SDK_INT >= 26) Notification.Builder(c, "updates") else Notification.Builder(c)
        notes.notify(2, b.setSmallIcon(R.drawable.ic_notify).setColor(0xFF3C8049.toInt())
            .setContentTitle("There's a newer Nevet app").setContentText(text).setAutoCancel(true)
            .setContentIntent(PendingIntent.getActivity(c, 2, open.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT))
            .build())
    }
}

class UpdateJob : JobService() {
    override fun onStartJob(p: JobParameters): Boolean {
        Thread {
            val done = try {
                Updater.byItself(this)
            } catch (e: Exception) {
                Log.w("Nevet", "app update: $e")
                true                                                              // (no internet, GitHub busy: next time)
            }
            jobFinished(p, !done)
        }.start()
        return true
    }

    override fun onStopJob(p: JobParameters) = true
}

/** How an update went: Android wants a tap first, or it couldn't be installed. (When it works, this app is replaced.) */
class InstallReceiver : BroadcastReceiver() {
    override fun onReceive(c: Context, i: Intent) {
        if (i.action != Updater.RESULT) return
        when (val how = i.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                @Suppress("DEPRECATION")
                val ask = (if (Build.VERSION.SDK_INT >= 33) i.getParcelableExtra(Intent.EXTRA_INTENT, Intent::class.java) else i.getParcelableExtra(Intent.EXTRA_INTENT)) ?: return
                if (Updater.visible > 0) c.startActivity(ask.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                else {
                    val code = Nevet.prefs(c).getLong("app_new", 0)
                    Nevet.prefs(c).edit().putLong("app_asked", code).apply()
                    Updater.tell(c, code, "Tap to update it.", Intent(c, SettingsActivity::class.java))
                }
            }
            PackageInstaller.STATUS_SUCCESS -> Unit
            else -> {
                val why = i.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE) ?: "Android said $how"
                Log.w("Nevet", "the app wasn't updated: $why")
                Nevet.prefs(c).edit().putString("app_error", if (how == PackageInstaller.STATUS_FAILURE_ABORTED) "" else why).apply()
            }
        }
    }
}
