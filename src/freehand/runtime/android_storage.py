"""Permission-gated Android Shared Storage controller for FreeDroid (Phase 3).

Supports two strictly opt-in modes (both default Off via Phase 1 feature flags):
1. `android_storage_saf` (Recommended): mounts a user-selected SAF-synced folder
   inside Alpine PRoot at `/mnt/android`.
2. `android_storage_full` (Power-user opt-in): mounts Android shared storage
   (e.g. `/storage/emulated/0`) at `/mnt/sdcard` ONLY when the feature flag is
   enabled AND Android explicitly reports storage permission granted.

Security invariants (never relaxed):
- Private Android app data (`/data/data/`, `/data/user/`, `shared_prefs`,
  `keystore`, `auth.json`, `/proc/`, `/sys/`, `/dev/`) are unconditionally
  rejected as storage mount sources.
- Registry persistence (`storage.json`) is atomic (temp file + os.replace) and
  thread-safe.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from pathlib import Path
from typing import Any

from freehand import toolpacks

GUEST_SAF_MOUNT = "/mnt/android"
GUEST_SDCARD_MOUNT = "/mnt/sdcard"

_FORBIDDEN_PATH_RE = re.compile(
    r"(?:^|/)(?:data/(?:data|user/\d+|misc|system)|proc|sys|dev|shared_prefs|keystore)(?:/|$)|auth\.json$",
    re.IGNORECASE,
)

_LOCK = threading.RLock()


class StoragePermissionError(ValueError):
    """Raised when a storage path is unsafe, invalid, or lacks permission."""


def _storage_config_path(toolpacks_root: Path | str | None = None) -> Path:
    root = Path(toolpacks_root) if toolpacks_root is not None else toolpacks.default_toolpacks_root()
    return root / "storage.json"


def is_safe_storage_host_path(path: str | Path) -> bool:
    """Return True iff *path* is an existing, non-private directory safe to mount."""
    if not path:
        return False
    raw = str(path).strip()
    if "\x00" in raw or ".." in Path(raw).parts:
        return False
    if _FORBIDDEN_PATH_RE.search(raw.replace("\\", "/")):
        return False
    try:
        resolved = Path(raw).resolve()
    except OSError:
        return False
    resolved_str = str(resolved).replace("\\", "/")
    if _FORBIDDEN_PATH_RE.search(resolved_str):
        return False
    # Never allow mounting filesystem root or FreeDroid's private home/vault
    if resolved == Path("/"):
        return False
    freehand_home = os.environ.get("FREEHAND_HOME", "").strip()
    if freehand_home:
        try:
            fh_resolved = Path(freehand_home).resolve()
            if resolved == fh_resolved or fh_resolved in resolved.parents or resolved in fh_resolved.parents:
                return False
        except OSError:
            pass
    return resolved.is_dir()


def _read_config_unlocked(toolpacks_root: Path | str | None = None) -> dict[str, Any]:
    cfg_path = _storage_config_path(toolpacks_root)
    if not cfg_path.is_file():
        return {"schema_version": 1, "saf_dir": "", "saf_label": ""}
    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {
                "schema_version": 1,
                "saf_dir": str(raw.get("saf_dir") or ""),
                "saf_label": str(raw.get("saf_label") or ""),
            }
    except (OSError, json.JSONDecodeError):
        pass
    return {"schema_version": 1, "saf_dir": "", "saf_label": ""}


def _write_config_unlocked(cfg: dict[str, Any], toolpacks_root: Path | str | None = None) -> None:
    cfg_path = _storage_config_path(toolpacks_root)
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".storage.", suffix=".tmp", dir=str(cfg_path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, cfg_path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def register_saf_folder(
    host_dir: str | Path,
    label: str = "",
    toolpacks_root: Path | str | None = None,
) -> dict[str, Any]:
    """Validate and atomically save a user-selected SAF-synced folder."""
    if not is_safe_storage_host_path(host_dir):
        raise StoragePermissionError(f"Blocked unsafe or unavailable storage folder: {host_dir!r}")
    resolved = str(Path(host_dir).resolve())
    clean_label = str(label or Path(resolved).name)[:80]
    with _LOCK:
        _write_config_unlocked(
            {"schema_version": 1, "saf_dir": resolved, "saf_label": clean_label},
            toolpacks_root,
        )
    return storage_status(toolpacks_root)


def clear_saf_folder(toolpacks_root: Path | str | None = None) -> dict[str, Any]:
    with _LOCK:
        _write_config_unlocked({"schema_version": 1, "saf_dir": "", "saf_label": ""}, toolpacks_root)
    return storage_status(toolpacks_root)


def is_full_storage_permission_granted() -> bool:
    val = os.environ.get("FREEHAND_STORAGE_PERMISSION_GRANTED", "").strip().lower()
    return val in ("1", "true", "yes")


def _configured_saf_dir(toolpacks_root: Path | str | None = None) -> str:
    with _LOCK:
        cfg = _read_config_unlocked(toolpacks_root)
    if cfg["saf_dir"] and is_safe_storage_host_path(cfg["saf_dir"]):
        return str(Path(cfg["saf_dir"]).resolve())
    env_saf = os.environ.get("FREEHAND_SAF_SYNC_DIR", "").strip()
    if env_saf and is_safe_storage_host_path(env_saf):
        return str(Path(env_saf).resolve())
    return ""


def _configured_shared_root() -> str:
    env_root = os.environ.get("FREEHAND_ANDROID_SHARED_ROOT", "").strip()
    if env_root and is_safe_storage_host_path(env_root):
        return str(Path(env_root).resolve())
    return ""


def resolve_storage_binds(toolpacks_root: Path | str | None = None) -> list[tuple[str, str]]:
    """Return validated (host_dir, guest_mount) PRoot bind pairs for active storage flags."""
    try:
        mgr = toolpacks.ToolPackManager(toolpacks_root)
        saf_on = mgr.get_flag("android_storage_saf")
        full_on = mgr.get_flag("android_storage_full")
    except Exception:
        return []

    binds: list[tuple[str, str]] = []
    if saf_on:
        saf_dir = _configured_saf_dir(toolpacks_root)
        if saf_dir:
            binds.append((saf_dir, GUEST_SAF_MOUNT))
    if full_on and is_full_storage_permission_granted():
        shared_root = _configured_shared_root()
        if shared_root:
            binds.append((shared_root, GUEST_SDCARD_MOUNT))
    return binds


def storage_status(toolpacks_root: Path | str | None = None) -> dict[str, Any]:
    """Return UI/API status for Android shared storage permissions and active mounts."""
    try:
        mgr = toolpacks.ToolPackManager(toolpacks_root)
        saf_on = mgr.get_flag("android_storage_saf")
        full_on = mgr.get_flag("android_storage_full")
    except Exception:
        saf_on = False
        full_on = False

    perm_granted = is_full_storage_permission_granted()
    saf_dir = _configured_saf_dir(toolpacks_root)
    shared_root = _configured_shared_root()
    binds = resolve_storage_binds(toolpacks_root)

    warnings: list[str] = []
    if full_on and not perm_granted:
        warnings.append("Full Android Storage is enabled, but Android All-Files permission is not granted yet.")
    if saf_on and not saf_dir:
        warnings.append("SAF Folder Access is enabled, but no synced folder is selected yet.")

    return {
        "saf_enabled": saf_on,
        "full_enabled": full_on,
        "permission_granted": perm_granted,
        "saf_dir": saf_dir,
        "shared_root": shared_root,
        "active_mounts": [{"host": h, "guest": g} for h, g in binds],
        "warnings": warnings,
    }
