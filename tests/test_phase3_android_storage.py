"""Phase 3 tests: SAF Android Storage (/mnt/android) & forbidden private path guards (Play Protect clean)."""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

from freehand import mobile_entry, toolpacks
from freehand.runtime import android_storage

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def test_storage_saf_default_on_and_play_protect_clean(tmp_path: Path, monkeypatch):
    tp_root = tmp_path / "toolpacks"
    saf_dir = tmp_path / "my_docs"
    saf_dir.mkdir()

    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(tp_root))
    monkeypatch.setenv("FREEHAND_SAF_SYNC_DIR", str(saf_dir))

    binds = android_storage.resolve_storage_binds(tp_root)
    assert len(binds) == 1 and binds[0][1] == "/mnt/android"
    st = android_storage.storage_status(tp_root)
    assert st["saf_enabled"] is True
    assert st["full_enabled"] is False
    assert len(st["active_mounts"]) == 1 and st["active_mounts"][0]["guest"] == "/mnt/android"


def test_saf_register_and_clear(tmp_path: Path, monkeypatch):
    tp_root = tmp_path / "toolpacks"
    saf_dir = tmp_path / "docs_saf"
    saf_dir.mkdir()
    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(tp_root))

    android_storage.register_saf_folder(str(saf_dir), "Docs", tp_root)
    binds = android_storage.resolve_storage_binds(tp_root)
    assert (str(saf_dir.resolve()), "/mnt/android") in binds

    android_storage.clear_saf_folder(tp_root)
    assert android_storage.resolve_storage_binds(tp_root) == []


def test_forbidden_private_paths_rejected_as_storage_mounts(tmp_path: Path, monkeypatch):
    tp_root = tmp_path / "toolpacks"
    home = tmp_path / "freehand_home"
    home.mkdir()
    monkeypatch.setenv("FREEHAND_HOME", str(home))

    for bad in [
        "/data/data/com.freehand.mobile/files",
        "/data/user/0/com.freehand.mobile/shared_prefs",
        "/proc/self",
        "/sys/kernel",
        str(home),
        str(home / "auth.json"),
    ]:
        with pytest.raises(android_storage.StoragePermissionError):
            android_storage.register_saf_folder(bad, 'evil', tp_root)


def test_http_api_storage_endpoints_and_clean_manifest_contracts(tmp_path: Path, monkeypatch):
    from test_all_features import _MockVaultServer

    home = tmp_path / "home"
    ws = tmp_path / "ws"
    saf = tmp_path / "saf_folder"
    home.mkdir(); ws.mkdir(); saf.mkdir()
    monkeypatch.setenv("FREEHAND_HOME", str(home))
    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(home / "toolpacks"))

    mobile_entry.stop_server()
    vault = _MockVaultServer(token="p3-vault-tok")
    vault.start()
    try:
        full_url = mobile_entry.start_server(str(home), str(ws), vault.url, vault.token)
        parsed = urllib.parse.urlparse(full_url)
        token = urllib.parse.parse_qs(parsed.query)["token"][0]
        base = f"{parsed.scheme}://{parsed.netloc}"
        hdrs = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

        with pytest.raises(urllib.error.HTTPError) as exc:
            _OPENER.open(urllib.request.Request(f"{base}/api/storage/status"))
        assert exc.value.code == 403

        req = urllib.request.Request(
            f"{base}/api/storage/saf",
            data=json.dumps({"path": str(saf), "label": "Projects"}).encode("utf-8"),
            headers=hdrs,
            method="POST",
        )
        with _OPENER.open(req) as resp:
            st = json.loads(resp.read().decode("utf-8"))
            assert st["saf_enabled"] is True
            assert any(m["guest"] == "/mnt/android" for m in st["active_mounts"])
    finally:
        mobile_entry.stop_server()
        vault.stop()

    # Play Protect hygiene contract: NO MANAGE_EXTERNAL_STORAGE / READ_EXTERNAL_STORAGE / WRITE_EXTERNAL_STORAGE!
    repo = Path(__file__).resolve().parent.parent
    manifest = (repo / "android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
    assert "MANAGE_EXTERNAL_STORAGE" not in manifest
    assert "READ_EXTERNAL_STORAGE" not in manifest
    assert "WRITE_EXTERNAL_STORAGE" not in manifest
    psm = (repo / "android/app/src/main/java/com/freehand/mobile/ProotSandboxManager.kt").read_text(encoding="utf-8")
    assert "isExternalStorageManager" not in psm
    assert "FREEHAND_SAF_SYNC_DIR" in psm
