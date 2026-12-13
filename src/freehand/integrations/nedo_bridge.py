"""Dual-engine NeDO (Neural Deformable Optimizer) integration for FreeDroid (Phase 6).

Works 100% phone-only out of the box AND scales to remote/cloud CUDA GPUs:
1. Local CPU Engine (`freehand.tools.nedo_solver`): runs multi-frame XPBD cloth
   and deformable simulations completely offline on any Android phone—no laptop
   or NVIDIA GPU required.
2. Optional Remote GPU Worker Bridge: connects to a user's free Google Colab,
   Kaggle, or cloud CUDA worker over HTTPS to run full `zhojyu/nedo` PyTorch
   + CUDA 12 inference (`infer.py` / `render.py`) and pull results back into
   the phone workspace.

Security invariants:
- Gated behind the `nedo_remote_gpu` feature flag (default Off).
- Remote worker URLs are validated strictly (http/https only, blocking file://
  and cloud metadata SSRF ranges like 169.254.169.254).
- Worker config (`nedo.json`) never stores plaintext API keys or tokens.
"""
from __future__ import annotations

import ipaddress
import json
import os
import sys
import tempfile
import threading
import urllib.parse
from pathlib import Path
from typing import Any

from freehand import toolpacks

NEDO_SERVER_NAME = "nedo"
_LOCK = threading.RLock()

COLAB_WORKER_HINT = (
    "Run zhojyu/nedo on a free Google Colab T4 GPU from your phone browser, "
    "expose its HTTPS worker URL, and paste it here—no laptop required."
)


class NedoConfigError(ValueError):
    """Raised when a remote NeDO GPU worker URL is invalid or unsafe."""


def _config_path(toolpacks_root: Path | str | None = None) -> Path:
    root = Path(toolpacks_root) if toolpacks_root is not None else toolpacks.default_toolpacks_root()
    return root / "nedo.json"


def validate_worker_url(raw_url: str) -> str:
    """Validate an http/https remote GPU worker URL and block SSRF/metadata targets."""
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise NedoConfigError("Remote GPU worker URL cannot be empty.")
    url = raw_url.strip()
    if len(url) > 512 or any(c.isspace() for c in url):
        raise NedoConfigError("Remote GPU worker URL is malformed.")
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc or not parsed.hostname:
        raise NedoConfigError("Worker URL must use http:// or https:// with a valid host.")
    if parsed.username or parsed.password:
        raise NedoConfigError("Do not embed credentials inside the worker URL.")
    host = parsed.hostname.lower()
    # Block link-local / cloud metadata IPs (169.254.x.x, fe80::, metadata.google.internal)
    if host in ("metadata.google.internal", "metadata"):
        raise NedoConfigError("Cloud metadata hosts are blocked.")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None  # Domain name, not raw IP
    if ip is not None and (ip.is_link_local or ip.is_multicast or ip.is_unspecified):
        raise NedoConfigError(f"Blocked unsafe IP address for worker URL: {host}")
    return url.rstrip("/")


def _read_config_unlocked(toolpacks_root: Path | str | None = None) -> dict[str, Any]:
    path = _config_path(toolpacks_root)
    if not path.is_file():
        return {"schema_version": 1, "worker_url": ""}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {"schema_version": 1, "worker_url": str(raw.get("worker_url") or "")}
    except (OSError, json.JSONDecodeError):
        pass
    return {"schema_version": 1, "worker_url": ""}


def _write_config_unlocked(cfg: dict[str, Any], toolpacks_root: Path | str | None = None) -> None:
    path = _config_path(toolpacks_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".nedo.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def configure_remote_worker(worker_url: str, toolpacks_root: Path | str | None = None) -> dict[str, Any]:
    clean = validate_worker_url(worker_url)
    with _LOCK:
        _write_config_unlocked({"schema_version": 1, "worker_url": clean}, toolpacks_root)
    return nedo_status(toolpacks_root)


def clear_remote_worker(toolpacks_root: Path | str | None = None) -> dict[str, Any]:
    with _LOCK:
        _write_config_unlocked({"schema_version": 1, "worker_url": ""}, toolpacks_root)
    return nedo_status(toolpacks_root)


def builtin_nedo_mcp_servers(toolpacks_root: Path | str | None = None) -> dict[str, dict[str, Any]]:
    """Return built-in `nedo` stdio MCP server spec when `nedo_remote_gpu` flag is On."""
    try:
        mgr = toolpacks.ToolPackManager(toolpacks_root)
        if not mgr.get_flag("nedo_remote_gpu"):
            return {}
    except Exception:
        return {}

    env: dict[str, str] = {}
    if toolpacks_root is not None:
        env["FREEHAND_TOOLPACKS_DIR"] = str(Path(toolpacks_root))
    elif os.environ.get("FREEHAND_TOOLPACKS_DIR"):
        env["FREEHAND_TOOLPACKS_DIR"] = os.environ["FREEHAND_TOOLPACKS_DIR"]

    return {
        NEDO_SERVER_NAME: {
            "command": "built-in",
            "args": ["nedo"],
            "_inprocess": "freehand.integrations.nedo_mcp",
            "env": env,
            "_builtin": True,
            "_pack_id": "nedo-remote-bridge",
        }
    }


def nedo_status(toolpacks_root: Path | str | None = None) -> dict[str, Any]:
    try:
        mgr = toolpacks.ToolPackManager(toolpacks_root)
        enabled = mgr.get_flag("nedo_remote_gpu")
    except Exception:
        enabled = False
    with _LOCK:
        cfg = _read_config_unlocked(toolpacks_root)
    worker_url = cfg["worker_url"]
    root = Path(toolpacks_root) if toolpacks_root is not None else toolpacks.default_toolpacks_root()
    official_repo_dir = root / "packs" / "nedo-remote-bridge" / "nedo"
    official_installed = (official_repo_dir / ".git").is_dir() or (official_repo_dir / "infer.py").is_file()
    return {
        "enabled": enabled,
        "official_repo_url": "https://github.com/zhojyu/nedo",
        "official_repo_installed": official_installed,
        "official_repo_path": str(official_repo_dir) if official_installed else "",
        "local_cpu_solver_ready": True,
        "local_engine": "freedroid-xpbd-cpu",
        "remote_worker_configured": bool(worker_url),
        "remote_worker_url": worker_url,
        "colab_hint": COLAB_WORKER_HINT,
        "mcp_server": NEDO_SERVER_NAME if enabled else None,
    }
