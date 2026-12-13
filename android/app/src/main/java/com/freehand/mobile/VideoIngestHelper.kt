package com.freehand.mobile

import android.graphics.Bitmap
import android.media.MediaCodec
import android.media.MediaExtractor
import android.media.MediaFormat
import android.media.MediaMetadataRetriever
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileOutputStream
import java.io.RandomAccessFile
import java.nio.ByteOrder
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * Zero-bloat hardware-accelerated Android video & audio ingest helper.
 *
 * Called directly in-process from Python (Chaquopy) via:
 *   `jclass("com.freehand.mobile.VideoIngestHelper").extractVideo(videoPath, outputDir, 6, 768)`
 *
 * Uses only Android framework APIs (MediaMetadataRetriever + MediaExtractor + MediaCodec):
 * - Extracts evenly spaced, aspect-preserved JPEG keyframes across the video timeline.
 * - Decodes the audio track (AAC/Opus/MP3/etc.) to a clean mono 16-bit PCM WAV (`audio.wav`)
 *   capped at 180 seconds so speech transcription and acoustic analysis run cleanly on-device.
 */
object VideoIngestHelper {

    private const val MAX_AUDIO_SECONDS = 180L
    private const val CODEC_TIMEOUT_US = 10_000L

    @JvmStatic
    fun extractVideo(
        videoPath: String,
        outputDir: String,
        maxFrames: Int = 6,
        maxDim: Int = 768
    ): String {
        val out = JSONObject()
        val dir = File(outputDir)
        dir.mkdirs()

        var durationMs = 0L
        var width = 0
        var height = 0
        var rotation = 0
        var hasAudio = false
        val framesArr = JSONArray()

        val retriever = MediaMetadataRetriever()
        try {
            retriever.setDataSource(videoPath)
            durationMs = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)
                ?.toLongOrNull() ?: 0L
            width = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH)
                ?.toIntOrNull() ?: 0
            height = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT)
                ?.toIntOrNull() ?: 0
            rotation = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_ROTATION)
                ?.toIntOrNull() ?: 0
            hasAudio = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_HAS_AUDIO) != null

            val frameCount = when {
                durationMs <= 0L -> 1
                durationMs < 3000L -> min(maxFrames, 3)
                else -> max(1, min(maxFrames, 8))
            }

            for (i in 0 until frameCount) {
                val frac = if (frameCount == 1) 0.1 else (0.05 + 0.90 * (i.toDouble() / (frameCount - 1)))
                val tsMs = if (durationMs > 0L) (durationMs * frac).toLong() else 0L
                val rawBmp = retriever.getFrameAtTime(tsMs * 1000L, MediaMetadataRetriever.OPTION_CLOSEST_SYNC)
                    ?: retriever.getFrameAtTime(tsMs * 1000L)
                    ?: continue
                try {
                    val scaled = scaleBitmap(rawBmp, maxDim)
                    try {
                        val fname = String.format("frame_%02d.jpg", i + 1)
                        val fpath = File(dir, fname)
                        FileOutputStream(fpath).use { fos ->
                            scaled.compress(Bitmap.CompressFormat.JPEG, 82, fos)
                        }
                        framesArr.put(
                            JSONObject()
                                .put("index", i + 1)
                                .put("timestamp_ms", tsMs)
                                .put("file", fname)
                                .put("width", scaled.width)
                                .put("height", scaled.height)
                        )
                    } finally {
                        if (scaled !== rawBmp) scaled.recycle()
                    }
                } finally {
                    rawBmp.recycle()
                }
            }
        } catch (e: Exception) {
            out.put("video_error", e.message ?: e.javaClass.simpleName)
        } finally {
            try {
                retriever.release()
            } catch (_: Exception) {
            }
        }

        out.put("duration_ms", durationMs)
        out.put("width", width)
        out.put("height", height)
        out.put("rotation", rotation)
        out.put("has_audio", hasAudio)
        out.put("frames", framesArr)

        if (hasAudio) {
            try {
                val audioInfo = decodeAudioToWav(videoPath, File(dir, "audio.wav"))
                if (audioInfo != null) {
                    out.put("audio_wav", "audio.wav")
                    out.put("sample_rate", audioInfo.optInt("sample_rate", 16000))
                    out.put("channels", audioInfo.optInt("channels", 1))
                    out.put("audio_mime", audioInfo.optString("mime", ""))
                }
            } catch (e: Exception) {
                out.put("audio_error", e.message ?: e.javaClass.simpleName)
            }
        }

        return out.toString()
    }

    private fun scaleBitmap(src: Bitmap, maxDim: Int): Bitmap {
        val w = src.width
        val h = src.height
        val longest = max(w, h)
        if (longest <= maxDim || maxDim <= 0) return src
        val ratio = maxDim.toFloat() / longest.toFloat()
        val nw = max(1, (w * ratio).roundToInt())
        val nh = max(1, (h * ratio).roundToInt())
        return Bitmap.createScaledBitmap(src, nw, nh, true)
    }

    /**
     * Decodes the first audio track of [videoPath] into a mono 16-bit PCM WAV file at [wavFile].
     * Caps output at [MAX_AUDIO_SECONDS] seconds so mobile RAM and storage remain bounded.
     */
    private fun decodeAudioToWav(videoPath: String, wavFile: File): JSONObject? {
        val extractor = MediaExtractor()
        var codec: MediaCodec? = null
        try {
            extractor.setDataSource(videoPath)
            var audioTrack = -1
            var format: MediaFormat? = null
            for (i in 0 until extractor.trackCount) {
                val fmt = extractor.getTrackFormat(i)
                val mime = fmt.getString(MediaFormat.KEY_MIME) ?: continue
                if (mime.startsWith("audio/")) {
                    audioTrack = i
                    format = fmt
                    break
                }
            }
            if (audioTrack < 0 || format == null) return null

            val mime = format.getString(MediaFormat.KEY_MIME) ?: return null
            var sampleRate = if (format.containsKey(MediaFormat.KEY_SAMPLE_RATE)) {
                format.getInteger(MediaFormat.KEY_SAMPLE_RATE)
            } else 44100
            var channels = if (format.containsKey(MediaFormat.KEY_CHANNEL_COUNT)) {
                format.getInteger(MediaFormat.KEY_CHANNEL_COUNT)
            } else 1

            extractor.selectTrack(audioTrack)
            codec = MediaCodec.createDecoderByType(mime)
            codec.configure(format, null, null, 0)
            codec.start()

            val info = MediaCodec.BufferInfo()
            var inputDone = false
            var outputDone = false
            val maxUs = MAX_AUDIO_SECONDS * 1_000_000L
            var totalPcmBytes = 0L

            FileOutputStream(wavFile).use { fos ->
                // Write 44-byte placeholder WAV header; patched at end with exact byte counts
                fos.write(ByteArray(44))

                val monoBuf = ByteArrayOutputStream(8192)
                while (!outputDone) {
                    if (!inputDone) {
                        val inIdx = codec.dequeueInputBuffer(CODEC_TIMEOUT_US)
                        if (inIdx >= 0) {
                            val inBuf = codec.getInputBuffer(inIdx)
                            if (inBuf != null) {
                                val sampleSize = extractor.readSampleData(inBuf, 0)
                                val pts = extractor.sampleTime
                                if (sampleSize < 0 || pts > maxUs) {
                                    codec.queueInputBuffer(inIdx, 0, 0, 0L, MediaCodec.BUFFER_FLAG_END_OF_STREAM)
                                    inputDone = true
                                } else {
                                    codec.queueInputBuffer(inIdx, 0, sampleSize, pts, 0)
                                    extractor.advance()
                                }
                            }
                        }
                    }

                    val outIdx = codec.dequeueOutputBuffer(info, CODEC_TIMEOUT_US)
                    if (outIdx == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                        val outFmt = codec.outputFormat
                        if (outFmt.containsKey(MediaFormat.KEY_SAMPLE_RATE)) {
                            sampleRate = outFmt.getInteger(MediaFormat.KEY_SAMPLE_RATE)
                        }
                        if (outFmt.containsKey(MediaFormat.KEY_CHANNEL_COUNT)) {
                            channels = outFmt.getInteger(MediaFormat.KEY_CHANNEL_COUNT)
                        }
                    } else if (outIdx >= 0) {
                        val outBuf = codec.getOutputBuffer(outIdx)
                        if (outBuf != null && info.size > 0) {
                            outBuf.position(info.offset)
                            outBuf.limit(info.offset + info.size)
                            val chunk = ByteArray(info.size)
                            outBuf.get(chunk)
                            val pcmMono = if (channels > 1) downmixToMono16(chunk, channels, monoBuf) else chunk
                            fos.write(pcmMono)
                            totalPcmBytes += pcmMono.size
                        }
                        codec.releaseOutputBuffer(outIdx, false)
                        if ((info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) {
                            outputDone = true
                        }
                    }
                }
            }

            if (totalPcmBytes <= 0L) {
                wavFile.delete()
                return null
            }

            writeWavHeader(wavFile, totalPcmBytes, sampleRate, 1)
            return JSONObject()
                .put("sample_rate", sampleRate)
                .put("channels", 1)
                .put("mime", mime)
                .put("pcm_bytes", totalPcmBytes)
        } finally {
            try {
                codec?.stop()
                codec?.release()
            } catch (_: Exception) {
            }
            try {
                extractor.release()
            } catch (_: Exception) {
            }
        }
    }

    private fun downmixToMono16(pcm: ByteArray, channels: Int, scratch: ByteArrayOutputStream): ByteArray {
        scratch.reset()
        val frameBytes = channels * 2
        val frames = pcm.size / frameBytes
        var offset = 0
        for (f in 0 until frames) {
            var sum = 0
            for (c in 0 until channels) {
                val lo = pcm[offset].toInt() and 0xFF
                val hi = pcm[offset + 1].toInt()
                sum += (hi shl 8) or lo
                offset += 2
            }
            val avg = (sum / channels).coerceIn(-32768, 32767)
            scratch.write(avg and 0xFF)
            scratch.write((avg shr 8) and 0xFF)
        }
        return scratch.toByteArray()
    }

    private fun writeWavHeader(wavFile: File, pcmBytes: Long, sampleRate: Int, channels: Int) {
        val byteRate = sampleRate * channels * 2
        val blockAlign = channels * 2
        val totalDataLen = pcmBytes + 36L
        val header = java.nio.ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN)
        header.put("RIFF".toByteArray(Charsets.US_ASCII))
        header.putInt(totalDataLen.toInt())
        header.put("WAVE".toByteArray(Charsets.US_ASCII))
        header.put("fmt ".toByteArray(Charsets.US_ASCII))
        header.putInt(16) // PCM chunk size
        header.putShort(1.toShort()) // PCM format
        header.putShort(channels.toShort())
        header.putInt(sampleRate)
        header.putInt(byteRate)
        header.putShort(blockAlign.toShort())
        header.putShort(16.toShort()) // bits per sample
        header.put("data".toByteArray(Charsets.US_ASCII))
        header.putInt(pcmBytes.toInt())
        RandomAccessFile(wavFile, "rw").use { raf ->
            raf.seek(0)
            raf.write(header.array())
        }
    }
}
