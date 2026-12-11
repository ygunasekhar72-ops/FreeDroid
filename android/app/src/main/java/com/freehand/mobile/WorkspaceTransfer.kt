package com.freehand.mobile

import android.content.Context
import android.net.Uri
import java.io.BufferedInputStream
import java.io.BufferedOutputStream
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.util.zip.ZipEntry
import java.util.zip.ZipInputStream
import java.util.zip.ZipOutputStream

/**
 * Safe POSIX Workspace <-> Android SAF ZIP transfer utility.
 *
 * Solves Android's `content://` URI limitation: all active codebases live in fast
 * internal POSIX storage (`filesDir/workspaces/<name>`), while users can import
 * any ZIP project or export/share their work via Android's native file picker.
 */
object WorkspaceTransfer {

    private const val MAX_IMPORT_BYTES = 250L * 1024 * 1024 // 250 MB safety cap

    fun importZipToWorkspace(context: Context, zipUri: Uri, workspaceName: String): File {
        val safeName = workspaceName.replace(Regex("[^A-Za-z0-9._-]"), "_").ifBlank { "imported-project" }
        val baseDir = File(context.filesDir, "workspaces").apply { mkdirs() }
        val targetDir = File(baseDir, safeName).apply { mkdirs() }
        val canonicalBase = targetDir.canonicalPath + File.separator
        var totalBytes = 0L

        context.contentResolver.openInputStream(zipUri)?.use { raw ->
            ZipInputStream(BufferedInputStream(raw)).use { zis ->
                var entry = zis.nextEntry
                while (entry != null) {
                    val out = File(targetDir, entry.name)
                    if (!out.canonicalPath.startsWith(canonicalBase)) {
                        throw SecurityException("Blocked zip-slip entry: ${entry.name}")
                    }
                    if (entry.isDirectory) {
                        out.mkdirs()
                    } else {
                        out.parentFile?.mkdirs()
                        FileOutputStream(out).use { fos ->
                            val buf = ByteArray(16_384)
                            while (true) {
                                val n = zis.read(buf)
                                if (n <= 0) break
                                totalBytes += n
                                if (totalBytes > MAX_IMPORT_BYTES) {
                                    throw SecurityException("Imported archive exceeds 250 MB limit.")
                                }
                                fos.write(buf, 0, n)
                            }
                        }
                    }
                    zis.closeEntry()
                    entry = zis.nextEntry
                }
            }
        } ?: throw IllegalStateException("Could not open selected ZIP file.")

        return targetDir
    }

    fun exportWorkspaceToZip(context: Context, workspaceDir: File, destUri: Uri) {
        val canonicalRoot = workspaceDir.canonicalFile
        context.contentResolver.openOutputStream(destUri)?.use { raw ->
            ZipOutputStream(BufferedOutputStream(raw)).use { zos ->
                canonicalRoot.walkTopDown()
                    .onEnter { dir -> dir.name !in setOf("node_modules", ".venv", "__pycache__") }
                    .forEach { file ->
                        if (file.isFile) {
                            val rel = file.relativeTo(canonicalRoot).path.replace(File.separatorChar, '/')
                            zos.putNextEntry(ZipEntry(rel))
                            FileInputStream(file).use { fis -> fis.copyTo(zos) }
                            zos.closeEntry()
                        }
                    }
            }
        } ?: throw IllegalStateException("Could not open destination URI for export.")
    }
}
