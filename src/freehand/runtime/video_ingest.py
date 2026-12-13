"""Smart On-Device Video + Audio Ingest Pipeline for FreeDroid.

Enables ANY vision-capable AI model (ChatGPT/OpenAI, Claude, NVIDIA, Gemini, Copilot) to
both WATCH uploaded videos and HEAR their audio:

1. Visual Watching:
   - Extracts evenly spaced, aspect-preserved JPEG keyframes (default 6 frames, max 768px)
     via Android's native hardware `VideoIngestHelper` (Chaquopy in-process, 0 APK bloat)
     or `ffmpeg`/`ffprobe` fallback on Linux/Desktop.
   - Returns inline base64 keyframes so the frontend attaches them directly as real visual
     image parts in the user's message.

2. Audio Hearing (Dual-Layer):
   - Extracts the video's audio track to a clean 16-bit mono PCM WAV (`audio.wav`).
   - Layer A (Automatic Speech-to-Text): When an OpenAI or Groq key is available in the
     trusted Control Plane (Android Keystore Vault), transcribes speech with timestamps
     using `/v1/audio/transcriptions` (Zero-Key-Exposure preserved — keys never reach bash).
   - Layer B (100% Offline Pure-Python Acoustic Timeline): Analyzes `audio.wav` in pure
     Python (`wave` + `struct` + `math`) to generate a second-by-second sound timeline
     (dBFS loudness, silence ratio, speech/dialogue vs. music/ambient vs. loud SFX/peaks).
"""
from __future__ import annotations

import base64
import json
import math
import os
import shutil
import struct
import subprocess
import urllib.error
import urllib.request
import uuid
import wave
from pathlib import Path
from typing import Any

VIDEO_EXTENSIONS: frozenset[str] = frozenset({
    ".mp4", ".mov", ".webm", ".mkv", ".m4v", ".3gp", ".avi", ".ts",
})

MAX_INLINE_FRAME_BYTES = 450_000
MAX_WHISPER_WAV_BYTES = 24 * 1024 * 1024


def is_video_filename(name: str) -> bool:
    return Path(name or "").suffix.lower() in VIDEO_EXTENSIONS


def format_ts(ms: int | float) -> str:
    sec = max(0.0, float(ms) / 1000.0)
    mins = int(sec // 60)
    rem = sec - mins * 60
    return f"{mins:02d}:{rem:04.1f}"


def _extract_via_android(video_path: Path, out_dir: Path, max_frames: int, max_dim: int) -> dict[str, Any] | None:
    """Invoke Kotlin `VideoIngestHelper.extractVideo` directly inside Chaquopy JVM on Android."""
    try:
        from java import jclass  # type: ignore[import-not-found]
        helper = jclass("com.freehand.mobile.VideoIngestHelper")
        raw = str(helper.extractVideo(str(video_path), str(out_dir), int(max_frames), int(max_dim)))
        data = json.loads(raw)
        if isinstance(data, dict):
            data["backend"] = "android-hardware"
            return data
    except Exception:  # noqa: BLE001
        return None
    return None


def _extract_via_ffmpeg(video_path: Path, out_dir: Path, max_frames: int, max_dim: int) -> dict[str, Any] | None:
    """Fallback video/audio extraction using ffprobe + ffmpeg (Linux/Desktop/PRoot)."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None
    ffprobe = shutil.which("ffprobe")
    duration_ms = 0
    width = 0
    height = 0
    has_audio = False

    if ffprobe:
        try:
            proc = subprocess.run(
                [ffprobe, "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(video_path)],
                capture_output=True, text=True, timeout=15, check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                meta = json.loads(proc.stdout)
                dur_s = float((meta.get("format") or {}).get("duration") or 0.0)
                duration_ms = int(dur_s * 1000)
                for st in meta.get("streams") or []:
                    if st.get("codec_type") == "video" and not width:
                        width = int(st.get("width") or 0)
                        height = int(st.get("height") or 0)
                    elif st.get("codec_type") == "audio":
                        has_audio = True
        except Exception:  # noqa: BLE001
            pass

    frame_count = 1 if duration_ms <= 0 else (min(max_frames, 3) if duration_ms < 3000 else max(1, min(max_frames, 8)))
    frames: list[dict[str, Any]] = []
    for i in range(frame_count):
        frac = 0.1 if frame_count == 1 else (0.05 + 0.90 * (i / (frame_count - 1)))
        ts_ms = int(duration_ms * frac) if duration_ms > 0 else 0
        fname = f"frame_{i + 1:02d}.jpg"
        fpath = out_dir / fname
        vf = f"scale='min({max_dim},iw)':'min({max_dim},ih)':force_original_aspect_ratio=decrease"
        cmd = [
            ffmpeg, "-y", "-ss", f"{ts_ms / 1000.0:.3f}", "-i", str(video_path),
            "-frames:v", "1", "-vf", vf, "-q:v", "4", str(fpath),
        ]
        try:
            subprocess.run(cmd, capture_output=True, timeout=15, check=False)
        except Exception:  # noqa: BLE001
            continue
        if fpath.is_file() and fpath.stat().st_size > 0:
            frames.append({
                "index": i + 1,
                "timestamp_ms": ts_ms,
                "file": fname,
                "width": width,
                "height": height,
            })

    out: dict[str, Any] = {
        "backend": "ffmpeg",
        "duration_ms": duration_ms,
        "width": width,
        "height": height,
        "rotation": 0,
        "has_audio": has_audio,
        "frames": frames,
    }

    wav_path = out_dir / "audio.wav"
    if has_audio or not ffprobe:
        try:
            proc = subprocess.run(
                [ffmpeg, "-y", "-i", str(video_path), "-t", "180", "-vn", "-ac", "1", "-ar", "16000",
                 "-sample_fmt", "s16", str(wav_path)],
                capture_output=True, timeout=30, check=False,
            )
            if proc.returncode == 0 and wav_path.is_file() and wav_path.stat().st_size > 44:
                out["has_audio"] = True
                out["audio_wav"] = "audio.wav"
                out["sample_rate"] = 16000
                out["channels"] = 1
        except Exception:  # noqa: BLE001
            pass

    return out


def analyze_audio_wav(wav_path: Path, *, window_s: float = 2.0) -> dict[str, Any]:
    """100% offline pure-Python acoustic & sound-event timeline analyzer for 16-bit PCM WAV."""
    try:
        with wave.open(str(wav_path), "rb") as wf:
            nchannels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            framerate = wf.getframerate() or 16000
            nframes = wf.getnframes()
            if sampwidth != 2 or nframes <= 0:
                return {"error": f"Unsupported WAV format (width={sampwidth}, frames={nframes})"}

            duration_s = nframes / float(framerate)
            win_frames = max(1, int(framerate * window_s))
            windows: list[dict[str, Any]] = []
            peak_amp = 0
            sum_sq_all = 0.0
            total_samples = 0
            silent_windows = 0

            offset_frames = 0
            while offset_frames < nframes:
                raw = wf.readframes(win_frames)
                if not raw:
                    break
                count = len(raw) // 2
                samples = struct.unpack(f"<{count}h", raw)
                if nchannels > 1:
                    samples = samples[::nchannels]
                if not samples:
                    break

                sum_sq = 0.0
                zc = 0
                prev = samples[0]
                local_peak = 0
                for s in samples:
                    a = abs(s)
                    if a > local_peak:
                        local_peak = a
                    sum_sq += s * s
                    if (s >= 0) != (prev >= 0):
                        zc += 1
                    prev = s

                if local_peak > peak_amp:
                    peak_amp = local_peak
                sum_sq_all += sum_sq
                total_samples += len(samples)

                rms = math.sqrt(sum_sq / len(samples))
                dbfs = 20.0 * math.log10(max(rms, 1e-6) / 32768.0)
                zcr = zc / float(len(samples))

                if dbfs < -46.0:
                    label = "silence"
                    silent_windows += 1
                elif dbfs > -10.0:
                    label = "loud SFX/peak"
                elif 0.03 <= zcr <= 0.22 and dbfs >= -34.0:
                    label = "speech/dialogue"
                elif dbfs >= -30.0:
                    label = "music/active audio"
                else:
                    label = "quiet ambient"

                t_start = offset_frames / float(framerate)
                t_end = min(duration_s, (offset_frames + len(samples)) / float(framerate))
                windows.append({
                    "start_s": round(t_start, 1),
                    "end_s": round(t_end, 1),
                    "dbfs": round(dbfs, 1),
                    "label": label,
                })
                offset_frames += win_frames
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)}

    if not windows:
        return {"duration_s": 0.0, "silent": True, "timeline": []}

    # Merge consecutive windows with the same acoustic label for a clean compact timeline
    merged: list[dict[str, Any]] = []
    for w in windows:
        if merged and merged[-1]["label"] == w["label"]:
            merged[-1]["end_s"] = w["end_s"]
            merged[-1]["dbfs"] = round((merged[-1]["dbfs"] + w["dbfs"]) / 2.0, 1)
        else:
            merged.append(dict(w))

    overall_rms = math.sqrt(sum_sq_all / max(1, total_samples))
    avg_dbfs = round(20.0 * math.log10(max(overall_rms, 1e-6) / 32768.0), 1)
    peak_dbfs = round(20.0 * math.log10(max(peak_amp, 1) / 32768.0), 1)
    silence_pct = round(100.0 * silent_windows / len(windows), 1)

    return {
        "duration_s": round(duration_s, 1),
        "sample_rate": framerate,
        "avg_dbfs": avg_dbfs,
        "peak_dbfs": peak_dbfs,
        "silence_pct": silence_pct,
        "silent": silence_pct >= 98.0,
        "timeline": merged[:24],
    }


def _multipart_audio_body(wav_bytes: bytes, filename: str, model: str) -> tuple[bytes, str]:
    boundary = f"----FreeDroidAudio{uuid.uuid4().hex}"
    parts: list[bytes] = []

    def add_field(name: str, value: str) -> None:
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n".encode("utf-8")
        )

    add_field("model", model)
    add_field("response_format", "verbose_json")
    parts.append(
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: audio/wav\r\n\r\n".encode("utf-8")
        + wav_bytes
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def transcribe_audio_wav(wav_path: Path, *, timeout: float = 25.0) -> dict[str, Any] | None:
    """Optionally transcribe spoken audio via OpenAI or Groq Whisper from the trusted Control Plane."""
    if not wav_path.is_file() or wav_path.stat().st_size > MAX_WHISPER_WAV_BYTES:
        return None
    try:
        from freehand.runtime import providers
    except Exception:  # noqa: BLE001
        return None

    candidates: list[tuple[str, str, str]] = []
    openai_key = providers.api_key("OPENAI_API_KEY")
    if openai_key:
        candidates.append(("https://api.openai.com/v1/audio/transcriptions", openai_key, "whisper-1"))
    groq_key = providers.api_key("GROQ_API_KEY")
    if groq_key:
        candidates.append(("https://api.groq.com/openai/v1/audio/transcriptions", groq_key, "whisper-large-v3-turbo"))
    if not candidates:
        return None

    wav_bytes = wav_path.read_bytes()
    for url, key, model in candidates:
        body, content_type = _multipart_audio_body(wav_bytes, wav_path.name, model)
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": content_type,
                "Accept": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            text = str(data.get("text") or "").strip()
            segments = [
                {
                    "start_s": round(float(s.get("start") or 0.0), 1),
                    "end_s": round(float(s.get("end") or 0.0), 1),
                    "text": str(s.get("text") or "").strip(),
                }
                for s in (data.get("segments") or [])
                if isinstance(s, dict) and str(s.get("text") or "").strip()
            ]
            return {"model": model, "language": str(data.get("language") or ""), "text": text, "segments": segments[:40]}
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            continue
    return None


def build_model_summary(
    rel_video_path: str,
    rel_dir: str,
    info: dict[str, Any],
    audio_analysis: dict[str, Any] | None,
    transcript: dict[str, Any] | None,
) -> str:
    """Build a crisp, structured <video_attachment> block paired with the attached keyframe images."""
    lines = [f"<video_attachment path=\"{rel_video_path}\">"]
    dur_ms = int(info.get("duration_ms") or 0)
    w = int(info.get("width") or 0)
    h = int(info.get("height") or 0)
    meta_parts = []
    if dur_ms > 0:
        meta_parts.append(f"duration={format_ts(dur_ms)}")
    if w > 0 and h > 0:
        meta_parts.append(f"resolution={w}x{h}")
    meta_parts.append(f"audio={'yes' if info.get('has_audio') else 'no'}")
    lines.append("Metadata: " + ", ".join(meta_parts))

    frames = info.get("frames") or []
    if frames:
        ts_list = ", ".join(f"Frame {f['index']} @ {format_ts(f['timestamp_ms'])}" for f in frames)
        lines.append(
            f"Visual keyframes ({len(frames)} images attached in chronological order with this message; "
            f"saved in {rel_dir}/): {ts_list}"
        )
    else:
        lines.append(f"Visual keyframes: unavailable on this runtime (raw video saved at {rel_video_path}).")

    if info.get("audio_wav"):
        lines.append(f"Extracted audio track: {rel_dir}/{info['audio_wav']}")

    if transcript and transcript.get("text"):
        lines.append(f"Speech transcript ({transcript.get('model', 'whisper')}):")
        if transcript.get("segments"):
            for seg in transcript["segments"][:30]:
                lines.append(f"  [{format_ts(seg['start_s'] * 1000)}–{format_ts(seg['end_s'] * 1000)}] {seg['text']}")
        else:
            lines.append(f"  {transcript['text'][:3000]}")
    elif info.get("has_audio"):
        lines.append("Speech transcript: not auto-transcribed (no Whisper API key configured; audio.wav is saved in workspace).")

    if audio_analysis and not audio_analysis.get("error"):
        if audio_analysis.get("silent"):
            lines.append("Audio analysis: track is silent (~100% silence).")
        else:
            lines.append(
                f"Audio analysis: avg={audio_analysis['avg_dbfs']} dBFS, "
                f"peak={audio_analysis['peak_dbfs']} dBFS, silence={audio_analysis['silence_pct']}%"
            )
            tl = audio_analysis.get("timeline") or []
            if tl:
                tl_str = "; ".join(
                    f"{format_ts(s['start_s'] * 1000)}–{format_ts(s['end_s'] * 1000)} [{s['label']}, {s['dbfs']} dB]"
                    for s in tl[:16]
                )
                lines.append(f"Sound timeline: {tl_str}")

    lines.append("</video_attachment>")
    return "\n".join(lines)


def ingest_video(
    video_path: Path,
    out_dir: Path,
    *,
    rel_video_path: str,
    rel_out_dir: str,
    max_frames: int = 6,
    max_dim: int = 768,
    enable_transcription: bool = True,
) -> dict[str, Any]:
    """Process an uploaded video: extract keyframes + audio WAV + acoustic timeline + optional transcript."""
    if out_dir.exists():
        shutil.rmtree(out_dir, ignore_errors=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    info = _extract_via_android(video_path, out_dir, max_frames, max_dim)
    if info is None:
        info = _extract_via_ffmpeg(video_path, out_dir, max_frames, max_dim)
    if info is None:
        info = {
            "backend": "metadata-only",
            "duration_ms": 0,
            "width": 0,
            "height": 0,
            "rotation": 0,
            "has_audio": False,
            "frames": [],
        }

    audio_analysis: dict[str, Any] | None = None
    transcript: dict[str, Any] | None = None
    wav_name = info.get("audio_wav")
    if wav_name:
        wav_path = out_dir / str(wav_name)
        if wav_path.is_file():
            audio_analysis = analyze_audio_wav(wav_path)
            if enable_transcription and not (audio_analysis and audio_analysis.get("silent")):
                transcript = transcribe_audio_wav(wav_path)

    frames_inline: list[dict[str, Any]] = []
    for f in info.get("frames") or []:
        fpath = out_dir / str(f.get("file") or "")
        if not fpath.is_file():
            continue
        raw = fpath.read_bytes()
        if 0 < len(raw) <= MAX_INLINE_FRAME_BYTES:
            frames_inline.append({
                "name": f"{video_path.stem}_{f['file']}",
                "timestamp_ms": int(f.get("timestamp_ms") or 0),
                "size": len(raw),
                "data": base64.b64encode(raw).decode("ascii"),
            })

    summary = build_model_summary(rel_video_path, rel_out_dir, info, audio_analysis, transcript)
    # Persist a manifest JSON inside out_dir so the agent can also inspect it from bash
    manifest = {
        "video": rel_video_path,
        "backend": info.get("backend"),
        "duration_ms": info.get("duration_ms", 0),
        "width": info.get("width", 0),
        "height": info.get("height", 0),
        "has_audio": bool(info.get("has_audio")),
        "audio_wav": f"{rel_out_dir}/{wav_name}" if wav_name else None,
        "frames": info.get("frames") or [],
        "audio_analysis": audio_analysis,
        "transcript": transcript,
    }
    (out_dir / "video_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    return {
        "video": manifest,
        "frames_inline": frames_inline,
        "video_summary": summary,
    }
