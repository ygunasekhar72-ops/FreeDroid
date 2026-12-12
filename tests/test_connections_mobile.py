"""Regression tests for deleting the sole/default connection and ChatGPT OAuth cleanup."""
from __future__ import annotations

from pathlib import Path
from freehand import connections, session
from freehand.runtime import auth


def test_delete_active_and_last_connection_clears_chatgpt_login(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("FREEHAND_HOME", str(tmp_path))
    monkeypatch.delenv("FREEHAND_MOBILE_VAULT_URL", raising=False)
    monkeypatch.delenv("FREEHAND_MOBILE_VAULT_TOKEN", raising=False)
    monkeypatch.delenv("FREEHAND_MOBILE_ANDROID", raising=False)

    # Seed a ChatGPT OAuth login in auth.Store()
    store = auth.Store()
    store.save({
        "active": "acct1",
        "accounts": {
            "acct1": {
                "client_id": "cid-1",
                "access_token": "tok-access",
                "refresh_token": "tok-refresh",
                "plan_usage": {"plan": "plus"},
            }
        },
    })
    assert store.has_login() is True

    # Seed two connections: one ChatGPT (active) and one Ollama
    session.write_settings({
        "active_connection": "gpt1",
        "provider": "openai-responses",
        "auth": "chatgpt",
        "connections": {
            "gpt1": {
                "name": "ChatGPT",
                "config": {"provider": "openai-responses", "auth": "chatgpt"},
            },
            "local1": {
                "name": "Ollama",
                "config": {
                    "provider": "openai-chat",
                    "api_base": "http://localhost:11434/v1",
                    "auth": "none",
                },
            },
        },
    })

    # 1. Deleting the active ChatGPT connection promotes Ollama and clears ChatGPT login
    res1 = connections.mutate({"operation": "delete", "id": "gpt1", "confirm": True})
    assert res1["ok"] is True
    ov1 = connections.overview()
    assert ov1["active"] == "local1"
    assert [item["id"] for item in ov1["items"]] == ["local1"]
    assert auth.Store().has_login() is False

    # 2. Deleting the last remaining connection leaves 0 connections cleanly (no ghost "current")
    res2 = connections.mutate({"operation": "delete", "id": "local1", "confirm": True})
    assert res2["ok"] is True
    ov2 = connections.overview()
    assert ov2["active"] is None
    assert ov2["items"] == []


def test_background_execution_and_serif_logo_contracts():
    import json
    from freehand import mobile_entry

    status = json.loads(mobile_entry.get_busy_status())
    assert set(status) >= {"busy", "active_count", "title"}
    assert status["busy"] is False

    manifest = Path("android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
    assert "android.permission.WAKE_LOCK" in manifest
    assert "android.permission.REQUEST_IGNORE_BATTERY_OPTIMIZATIONS" in manifest
    assert 'android:launchMode="singleTop"' in manifest

    service_kt = Path("android/app/src/main/java/com/freehand/mobile/FreehandService.kt").read_text(encoding="utf-8")
    assert "PARTIAL_WAKE_LOCK" in service_kt
    assert "get_busy_status" in service_kt
    assert "postTaskCompleteNotification" in service_kt

    for svg_name in ("logo-on-dark.svg", "logo-on-light.svg", "splash.svg"):
        svg = Path(f"src/freehand/web/{svg_name}").read_text(encoding="utf-8")
        assert "<text" not in svg, f"{svg_name} should use vector paths, not system fallback <text>"
        assert '<g class="word"' in svg


def test_native_android_direct_downloads_contract():
    ma = Path("android/app/src/main/java/com/freehand/mobile/MainActivity.kt").read_text(encoding="utf-8")
    mb = Path("android/app/src/main/java/com/freehand/mobile/MobileBridge.kt").read_text(encoding="utf-8")
    jsb = Path("src/freehand/web/mobile-bridge.js").read_text(encoding="utf-8")
    app_js = Path("src/freehand/web/app.js").read_text(encoding="utf-8")

    assert "MediaStore.Downloads.EXTERNAL_CONTENT_URI" in ma
    assert "fun downloadDirectlyToDownloads(" in ma
    assert "fun downloadBase64ToDownloads(" in ma
    assert "fun downloadUrl(" in mb
    assert "fun downloadBase64(" in mb
    assert "downloadUrl:" in jsb and "downloadBlob:" in jsb
    assert "window.freehandMobile?.downloadUrl" in app_js
    assert "window.freehandMobile?.downloadBlob" in app_js


def test_v014_mobile_polish_contracts(tmp_path, monkeypatch):
    """Verify v0.1.4 Android polish: Open-in-browser URL handoff, clipboard readText,
    native <dialog>.close() on Back, extension-safe file chooser, and uiMode configChanges."""
    import os
    from pathlib import Path as _P

    repo = _P(__file__).resolve().parents[1]
    srv_src = (repo / "src/freehand/server.py").read_text(encoding="utf-8")
    app_src = (repo / "src/freehand/web/app.js").read_text(encoding="utf-8")
    bridge_js = (repo / "src/freehand/web/mobile-bridge.js").read_text(encoding="utf-8")
    ui_js = (repo / "src/freehand/web/mobile-ui.js").read_text(encoding="utf-8")
    bridge_kt = (repo / "android/app/src/main/java/com/freehand/mobile/MobileBridge.kt").read_text(encoding="utf-8")
    main_kt = (repo / "android/app/src/main/java/com/freehand/mobile/MainActivity.kt").read_text(encoding="utf-8")
    manifest = (repo / "android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")

    # 1. Open in browser returns live preview URL on Android instead of running xdg-open
    assert 'if os.environ.get("FREEHAND_MOBILE_ANDROID") == "1" and action == "browser":' in srv_src
    assert 'return {"ok": True, "url": url}' in srv_src
    assert "window.freehandMobile.openExternal(res.url)" in app_src
    assert "fun openExternal(url: String)" in bridge_kt
    assert "fun openExternalUrl(rawUrl: String)" in main_kt

    # 2. Native clipboard readText for Terminal PASTE button
    assert "fun readText(): String" in bridge_kt
    assert 'typeof native.readText === "function"' in bridge_js

    # 3. Android Back closes native <dialog[open]> via .close()
    assert 'openDialog.tagName === "DIALOG" && typeof openDialog.close === "function"' in ui_js
    assert "openDialog.close();" in ui_js

    # 4. File chooser normalizes extension filters (e.g. .md) so DocumentsUI doesn't grey out files
    assert 'val hasExtension = rawTypes.any { it.startsWith(".") }' in main_kt
    assert "downloadSavePicker" not in main_kt

    # 5. AndroidManifest handles uiMode|density without recreating WebView on Dark/Light toggle
    assert "uiMode|density" in manifest


def test_custom_endpoint_after_deleting_last_connection(tmp_path, monkeypatch):
    """Regression: deleting the last connection sets active_connection=None; adding a Custom
    endpoint (cid=None, default=False) must NOT hit None==None and fail with model-required."""
    monkeypatch.setenv("FREEHAND_HOME", str(tmp_path))
    monkeypatch.delenv("FREEHAND_MOBILE_VAULT_URL", raising=False)
    monkeypatch.delenv("FREEHAND_MOBILE_VAULT_TOKEN", raising=False)
    monkeypatch.delenv("FREEHAND_MOBILE_ANDROID", raising=False)

    from freehand import connections, session

    v0 = connections.overview()
    cid0 = v0["items"][0]["id"]
    connections.mutate({"operation": "delete", "id": cid0, "confirm": True})
    assert connections.overview()["active"] is None

    # Save custom endpoint with no model yet (exact payload workbench.js sends)
    res = connections.mutate({
        "name": "Custom Gateway",
        "config": {"provider": "openai-chat", "api_base": "https://api.example.com/v1", "auth": "api_key"},
        "key": "sk-custom-test-key",
        "default": False,
    })
    cid = res["id"]
    assert res["ok"] is True

    v1 = connections.overview()
    assert len(v1["items"]) == 1
    assert v1["items"][0]["credential"]["ready"] is True
    assert v1["active"] is None

    # Now pick a model & activate it
    connections.mutate({"operation": "activate", "id": cid, "model": "my-custom-model"})
    v2 = connections.overview()
    assert v2["active"] == cid
    assert v2["items"][0]["config"]["model"] == "my-custom-model"
    assert session.read_settings()["model"] == "my-custom-model"
