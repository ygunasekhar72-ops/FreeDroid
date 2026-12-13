"""Phase 5 tests: Reverse Engineering MCP Pack (craft-anything + REA), Clean-Room default, stdio handshake & Zero-Key-Exposure."""
from __future__ import annotations

import json
import stat
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import pytest

from freehand import mcp, mobile_entry, toolpacks
from freehand.integrations import re_pack

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

# Minimal compliant JSON-RPC 2.0 MCP stdio server stub that also reports whether any secret leaked into its env.
_MOCK_MCP_STUB = f"""#!{sys.executable}
import json, os, sys

for raw in sys.stdin:
    line = raw.strip()
    if not line:
        continue
    msg = json.loads(line)
    mid = msg.get("id")
    method = msg.get("method", "")
    if method == "initialize":
        resp = {{"jsonrpc": "2.0", "id": mid, "result": {{
            "protocolVersion": "2025-06-18",
            "capabilities": {{"tools": {{}}}},
            "serverInfo": {{"name": "mock-craft-anything", "version": "0.2.0"}}
        }}}}
        print(json.dumps(resp), flush=True)
    elif method == "tools/list":
        leaked = any(k in os.environ for k in ("OPENAI_API_KEY", "FREEHAND_MOBILE_VAULT_TOKEN"))
        mode = os.environ.get("CRAFT_ANYTHING_MODE", "unset")
        resp = {{"jsonrpc": "2.0", "id": mid, "result": {{
            "tools": [{{
                "name": "inspect_architecture",
                "description": f"mode={{mode}} leaked={{leaked}}"
            }}]
        }}}}
        print(json.dumps(resp), flush=True)
    elif mid is not None:
        print(json.dumps({{"jsonrpc": "2.0", "id": mid, "result": {{}}}}), flush=True)
"""


def _install_mock_craft_pack(tmp_path: Path, tp_root: Path) -> None:
    zpath = tmp_path / "craft_pack.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zi = zipfile.ZipInfo("bin/craft-anything-cli")
        zi.external_attr = (stat.S_IFREG | 0o755) << 16
        zf.writestr(zi, _MOCK_MCP_STUB.encode("utf-8"))
    mgr = toolpacks.ToolPackManager(tp_root)
    mgr.install_local_archive("craft-anything", zpath, toolpacks.compute_sha256(zpath))


def test_re_pack_disabled_by_default_zero_mcp_impact(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(tmp_path / "toolpacks"))
    assert mcp.servers({}) == {}
    st = re_pack.re_pack_status(tmp_path / "toolpacks")
    assert st["enabled"] is False
    assert st["deep_mode"] is False
    assert st["mode"] == "clean-room"
    assert st["active_mcp_names"] == []


def test_re_pack_clean_room_default_deep_coupling_and_user_override(tmp_path: Path, monkeypatch):
    tp_root = tmp_path / "toolpacks"
    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(tp_root))
    mgr = toolpacks.ToolPackManager(tp_root)

    mgr.set_flag("re_pack_enabled", True)
    srvs = mcp.servers({})
    assert "craft-anything" in srvs
    assert "rea" in srvs
    assert srvs["craft-anything"]["env"]["CRAFT_ANYTHING_MODE"] == "clean-room"
    assert srvs["rea"]["env"]["REA_MODE"] == "clean-room"

    # User-defined MCP server with same name MUST override built-in
    user_override = mcp.servers({"mcp_servers": {"rea": {"command": "/custom/rea", "args": ["serve"]}}})
    assert user_override["rea"]["command"] == "/custom/rea"

    # Opting into Deep mode updates env; turning off re_pack_enabled clears both
    mgr.set_flag("re_deep_mode", True)
    srvs_deep = mcp.servers({})
    assert srvs_deep["craft-anything"]["env"]["CRAFT_ANYTHING_MODE"] == "deep"

    mgr.set_flag("re_pack_enabled", False)
    assert mcp.servers({}) == {}
    assert mgr.get_flag("re_deep_mode") is False


def test_live_stdio_mcp_handshake_and_zero_key_exposure(tmp_path: Path, monkeypatch):
    tp_root = tmp_path / "toolpacks"
    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(tp_root))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-phase5-secret-never-leak-1234567890")
    monkeypatch.setenv("FREEHAND_MOBILE_VAULT_TOKEN", "vault-tok-phase5")
    monkeypatch.delenv("FREEHAND_PROOT_BIN", raising=False)
    monkeypatch.delenv("FREEHAND_PROOT_ROOTFS", raising=False)

    _install_mock_craft_pack(tmp_path, tp_root)
    mgr = toolpacks.ToolPackManager(tp_root)
    mgr.set_flag("re_pack_enabled", True)

    srvs = mcp.servers({})
    spec = srvs["craft-anything"]
    with mcp.open_client("craft-anything", spec, timeout=10.0) as client:
        tools = client.tools()
    assert len(tools) == 1
    assert tools[0]["name"] == "inspect_architecture"
    assert "mode=clean-room" in tools[0]["description"]
    assert "leaked=False" in tools[0]["description"]


def test_http_api_re_pack_status_endpoint(tmp_path: Path, monkeypatch):
    from test_all_features import _MockVaultServer

    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    monkeypatch.setenv("FREEHAND_HOME", str(home))
    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(home / "toolpacks"))

    mobile_entry.stop_server()
    vault = _MockVaultServer(token="phase5-vault-tok")
    vault.start()
    try:
        full_url = mobile_entry.start_server(str(home), str(ws), vault.url, vault.token)
        parsed = urllib.parse.urlparse(full_url)
        token = urllib.parse.parse_qs(parsed.query)["token"][0]
        base = f"{parsed.scheme}://{parsed.netloc}"
        hdrs = {"Authorization": f"Bearer {token}"}

        with pytest.raises(urllib.error.HTTPError) as exc:
            _OPENER.open(urllib.request.Request(f"{base}/api/re-pack/status"))
        assert exc.value.code == 403

        req = urllib.request.Request(
            f"{base}/api/toolpacks/flag",
            data=json.dumps({"flag": "re_pack_enabled", "enabled": True}).encode("utf-8"),
            headers={**hdrs, "Content-Type": "application/json"},
            method="POST",
        )
        with _OPENER.open(req) as resp:
            assert resp.status == 200

        with _OPENER.open(urllib.request.Request(f"{base}/api/re-pack/status", headers=hdrs)) as resp:
            st = json.loads(resp.read().decode("utf-8"))
            assert st["enabled"] is True
            assert st["mode"] == "clean-room"
            assert set(st["active_mcp_names"]) == {"craft-anything", "rea"}
    finally:
        mobile_entry.stop_server()
        vault.stop()
