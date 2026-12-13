"""Tests for FreeDroid smart video + audio ingest pipeline (visual keyframes + audio/speech)."""
from __future__ import annotations

import json
import math
import shutil
import struct
import subprocess
import threading
import urllib.parse
import urllib.request
import wave
from pathlib import Path
from unittest import mock

import pytest

from freehand import server
from freehand.runtime import video_ingest


def _write_test_wav(path: Path, sample_rate: int = 16000) -> None:
    """Create a 6-second mono 16-bit PCM WAV: 2s silence, 2s speech-like band, 2s loud SFX peak."""
    samples: list[int] = []
    # 0-2s: silence
    samples.extend([0] * (sample_rate * 2))
    # 2-4s: moderate amplitude ~900 Hz wave (speech/dialogue ZCR ~0.11)
    for i in range(sample_rate * 2):
        val = int(4500 * math.sin(2.0 * math.pi * 900.0 * i / sample_rate))
        samples.append(val)
    # 4-6s: loud peak ~24000 amplitude (loud SFX/peak > -10 dBFS)
    for i in range(sample_rate * 2):
        val = int(24000 * math.sin(2.0 * math.pi * 300.0 * i / sample_rate))
        samples.append(val)

    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack(f"<{len(samples)}h", *samples))


def test_analyze_audio_wav_detects_silence_speech_and_loud_sfx(tmp_path: Path) -> None:
    wav_path = tmp_path / "sample.wav"
    _write_test_wav(wav_path)
    res = video_ingest.analyze_audio_wav(wav_path, window_s=2.0)
    assert "error" not in res
    assert res["duration_s"] == pytest.approx(6.0, abs=0.1)
    assert res["silent"] is False
    assert res["peak_dbfs"] > -5.0
    labels = [seg["label"] for seg in res["timeline"]]
    assert "silence" in labels
    assert "speech/dialogue" in labels
    assert "loud SFX/peak" in labels


def test_ingest_video_with_mocked_android_backend_and_transcript(tmp_path: Path) -> None:
    video_path = tmp_path / "gameplay.mp4"
    video_path.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64)
    out_dir = tmp_path / "gameplay_video"

    def _fake_android(vp: Path, od: Path, max_frames: int, max_dim: int) -> dict:
        # Minimal valid JPEG bytes
        jpg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"
        (od / "frame_01.jpg").write_bytes(jpg)
        (od / "frame_02.jpg").write_bytes(jpg)
        _write_test_wav(od / "audio.wav")
        return {
            "backend": "android-hardware",
            "duration_ms": 6000,
            "width": 1280,
            "height": 720,
            "rotation": 0,
            "has_audio": True,
            "audio_wav": "audio.wav",
            "frames": [
                {"index": 1, "timestamp_ms": 300, "file": "frame_01.jpg", "width": 768, "height": 432},
                {"index": 2, "timestamp_ms": 5700, "file": "frame_02.jpg", "width": 768, "height": 432},
            ],
        }

    fake_tx = {
        "model": "whisper-1",
        "language": "en",
        "text": "Watch the sword slash effect here.",
        "segments": [{"start_s": 2.0, "end_s": 4.2, "text": "Watch the sword slash effect here."}],
    }

    with mock.patch.object(video_ingest, "_extract_via_android", side_effect=_fake_android), \
         mock.patch.object(video_ingest, "transcribe_audio_wav", return_value=fake_tx):
        pack = video_ingest.ingest_video(
            video_path,
            out_dir,
            rel_video_path="uploads/gameplay.mp4",
            rel_out_dir="uploads/gameplay_video",
        )

    assert len(pack["frames_inline"]) == 2
    assert pack["video"]["has_audio"] is True
    assert pack["video"]["transcript"]["text"] == "Watch the sword slash effect here."
    summary = pack["video_summary"]
    assert '<video_attachment path="uploads/gameplay.mp4">' in summary
    assert "Frame 1 @ 00:00.3" in summary
    assert "Watch the sword slash effect here." in summary
    assert "Sound timeline:" in summary
    assert (out_dir / "video_manifest.json").is_file()


def test_live_http_video_upload_endpoint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FREEHAND_HOME", str(tmp_path / "fh_home"))
    work = tmp_path / "workspace"
    work.mkdir()
    httpd, hub = server.make_server(work, port=0)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        mp4_path = tmp_path / "clip.mp4"
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg:
            proc = subprocess.run(
                [
                    ffmpeg, "-y",
                    "-f", "lavfi", "-i", "testsrc=duration=4:size=320x240:rate=10",
                    "-f", "lavfi", "-i", "sine=frequency=600:duration=4",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
                    str(mp4_path),
                ],
                capture_output=True, timeout=20, check=False,
            )
            if proc.returncode != 0 or not mp4_path.is_file():
                mp4_path.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64)
        else:
            mp4_path.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64)

        req = urllib.request.Request(
            f"{base}/api/upload?name=clip.mp4",
            data=mp4_path.read_bytes(),
            headers={
                "Authorization": f"Bearer {hub.token}",
                "Content-Type": "application/octet-stream",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            res = json.loads(resp.read().decode("utf-8"))

        assert res["ok"] is True
        assert res["is_video"] is True
        assert res["path"] == "uploads/clip.mp4"
        assert "<video_attachment" in res["video_summary"]
        assert (work / "uploads" / "clip.mp4").is_file()
        assert (work / "uploads" / "clip_video" / "video_manifest.json").is_file()
        if ffmpeg and res["video"]["backend"] == "ffmpeg":
            assert len(res["frames_inline"]) >= 3
            assert res["video"]["has_audio"] is True
            assert res["video"]["audio_analysis"]["silent"] is False
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_kotlin_video_ingest_helper_present_and_zero_bloat() -> None:
    kt = Path("android/app/src/main/java/com/freehand/mobile/VideoIngestHelper.kt").read_text(encoding="utf-8")
    assert "@JvmStatic" in kt
    assert "fun extractVideo(" in kt
    assert "MediaMetadataRetriever" in kt
    assert "MediaExtractor" in kt
    assert "MediaCodec" in kt
