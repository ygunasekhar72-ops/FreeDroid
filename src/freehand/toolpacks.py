"""Opt-in Tool Pack Manager & Feature Flags Registry for FreeDroid (Phase 1).

Design invariants:
- Every new v0.2+ capability sits behind a feature flag that defaults to False so
  v0.1.4 behavior is completely unchanged until a user opts in.
- Pack artifacts are verified by SHA-256 before extraction and extracted strictly
  inside `<toolpacks_root>/packs/<pack_id>/` with full path-traversal, symlink,
  and size-limit guards.
- Registry persistence is atomic (temp file + os.replace) and protected by an
  in-process RLock for high-concurrency safety.
- Zero-Key-Exposure: this module never reads, logs, or stores secrets or vault
  credentials.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import tarfile
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from typing import Any

PACK_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,47}$")
SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")

# Hard cap on extracted bytes per pack (512 MB safety ceiling against zip bombs).
MAX_PACK_EXTRACTED_BYTES = 512 * 1024 * 1024
MAX_PACK_FILES = 25_000

# All v0.2+ feature flags — strictly False by default so v0.1.4 stays untouched.
FEATURE_FLAGS: dict[str, dict[str, Any]] = {
    "advanced_terminal": {
        "label": "Advanced Terminal Mode",
        "detail": "Enable desktop-level agent commands and full Linux toolchain inside Alpine PRoot.",
        "phase": "Phase 2",
        "default": False,
    },
    "android_storage_saf": {
        "label": "Android Folder Access (SAF)",
        "detail": "Sync a user-selected Android folder into your workspace via Storage Access Framework.",
        "phase": "Phase 3",
        "default": False,
    },
    "android_storage_full": {
        "label": "Full Android Storage (/mnt/sdcard)",
        "detail": "Opt-in full shared storage mount inside PRoot (requires All Files permission).",
        "phase": "Phase 3",
        "default": False,
    },
    "skills_3d_game": {
        "label": "3D Modeling & Game Builder Skills",
        "detail": "Enable built-in Three.js, shader, physics, and mobile WebGL game-building playbooks.",
        "phase": "Phase 4",
        "default": False,
    },
    "re_pack_enabled": {
        "label": "Reverse Engineering Pack (MCP)",
        "detail": "Enable built-in craft-anything and REA MCP servers inside the isolated sandbox.",
        "phase": "Phase 5",
        "default": False,
    },
    "re_deep_mode": {
        "label": "Reverse Engineering Deep Mode",
        "detail": "Allow deep binary inspection beyond Clean-Room mode (requires Reverse Engineering Pack).",
        "phase": "Phase 5",
        "default": False,
    },
    "nedo_remote_gpu": {
        "label": "NeDO Deformable Physics & GPU Bridge",
        "detail": "On-device phone CPU XPBD cloth/soft-body solver plus optional Google Colab/cloud CUDA worker for zhojyu/nedo.",
        "phase": "Phase 6",
        "default": False,
    },
}

# Catalog of opt-in Tool Packs (downloaded/installed on demand, never bloating base APK).
PACK_CATALOG: dict[str, dict[str, Any]] = {
    "desktop-toolchain": {
        "name": "Desktop Linux Toolchain",
        "version": "0.2.0",
        "phase": "Phase 2",
        "license": "Alpine / MIT / GPL",
        "estimated_size_mb": 180,
        "requires_flag": "advanced_terminal",
        "description": "Full bash, coreutils, git, curl, jq, ripgrep, Node.js, npm, ffmpeg, and OpenSSH inside Alpine PRoot.",
    },
    "skills-3d-game": {
        "name": "3D Modeling & Game Builder Skills",
        "version": "0.2.0",
        "phase": "Phase 4",
        "license": "MIT",
        "estimated_size_mb": 1,
        "requires_flag": "skills_3d_game",
        "description": "Curated Three.js, GLSL shader, physics, mobile joystick HUD, and offline glTF/HTML export skills.",
    },
    "craft-anything": {
        "name": "Craft Anything (ARM64 MCP)",
        "version": "0.2.0",
        "phase": "Phase 5",
        "license": "MIT / Apache-2.0",
        "estimated_size_mb": 28,
        "requires_flag": "re_pack_enabled",
        "description": "Static aarch64 Rust reverse-engineering engine (~320 tools) exposed over local MCP.",
    },
    "rea-agents": {
        "name": "REA — Reverse Engineer Anything",
        "version": "0.2.0",
        "phase": "Phase 5",
        "license": "MIT",
        "estimated_size_mb": 35,
        "requires_flag": "re_pack_enabled",
        "description": "Node.js evidence-first reverse-engineering MCP server and CLI for JS, web, and Android apps.",
    },
    "nedo-remote-bridge": {
        "name": "NeDO Deformable Physics & GPU Bridge",
        "version": "0.2.0",
        "phase": "Phase 6",
        "license": "Apache-2.0 (code) / Research weights",
        "estimated_size_mb": 2,
        "requires_flag": "nedo_remote_gpu",
        "description": "Dual-engine MCP: offline phone CPU XPBD deformable solver + optional Colab/cloud zhojyu/nedo CUDA worker.",
    },
}


class ToolPackError(ValueError):
    """Raised on invalid pack ID, failed integrity verification, or unsafe archive."""


def default_toolpacks_root(freehand_home: Path | str | None = None) -> Path:
    """Resolve the sandbox-isolated directory for toolpacks & registry state."""
    env_dir = os.environ.get("FREEHAND_TOOLPACKS_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    if freehand_home is not None:
        return Path(freehand_home) / "toolpacks"
    env_home = os.environ.get("FREEHAND_HOME", "").strip()
    if env_home:
        return Path(env_home) / "toolpacks"
    return Path.home() / ".freehand" / "toolpacks"


def validate_pack_id(pack_id: str) -> str:
    if not isinstance(pack_id, str) or not PACK_ID_RE.fullmatch(pack_id):
        raise ToolPackError(f"Invalid pack id: {pack_id!r}")
    return pack_id


def compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65_536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def verify_sha256(path: Path, expected_sha256: str) -> str:
    if not isinstance(expected_sha256, str) or not SHA256_RE.fullmatch(expected_sha256.strip()):
        raise ToolPackError("Expected SHA-256 must be a 64-character hex digest.")
    actual = compute_sha256(path)
    if actual.lower() != expected_sha256.strip().lower():
        raise ToolPackError(
            f"SHA-256 mismatch for {path.name}: expected {expected_sha256.lower()}, got {actual.lower()}"
        )
    return actual.lower()


def _safe_rel_target(dest_root: Path, member_name: str) -> Path:
    if not member_name or "\x00" in member_name:
        raise ToolPackError(f"Unsafe archive entry name: {member_name!r}")
    normalized = member_name.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise ToolPackError(f"Absolute path not allowed in pack archive: {member_name!r}")
    parts = [p for p in normalized.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise ToolPackError(f"Path traversal not allowed in pack archive: {member_name!r}")
    dest_resolved = dest_root.resolve()
    target = (dest_resolved / Path(*parts)).resolve() if parts else dest_resolved
    if target != dest_resolved and dest_resolved not in target.parents:
        raise ToolPackError(f"Archive entry escapes pack root: {member_name!r}")
    return target


def safe_extract_archive(
    archive_path: Path,
    dest_dir: Path,
    *,
    max_bytes: int = MAX_PACK_EXTRACTED_BYTES,
    max_files: int = MAX_PACK_FILES,
) -> int:
    """Safely extract a .zip or .tar(.gz/.xz) archive into dest_dir.

    Blocks path traversal, absolute paths, symlinks/hardlinks, special device
    files, and zip-bomb payloads. Returns total extracted byte count.
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    total_bytes = 0
    file_count = 0

    if zipfile.is_zipfile(archive_path):
        with zipfile.ZipFile(archive_path, "r") as zf:
            for info in zf.infolist():
                # Reject symlinks encoded in unix external_attr (0o120000)
                mode = (info.external_attr >> 16) & 0o170000
                if mode == 0o120000:
                    raise ToolPackError(f"Symlink entries are not allowed in pack archive: {info.filename!r}")
                target = _safe_rel_target(dest_dir, info.filename)
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                file_count += 1
                if file_count > max_files:
                    raise ToolPackError(f"Pack archive exceeds file count limit ({max_files}).")
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, target.open("wb") as dst:
                    while True:
                        chunk = src.read(65_536)
                        if not chunk:
                            break
                        total_bytes += len(chunk)
                        if total_bytes > max_bytes:
                            raise ToolPackError(f"Pack archive exceeds size limit ({max_bytes} bytes).")
                        dst.write(chunk)
                # Preserve executable bit for scripts/binaries
                unix_perm = (info.external_attr >> 16) & 0o777
                if unix_perm & 0o111:
                    os.chmod(target, 0o755)
        return total_bytes

    try:
        tf = tarfile.open(archive_path, "r:*")
    except tarfile.TarError as exc:
        raise ToolPackError(f"Unsupported or corrupted pack archive: {exc}") from exc

    with tf:
        for member in tf.getmembers():
            if member.issym() or member.islnk() or member.isdev() or member.isfifo():
                raise ToolPackError(f"Unsafe tar entry type (link/device) not allowed: {member.name!r}")
            target = _safe_rel_target(dest_dir, member.name)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if not member.isfile():
                continue
            file_count += 1
            if file_count > max_files:
                raise ToolPackError(f"Pack archive exceeds file count limit ({max_files}).")
            target.parent.mkdir(parents=True, exist_ok=True)
            src = tf.extractfile(member)
            if src is None:
                continue
            with src, target.open("wb") as dst:
                while True:
                    chunk = src.read(65_536)
                    if not chunk:
                        break
                    total_bytes += len(chunk)
                    if total_bytes > max_bytes:
                        raise ToolPackError(f"Pack archive exceeds size limit ({max_bytes} bytes).")
                    dst.write(chunk)
            if member.mode & 0o111:
                os.chmod(target, 0o755)
    return total_bytes


class ToolPackManager:
    """Thread-safe, atomic manager for opt-in feature flags and tool packs."""

    def __init__(self, root: Path | str | None = None):
        self.root = Path(root) if root is not None else default_toolpacks_root()
        self.packs_dir = self.root / "packs"
        self.staging_dir = self.root / "staging"
        self.registry_path = self.root / "registry.json"
        self._lock = threading.RLock()

    def _ensure_dirs(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.packs_dir.mkdir(parents=True, exist_ok=True)
        self.staging_dir.mkdir(parents=True, exist_ok=True)

    def _default_state(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "flags": {k: bool(meta["default"]) for k, meta in FEATURE_FLAGS.items()},
            "installed": {},
        }

    def _read_state_unlocked(self) -> dict[str, Any]:
        state = self._default_state()
        if not self.registry_path.is_file():
            return state
        try:
            raw = json.loads(self.registry_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return state
        if isinstance(raw, dict):
            saved_flags = raw.get("flags")
            if isinstance(saved_flags, dict):
                for k in FEATURE_FLAGS:
                    if isinstance(saved_flags.get(k), bool):
                        state["flags"][k] = saved_flags[k]
            saved_installed = raw.get("installed")
            if isinstance(saved_installed, dict):
                clean_installed: dict[str, Any] = {}
                for pid, rec in saved_installed.items():
                    if isinstance(pid, str) and PACK_ID_RE.fullmatch(pid) and isinstance(rec, dict):
                        clean_installed[pid] = rec
                state["installed"] = clean_installed
        return state

    def _write_state_unlocked(self, state: dict[str, Any]) -> None:
        self._ensure_dirs()
        fd, tmp_name = tempfile.mkstemp(prefix=".registry.", suffix=".tmp", dir=str(self.root))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(state, f, indent=2, sort_keys=True)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_name, self.registry_path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def get_flag(self, flag: str) -> bool:
        if flag not in FEATURE_FLAGS:
            raise ToolPackError(f"Unknown feature flag: {flag!r}")
        with self._lock:
            return bool(self._read_state_unlocked()["flags"].get(flag, False))

    def set_flag(self, flag: str, enabled: bool) -> dict[str, Any]:
        if flag not in FEATURE_FLAGS:
            raise ToolPackError(f"Unknown feature flag: {flag!r}")
        if not isinstance(enabled, bool):
            raise ToolPackError("Flag value must be a boolean.")
        with self._lock:
            state = self._read_state_unlocked()
            state["flags"][flag] = enabled
            # Safety coupling: disabling re_pack_enabled also turns off re_deep_mode.
            if flag == "re_pack_enabled" and not enabled:
                state["flags"]["re_deep_mode"] = False
            self._write_state_unlocked(state)
            return self.snapshot()

    def install_local_archive(
        self,
        pack_id: str,
        archive_path: Path | str,
        expected_sha256: str,
        *,
        version: str | None = None,
        enable: bool = True,
        max_bytes: int = MAX_PACK_EXTRACTED_BYTES,
    ) -> dict[str, Any]:
        """Verify SHA-256 and atomically install a pack archive into packs/<pack_id>."""
        pid = validate_pack_id(pack_id)
        src = Path(archive_path)
        if not src.is_file():
            raise ToolPackError(f"Pack archive not found: {src}")

        digest = verify_sha256(src, expected_sha256)

        with self._lock:
            self._ensure_dirs()
            stage_dir = Path(tempfile.mkdtemp(prefix=f".stage-{pid}-", dir=str(self.staging_dir)))
            target_dir = self.packs_dir / pid
            backup_dir: Path | None = None
            try:
                extracted_bytes = safe_extract_archive(src, stage_dir, max_bytes=max_bytes)
                if target_dir.exists():
                    backup_dir = Path(tempfile.mkdtemp(prefix=f".backup-{pid}-", dir=str(self.staging_dir)))
                    backup_dir.rmdir()
                    os.replace(target_dir, backup_dir)
                os.replace(stage_dir, target_dir)
                state = self._read_state_unlocked()
                catalog_meta = PACK_CATALOG.get(pid, {})
                state["installed"][pid] = {
                    "id": pid,
                    "version": version or str(catalog_meta.get("version") or "0.0.0"),
                    "sha256": digest,
                    "enabled": bool(enable),
                    "extracted_bytes": extracted_bytes,
                    "installed_at": int(time.time()),
                    "path": str(target_dir),
                }
                self._write_state_unlocked(state)
                if backup_dir is not None and backup_dir.exists():
                    shutil.rmtree(backup_dir, ignore_errors=True)
            except Exception:
                # Roll back target_dir if swap partially happened, and always clean staging
                if backup_dir is not None and backup_dir.exists() and not target_dir.exists():
                    try:
                        os.replace(backup_dir, target_dir)
                    except OSError:
                        pass
                shutil.rmtree(stage_dir, ignore_errors=True)
                if backup_dir is not None:
                    shutil.rmtree(backup_dir, ignore_errors=True)
                raise
            return self.snapshot()

    def set_pack_enabled(self, pack_id: str, enabled: bool) -> dict[str, Any]:
        pid = validate_pack_id(pack_id)
        with self._lock:
            state = self._read_state_unlocked()
            rec = state["installed"].get(pid)
            if not rec:
                raise ToolPackError(f"Pack {pid!r} is not installed.")
            rec["enabled"] = bool(enabled)
            self._write_state_unlocked(state)
            return self.snapshot()

    def uninstall_pack(self, pack_id: str) -> dict[str, Any]:
        pid = validate_pack_id(pack_id)
        with self._lock:
            state = self._read_state_unlocked()
            state["installed"].pop(pid, None)
            target_dir = self.packs_dir / pid
            if target_dir.exists():
                shutil.rmtree(target_dir)
            self._write_state_unlocked(state)
            return self.snapshot()

    def snapshot(self) -> dict[str, Any]:
        """Return a UI- and API-ready view of all feature flags and tool packs."""
        with self._lock:
            state = self._read_state_unlocked()
            flags_list = []
            for fid, meta in FEATURE_FLAGS.items():
                flags_list.append({
                    "id": fid,
                    "label": meta["label"],
                    "detail": meta["detail"],
                    "phase": meta["phase"],
                    "default": bool(meta["default"]),
                    "enabled": bool(state["flags"].get(fid, False)),
                })

            packs_list = []
            seen: set[str] = set()
            for pid, meta in PACK_CATALOG.items():
                seen.add(pid)
                rec = state["installed"].get(pid)
                on_disk = (self.packs_dir / pid).is_dir()
                installed = bool(rec) and on_disk
                enabled = bool(rec.get("enabled")) if installed else False
                packs_list.append({
                    "id": pid,
                    "name": meta["name"],
                    "version": rec["version"] if installed else meta["version"],
                    "phase": meta["phase"],
                    "license": meta["license"],
                    "estimated_size_mb": meta["estimated_size_mb"],
                    "requires_flag": meta["requires_flag"],
                    "description": meta["description"],
                    "status": "enabled" if enabled else ("disabled" if installed else "not_installed"),
                    "installed": installed,
                    "enabled": enabled,
                    "sha256": rec.get("sha256", "") if installed else "",
                    "extracted_bytes": rec.get("extracted_bytes", 0) if installed else 0,
                })
            # Include any custom/local installed packs not in static catalog
            for pid, rec in sorted(state["installed"].items()):
                if pid in seen:
                    continue
                on_disk = (self.packs_dir / pid).is_dir()
                if not on_disk:
                    continue
                enabled = bool(rec.get("enabled"))
                packs_list.append({
                    "id": pid,
                    "name": pid,
                    "version": str(rec.get("version") or "0.0.0"),
                    "phase": "Custom",
                    "license": "Custom",
                    "estimated_size_mb": round(rec.get("extracted_bytes", 0) / (1024 * 1024), 2),
                    "requires_flag": None,
                    "description": "Locally installed tool pack.",
                    "status": "enabled" if enabled else "disabled",
                    "installed": True,
                    "enabled": enabled,
                    "sha256": rec.get("sha256", ""),
                    "extracted_bytes": rec.get("extracted_bytes", 0),
                })

            return {
                "schema_version": 1,
                "flags": flags_list,
                "flag_values": dict(state["flags"]),
                "packs": packs_list,
                "summary": {
                    "flags_enabled": sum(1 for v in state["flags"].values() if v),
                    "flags_total": len(FEATURE_FLAGS),
                    "packs_installed": sum(1 for p in packs_list if p["installed"]),
                    "packs_enabled": sum(1 for p in packs_list if p["enabled"]),
                },
            }
