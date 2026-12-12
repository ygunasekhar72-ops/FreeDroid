package com.freehand.mobile

import android.Manifest
import android.annotation.SuppressLint
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.ServiceConnection
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.Message
import android.os.PowerManager
import android.provider.Settings
import android.util.Base64
import android.view.Gravity
import android.view.View
import android.webkit.CookieManager
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLDecoder
import java.util.concurrent.Executors

/**
 * Production Android WebView host for Freehand-Mobile.
 *
 * Features:
 * - Android 15 (API 35) edge-to-edge WindowInsets padding (status bar, camera cutout, nav bar, IME)
 * - Branded dark splash/loading overlay with live engine bootstrap status
 * - Zero race-condition engine sync (service binding + broadcasts + fallback poll)
 * - Smart Android Back button (closes overlays/drawers/terminal first, minimizes app on main screen)
 * - External browser handoff for OAuth sign-in, external links, and local dev server previews
 * - Authenticated loopback & data-URI DownloadListener + <input type="file"> attachment picker
 * - Loopback-locked origin policy + dark system bars
 */
class MainActivity : AppCompatActivity() {

    private lateinit var rootView: FrameLayout
    private lateinit var webView: WebView
    private lateinit var splashOverlay: LinearLayout
    private lateinit var splashStatus: TextView
    private val mainHandler = Handler(Looper.getMainLooper())
    private val io = Executors.newSingleThreadExecutor()

    private var service: FreehandService? = null
    private var pendingImportCb: String? = null
    private var pendingExportCb: String? = null
    private var pendingExportDir: File? = null
    private var pendingDownloadUrl: String? = null
    private var fileChooserCallback: ValueCallback<Array<Uri>>? = null

    private val notifPermLauncher = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { /* optional notification permission handled gracefully */ }

    private val webFileChooser = registerForActivityResult(
        ActivityResultContracts.OpenMultipleDocuments()
    ) { uris: List<Uri> ->
        val cb = fileChooserCallback
        fileChooserCallback = null
        cb?.onReceiveValue(if (uris.isEmpty()) null else uris.toTypedArray())
    }

    private val importZipPicker = registerForActivityResult(
        ActivityResultContracts.OpenDocument()
    ) { uri: Uri? ->
        val cb = pendingImportCb ?: return@registerForActivityResult
        pendingImportCb = null
        if (uri == null) {
            resolveJs(cb, null)
            return@registerForActivityResult
        }
        io.execute {
            try {
                val name = "project-${System.currentTimeMillis() / 1000}"
                val dir = WorkspaceTransfer.importZipToWorkspace(this, uri, name)
                resolveJs(cb, dir.absolutePath)
            } catch (_: Exception) {
                resolveJs(cb, null)
            }
        }
    }

    private val exportZipPicker = registerForActivityResult(
        ActivityResultContracts.CreateDocument("application/zip")
    ) { uri: Uri? ->
        val cb = pendingExportCb ?: return@registerForActivityResult
        val srcDir = pendingExportDir
        pendingExportCb = null
        pendingExportDir = null
        if (uri == null || srcDir == null || !srcDir.isDirectory) {
            resolveJs(cb, null)
            return@registerForActivityResult
        }
        io.execute {
            try {
                WorkspaceTransfer.exportWorkspaceToZip(this, srcDir, uri)
                resolveJs(cb, uri.toString())
            } catch (_: Exception) {
                resolveJs(cb, null)
            }
        }
    }

    private val downloadSavePicker = registerForActivityResult(
        ActivityResultContracts.CreateDocument("*/*")
    ) { uri: Uri? ->
        val dlUrl = pendingDownloadUrl
        pendingDownloadUrl = null
        if (uri == null || dlUrl.isNullOrBlank()) return@registerForActivityResult
        io.execute {
            try {
                if (dlUrl.startsWith("data:")) {
                    val comma = dlUrl.indexOf(',')
                    if (comma > 0) {
                        val header = dlUrl.substring(5, comma)
                        val payload = dlUrl.substring(comma + 1)
                        val bytes = if (header.endsWith(";base64")) {
                            Base64.decode(payload, Base64.DEFAULT)
                        } else {
                            URLDecoder.decode(payload, "UTF-8").toByteArray(Charsets.UTF_8)
                        }
                        contentResolver.openOutputStream(uri)?.use { it.write(bytes) }
                    }
                    return@execute
                }
                val parsed = URL(dlUrl)
                if (parsed.host != "127.0.0.1" && parsed.host != "localhost") return@execute
                val conn = parsed.openConnection() as HttpURLConnection
                conn.connectTimeout = 10_000
                conn.readTimeout = 30_000
                CookieManager.getInstance().getCookie(dlUrl)?.let { cookie ->
                    conn.setRequestProperty("Cookie", cookie)
                }
                extractEngineToken()?.let { token ->
                    conn.setRequestProperty("Authorization", "Bearer $token")
                }
                conn.inputStream.use { inp ->
                    contentResolver.openOutputStream(uri)?.use { out ->
                        inp.copyTo(out)
                    }
                }
            } catch (_: Exception) {}
        }
    }

    private val serviceConn = object : ServiceConnection {
        override fun onServiceConnected(name: ComponentName?, binder: IBinder?) {
            service = (binder as? FreehandService.LocalBinder)?.getService()
            service?.isAppInForeground = !isFinishing && !isDestroyed
            service?.currentStatus?.let { setSplashText(it) }
            service?.webUrl?.let { loadLocalUrl(it) }
        }
        override fun onServiceDisconnected(name: ComponentName?) {
            service = null
        }
    }

    private val engineReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            when (intent?.action) {
                FreehandService.ACTION_ENGINE_STATUS -> {
                    intent.getStringExtra(FreehandService.EXTRA_STATUS)?.let { setSplashText(it) }
                }
                FreehandService.ACTION_ENGINE_READY -> {
                    intent.getStringExtra(FreehandService.EXTRA_URL)?.let { loadLocalUrl(it) }
                }
            }
        }
    }

    private val bootPollRunnable = object : Runnable {
        override fun run() {
            val url = service?.webUrl
            if (url != null) {
                loadLocalUrl(url)
            } else {
                service?.currentStatus?.let { setSplashText(it) }
                mainHandler.postDelayed(this, 350L)
            }
        }
    }

    private fun isOwnEngineUri(uri: Uri): Boolean {
        val host = uri.host ?: return false
        if (host != "127.0.0.1" && host != "localhost") return false
        val ownUrl = service?.webUrl ?: return true
        val ownPort = try { Uri.parse(ownUrl).port } catch (_: Exception) { -1 }
        return ownPort <= 0 || uri.port == ownPort
    }

    private fun extractEngineToken(): String? {
        val ownUrl = service?.webUrl ?: return null
        return try {
            Uri.parse(ownUrl).getQueryParameter("token")
        } catch (_: Exception) {
            null
        }
    }

    private fun openInExternalBrowser(uri: Uri) {
        if (uri.scheme == "https" || uri.scheme == "http") {
            try {
                startActivity(Intent(Intent.ACTION_VIEW, uri))
            } catch (_: Exception) {}
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        // Match Android system bars to Freehand Mobile dark surface and handle API 35 edge-to-edge cleanly
        val bgColor = Color.parseColor("#141417")
        @Suppress("DEPRECATION")
        window.statusBarColor = bgColor
        @Suppress("DEPRECATION")
        window.navigationBarColor = bgColor
        WindowCompat.setDecorFitsSystemWindows(window, false)
        WindowInsetsControllerCompat(window, window.decorView).apply {
            isAppearanceLightStatusBars = false
            isAppearanceLightNavigationBars = false
        }

        requestNotificationsIfNeeded()
        requestIgnoreBatteryOptimizationsIfNeeded()

        rootView = FrameLayout(this).apply { setBackgroundColor(bgColor) }
        val root = rootView
        ViewCompat.setOnApplyWindowInsetsListener(root) { v, windowInsets ->
            val insets = windowInsets.getInsets(
                WindowInsetsCompat.Type.systemBars() or
                    WindowInsetsCompat.Type.displayCutout() or
                    WindowInsetsCompat.Type.ime()
            )
            v.setPadding(insets.left, insets.top, insets.right, insets.bottom)
            WindowInsetsCompat.CONSUMED
        }

        webView = WebView(this).apply {
            setLayerType(View.LAYER_TYPE_HARDWARE, null)
            setBackgroundColor(bgColor)
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.useWideViewPort = true
            settings.loadWithOverviewMode = true
            settings.builtInZoomControls = false
            settings.displayZoomControls = false
            settings.textZoom = 100
            settings.allowFileAccess = false
            settings.allowContentAccess = true
            settings.mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
            settings.setSupportMultipleWindows(true)
            settings.javaScriptCanOpenWindowsAutomatically = true

            webChromeClient = object : WebChromeClient() {
                override fun onShowFileChooser(
                    webView: WebView?,
                    filePathCallback: ValueCallback<Array<Uri>>?,
                    fileChooserParams: FileChooserParams?
                ): Boolean {
                    fileChooserCallback?.onReceiveValue(null)
                    fileChooserCallback = filePathCallback
                    val types = fileChooserParams?.acceptTypes
                        ?.filter { it.isNotBlank() }
                        ?.toTypedArray()
                        ?.takeIf { it.isNotEmpty() }
                        ?: arrayOf("*/*")
                    webFileChooser.launch(types)
                    return true
                }

                override fun onCreateWindow(
                    view: WebView?,
                    isDialog: Boolean,
                    isUserGesture: Boolean,
                    resultMsg: Message?
                ): Boolean {
                    // Handle window.open(...) for OAuth sign-in & "Open in your browser" dev previews
                    val temp = WebView(this@MainActivity)
                    temp.webViewClient = object : WebViewClient() {
                        override fun shouldOverrideUrlLoading(
                            v: WebView?,
                            request: WebResourceRequest?
                        ): Boolean {
                            request?.url?.let { openInExternalBrowser(it) }
                            temp.destroy()
                            return true
                        }
                    }
                    val transport = resultMsg?.obj as? WebView.WebViewTransport ?: return false
                    transport.webView = temp
                    resultMsg.sendToTarget()
                    return true
                }
            }
            webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean {
                    val uri = request?.url ?: return true
                    if (isOwnEngineUri(uri)) return false
                    openInExternalBrowser(uri)
                    return true
                }

                override fun onPageFinished(view: WebView?, url: String?) {
                    super.onPageFinished(view, url)
                    if (url != null && url.startsWith("http://127.0.0.1:")) {
                        splashOverlay.animate().alpha(0f).setDuration(200).withEndAction {
                            splashOverlay.visibility = View.GONE
                        }.start()
                    }
                }
            }
            setDownloadListener { url, _, contentDisposition, _, _ ->
                pendingDownloadUrl = url
                val guess = Regex("filename=\"?([^\";]+)\"?")
                    .find(contentDisposition ?: "")?.groupValues?.getOrNull(1)
                    ?: "freehand-export"
                downloadSavePicker.launch(guess)
            }
            addJavascriptInterface(
                MobileBridge(
                    activity = this@MainActivity,
                    onPickFolder = { cb ->
                        pendingImportCb = cb
                        importZipPicker.launch(arrayOf("application/zip", "application/x-zip-compressed"))
                    },
                    onSaveAs = { cb, name ->
                        pendingExportCb = cb
                        pendingExportDir = File(filesDir, "workspaces")
                        val zipName = if (name.endsWith(".zip")) name else "$name.zip"
                        exportZipPicker.launch(zipName)
                    },
                    onRestartService = { cb ->
                        splashOverlay.alpha = 1f
                        splashOverlay.visibility = View.VISIBLE
                        setSplashText("Restarting FreeDroid…")
                        service?.restartEngine()
                        mainHandler.postDelayed(bootPollRunnable, 500L)
                        resolveJs(cb, "restarting")
                    }
                ),
                "AndroidFreehand"
            )
        }

        splashOverlay = buildSplashOverlay(bgColor)
        root.addView(webView, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        root.addView(splashOverlay, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        setContentView(root)
        ViewCompat.requestApplyInsets(root)

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                webView.evaluateJavascript(
                    "(typeof window.__freehandMobileBack === 'function') ? window.__freehandMobileBack() : 'exit';"
                ) { result ->
                    if (result == null || result.contains("exit")) {
                        moveTaskToBack(true)
                    }
                }
            }
        })

        val svcIntent = Intent(this, FreehandService::class.java)
        startForegroundService(svcIntent)
        bindService(svcIntent, serviceConn, Context.BIND_AUTO_CREATE)

        val filter = IntentFilter().apply {
            addAction(FreehandService.ACTION_ENGINE_READY)
            addAction(FreehandService.ACTION_ENGINE_STATUS)
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            registerReceiver(engineReceiver, filter, RECEIVER_NOT_EXPORTED)
        } else {
            @Suppress("UnspecifiedRegisterReceiverFlag")
            registerReceiver(engineReceiver, filter)
        }
        mainHandler.postDelayed(bootPollRunnable, 350L)
    }

    private fun buildSplashOverlay(bgColor: Int): LinearLayout {
        val dp = resources.displayMetrics.density
        val container = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setBackgroundColor(bgColor)
            setPadding((28 * dp).toInt(), (28 * dp).toInt(), (28 * dp).toInt(), (28 * dp).toInt())
        }
        val logo = ImageView(this).apply {
            setImageResource(R.mipmap.ic_launcher)
            layoutParams = LinearLayout.LayoutParams((84 * dp).toInt(), (84 * dp).toInt()).apply {
                bottomMargin = (18 * dp).toInt()
            }
        }
        val title = TextView(this).apply {
            text = "FreeDroid"
            textSize = 22f
            setTextColor(Color.WHITE)
            gravity = Gravity.CENTER
        }
        val spinner = ProgressBar(this).apply {
            isIndeterminate = true
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply {
                topMargin = (20 * dp).toInt()
                bottomMargin = (12 * dp).toInt()
            }
        }
        splashStatus = TextView(this).apply {
            text = "Preparing FreeDroid…"
            textSize = 14f
            setTextColor(Color.parseColor("#A1A1AA"))
            gravity = Gravity.CENTER
        }
        container.addView(logo)
        container.addView(title)
        container.addView(spinner)
        container.addView(splashStatus)
        return container
    }

    fun applySystemTheme(dark: Boolean) {
        runOnUiThread {
            val bg = Color.parseColor(if (dark) "#141417" else "#FFFFFF")
            @Suppress("DEPRECATION")
            window.statusBarColor = bg
            @Suppress("DEPRECATION")
            window.navigationBarColor = bg
            WindowInsetsControllerCompat(window, window.decorView).apply {
                isAppearanceLightStatusBars = !dark
                isAppearanceLightNavigationBars = !dark
            }
            if (::rootView.isInitialized) rootView.setBackgroundColor(bg)
            if (::webView.isInitialized) webView.setBackgroundColor(bg)
        }
    }

    private fun setSplashText(msg: String) {
        runOnUiThread { splashStatus.text = msg }
    }

    private fun requestNotificationsIfNeeded() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            val granted = ContextCompat.checkSelfPermission(
                this, Manifest.permission.POST_NOTIFICATIONS
            ) == PackageManager.PERMISSION_GRANTED
            if (!granted) {
                notifPermLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
            }
        }
    }

    override fun onResume() {
        super.onResume()
        service?.isAppInForeground = true
        if (::webView.isInitialized) {
            webView.onResume()
            webView.resumeTimers()
            webView.evaluateJavascript(
                "window.dispatchEvent(new CustomEvent('freedroid:resume'));",
                null
            )
        }
    }

    override fun onPause() {
        service?.isAppInForeground = false
        // Intentionally do NOT call webView.pauseTimers() so background SSE/state recovers cleanly
        super.onPause()
    }

    private fun requestIgnoreBatteryOptimizationsIfNeeded() {
        try {
            val pm = getSystemService(PowerManager::class.java) ?: return
            if (pm.isIgnoringBatteryOptimizations(packageName)) return
            val prefs = getSharedPreferences("freehand_ui_prefs", Context.MODE_PRIVATE)
            if (prefs.getBoolean("battery_opt_prompted", false)) return
            prefs.edit().putBoolean("battery_opt_prompted", true).apply()
            val intent = Intent(
                Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                Uri.parse("package:$packageName")
            )
            startActivity(intent)
        } catch (_: Exception) {}
    }

    override fun onDestroy() {
        mainHandler.removeCallbacks(bootPollRunnable)
        try { unregisterReceiver(engineReceiver) } catch (_: Exception) {}
        try { unbindService(serviceConn) } catch (_: Exception) {}
        io.shutdownNow()
        super.onDestroy()
    }

    private fun loadLocalUrl(url: String) {
        runOnUiThread {
            mainHandler.removeCallbacks(bootPollRunnable)
            if (webView.url != url) {
                webView.loadUrl(url)
            }
        }
    }

    private fun resolveJs(cbId: String, value: String?) {
        val encoded = if (value == null) "null" else JSONObject.quote(value)
        runOnUiThread {
            webView.evaluateJavascript(
                "window.__freehandMobileResolve(${JSONObject.quote(cbId)}, $encoded);",
                null
            )
        }
    }
}
