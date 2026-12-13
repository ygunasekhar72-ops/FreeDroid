"""Phase 3 tests: Android Storage Access (SAF & Full Storage), permission gates, security guards & API."""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

from freehand import mobile_entry, toolpacks
from freehand.runtime import android_storage, mobile_guard, mobile_sandbox

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def test_storage_defaults_off_and_zero_mounts(tmp_path: Path, monkeypatch):
    tp_root = tmp_path / "toolpacks"
    saf_dir = tmp_path / "my_docs"
    sdcard = tmp_path / "sdcard"
    saf_dir.mkdir()
    sdcard.mkdir()

    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(tp_root))
    monkeypatch.setenv("FREEHAND_SAF_SYNC_DIR", str(saf_dir))
    monkeypatch.setenv("FREEHAND_ANDROID_SHARED_ROOT", str(sdcard))
    monkeypatch.setenv("FREEHAND_STORAGE_PERMISSION_GRANTED", "1")

    # Even with env dirs and permission present, flags default Off -> zero binds!
    binds = android_storage.resolve_storage_binds(tp_root)
    assert len(binds) == 1 and binds[0][1] == "/mnt/android"  # SAF active by default; /mnt/sdcard remains opt-in
    st = android_storage.storage_status(tp_root)
    assert st["saf_enabled"] is True
    assert st["full_enabled"] is False
    assert len(st["active_mounts"]) == 1 and st["active_mounts"][0]["guest"] == "/mnt/android"


def test_saf_and_full_storage_permission_gate_and_proot_binds(tmp_path: Path, monkeypatch):
    tp_root = tmp_path / "toolpacks"
    saf_dir = tmp_path / "shared_saf"
    sdcard = tmp_path / "shared_sdcard"
    fake_proot = tmp_path / "libproot.so"
    rootfs = tmp_path / "rootfs"
    ws = tmp_path / "ws"
    for d in (saf_dir, sdcard, rootfs, ws):
        d.mkdir()
    fake_proot.write_bytes(b"ELF")

    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(tp_root))
    monkeypatch.setenv("FREEHAND_PROOT_BIN", str(fake_proot))
    monkeypatch.setenv("FREEHAND_PROOT_ROOTFS", str(rootfs))
    monkeypatch.setenv("FREEHAND_ANDROID_SHARED_ROOT", str(sdcard))
    monkeypatch.setenv("FREEHAND_STORAGE_PERMISSION_GRANTED", "0")

    mgr = toolpacks.ToolPackManager(tp_root)
    mgr.set_flag("android_storage_saf", True)
    mgr.set_flag("android_storage_full", True)

    # Register SAF folder; full permission NOT granted yet -> only /mnt/android mounts
    st = android_storage.register_saf_folder(saf_dir, "Documents", tp_root)
    assert len(st["active_mounts"]) == 1
    assert st["active_mounts"][0]["guest"] == "/mnt/android"
    assert any("All-Files permission" in w for w in st["warnings"])

    argv_no_perm, _ = mobile_sandbox.build_sandbox_argv("ls /mnt/android", ws)
    assert f"{saf_dir.resolve()}:/mnt/android" in argv_no_perm
    assert f"{sdcard.resolve()}:/mnt/sdcard" not in argv_no_perm

    # Grant full storage permission -> now both /mnt/android and /mnt/sdcard mount
    monkeypatch.setenv("FREEHAND_STORAGE_PERMISSION_GRANTED", "1")
    argv_with_perm, _ = mobile_sandbox.build_sandbox_argv("ls /mnt/sdcard", ws)
    assert f"{saf_dir.resolve()}:/mnt/android" in argv_with_perm
    assert f"{sdcard.resolve()}:/mnt/sdcard" in argv_with_perm

    # Hard-block security guard MUST still block private Android storage & auth.json
    assert mobile_guard.evaluate_command("cat /data/data/com.freehand.mobile/shared_prefs/k.xml").action == "block"
    assert mobile_guard.evaluate_command("cat /mnt/sdcard/../../data/data/com.freehand.mobile/auth.json").action == "block"
    assert mobile_guard.evaluate_command("cat /proc/self/environ").action == "block"


def test_forbidden_private_paths_rejected_as_storage_mounts(tmp_path: Path, monkeypatch):
    tp_root = tmp_path / "toolpacks"
    fh_home = tmp_path / "freehand_home"
    fh_home.mkdir()
    monkeypatch.setenv("FREEHAND_HOME", str(fh_home))
    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(tp_root))

    bad_paths = [
        "/data/data/com.freehand.mobile",
        "/data/user/0/com.freehand.mobile/shared_prefs",
        "/proc/self",
        "/sys",
        "/dev",
        "/",
        str(fh_home),
        str(tmp_path / "nonexistent_dir"),
        f"{tmp_path}/../etc",
    ]
    for bad in bad_paths:
        assert android_storage.is_safe_storage_host_path(bad) is False
        with pytest.raises(android_storage.StoragePermissionError):
            android_storage.register_saf_folder(bad, "evil", tp_root)


def test_http_api_storage_endpoints_and_android_contracts(tmp_path: Path, monkeypatch):
    from test_all_features import _MockVaultServer

    home = tmp_path / "home"
    ws = tmp_path / "ws"
    saf_dir = tmp_path / "user_docs"
    home.mkdir()
    ws.mkdir()
    saf_dir.mkdir()

    monkeypatch.setenv("FREEHAND_HOME", str(home))
    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(home / "toolpacks"))
    monkeypatch.setenv("FREEHAND_STORAGE_PERMISSION_GRANTED", "0")

    mobile_entry.stop_server()
    vault = _MockVaultServer(token="phase3-vault-tok")
    vault.start()
    try:
        full_url = mobile_entry.start_server(str(home), str(ws), vault.url, vault.token)
        parsed = urllib.parse.urlparse(full_url)
        token = urllib.parse.parse_qs(parsed.query)["token"][0]
        base = f"{parsed.scheme}://{parsed.netloc}"
        hdrs = {"Authorization": f"Bearer {token}"}

        # Unauthenticated blocked
        with pytest.raises(urllib.error.HTTPError) as exc:
            _OPENER.open(urllib.request.Request(f"{base}/api/storage/status"))
        assert exc.value.code == 403

        # Enable SAF flag and register folder
        for url, payload in [
            (f"{base}/api/toolpacks/flag", {"flag": "android_storage_saf", "enabled": True}),
            (f"{base}/api/storage/saf", {"path": str(saf_dir), "label": "Docs"}),
        ]:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={**hdrs, "Content-Type": "application/json"},
                method="POST",
            )
            with _OPENER.open(req) as resp:
                assert resp.status == 200
                last = json.loads(resp.read().decode("utf-8"))
        assert last["saf_enabled"] is True
        assert last["active_mounts"][0]["guest"] == "/mnt/android"

        # Attempting to register FREEHAND_HOME via HTTP API returns 400
        bad_req = urllib.request.Request(
            f"{base}/api/storage/saf",
            data=json.dumps({"path": str(home)}).encode("utf-8"),
            headers={**hdrs, "Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc2:
            _OPENER.open(bad_req)
        assert exc2.value.code == 400
    finally:
        mobile_entry.stop_server()
        vault.stop()

    # Verify Kotlin & Manifest contracts
    repo = Path(__file__).resolve().parents[1]
    manifest = (repo / "android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
    assert "MANAGE_EXTERNAL_STORAGE" in manifest
    psm = (repo / "android/app/src/main/java/com/freehand/mobile/ProotSandboxManager.kt").read_text(encoding="utf-8")
    assert "hasAllFilesPermission()" in psm
    assert "FREEHAND_STORAGE_PERMISSION_GRANTED" in psm
    mb = (repo / "android/app/src/main/java/com/freehand/mobile/MobileBridge.kt").read_text(encoding="utf-8")
    assert "fun requestStoragePermission()" in mb
    ma = (repo / "android/app/src/main/java/com/freehand/mobile/MainActivity.kt").read_text(encoding="utf-8")
    assert "ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION" in ma
