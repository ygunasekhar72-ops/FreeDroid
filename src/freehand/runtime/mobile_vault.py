"""Hardware-backed Android Keystore credential bridge for Freehand-Mobile.

Standard library only (Python 3.9+ compatible) so it works inside freehand.runtime.

Security model:
- On Android, the Kotlin host app stores API keys and OAuth tokens exclusively in
  Android Keystore (AES-256-GCM / StrongBox). Plaintext `auth.json` is NEVER written.
- On startup, FreehandService.kt starts a loopback-only Keystore broker bound to
  127.0.0.1:<ephemeral_port> protected by a 256-bit per-boot secret passed ONLY to
  the trusted Python Control Plane process via:
      FREEHAND_MOBILE_VAULT_URL   (e.g. http://127.0.0.1:41234)
      FREEHAND_MOBILE_VAULT_TOKEN (<urlsafe 256-bit token>)
- `mobile_sandbox.py` strips FREEHAND_MOBILE_VAULT_* and all *KEY*/*SECRET*/*TOKEN*
  variables from every bash/PTY child process before exec, and blocks /proc/*/environ
  access, so prompt-injected bash commands cannot reach or query the Keystore broker.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

VAULT_URL_ENV = "FREEHAND_MOBILE_VAULT_URL"
VAULT_TOKEN_ENV = "FREEHAND_MOBILE_VAULT_TOKEN"
ANDROID_MODE_ENV = "FREEHAND_MOBILE_ANDROID"


class VaultError(RuntimeError):
    """Raised when the Android Keystore credential broker is unreachable or rejects a request."""


def is_mobile_vault_active() -> bool:
    """True when running under the Android Keystore broker (plaintext auth.json disabled)."""
    return bool(os.environ.get(VAULT_URL_ENV, "").strip()) or os.environ.get(ANDROID_MODE_ENV) == "1"


def _vault_config() -> tuple[str, str]:
    url = os.environ.get(VAULT_URL_ENV, "").strip().rstrip("/")
    token = os.environ.get(VAULT_TOKEN_ENV, "").strip()
    if not url or not token:
        raise VaultError("Android Keystore vault is required in mobile mode, but broker URL/token is missing.")
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost"):
        raise VaultError(f"Refusing non-loopback Keystore vault URL: {url}")
    return url, token


_DIRECT_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _request(method: str, path: str, payload: dict[str, Any] | None = None, timeout: float = 10.0) -> dict[str, Any]:
    base, token = _vault_config()
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {
        "X-Freehand-Vault-Token": token,
        "Accept": "application/json",
    }
    if body is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(f"{base}{path}", data=body, headers=headers, method=method)
    try:
        with _DIRECT_OPENER.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise VaultError(f"Keystore vault HTTP {exc.code}: {detail}") from None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise VaultError(f"Keystore vault request failed: {exc}") from None


def load_vault_state() -> dict[str, Any]:
    """Read the full credential state (api_keys + OAuth accounts) from Android Keystore."""
    data = _request("GET", "/vault/state")
    if not isinstance(data, dict):
        return {"active": None, "accounts": {}, "api_keys": {}}
    data.setdefault("active", None)
    data.setdefault("accounts", {})
    data.setdefault("api_keys", {})
    return data


def save_vault_state(data: dict[str, Any]) -> None:
    """Persist the credential state into Android Keystore (never plaintext disk)."""
    _request("PUT", "/vault/state", data)


def get_api_keys() -> dict[str, str]:
    """Return all saved API keys from Android Keystore."""
    data = load_vault_state()
    keys = data.get("api_keys")
    return {k: v for k, v in keys.items() if isinstance(v, str) and v} if isinstance(keys, dict) else {}


def set_api_key(name: str, value: str | None) -> bool:
    """Save or delete a single API key in Android Keystore."""
    res = _request("POST", "/vault/api-key", {"name": name, "value": value})
    return bool(res.get("changed", True))


def known_secret_values() -> list[str]:
    """Return active secret strings for output redaction (Control Plane memory only)."""
    secrets_list: list[str] = []
    token = os.environ.get(VAULT_TOKEN_ENV, "").strip()
    if token:
        secrets_list.append(token)
    if is_mobile_vault_active():
        try:
            state = load_vault_state()
            for v in (state.get("api_keys") or {}).values():
                if isinstance(v, str) and len(v) >= 8:
                    secrets_list.append(v)
            for acct in (state.get("accounts") or {}).values():
                if isinstance(acct, dict):
                    for k in ("access_token", "refresh_token", "id_token"):
                        val = acct.get(k)
                        if isinstance(val, str) and len(val) >= 8:
                            secrets_list.append(val)
        except VaultError:
            pass
    return secrets_list
