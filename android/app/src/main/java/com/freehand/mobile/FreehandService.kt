package com.freehand.mobile

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.os.Binder
import android.os.IBinder
import android.os.PowerManager
import androidx.core.app.NotificationCompat
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONObject
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledExecutorService
import java.util.concurrent.TimeUnit

/**
 * Foreground service hosting:
 * 1. KeystoreVault (hardware-backed loopback credential broker)
 * 2. Embedded CPython 3.11 via Chaquopy running FreeDroid's Control Plane in-process
 * 3. Isolated Alpine Linux rootfs + PRoot sandbox for real developer toolchains
 * 4. Background Agent Monitor: holds a PARTIAL_WAKE_LOCK while AI tasks run so work
 *    continues uninterrupted while the user switches to Instagram, Netflix, or any other app,
 *    and posts a tap-to-open completion notification when done.
 */
class FreehandService : Service() {

    inner class LocalBinder : Binder() {
        fun getService(): FreehandService = this@FreehandService
    }

    private val binder = LocalBinder()
    private val io = Executors.newSingleThreadExecutor()
    private var bgMonitor: ScheduledExecutorService? = null
    private lateinit var vault: KeystoreVault
    private lateinit var sandbox: ProotSandboxManager
    private lateinit var bootstrapper: RuntimeBootstrapper
    private var wakeLock: PowerManager.WakeLock? = null

    @Volatile var webUrl: String? = null
        private set
    @Volatile var currentStatus: String = "Preparing FreeDroid…"
        private set
    @Volatile var isAppInForeground: Boolean = true
    @Volatile private var wasBusy: Boolean = false
    @Volatile private var lastActiveTitle: String = ""

    override fun onCreate() {
        super.onCreate()
        createNotificationChannels()
        startForeground(NOTIF_ID, buildNotification(currentStatus, indeterminate = false))
        val pm = getSystemService(PowerManager::class.java)
        wakeLock = pm?.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "FreeDroid:BackgroundAgent")?.apply {
            setReferenceCounted(false)
        }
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
        stopBackgroundMonitor()
        releaseWakeLock()
        stopEngine()
        vault.stop()
        io.shutdownNow()
        super.onDestroy()
    }

    fun restartEngine() {
        io.execute {
            stopBackgroundMonitor()
            releaseWakeLock()
            stopEngine()
            startEngine()
        }
    }

    private fun reportStatus(text: String, indeterminate: Boolean = false) {
        currentStatus = text
        updateNotification(text, indeterminate)
        sendBroadcast(Intent(ACTION_ENGINE_STATUS).setPackage(packageName).putExtra(EXTRA_STATUS, text))
    }

    private fun acquireWakeLock() {
        try {
            val wl = wakeLock ?: return
            if (!wl.isHeld) {
                // 30-minute safety timeout, refreshed as long as agent stays busy
                wl.acquire(30L * 60L * 1000L)
            }
        } catch (_: Exception) {}
    }

    private fun releaseWakeLock() {
        try {
            val wl = wakeLock ?: return
            if (wl.isHeld) wl.release()
        } catch (_: Exception) {}
    }

    private fun startBackgroundMonitor() {
        stopBackgroundMonitor()
        val exec = Executors.newSingleThreadScheduledExecutor()
        bgMonitor = exec
        exec.scheduleWithFixedDelay({
            try {
                if (webUrl == null || !Python.isStarted()) return@scheduleWithFixedDelay
                val raw = Python.getInstance()
                    .getModule("freehand.mobile_entry")
                    .callAttr("get_busy_status")
                    .toString()
                val obj = JSONObject(raw)
                val busy = obj.optBoolean("busy", false)
                val title = obj.optString("title", "").trim()

                if (busy) {
                    acquireWakeLock()
                    if (title.isNotEmpty()) lastActiveTitle = title
                    val label = if (title.isNotEmpty()) {
                        "Working in background: $title"
                    } else {
                        "Working on your task in background…"
                    }
                    if (!wasBusy || currentStatus != label) {
                        currentStatus = label
                        updateNotification(label, indeterminate = true)
                    }
                    wasBusy = true
                } else if (wasBusy) {
                    wasBusy = false
                    releaseWakeLock()
                    currentStatus = "FreeDroid running locally"
                    updateNotification(currentStatus, indeterminate = false)
                    if (!isAppInForeground) {
                        val doneBody = if (lastActiveTitle.isNotEmpty()) {
                            "Finished: $lastActiveTitle — tap to view"
                        } else {
                            "Your background task is complete — tap to view"
                        }
                        postTaskCompleteNotification("FreeDroid finished", doneBody)
                    }
                    lastActiveTitle = ""
                }
            } catch (_: Exception) {}
        }, 2L, 2L, TimeUnit.SECONDS)
    }

    private fun stopBackgroundMonitor() {
        try {
            bgMonitor?.shutdownNow()
        } catch (_: Exception) {}
        bgMonitor = null
        wasBusy = false
    }

    private fun startEngine() {
        io.execute {
            try {
                bootstrapper.ensureReady { status -> reportStatus(status) }

                reportStatus("Starting embedded Python runtime…")
                if (!Python.isStarted()) {
                    Python.start(AndroidPlatform(applicationContext))
                }

                reportStatus("Booting FreeDroid server…")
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
                reportStatus("FreeDroid running locally")
                startBackgroundMonitor()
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

    private fun createNotificationChannels() {
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(
            NotificationChannel(CHANNEL_ID, "FreeDroid Engine", NotificationManager.IMPORTANCE_LOW)
        )
        nm.createNotificationChannel(
            NotificationChannel(COMPLETE_CHANNEL_ID, "Background Task Alerts", NotificationManager.IMPORTANCE_HIGH)
        )
    }

    private fun reopenIntent(): PendingIntent {
        val intent = Intent(this, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
        }
        return PendingIntent.getActivity(
            this,
            0,
            intent,
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )
    }

    private fun buildNotification(text: String, indeterminate: Boolean): Notification {
        val builder = NotificationCompat.Builder(this, CHANNEL_ID)
            .setContentTitle("FreeDroid")
            .setContentText(text)
            .setSmallIcon(R.drawable.ic_stat_freehand)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setContentIntent(reopenIntent())
        if (indeterminate) {
            builder.setProgress(0, 0, true)
        }
        return builder.build()
    }

    private fun updateNotification(text: String, indeterminate: Boolean) {
        val nm = getSystemService(NotificationManager::class.java)
        nm.notify(NOTIF_ID, buildNotification(text, indeterminate))
    }

    private fun postTaskCompleteNotification(title: String, body: String) {
        val nm = getSystemService(NotificationManager::class.java)
        val notif = NotificationCompat.Builder(this, COMPLETE_CHANNEL_ID)
            .setContentTitle(title)
            .setContentText(body)
            .setSmallIcon(R.drawable.ic_stat_freehand)
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)
            .setContentIntent(reopenIntent())
            .build()
        nm.notify(COMPLETE_NOTIF_ID, notif)
    }

    companion object {
        const val CHANNEL_ID = "freehand_engine_channel"
        const val COMPLETE_CHANNEL_ID = "freedroid_task_complete"
        const val NOTIF_ID = 1001
        const val COMPLETE_NOTIF_ID = 1002
        const val ACTION_RESTART = "com.freehand.mobile.ACTION_RESTART"
        const val ACTION_ENGINE_READY = "com.freehand.mobile.ACTION_ENGINE_READY"
        const val ACTION_ENGINE_STATUS = "com.freehand.mobile.ACTION_ENGINE_STATUS"
        const val EXTRA_URL = "web_url"
        const val EXTRA_STATUS = "status_text"
    }
}
