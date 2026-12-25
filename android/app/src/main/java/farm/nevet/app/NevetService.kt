package farm.nevet.app

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.content.pm.ServiceInfo
import android.net.wifi.WifiManager
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager

/** Keeps Nevet running: holds the Python process, starts it again when it ends, and shows the notification. */
class NevetService : Service() {
    companion object {
        const val STOP = "farm.nevet.app.STOP"
        const val RESTART = "farm.nevet.app.RESTART"
        private const val CHANNEL = "running"
        private const val NOTE = 1
    }

    private val main = Handler(Looper.getMainLooper())
    private var bound: ServiceConnection? = null
    private var stopping = false
    private var quick = 0                    // times in a row that Python ended soon after it started
    private var startedAt = 0L
    private var cpu: PowerManager.WakeLock? = null
    private var radio: WifiManager.WifiLock? = null
    private var shown = ""

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        foreground()
        when (intent?.action) {
            STOP -> {
                Nevet.prefs(this).edit().putBoolean("stopped", true).apply()
                end()
                return START_NOT_STICKY
            }
            RESTART -> {
                Nevet.prefs(this).edit().putBoolean("stopped", false).apply()
                quick = 0
                if (bound != null) endPython { again(0) } else hold()
            }
            else -> {
                if (Nevet.other(this).isNotEmpty() || Nevet.stopped(this)) {
                    end()
                    return START_NOT_STICKY
                }
                if (bound == null) hold()
            }
        }
        locks()
        main.removeCallbacks(tick)
        main.post(tick)
        return START_STICKY
    }

    // ------------------------------------------------ Python's process
    private fun hold() {
        if (stopping || bound != null) return
        Nevet.say(this, "starting")
        startedAt = System.currentTimeMillis()
        val c = object : ServiceConnection {
            override fun onServiceConnected(name: ComponentName?, service: IBinder?) {}
            override fun onServiceDisconnected(name: ComponentName?) {      // the process ended
                if (bound !== this) return
                quick = if (System.currentTimeMillis() - startedAt < 60_000) quick + 1 else 0
                again(if (quick < 3) 500L else minOf(60_000L, 5_000L * quick))
            }
        }
        bound = c
        bindService(Intent(this, PyService::class.java), c, Context.BIND_AUTO_CREATE or Context.BIND_IMPORTANT)
    }

    private fun letGo() {
        bound?.let { try { unbindService(it) } catch (e: IllegalArgumentException) { } }
        bound = null
    }

    private fun again(after: Long) {
        letGo()
        main.postDelayed({ hold() }, after)
    }

    /** Ask Nevet to finish what it's doing and end; if it can't be asked, end its process. */
    private fun endPython(then: () -> Unit) {
        val c = bound
        letGo()                                                   // (so its end isn't taken for a crash)
        val pid = Nevet.status(this).optInt("pid", 0)
        Thread {
            try {
                if (c != null) Nevet.json(this, "restart", post = true, timeout = 4000)
                Thread.sleep(1500)
            } catch (e: Exception) {
            }
            if (c != null && pid > 0 && pid != android.os.Process.myPid()) android.os.Process.killProcess(pid)
            Thread.sleep(300)
            main.post(then)
        }.start()
    }

    private fun end() {
        if (stopping) return
        stopping = true
        main.removeCallbacks(tick)
        endPython {
            stopping = false
            if (!Nevet.stopped(this) && Nevet.other(this).isEmpty()) {       // (opened again meanwhile)
                hold()
                main.post(tick)
                return@endPython
            }
            Nevet.say(this, "stopped")
            if (Build.VERSION.SDK_INT >= 24) stopForeground(STOP_FOREGROUND_REMOVE)
            stopSelf()
        }
    }

    override fun onDestroy() {
        main.removeCallbacksAndMessages(null)
        letGo()
        cpu?.let { if (it.isHeld) it.release() }
        radio?.let { if (it.isHeld) it.release() }
        super.onDestroy()
    }

    // ------------------------------------------------ staying awake for the others on the Wi-Fi
    @Suppress("DEPRECATION")
    private fun locks() {
        val want = Nevet.awake(this)
        if (cpu == null) cpu = (getSystemService(POWER_SERVICE) as PowerManager)
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "nevet:server").apply { setReferenceCounted(false) }
        if (radio == null) radio = (applicationContext.getSystemService(WIFI_SERVICE) as WifiManager)
            .createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "nevet:server").apply { setReferenceCounted(false) }
        if (want) { cpu?.acquire(); radio?.acquire() } else { cpu?.release(); radio?.release() }
    }

    // ------------------------------------------------ the notification
    private val tick = object : Runnable {
        override fun run() {
            val text = text()
            if (text != shown) {
                shown = text
                (getSystemService(NOTIFICATION_SERVICE) as NotificationManager).notify(NOTE, note(text))
            }
            main.postDelayed(this, if (text.startsWith("Starting")) 2000 else 20_000)
        }
    }

    private fun text(): String {
        val s = Nevet.status(this)
        return when (s.optString("state")) {
            "running" -> {
                val lan = if (Nevet.wifi(this)) Nevet.lan() else null
                if (lan != null) "Others on the Wi-Fi: http://$lan:${s.optInt("port")}" else "On this phone"
            }
            "failed" -> "It couldn't start. Tap to see why."
            else -> "Starting..."
        }
    }

    private fun foreground() {
        if (Build.VERSION.SDK_INT >= 26) {
            (getSystemService(NOTIFICATION_SERVICE) as NotificationManager).createNotificationChannel(
                NotificationChannel(CHANNEL, "Nevet is running", NotificationManager.IMPORTANCE_LOW).apply { setShowBadge(false) })
        }
        shown = text()
        if (Build.VERSION.SDK_INT >= 34) startForeground(NOTE, note(shown), ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
        else startForeground(NOTE, note(shown))
    }

    private fun note(text: String): Notification {
        val fixed = PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), fixed)
        val stop = PendingIntent.getService(this, 1, Intent(this, NevetService::class.java).setAction(STOP), fixed)
        @Suppress("DEPRECATION")
        val b = if (Build.VERSION.SDK_INT >= 26) Notification.Builder(this, CHANNEL) else Notification.Builder(this)
        return b.setSmallIcon(R.drawable.ic_notify).setColor(0xFF3C8049.toInt())
            .setContentTitle("Nevet is running").setContentText(text)
            .setContentIntent(open).setOngoing(true).setShowWhen(false).setOnlyAlertOnce(true)
            .addAction(Notification.Action.Builder(null, "Stop", stop).build())
            .build()
    }
}
