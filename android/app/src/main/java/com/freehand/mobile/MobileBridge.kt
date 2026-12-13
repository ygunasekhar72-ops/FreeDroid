package com.freehand.mobile

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Intent
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.os.Build
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import android.webkit.JavascriptInterface
import androidx.core.app.NotificationCompat

/**
 * Android WebView JavascriptInterface (`window.AndroidFreehand`).
 * Replaces all Electron IPC handlers from FreeHand's desktop/preload.js.
 */
class MobileBridge(
    private val activity: MainActivity,
    private val onPickFolder: (callbackId: String) -> Unit,
    private val onSaveAs: (callbackId: String, fileName: String) -> Unit,
    private val onRestartService: (callbackId: String) -> Unit
) {

    private val prefs = activity.getSharedPreferences("freehand_ui_prefs", Context.MODE_PRIVATE)

    @JavascriptInterface
    fun pickFolder(callbackId: String) {
        activity.runOnUiThread { onPickFolder(callbackId) }
    }

    @JavascriptInterface
    fun saveAs(callbackId: String, fileName: String) {
        activity.runOnUiThread { onSaveAs(callbackId, fileName) }
    }

    @JavascriptInterface
    fun restartService(callbackId: String) {
        activity.runOnUiThread { onRestartService(callbackId) }
    }

    @JavascriptInterface
    fun lastFolder(): String = prefs.getString("last_folder", "") ?: ""

    @JavascriptInterface
    fun rememberFolder(folder: String) {
        prefs.edit().putString("last_folder", folder).apply()
    }

    @JavascriptInterface
    fun saveUIState(json: String) {
        prefs.edit().putString("ui_state_wal", json).apply()
    }

    @JavascriptInterface
    fun setSystemTheme(dark: Boolean) {
        activity.applySystemTheme(dark)
    }

    @JavascriptInterface
    fun copyText(text: String) {
        activity.runOnUiThread {
            try {
                val cm = activity.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                cm.setPrimaryClip(ClipData.newPlainText("FreeDroid", text))
            } catch (_: Exception) {}
        }
    }

    @JavascriptInterface
    fun readText(): String {
        return try {
            val cm = activity.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            val clip = cm.primaryClip ?: return ""
            if (clip.itemCount <= 0) return ""
            clip.getItemAt(0).coerceToText(activity)?.toString() ?: ""
        } catch (_: Exception) {
            ""
        }
    }

    @JavascriptInterface
    fun openExternal(url: String) {
        activity.openExternalUrl(url)
    }

    @JavascriptInterface
    fun haptic(kind: String) {
        val duration = if (kind == "medium") 35L else 15L
        try {
            val vibrator = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                activity.getSystemService(VibratorManager::class.java).defaultVibrator
            } else {
                @Suppress("DEPRECATION")
                activity.getSystemService(Context.VIBRATOR_SERVICE) as Vibrator
            }
            vibrator.vibrate(VibrationEffect.createOneShot(duration, VibrationEffect.DEFAULT_AMPLITUDE))
        } catch (_: Exception) {}
    }

    @JavascriptInterface
    fun notify(title: String, body: String, sessionId: String, ok: Boolean) {
        val nm = activity.getSystemService(NotificationManager::class.java)
        val chId = "freehand_turn_alerts"
        nm.createNotificationChannel(
            NotificationChannel(chId, "Turn Alerts", NotificationManager.IMPORTANCE_DEFAULT)
        )
        val reopen = PendingIntent.getActivity(
            activity,
            sessionId.hashCode(),
            Intent(activity, MainActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
            },
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )
        val notif = NotificationCompat.Builder(activity, chId)
            .setContentTitle(title.ifBlank { "FreeDroid" })
            .setContentText(body)
            .setSmallIcon(R.drawable.ic_stat_freehand)
            .setAutoCancel(true)
            .setContentIntent(reopen)
            .build()
        nm.notify(sessionId.hashCode(), notif)
    }

    @JavascriptInterface
    fun downloadUrl(url: String, filename: String) {
        activity.downloadDirectlyToDownloads(url, filename)
    }

    @JavascriptInterface
    fun hasStoragePermission(): Boolean = ProotSandboxManager(activity).hasAllFilesPermission()

    @JavascriptInterface
    fun requestStoragePermission() {
        activity.requestSharedStoragePermission()
    }

    @JavascriptInterface
    fun downloadBase64(filename: String, mimeType: String, base64Data: String) {
        activity.downloadBase64ToDownloads(filename, mimeType, base64Data)
    }
}
