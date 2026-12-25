package farm.nevet.app

import android.app.Service
import android.content.Intent
import android.os.Binder
import android.os.Build
import android.os.IBinder
import android.os.Process
import android.util.Log
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONObject
import java.io.File

/** Python in a process of its own: when Nevet restarts (a new version), the process ends and NevetService starts another. */
class PyService : Service() {
    override fun onBind(intent: Intent?): IBinder = Binder()

    override fun onCreate() {
        super.onCreate()
        Thread({
            try {
                val bundle = File(filesDir, "webapp.zip")
                assets.open("webapp.zip").use { a -> bundle.outputStream().use { a.copyTo(it) } }
                Python.start(AndroidPlatform(this))
                val options = JSONObject()
                    .put("wifi", Nevet.wifi(this)).put("updates", Nevet.updates(this))
                    .put("device", "${Build.MANUFACTURER} ${Build.MODEL} (Nevet app, Android ${Build.VERSION.RELEASE})")
                Python.getInstance().getModule("nevet_main")
                    .callAttr("run", Nevet.root(this).path, bundle.path, Nevet.version(this), options.toString())
            } catch (e: Throwable) {
                Log.e("Nevet", "Python stopped", e)
                Process.killProcess(Process.myPid())
            }
        }, "nevet").start()
    }
}
