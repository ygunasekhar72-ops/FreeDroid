package com.freehand.mobile

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.os.Binder
import android.os.IBinder
import androidx.core.app.NotificationCompat
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.util.concurrent.Executors

/**
 * Foreground service hosting:
 * 1. KeystoreVault (hardware-backed loopback credential broker)
 * 2. Embedded CPython 3.11 via Chaquopy running FreeHand's Control Plane in-process
 * 3. Isolated Alpine Linux rootfs + PRoot sandbox for real developer toolchains
 */
class FreehandService : Service() {

    inner class LocalBinder : Binder() {
        fun getService(): FreehandService = this@FreehandService
    }

    private val binder = LocalBinder()
    private val io = Executors.newSingleThreadExecutor()
    private lateinit var vault: KeystoreVault
    private lateinit var sandbox: ProotSandboxManager
    private lateinit var bootstrapper: RuntimeBootstrapper

    @Volatile var webUrl: String? = null
        private set
    @Volatile var currentStatus: String = "Preparing Freehand Mobile…"
        private set

    override fun onCreate() {
        super.onCreate()
        createNotificationChannel()
        startForeground(NOTIF_ID, buildNotification(currentStatus))
        vault = KeystoreVault(this).also { it.start() }
        sandbox = ProotSandboxManager(this).also { it.ensureDirectories() }
        bootstrapper = RuntimeBootstrapper(this)
        startEngine()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_RESTART) {
            restartEngine()
        }
        return START_STICKY
    }

    override fun onBind(intent: Intent?): IBinder = binder

    /**
     * Android 15 (API 35) enforces a 6-hour per 24h cap on `dataSync` foreground services.
     * Stopping gracefully here prevents ForegroundServiceDidNotStopInTimeException crashes.
     */
    override fun onTimeout(startId: Int, fgsType: Int) {
        stopEngine()
        stopSelf(startId)
    }

    override fun onDestroy() {
        stopEngine()
        vault.stop()
        io.shutdownNow()
        super.onDestroy()
    }

    fun restartEngine() {
        io.execute {
            stopEngine()
            startEngine()
        }
    }

    private fun reportStatus(text: String) {
        currentStatus = text
        updateNotification(text)
        sendBroadcast(Intent(ACTION_ENGINE_STATUS).setPackage(packageName).putExtra(EXTRA_STATUS, text))
    }

    private fun startEngine() {
        io.execute {
            try {
                bootstrapper.ensureReady { status -> reportStatus(status) }

                reportStatus("Starting embedded Python runtime…")
                if (!Python.isStarted()) {
                    Python.start(AndroidPlatform(applicationContext))
                }

                reportStatus("Booting Freehand Mobile server…")
                val py = Python.getInstance()
                val entry = py.getModule("freehand.mobile_entry")
                val ready = sandbox.isProotReady()
                val prootBin = if (ready) sandbox.prootBinary.absolutePath else ""
                val prootRootfs = if (ready) sandbox.rootfsDir.absolutePath else ""
                val prootLoader = if (ready && sandbox.prootLoaderBinary.isFile) sandbox.prootLoaderBinary.absolutePath else ""
                val prootTmp = if (ready) sandbox.prootTmpDir.absolutePath else ""

                val url = entry.callAttr(
                    "start_server",
                    sandbox.freehandHomeDir.absolutePath,
                    sandbox.workspacesDir.absolutePath,
                    vault.baseUrl,
                    vault.bootToken,
                    prootBin,
                    prootRootfs,
                    prootLoader,
                    prootTmp
                ).toString()

                webUrl = url
                reportStatus("Freehand Mobile running locally")
                sendBroadcast(
                    Intent(ACTION_ENGINE_READY)
                        .setPackage(packageName)
                        .putExtra(EXTRA_URL, url)
                )
            } catch (e: Exception) {
                reportStatus("Engine startup failed: ${e.message ?: e.javaClass.simpleName}")
            }
        }
    }

    private fun stopEngine() {
        webUrl = null
        try {
            if (Python.isStarted()) {
                Python.getInstance().getModule("freehand.mobile_entry").callAttr("stop_server")
            }
        } catch (_: Exception) {}
    }

    private fun createNotificationChannel() {
        val nm = getSystemService(NotificationManager::class.java)
        val channel = NotificationChannel(
            CHANNEL_ID,
            "Freehand Mobile Engine",
            NotificationManager.IMPORTANCE_LOW
        )
        nm.createNotificationChannel(channel)
    }

    private fun buildNotification(text: String): Notification {
        val openIntent = PendingIntent.getActivity(
            this,
            0,
            Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setContentTitle("Freehand Mobile")
            .setContentText(text)
            .setSmallIcon(R.drawable.ic_stat_freehand)
            .setOngoing(true)
            .setContentIntent(openIntent)
            .build()
    }

    private fun updateNotification(text: String) {
        val nm = getSystemService(NotificationManager::class.java)
        nm.notify(NOTIF_ID, buildNotification(text))
    }

    companion object {
        const val CHANNEL_ID = "freehand_engine_channel"
        const val NOTIF_ID = 1001
        const val ACTION_RESTART = "com.freehand.mobile.ACTION_RESTART"
        const val ACTION_ENGINE_READY = "com.freehand.mobile.ACTION_ENGINE_READY"
        const val ACTION_ENGINE_STATUS = "com.freehand.mobile.ACTION_ENGINE_STATUS"
        const val EXTRA_URL = "web_url"
        const val EXTRA_STATUS = "status_text"
    }
}
