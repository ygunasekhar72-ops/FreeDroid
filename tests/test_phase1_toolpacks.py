"""Phase 1 tests: Tool Pack Manager, Feature Flags, SHA-256 verification, archive security & HTTP API."""
from __future__ import annotations

import hashlib
import io
import json
import os
import tarfile
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import pytest

from freehand import mobile_entry, toolpacks

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _make_zip(path: Path, entries: dict[str, bytes]) -> str:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return toolpacks.compute_sha256(path)


def _make_tar_gz(path: Path, entries: dict[str, bytes]) -> str:
    with tarfile.open(path, "w:gz") as tf:
        for name, data in entries.items():
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            info.mode = 0o755 if name.endswith(".sh") else 0o644
            tf.addfile(info, io.BytesIO(data))
    return toolpacks.compute_sha256(path)


def test_defaults_all_flags_off_and_no_packs_installed(tmp_path: Path):
    mgr = toolpacks.ToolPackManager(tmp_path / "toolpacks")
    snap = mgr.snapshot()
    assert snap["summary"]["flags_enabled"] == 1  # android_storage_saf is On by default
    assert snap["summary"]["packs_installed"] == 0
    assert snap["summary"]["packs_enabled"] == 0
    assert snap["flag_values"]["android_storage_saf"] is True
    assert all(v is False for k, v in snap["flag_values"].items() if k != "android_storage_saf")
    assert len(snap["flags"]) == len(toolpacks.FEATURE_FLAGS)
    assert len(snap["packs"]) == len(toolpacks.PACK_CATALOG)


def test_flag_toggle_persistence_and_safety_coupling(tmp_path: Path):
    root = tmp_path / "toolpacks"
    mgr = toolpacks.ToolPackManager(root)

    mgr.set_flag("advanced_terminal", True)
    mgr.set_flag("skills_3d_game", True)
    assert mgr.get_flag("advanced_terminal") is True
    assert mgr.get_flag("skills_3d_game") is True

    mgr.set_flag("advanced_terminal", False)
    assert mgr.get_flag("advanced_terminal") is False

    # Re-open fresh manager to verify atomic persistence
    mgr2 = toolpacks.ToolPackManager(root)
    assert mgr2.get_flag("advanced_terminal") is False
    assert mgr2.get_flag("skills_3d_game") is True

    with pytest.raises(toolpacks.ToolPackError):
        mgr.set_flag("nonexistent_flag", True)
    with pytest.raises(toolpacks.ToolPackError):
        mgr.set_flag("advanced_terminal", "yes")  # type: ignore[arg-type]


def test_sha256_mismatch_rejected_and_staging_cleaned(tmp_path: Path):
    mgr = toolpacks.ToolPackManager(tmp_path / "toolpacks")
    archive = tmp_path / "pack.zip"
    _make_zip(archive, {"manifest.json": b'{"ok":true}'})
    bad_hash = "0" * 64

    with pytest.raises(toolpacks.ToolPackError, match="SHA-256 mismatch"):
        mgr.install_local_archive("skills-3d-game", archive, bad_hash)

    assert not (mgr.packs_dir / "skills-3d-game").exists()
    assert mgr.snapshot()["summary"]["packs_installed"] == 0


def test_pack_id_and_archive_traversal_blocked(tmp_path: Path):
    mgr = toolpacks.ToolPackManager(tmp_path / "toolpacks")
    good_zip = tmp_path / "ok.zip"
    good_sha = _make_zip(good_zip, {"readme.txt": b"hi"})

    for bad_id in ["../escape", "a/b", "pack;rm", "", "UPPER", "x" * 60]:
        with pytest.raises(toolpacks.ToolPackError):
            mgr.install_local_archive(bad_id, good_zip, good_sha)

    # Zip-slip traversal
    evil_zip = tmp_path / "evil.zip"
    evil_sha = _make_zip(evil_zip, {"../../escaped.txt": b"pwn"})
    with pytest.raises(toolpacks.ToolPackError, match="traversal"):
        mgr.install_local_archive("skills-3d-game", evil_zip, evil_sha)
    assert not (tmp_path / "escaped.txt").exists()

    # Tar symlink attack
    evil_tar = tmp_path / "evil.tar.gz"
    with tarfile.open(evil_tar, "w:gz") as tf:
        sym = tarfile.TarInfo(name="link_to_etc")
        sym.type = tarfile.SYMTYPE
        sym.linkname = "/etc/passwd"
        tf.addfile(sym)
    evil_tar_sha = toolpacks.compute_sha256(evil_tar)
    with pytest.raises(toolpacks.ToolPackError, match="Unsafe tar entry"):
        mgr.install_local_archive("skills-3d-game", evil_tar, evil_tar_sha)

    # Size-limit (zip bomb) guard
    big_zip = tmp_path / "big.zip"
    big_sha = _make_zip(big_zip, {"blob.bin": b"A" * 4096})
    with pytest.raises(toolpacks.ToolPackError, match="size limit"):
        mgr.install_local_archive("skills-3d-game", big_zip, big_sha, max_bytes=1024)


def test_full_install_enable_disable_uninstall_lifecycle(tmp_path: Path):
    mgr = toolpacks.ToolPackManager(tmp_path / "toolpacks")
    tar_path = tmp_path / "craft.tar.gz"
    digest = _make_tar_gz(tar_path, {"bin/run.sh": b"#!/bin/sh\necho ok\n", "README.md": b"# Pack\n"})

    snap = mgr.install_local_archive("desktop-toolchain", tar_path, digest, version="0.2.0")
    pack = next(p for p in snap["packs"] if p["id"] == "desktop-toolchain")
    assert pack["installed"] is True
    assert pack["enabled"] is True
    assert pack["status"] == "enabled"
    assert pack["sha256"] == digest
    assert (mgr.packs_dir / "desktop-toolchain" / "bin" / "run.sh").is_file()

    # Disable
    snap = mgr.set_pack_enabled("desktop-toolchain", False)
    pack = next(p for p in snap["packs"] if p["id"] == "desktop-toolchain")
    assert pack["installed"] is True
    assert pack["enabled"] is False
    assert pack["status"] == "disabled"

    # Re-enable
    snap = mgr.set_pack_enabled("desktop-toolchain", True)
    pack = next(p for p in snap["packs"] if p["id"] == "desktop-toolchain")
    assert pack["enabled"] is True

    # Uninstall cleanly removes files and registry record
    snap = mgr.uninstall_pack("desktop-toolchain")
    pack = next(p for p in snap["packs"] if p["id"] == "desktop-toolchain")
    assert pack["installed"] is False
    assert pack["status"] == "not_installed"
    assert not (mgr.packs_dir / "desktop-toolchain").exists()


def test_http_api_toolpacks_endpoints_and_zero_key_exposure(tmp_path: Path, monkeypatch):
    from test_all_features import _MockVaultServer

    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()

    # Inject a fake secret env var to verify Zero-Key-Exposure in toolpacks API
    secret_sentinel = "sk-phase1-super-secret-do-not-leak-99999"
    monkeypatch.setenv("OPENAI_API_KEY", secret_sentinel)
    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(home / "toolpacks"))

    mobile_entry.stop_server()
    vault = _MockVaultServer(token="phase1-vault-tok")
    vault.start()
    try:
        full_url = mobile_entry.start_server(str(home), str(ws), vault.url, vault.token)
        parsed = urllib.parse.urlparse(full_url)
        token = urllib.parse.parse_qs(parsed.query)["token"][0]
        base = f"{parsed.scheme}://{parsed.netloc}"
        hdrs = {"Authorization": f"Bearer {token}"}

        # Unauthenticated request must be rejected
        with pytest.raises(urllib.error.HTTPError) as exc:
            _OPENER.open(urllib.request.Request(f"{base}/api/toolpacks"))
        assert exc.value.code == 403

        # Authenticated GET /api/toolpacks
        with _OPENER.open(urllib.request.Request(f"{base}/api/toolpacks", headers=hdrs)) as resp:
            assert resp.status == 200
            raw = resp.read().decode("utf-8")
            assert secret_sentinel not in raw
            snap = json.loads(raw)
            assert snap["summary"]["flags_enabled"] == 1  # android_storage_saf is On by default

        # POST /api/toolpacks/flag
        req = urllib.request.Request(
            f"{base}/api/toolpacks/flag",
            data=json.dumps({"flag": "advanced_terminal", "enabled": True}).encode("utf-8"),
            headers={**hdrs, "Content-Type": "application/json"},
            method="POST",
        )
        with _OPENER.open(req) as resp:
            assert resp.status == 200
            snap2 = json.loads(resp.read().decode("utf-8"))
            assert snap2["flag_values"]["advanced_terminal"] is True
            assert snap2["summary"]["flags_enabled"] == 2

        # Unknown flag returns 400
        bad_req = urllib.request.Request(
            f"{base}/api/toolpacks/flag",
            data=json.dumps({"flag": "bad_flag", "enabled": True}).encode("utf-8"),
            headers={**hdrs, "Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc2:
            _OPENER.open(bad_req)
        assert exc2.value.code == 400
    finally:
        mobile_entry.stop_server()
        vault.stop()
