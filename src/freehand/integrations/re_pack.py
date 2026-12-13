"""Opt-in Reverse Engineering MCP Pack integration (`craft-anything` + `rea-agents`) for FreeDroid (Phase 5).

Both `storytold/craft-anything` (Rust CLI/MCP) and `morluto/rea` (Node.js CLI/MCP)
speak standard MCP over stdio, plugging directly into `freehand.mcp` with
Zero-Key-Exposure env scrubbing and Alpine PRoot isolation.

Safety invariants:
- Gated behind the `re_pack_enabled` feature flag (default Off) so v0.1.4 is
  completely untouched when disabled.
- Defaults to Clean-Room mode (`CRAFT_ANYTHING_MODE=clean-room`); Deep mode
  requires explicit user opt-in via `re_deep_mode`.
- User-defined entries in `settings["mcp_servers"]` always take precedence over
  built-in MCP definitions.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

from freehand import toolpacks
from freehand.runtime import advanced_terminal, mobile_sandbox

CRAFT_SERVER_NAME = "craft-anything"
REA_SERVER_NAME = "rea"

CRAFT_INSTALL_HINT = "Install static aarch64 craft-anything-cli into Tool Pack 'craft-anything' or PATH"
REA_INSTALL_HINT = "apk add --no-cache nodejs npm && npm install -g rea-agents"


def _resolve_pack_binary(
    pack_id: str,
    bin_name: str,
    toolpacks_root: Path | str | None = None,
) -> tuple[str | None, bool]:
    """Return (executable_path_or_cmd, is_ready) for a toolpack binary or PATH binary."""
    mgr = toolpacks.ToolPackManager(toolpacks_root)
    snap = mgr.snapshot()
    pack_rec = next((p for p in snap["packs"] if p["id"] == pack_id), None)
    host_bin = mgr.packs_dir / pack_id / "bin" / bin_name
    if pack_rec and pack_rec.get("installed") and pack_rec.get("enabled") and host_bin.is_file():
        if mobile_sandbox.is_proot_configured():
            return f"{advanced_terminal.GUEST_PACKS_ROOT}/{pack_id}/bin/{bin_name}", True
        return str(host_bin), True

    if mobile_sandbox.proot_has_binary(bin_name):
        return bin_name, True
    if not mobile_sandbox.is_proot_configured() and shutil.which(bin_name):
        return bin_name, True
    return None, False


def builtin_re_mcp_servers(toolpacks_root: Path | str | None = None) -> dict[str, dict[str, Any]]:
    """Return built-in MCP server specs for craft-anything & REA when `re_pack_enabled` is On."""
    try:
        mgr = toolpacks.ToolPackManager(toolpacks_root)
        if not mgr.get_flag("re_pack_enabled"):
            return {}
        deep = mgr.get_flag("re_deep_mode")
    except Exception:
        return {}

    mode = "deep" if deep else "clean-room"
    servers: dict[str, dict[str, Any]] = {}

    craft_bin, _ = _resolve_pack_binary("craft-anything", "craft-anything-cli", toolpacks_root)
    servers[CRAFT_SERVER_NAME] = {
        "command": craft_bin or "craft-anything-cli",
        "args": ["mcp"],
        "env": {"CRAFT_ANYTHING_MODE": mode},
        "_builtin": True,
        "_pack_id": "craft-anything",
    }

    rea_bin, rea_pack_ready = _resolve_pack_binary("rea-agents", "rea-agents", toolpacks_root)
    if rea_bin and rea_pack_ready and rea_bin != "npx":
        servers[REA_SERVER_NAME] = {
            "command": rea_bin,
            "args": ["mcp"],
            "env": {"REA_MODE": mode},
            "_builtin": True,
            "_pack_id": "rea-agents",
        }
    else:
        servers[REA_SERVER_NAME] = {
            "command": "npx",
            "args": ["-y", "rea-agents", "mcp"],
            "env": {"REA_MODE": mode},
            "_builtin": True,
            "_pack_id": "rea-agents",
        }

    return servers


def re_pack_status(toolpacks_root: Path | str | None = None) -> dict[str, Any]:
    """Return UI/API readiness snapshot for the Reverse Engineering MCP pack."""
    try:
        mgr = toolpacks.ToolPackManager(toolpacks_root)
        enabled = mgr.get_flag("re_pack_enabled")
        deep = mgr.get_flag("re_deep_mode") if enabled else False
    except Exception:
        enabled = False
        deep = False

    craft_bin, craft_ready = _resolve_pack_binary("craft-anything", "craft-anything-cli", toolpacks_root)
    rea_bin, rea_direct_ready = _resolve_pack_binary("rea-agents", "rea-agents", toolpacks_root)
    npx_ready = mobile_sandbox.proot_has_binary("npx")
    rea_ready = rea_direct_ready or npx_ready

    active = list(builtin_re_mcp_servers(toolpacks_root).keys()) if enabled else []
    return {
        "enabled": enabled,
        "deep_mode": deep,
        "mode": "deep" if deep else "clean-room",
        "active_mcp_names": active,
        "servers": {
            CRAFT_SERVER_NAME: {
                "ready": craft_ready,
                "command": craft_bin or "craft-anything-cli",
                "install_hint": CRAFT_INSTALL_HINT,
            },
            REA_SERVER_NAME: {
                "ready": rea_ready,
                "command": rea_bin if rea_direct_ready else "npx -y rea-agents mcp",
                "install_hint": REA_INSTALL_HINT,
            },
        },
    }
