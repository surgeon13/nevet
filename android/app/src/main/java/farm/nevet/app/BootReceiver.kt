package farm.nevet.app

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** Starts Nevet with the phone, and again after the app was updated. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(c: Context, intent: Intent) {
        val wanted = when (intent.action) {
            Intent.ACTION_BOOT_COMPLETED -> Nevet.boot(c)
            Intent.ACTION_MY_PACKAGE_REPLACED -> true
            else -> false
        }
        // (not before the app was opened for the first time, nor after "Stop", nor when it shows another Nevet)
        if (wanted && Nevet.prefs(c).getBoolean("opened", false) && !Nevet.stopped(c) && Nevet.other(c).isEmpty()) {
            try { Nevet.start(c) } catch (e: IllegalStateException) { android.util.Log.w("Nevet", "can't start with the phone", e) }
        }
    }
}
