package com.freehand.mobile

import android.content.Context
import android.content.SharedPreferences
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import org.json.JSONObject
import java.io.BufferedInputStream
import java.io.OutputStreamWriter
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.Base64
import java.util.concurrent.Executors

/**
 * Hardware-backed Android Keystore credential vault + loopback-only HTTP broker.
 *
 * Security invariants:
 * - Credentials are encrypted at rest with AES-256-GCM via Android Keystore (TEE/StrongBox).
 * - Plaintext auth.json is NEVER written to disk.
 * - The loopback broker binds exclusively to 127.0.0.1 on an OS-assigned ephemeral port.
 * - Every request must carry the 256-bit per-boot `X-Freehand-Vault-Token` header verified
 *   in constant time. That token is given ONLY to the trusted Python Control Plane and is
 *   stripped before spawning any bash or PTY subprocess.
 */
class KeystoreVault(context: Context) {

    private val prefs: SharedPreferences
    private val executor = Executors.newCachedThreadPool()
    @Volatile private var serverSocket: ServerSocket? = null

    val bootToken: String = generateBootToken()
    var port: Int = 0
        private set

    val baseUrl: String
        get() = "http://127.0.0.1:$port"

    init {
        val masterKey = MasterKey.Builder(context)
            .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
            .build()
        prefs = EncryptedSharedPreferences.create(
            context,
            "freehand_keystore_vault",
            masterKey,
            EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
            EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
        )
    }

    fun start() {
        if (serverSocket != null) return
        val ss = ServerSocket(0, 16, InetAddress.getByName("127.0.0.1"))
        port = ss.localPort
        serverSocket = ss
        executor.execute {
            while (!ss.isClosed) {
                try {
                    val client = ss.accept()
                    executor.execute { handleClient(client) }
                } catch (_: Exception) {
                    if (ss.isClosed) break
                }
            }
        }
    }

    fun stop() {
        try {
            serverSocket?.close()
        } catch (_: Exception) {}
        serverSocket = null
        executor.shutdownNow()
    }

    @Synchronized
    fun readState(): JSONObject {
        val raw = prefs.getString(STATE_KEY, null)
        val obj = if (raw.isNullOrBlank()) JSONObject() else JSONObject(raw)
        if (!obj.has("active")) obj.put("active", JSONObject.NULL)
        if (!obj.has("accounts")) obj.put("accounts", JSONObject())
        if (!obj.has("api_keys")) obj.put("api_keys", JSONObject())
        return obj
    }

    @Synchronized
    fun writeState(state: JSONObject) {
        prefs.edit().putString(STATE_KEY, state.toString()).apply()
    }

    @Synchronized
    fun setApiKey(name: String, value: String?): Boolean {
        val state = readState()
        val keys = state.optJSONObject("api_keys") ?: JSONObject()
        val existed = keys.has(name)
        if (value == null) {
            if (!existed) return false
            keys.remove(name)
        } else {
            keys.put(name, value)
        }
        state.put("api_keys", keys)
        writeState(state)
        return true
    }

    private fun handleClient(socket: Socket) {
        socket.use { s ->
            s.soTimeout = 5_000
            val input = BufferedInputStream(s.getInputStream())
            val rawHeaders = readHeaderBlock(input) ?: return
            val lines = rawHeaders.split("\r\n")
            if (lines.isEmpty()) return
            val reqParts = lines[0].split(" ")
            if (reqParts.size < 2) return
            val method = reqParts[0].uppercase()
            val path = reqParts[1].substringBefore("?")

            val headers = mutableMapOf<String, String>()
            for (i in 1 until lines.size) {
                val idx = lines[i].indexOf(':')
                if (idx > 0) {
                    headers[lines[i].substring(0, idx).trim().lowercase()] =
                        lines[i].substring(idx + 1).trim()
                }
            }

            val givenToken = headers["x-freehand-vault-token"] ?: ""
            if (!constantTimeEquals(givenToken, bootToken)) {
                writeResponse(s, 403, """{"error":"forbidden"}""")
                return
            }

            val contentLength = headers["content-length"]?.toIntOrNull()?.coerceIn(0, 1_048_576) ?: 0
            val bodyBytes = ByteArray(contentLength)
            var read = 0
            while (read < contentLength) {
                val n = input.read(bodyBytes, read, contentLength - read)
                if (n <= 0) break
                read += n
            }
            val bodyStr = String(bodyBytes, 0, read, Charsets.UTF_8)

            when {
                method == "GET" && path == "/vault/state" -> {
                    writeResponse(s, 200, readState().toString())
                }
                method == "PUT" && path == "/vault/state" -> {
                    writeState(JSONObject(bodyStr))
                    writeResponse(s, 200, """{"ok":true}""")
                }
                method == "POST" && path == "/vault/api-key" -> {
                    val payload = JSONObject(bodyStr)
                    val name = payload.optString("name", "")
                    if (name.isBlank()) {
                        writeResponse(s, 400, """{"error":"missing key name"}""")
                    } else {
                        val value = if (payload.isNull("value")) null else payload.optString("value", "")
                        val changed = setApiKey(name, value)
                        writeResponse(s, 200, JSONObject().put("changed", changed).toString())
                    }
                }
                else -> writeResponse(s, 404, """{"error":"not found"}""")
            }
        }
    }

    private fun readHeaderBlock(input: BufferedInputStream): String? {
        val buf = StringBuilder()
        var prev = 0
        while (buf.length < 16_384) {
            val b = input.read()
            if (b == -1) return null
            buf.append(b.toChar())
            if (buf.length >= 4 && buf.endsWith("\r\n\r\n")) {
                return buf.substring(0, buf.length - 4)
            }
            prev = b
        }
        return if (prev != 0) buf.toString() else null
    }

    private fun writeResponse(socket: Socket, status: Int, jsonBody: String) {
        val statusText = when (status) {
            200 -> "OK"
            400 -> "Bad Request"
            403 -> "Forbidden"
            404 -> "Not Found"
            else -> "Error"
        }
        val bytes = jsonBody.toByteArray(Charsets.UTF_8)
        val out = OutputStreamWriter(socket.getOutputStream(), Charsets.UTF_8)
        out.write("HTTP/1.1 $status $statusText\r\n")
        out.write("Content-Type: application/json; charset=utf-8\r\n")
        out.write("Content-Length: ${bytes.size}\r\n")
        out.write("Connection: close\r\n\r\n")
        out.flush()
        socket.getOutputStream().write(bytes)
        socket.getOutputStream().flush()
    }

    companion object {
        private const val STATE_KEY = "vault_state_json"

        private fun generateBootToken(): String {
            val bytes = ByteArray(32)
            SecureRandom().nextBytes(bytes)
            return Base64.getUrlEncoder().withoutPadding().encodeToString(bytes)
        }

        private fun constantTimeEquals(a: String, b: String): Boolean =
            MessageDigest.isEqual(a.toByteArray(Charsets.UTF_8), b.toByteArray(Charsets.UTF_8))
    }
}
