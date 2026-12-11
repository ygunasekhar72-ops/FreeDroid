package com.freehand.mobile

import android.content.Context
import android.os.Build
import android.system.Os
import java.io.BufferedInputStream
import java.io.File
import java.io.FileOutputStream
import java.util.zip.GZIPInputStream

/**
 * First-run extractor for isolated Alpine Linux rootfs (`assets/alpine-rootfs-aarch64.tgz`)
 * with full POSIX symlink/hardlink support and DNS configuration for `apk add`.
 *
 * Preserves user-installed Alpine packages across app updates by keying extraction
 * to the bundled rootfs asset version rather than the app's versionCode.
 */
class RuntimeBootstrapper(private val context: Context) {

    private val rootfsMarker = File(context.filesDir, ".rootfs_asset_version")

    fun ensureReady(onStatus: (String) -> Unit) {
        val sandbox = ProotSandboxManager(context)
        sandbox.ensureDirectories()

        // Bundled Alpine rootfs is aarch64; skip extraction on non-arm64 ABIs.
        val isArm64 = Build.SUPPORTED_ABIS.any { it == "arm64-v8a" }
        if (!isArm64 || !assetExists("alpine-rootfs-aarch64.tgz")) {
            return
        }

        val busyboxFile = File(sandbox.rootfsDir, "bin/busybox")
        val apkFile = File(sandbox.rootfsDir, "sbin/apk")
        val installedRootfs = if (rootfsMarker.isFile) rootfsMarker.readText().trim() else ""

        // Only extract on first install or if the base rootfs is missing/corrupted.
        // Never overwrite user-installed apk packages when updating the app APK.
        if (!busyboxFile.isFile || !apkFile.isFile || installedRootfs != ROOTFS_ASSET_VERSION) {
            if (!busyboxFile.isFile || !apkFile.isFile) {
                onStatus("Setting up isolated Linux sandbox…")
                extractAssetTarGz("alpine-rootfs-aarch64.tgz", sandbox.rootfsDir)
            }
            rootfsMarker.writeText(ROOTFS_ASSET_VERSION)
        }
        ensureAlpineDns(sandbox.rootfsDir)
    }

    private fun ensureAlpineDns(rootfsDir: File) {
        try {
            val etc = File(rootfsDir, "etc").apply { mkdirs() }
            val resolv = File(etc, "resolv.conf")
            if (!resolv.isFile || resolv.length() == 0L) {
                resolv.writeText("nameserver 8.8.8.8\nnameserver 1.1.1.1\n")
            }
        } catch (_: Exception) {}
    }

    private fun assetExists(name: String): Boolean = try {
        context.assets.open(name).close()
        true
    } catch (_: Exception) {
        false
    }

    /**
     * Pure-Kotlin POSIX ustar tar.gz extractor with path traversal protection,
     * symlink (`2`) & hardlink (`1`) creation, and executable permission restoration.
     */
    private fun extractAssetTarGz(assetName: String, destDir: File) {
        destDir.mkdirs()
        val destCanonical = destDir.canonicalPath + File.separator
        context.assets.open(assetName).use { raw ->
            GZIPInputStream(BufferedInputStream(raw)).use { gzis ->
                val header = ByteArray(512)
                while (true) {
                    if (!readFully(gzis, header)) break
                    if (header.all { it == 0.toByte() }) break

                    val name = readTarString(header, 0, 100)
                    val prefix = readTarString(header, 345, 155)
                    val fullName = if (prefix.isNotEmpty()) "$prefix/$name" else name
                    val mode = readTarOctal(header, 100, 8)
                    val size = readTarOctal(header, 124, 12)
                    val typeFlag = header[156].toInt().toChar()
                    val linkName = readTarString(header, 157, 100)

                    val cleanName = fullName.removePrefix("./").removePrefix("/")
                    val outFile = File(destDir, cleanName)
                    val safe = cleanName.isNotEmpty() &&
                        !cleanName.contains("..") &&
                        outFile.parentFile?.canonicalPath?.let { it == destDir.canonicalPath || it.startsWith(destCanonical) } != false

                    when (typeFlag) {
                        '5' -> if (safe) outFile.mkdirs()
                        '0', '\u0000' -> {
                            if (safe) {
                                outFile.parentFile?.mkdirs()
                                if (outFile.exists()) outFile.delete()
                                FileOutputStream(outFile).use { fos ->
                                    copyExact(gzis, fos, size)
                                }
                                if ((mode and 0b001001001L) != 0L) {
                                    outFile.setExecutable(true, false)
                                }
                            } else {
                                skipExact(gzis, size)
                            }
                            val pad = (512 - (size % 512)) % 512
                            if (pad > 0) skipExact(gzis, pad)
                        }
                        '2' -> {
                            if (safe && linkName.isNotEmpty()) {
                                outFile.parentFile?.mkdirs()
                                try {
                                    outFile.delete()
                                    Os.symlink(linkName, outFile.absolutePath)
                                } catch (_: Exception) {}
                            }
                        }
                        '1' -> {
                            if (safe && linkName.isNotEmpty()) {
                                val target = File(destDir, linkName.removePrefix("./").removePrefix("/"))
                                outFile.parentFile?.mkdirs()
                                try {
                                    outFile.delete()
                                    if (target.exists()) Os.link(target.absolutePath, outFile.absolutePath)
                                } catch (_: Exception) {}
                            }
                        }
                        else -> {
                            if (size > 0) {
                                skipExact(gzis, size)
                                val pad = (512 - (size % 512)) % 512
                                if (pad > 0) skipExact(gzis, pad)
                            }
                        }
                    }
                }
            }
        }
    }

    private fun readFully(stream: GZIPInputStream, buf: ByteArray): Boolean {
        var offset = 0
        while (offset < buf.size) {
            val n = stream.read(buf, offset, buf.size - offset)
            if (n <= 0) return false
            offset += n
        }
        return true
    }

    private fun copyExact(src: GZIPInputStream, dst: FileOutputStream, length: Long) {
        val buf = ByteArray(16_384)
        var rem = length
        while (rem > 0) {
            val n = src.read(buf, 0, minOf(buf.size.toLong(), rem).toInt())
            if (n <= 0) break
            dst.write(buf, 0, n)
            rem -= n
        }
    }

    private fun skipExact(src: GZIPInputStream, length: Long) {
        val buf = ByteArray(8_192)
        var rem = length
        while (rem > 0) {
            val n = src.read(buf, 0, minOf(buf.size.toLong(), rem).toInt())
            if (n <= 0) break
            rem -= n
        }
    }

    private fun readTarString(buf: ByteArray, offset: Int, len: Int): String {
        var end = offset
        val limit = offset + len
        while (end < limit && buf[end] != 0.toByte()) end++
        return String(buf, offset, end - offset, Charsets.UTF_8).trim()
    }

    private fun readTarOctal(buf: ByteArray, offset: Int, len: Int): Long {
        val s = readTarString(buf, offset, len).trim()
        return if (s.isEmpty()) 0L else s.toLongOrNull(8) ?: 0L
    }

    companion object {
        private const val ROOTFS_ASSET_VERSION = "alpine-3.21.2-aarch64"
    }
}
