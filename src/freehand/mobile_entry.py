"""In-process Android entry point invoked directly by FreehandService.kt via Chaquopy.

Boots FreeHand's local loopback HTTP/SSE server (`freehand.server.make_server`)
inside the embedded CPython interpreter—zero external `python3` binary needed.
"""
from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any

_lock = threading.Lock()
_httpd: Any = None
_hub: Any = None
_url: str | None = None


def _configure_tls_ca_bundle() -> None:
    """Wire Mozilla's CA bundle from certifi so HTTPS API calls verify cleanly on Android."""
    if os.environ.get("SSL_CERT_FILE"):
        return
    try:
        import certifi  # type: ignore

        ca_path = certifi.where()
        if ca_path and Path(ca_path).is_file():
            os.environ["SSL_CERT_FILE"] = ca_path
            os.environ["REQUESTS_CA_BUNDLE"] = ca_path
    except Exception:  # noqa: BLE001
        pass


def start_server(
    freehand_home: str,
    workdir: str,
    vault_url: str,
    vault_token: str,
    proot_bin: str = "",
    proot_rootfs: str = "",
    proot_loader: str = "",
    proot_tmp_dir: str = "",
) -> str:
    """Configure mobile security environment, start the local server, and return its URL."""
    global _httpd, _hub, _url
    with _lock:
        if _httpd is not None and _url is not None:
            return _url

        Path(freehand_home).mkdir(parents=True, exist_ok=True)
        Path(workdir).mkdir(parents=True, exist_ok=True)

        _configure_tls_ca_bundle()

        os.environ["FREEHAND_HOME"] = freehand_home
        os.environ["HOME"] = freehand_home
        os.environ["FREEHAND_MOBILE_ANDROID"] = "1"
        # Hard-blocks on Keystore/auth.json/environ stay enforced; disable interactive approval popups
        os.environ["FREEHAND_MOBILE_GUARD"] = "0"
        os.environ["FREEHAND_MOBILE_VAULT_URL"] = vault_url
        os.environ["FREEHAND_MOBILE_VAULT_TOKEN"] = vault_token
        if proot_bin:
            os.environ["FREEHAND_PROOT_BIN"] = proot_bin
        if proot_rootfs:
            os.environ["FREEHAND_PROOT_ROOTFS"] = proot_rootfs
        if proot_loader:
            os.environ["PROOT_LOADER"] = proot_loader
        if proot_tmp_dir:
            Path(proot_tmp_dir).mkdir(parents=True, exist_ok=True)
            os.environ["PROOT_TMP_DIR"] = proot_tmp_dir

        from freehand import server

        httpd, hub = server.make_server(Path(workdir), port=0)
        url = server.address(httpd, hub)
        thread = threading.Thread(
            target=httpd.serve_forever,
            kwargs={"poll_interval": 0.5},
            daemon=True,
            name="freehand-mobile-http",
        )
        thread.start()
        _httpd = httpd
        _hub = hub
        _url = url
        return url


def stop_server() -> None:
    """Gracefully stop the running local HTTP server."""
    global _httpd, _hub, _url
    with _lock:
        if _httpd is not None:
            try:
                _httpd.shutdown()
                _httpd.server_close()
            except Exception:  # noqa: BLE001
                pass
        _httpd = None
        _hub = None
        _url = None


def get_busy_status() -> str:
    """Return JSON status of active background agent turns for FreehandService WakeLock & notifications."""
    import json
    from freehand import session

    hub = _hub
    if hub is None:
        return json.dumps({"busy": False, "active_count": 0, "title": ""})
    try:
        with hub.lock:
            active = [c for c in hub.controllers.values() if c.busy]
        title = ""
        if active:
            try:
                info = session.info(active[0].dir) or {}
                title = str(info.get("title") or "").strip()
            except Exception:  # noqa: BLE001
                title = ""
        return json.dumps({"busy": bool(active), "active_count": len(active), "title": title})
    except Exception:  # noqa: BLE001
        return json.dumps({"busy": False, "active_count": 0, "title": ""})
