"""Phase 6 tests: Dual-engine NeDO Deformable Physics (on-device XPBD CPU + optional Colab/cloud GPU MCP)."""
from __future__ import annotations

import json
import struct
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

from freehand import mcp, mobile_entry, toolpacks
from freehand.integrations import nedo_bridge
from freehand.tools import nedo_solver

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def test_nedo_disabled_by_default_zero_mcp_impact(tmp_path: Path, monkeypatch):
    tp_root = tmp_path / "toolpacks"
    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(tp_root))
    assert "nedo" not in mcp.servers({})
    st = nedo_bridge.nedo_status(tp_root)
    assert st["enabled"] is False
    assert st["local_cpu_solver_ready"] is True
    assert st["local_engine"] == "freedroid-xpbd-cpu"
    assert st["remote_worker_configured"] is False
    assert st["mcp_server"] is None


def test_on_device_xpbd_solver_and_glb_export(tmp_path: Path):
    for preset in ("cloth", "flag", "cape"):
        sim = nedo_solver.simulate_cloth(preset=preset, nx=8, ny=8, frames=12)
        assert sim["preset"] == preset
        assert sim["frames_count"] == 12
        assert sim["vertices_per_frame"] == 81
        assert sim["max_displacement"] > 0.05

        out_dir = tmp_path / f"sim_{preset}"
        res = nedo_solver.export_simulation(sim, out_dir, color="#6366f1")
        sim_json = Path(res["simulation_json"])
        glb_path = Path(res["final_glb"])
        assert sim_json.is_file()
        assert glb_path.is_file()

        glb_bytes = glb_path.read_bytes()
        magic, version, length = struct.unpack("<4sII", glb_bytes[:12])
        assert magic == b"glTF"
        assert version == 2
        assert length == len(glb_bytes)

        meta = json.loads(sim_json.read_text(encoding="utf-8"))
        assert len(meta["frames"]) == 12
        assert len(meta["indices"]) == 8 * 8 * 6


def test_remote_worker_url_validation_blocks_ssrf(tmp_path: Path):
    tp_root = tmp_path / "toolpacks"

    # Valid Colab / cloud HTTPS worker URLs succeed
    st = nedo_bridge.configure_remote_worker("https://nedo-t4.trycloudflare.com/", tp_root)
    assert st["remote_worker_configured"] is True
    assert st["remote_worker_url"] == "https://nedo-t4.trycloudflare.com"

    # Unsafe / SSRF / credential-bearing URLs must be rejected
    bad_urls = [
        "",
        "   ",
        "file:///etc/passwd",
        "ftp://gpu.example.com",
        "http://169.254.169.254/latest/meta-data/",
        "http://metadata.google.internal/computeMetadata/v1/",
        "http://0.0.0.0:8080",
        "https://user:secret@gpu.example.com/infer",
        "https://example.com/has space",
    ]
    for bad in bad_urls:
        with pytest.raises(nedo_bridge.NedoConfigError):
            nedo_bridge.validate_worker_url(bad)

    st_cleared = nedo_bridge.clear_remote_worker(tp_root)
    assert st_cleared["remote_worker_configured"] is False
    assert st_cleared["remote_worker_url"] == ""


def test_live_stdio_nedo_mcp_server_and_user_override(tmp_path: Path, monkeypatch):
    tp_root = tmp_path / "toolpacks"
    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(tp_root))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-phase6-secret-never-leak-9876543210")
    monkeypatch.setenv("FREEHAND_MOBILE_VAULT_TOKEN", "vault-tok-phase6")
    monkeypatch.delenv("FREEHAND_PROOT_BIN", raising=False)
    monkeypatch.delenv("FREEHAND_PROOT_ROOTFS", raising=False)

    mgr = toolpacks.ToolPackManager(tp_root)
    mgr.set_flag("nedo_remote_gpu", True)

    srvs = mcp.servers({})
    assert "nedo" in srvs

    # User-defined `nedo` MCP server overrides built-in
    override = mcp.servers({"mcp_servers": {"nedo": {"command": "/custom/nedo", "args": ["mcp"]}}})
    assert override["nedo"]["command"] == "/custom/nedo"

    out_dir = tmp_path / "mcp_out"
    with mcp.open_client("nedo", srvs["nedo"], timeout=15.0) as client:
        tools = client.tools()
        names = {t["name"] for t in tools}
        assert names == {"nedo_status", "nedo_simulate_local", "nedo_submit_remote"}

        status_res = client.call("nedo_status", {})
        status_text = status_res["content"][0]["text"]
        assert "sk-phase6-secret" not in status_text
        assert "vault-tok-phase6" not in status_text
        st_payload = json.loads(status_text)
        assert st_payload["local_cpu_solver_ready"] is True

        sim_res = client.call(
            "nedo_simulate_local",
            {"preset": "flag", "nx": 8, "ny": 8, "frames": 10, "output_dir": str(out_dir)},
        )
        assert not sim_res.get("isError")
        sim_payload = json.loads(sim_res["content"][0]["text"])
        assert Path(sim_payload["final_glb"]).is_file()
        assert Path(sim_payload["simulation_json"]).is_file()

        # Without a remote worker URL, nedo_submit_remote fails cleanly with helpful offline guidance
        remote_res = client.call("nedo_submit_remote", {})
        assert remote_res.get("isError") is True
        assert "nedo_simulate_local" in remote_res["content"][0]["text"]


def test_http_api_nedo_status_and_worker_endpoints(tmp_path: Path, monkeypatch):
    from test_all_features import _MockVaultServer

    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    monkeypatch.setenv("FREEHAND_HOME", str(home))
    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(home / "toolpacks"))

    mobile_entry.stop_server()
    vault = _MockVaultServer(token="phase6-vault-tok")
    vault.start()
    try:
        full_url = mobile_entry.start_server(str(home), str(ws), vault.url, vault.token)
        parsed = urllib.parse.urlparse(full_url)
        token = urllib.parse.parse_qs(parsed.query)["token"][0]
        base = f"{parsed.scheme}://{parsed.netloc}"
        hdrs = {"Authorization": f"Bearer {token}"}

        # Unauthenticated requests blocked with 403
        with pytest.raises(urllib.error.HTTPError) as exc:
            _OPENER.open(urllib.request.Request(f"{base}/api/nedo/status"))
        assert exc.value.code == 403

        # Enable Phase 6 flag
        req = urllib.request.Request(
            f"{base}/api/toolpacks/flag",
            data=json.dumps({"flag": "nedo_remote_gpu", "enabled": True}).encode("utf-8"),
            headers={**hdrs, "Content-Type": "application/json"},
            method="POST",
        )
        with _OPENER.open(req) as resp:
            assert resp.status == 200

        # Configure valid remote Colab URL
        req = urllib.request.Request(
            f"{base}/api/nedo/worker",
            data=json.dumps({"url": "https://colab-t4-worker.trycloudflare.com"}).encode("utf-8"),
            headers={**hdrs, "Content-Type": "application/json"},
            method="POST",
        )
        with _OPENER.open(req) as resp:
            st = json.loads(resp.read().decode("utf-8"))
            assert st["enabled"] is True
            assert st["remote_worker_configured"] is True
            assert st["remote_worker_url"] == "https://colab-t4-worker.trycloudflare.com"

        # SSRF URL rejected with HTTP 400
        bad_req = urllib.request.Request(
            f"{base}/api/nedo/worker",
            data=json.dumps({"url": "http://169.254.169.254/latest/meta-data"}).encode("utf-8"),
            headers={**hdrs, "Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc:
            _OPENER.open(bad_req)
        assert exc.value.code == 400

        # Clear remote worker -> returns to phone CPU mode
        clr_req = urllib.request.Request(
            f"{base}/api/nedo/worker",
            data=json.dumps({"clear": True}).encode("utf-8"),
            headers={**hdrs, "Content-Type": "application/json"},
            method="POST",
        )
        with _OPENER.open(clr_req) as resp:
            st = json.loads(resp.read().decode("utf-8"))
            assert st["remote_worker_configured"] is False
            assert st["local_cpu_solver_ready"] is True
    finally:
        mobile_entry.stop_server()
        vault.stop()
