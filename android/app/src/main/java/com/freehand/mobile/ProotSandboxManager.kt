package com.freehand.mobile

import android.content.Context
import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import android.os.Environment
import androidx.core.content.ContextCompat
import java.io.File

/**
 * Manages the isolated Linux userspace (`proot` + Alpine rootfs) for Freehand-Mobile.
 *
 * The sandbox directory lives under `filesDir/sandbox/` and ONLY bind-mounts the
 * active project workspace and session transcript directory when executing `bash`.
 * Android Keystore and `shared_prefs` are never mounted inside the proot rootfs.
 */
class ProotSandboxManager(private val context: Context) {

    val sandboxRoot: File = File(context.filesDir, "sandbox")
    val rootfsDir: File = File(sandboxRoot, "rootfs")
    val toolpacksDir: File = File(sandboxRoot, "toolpacks")
    val safSyncDir: File = File(sandboxRoot, "android_saf")
    val workspacesDir: File = File(context.filesDir, "workspaces")
    val freehandHomeDir: File = File(context.filesDir, "freehand_home")
    val prootTmpDir: File = File(context.cacheDir, "proot-tmp")

    val prootBinary: File
        get() = File(context.applicationInfo.nativeLibraryDir, "libproot.so")

    val prootLoaderBinary: File
        get() = File(context.applicationInfo.nativeLibraryDir, "libproot-loader.so")

    fun ensureDirectories() {
        sandboxRoot.mkdirs()
        rootfsDir.mkdirs()
        toolpacksDir.mkdirs()
        safSyncDir.mkdirs()
        workspacesDir.mkdirs()
        freehandHomeDir.mkdirs()
        prootTmpDir.mkdirs()
    }

    /**
     * Check ABI compatibility and real extracted binaries (`bin/busybox` and `sbin/apk`)
     * instead of `bin/sh` (an absolute symlink that only resolves inside proot).
     */
    fun isProotReady(): Boolean =
        Build.SUPPORTED_ABIS.any { it == "arm64-v8a" } &&
            prootBinary.isFile &&
            prootBinary.canExecute() &&
            File(rootfsDir, "bin/busybox").isFile &&
            File(rootfsDir, "sbin/apk").isFile

    fun hasAllFilesPermission(): Boolean =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            Environment.isExternalStorageManager()
        } else {
            ContextCompat.checkSelfPermission(
                context,
                Manifest.permission.READ_EXTERNAL_STORAGE
            ) == PackageManager.PERMISSION_GRANTED
        }

    fun sandboxEnv(): Map<String, String> {
        ensureDirectories()
        val env = mutableMapOf(
            "FREEHAND_HOME" to freehandHomeDir.absolutePath,
            "FREEHAND_TOOLPACKS_DIR" to toolpacksDir.absolutePath,
            "FREEHAND_SAF_SYNC_DIR" to safSyncDir.absolutePath,
            "FREEHAND_ANDROID_SHARED_ROOT" to Environment.getExternalStorageDirectory().absolutePath,
            "FREEHAND_STORAGE_PERMISSION_GRANTED" to if (hasAllFilesPermission()) "1" else "0",
            "FREEHAND_MOBILE_ANDROID" to "1",
            "FREEHAND_MOBILE_GUARD" to "0",
        )
        if (isProotReady()) {
            env["FREEHAND_PROOT_BIN"] = prootBinary.absolutePath
            env["FREEHAND_PROOT_ROOTFS"] = rootfsDir.absolutePath
            env["PROOT_TMP_DIR"] = prootTmpDir.absolutePath
            if (prootLoaderBinary.isFile) {
                env["PROOT_LOADER"] = prootLoaderBinary.absolutePath
            }
        }
        return env
    }
}
