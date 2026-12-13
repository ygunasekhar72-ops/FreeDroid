"""Advanced Terminal Mode for FreeDroid (Phase 2).

Gives AI agents desktop-level Linux command capabilities inside the existing
Alpine PRoot sandbox ONLY when the user opts into the `advanced_terminal`
feature flag. When disabled (default), FreeDroid runs bit-for-bit identically
to v0.1.4 Standard Mode.

Security guarantees (never relaxed in Advanced Mode):
- Zero-Key-Exposure: all API keys, secrets, and vault tokens remain stripped
  from every subprocess environment and redacted from stdout/stderr.
- Blind PRoot isolation: Android Keystore and /data/data/<pkg>/shared_prefs
  are never mounted.
- Package validation: apk package names are strictly allowlisted by regex
  before constructing any install command.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Iterable

from freehand import toolpacks

ALPINE_BASE_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
ADVANCED_USER_BIN = "/root/.local/bin"
GUEST_PACKS_ROOT = "/opt/freedroid/packs"

STANDARD_BASH_TIMEOUT_S = 120
ADVANCED_BASH_TIMEOUT_S = 300

STANDARD_PTY_PASTE_MAX_BYTES = 65_536
ADVANCED_PTY_PASTE_MAX_BYTES = 262_144  # 256 KB for desktop-scale scripts

APK_PKG_RE = re.compile(r"^[a-z0-9][a-z0-9_+.-]{0,48}$")

# Curated desktop-grade Linux toolchain installable on-demand inside Alpine PRoot.
DESKTOP_TOOLCHAIN_PACKAGES: tuple[str, ...] = (
    "bash",
    "coreutils",
    "findutils",
    "gawk",
    "sed",
    "grep",
    "git",
    "curl",
    "wget",
    "jq",
    "ripgrep",
    "python3",
    "py3-pip",
    "nodejs",
    "npm",
    "openssh-client",
    "sqlite",
    "ffmpeg",
    "zip",
    "unzip",
    "tar",
    "ca-certificates",
)

# Representative binaries probed for toolchain readiness reporting.
PROBED_BINARIES: tuple[str, ...] = (
    "bash",
    "git",
    "curl",
    "jq",
    "rg",
    "python3",
    "node",
    "npm",
    "ssh",
    "sqlite3",
    "ffmpeg",
)


def is_advanced_terminal_enabled(toolpacks_root: Path | str | None = None) -> bool:
    """Return True iff the user enabled `advanced_terminal` (or explicit env override)."""
    env_override = os.environ.get("FREEHAND_ADVANCED_TERMINAL", "").strip().lower()
    if env_override in ("1", "true", "yes", "on"):
        return True
    if env_override in ("0", "false", "no", "off"):
        return False
    try:
        mgr = toolpacks.ToolPackManager(toolpacks_root)
        return mgr.get_flag("advanced_terminal")
    except Exception:
        return False


def enabled_toolpack_binds(toolpacks_root: Path | str | None = None) -> list[tuple[str, str]]:
    """Return (host_path, guest_path) bind pairs for enabled installed tool packs."""
    try:
        mgr = toolpacks.ToolPackManager(toolpacks_root)
        snap = mgr.snapshot()
    except Exception:
        return []
    binds: list[tuple[str, str]] = []
    for pack in snap.get("packs", []):
        if pack.get("installed") and pack.get("enabled"):
            pid = str(pack["id"])
            host_dir = mgr.packs_dir / pid
            if host_dir.is_dir():
                binds.append((str(host_dir.resolve()), f"{GUEST_PACKS_ROOT}/{pid}"))
    return binds


def build_advanced_path(toolpacks_root: Path | str | None = None, *, for_proot: bool = True) -> str:
    """Build extended PATH including /root/.local/bin and enabled toolpack bin/ dirs."""
    parts: list[str] = []
    for host_dir, guest_dir in enabled_toolpack_binds(toolpacks_root):
        bin_sub = Path(host_dir) / "bin"
        if bin_sub.is_dir():
            parts.append(f"{guest_dir}/bin" if for_proot else str(bin_sub))
    if for_proot:
        parts.append(ADVANCED_USER_BIN)
        parts.append(ALPINE_BASE_PATH)
    else:
        existing = os.environ.get("PATH", ALPINE_BASE_PATH)
        parts.append(existing)
    # Deduplicate preserving order
    seen: set[str] = set()
    deduped: list[str] = []
    for item in ":".join(parts).split(":"):
        if item and item not in seen:
            seen.add(item)
            deduped.append(item)
    return ":".join(deduped)


def preferred_proot_shell(rootfs: str | Path, *, advanced: bool) -> str:
    """Choose /bin/bash in Advanced Mode when installed in rootfs, else /bin/sh."""
    if advanced:
        rootfs_path = Path(rootfs)
        for rel in ("bin/bash", "usr/bin/bash"):
            cand = rootfs_path / rel
            if cand.is_file() or cand.is_symlink():
                return "/" + rel
    return "/bin/sh"


def default_bash_timeout_s(base_timeout_s: int = STANDARD_BASH_TIMEOUT_S) -> int:
    if is_advanced_terminal_enabled():
        return max(int(base_timeout_s), ADVANCED_BASH_TIMEOUT_S)
    return int(base_timeout_s)


def pty_paste_limit_bytes() -> int:
    return ADVANCED_PTY_PASTE_MAX_BYTES if is_advanced_terminal_enabled() else STANDARD_PTY_PASTE_MAX_BYTES


def build_toolchain_install_command(packages: Iterable[str] | None = None) -> str:
    """Validate package names and build a safe Alpine `apk add` command."""
    pkgs = list(DESKTOP_TOOLCHAIN_PACKAGES if packages is None else packages)
    if not pkgs:
        raise ValueError("Package list cannot be empty.")
    cleaned: list[str] = []
    for pkg in pkgs:
        if not isinstance(pkg, str) or not APK_PKG_RE.fullmatch(pkg):
            raise ValueError(f"Invalid Alpine package name: {pkg!r}")
        if pkg not in cleaned:
            cleaned.append(pkg)
    return "apk update && apk add --no-cache " + " ".join(cleaned)


def detect_toolchain_status(toolpacks_root: Path | str | None = None) -> dict[str, Any]:
    """Probe current desktop-toolchain readiness inside PRoot (or host fallback)."""
    from freehand.runtime import mobile_sandbox

    enabled = is_advanced_terminal_enabled(toolpacks_root)
    proot_on = mobile_sandbox.is_proot_configured()
    available = [b for b in PROBED_BINARIES if mobile_sandbox.proot_has_binary(b)]
    missing = [b for b in PROBED_BINARIES if b not in available]

    if proot_on:
        shell = preferred_proot_shell(os.environ["FREEHAND_PROOT_ROOTFS"].strip(), advanced=enabled)
    else:
        shell = "/bin/bash" if (enabled and Path("/bin/bash").is_file()) else "/bin/sh"

    return {
        "enabled": enabled,
        "mode": "advanced" if enabled else "standard",
        "proot_configured": proot_on,
        "preferred_shell": shell,
        "default_timeout_s": default_bash_timeout_s(),
        "pty_paste_limit_bytes": pty_paste_limit_bytes(),
        "available": available,
        "missing": missing,
        "available_count": len(available),
        "total_probed": len(PROBED_BINARIES),
        "ready": len(missing) == 0,
        "install_command": build_toolchain_install_command(),
    }


def advanced_prompt_addendum(toolpacks_root: Path | str | None = None) -> str:
    """Short system-prompt hint appended ONLY when Advanced Terminal Mode is active."""
    if not is_advanced_terminal_enabled(toolpacks_root):
        return ""
    status = detect_toolchain_status(toolpacks_root)
    avail = ", ".join(status["available"]) if status["available"] else "core busybox"
    return (
        "\n\n[Advanced Terminal Mode Active]\n"
        f"- Shell: {status['preferred_shell']} (default timeout: {status['default_timeout_s']}s, "
        "non-interactive GIT_TERMINAL_PROMPT=0, PAGER=cat).\n"
        f"- Detected desktop tools: {avail}.\n"
        f"- Enabled toolpack binaries are mounted under {GUEST_PACKS_ROOT}/<pack>/bin on PATH.\n"
    )
