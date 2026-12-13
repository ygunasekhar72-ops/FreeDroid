"""Phase 5 stress test: 200 concurrent /api/re-pack/status ops + 30 parallel live stdio MCP handshakes."""
from __future__ import annotations

import concurrent.futures
import json
import os
import stat
import statistics
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from freehand import mcp, mobile_entry, toolpacks
from test_all_features import _MockVaultServer
from test_phase5_re_pack import _MOCK_MCP_STUB

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _req(method: str, url: str, headers: dict, payload: dict | None = None):
    t0 = time.perf_counter()
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    hdrs = dict(headers)
    if data is not None:
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    with _OPENER.open(req, timeout=10.0) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8")), (time.perf_counter() - t0) * 1000.0


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="fd_phase5_stress_"))
    home = tmp / "home"
    ws = tmp / "ws"
    home.mkdir()
    ws.mkdir()
    tp_root = home / "toolpacks"
    os.environ["FREEHAND_HOME"] = str(home)
    os.environ["FREEHAND_TOOLPACKS_DIR"] = str(tp_root)
    os.environ["OPENAI_API_KEY"] = "sk-phase5-stress-secret-0123456789abcdef"
    os.environ["FREEHAND_MOBILE_VAULT_TOKEN"] = "vault-stress-phase5"

    # Install verified mock craft-anything MCP pack
    zpath = tmp / "craft_pack.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zi = zipfile.ZipInfo("bin/craft-anything-cli")
        zi.external_attr = (stat.S_IFREG | 0o755) << 16
        zf.writestr(zi, _MOCK_MCP_STUB.encode("utf-8"))
    mgr = toolpacks.ToolPackManager(tp_root)
    mgr.install_local_archive("craft-anything", zpath, toolpacks.compute_sha256(zpath))
    mgr.set_flag("re_pack_enabled", True)

    mobile_entry.stop_server()
    vault = _MockVaultServer(token="phase5-stress-vault")
    vault.start()
    full_url = mobile_entry.start_server(str(home), str(ws), vault.url, vault.token)
    parsed = urllib.parse.urlparse(full_url)
    token = urllib.parse.parse_qs(parsed.query)["token"][0]
    base = f"{parsed.scheme}://{parsed.netloc}"
    hdrs = {"Authorization": f"Bearer {token}"}

    try:
        # 1. 200 concurrent HTTP /api/re-pack/status ops across 24 threads
        latencies: list[float] = []
        http_errors: list[str] = []

        def http_worker(i: int):
            try:
                code, body, ms = _req("GET", f"{base}/api/re-pack/status", hdrs)
                assert code == 200 and body["enabled"] is True and body["servers"]["craft-anything"]["ready"] is True
                return ms
            except Exception as exc:
                http_errors.append(f"http[{i}]: {exc}")
                return None

        with concurrent.futures.ThreadPoolExecutor(max_workers=24) as pool:
            for ms in pool.map(http_worker, range(200)):
                if ms is not None:
                    latencies.append(ms)

        assert not http_errors, f"HTTP errors: {http_errors[:5]}"
        p95 = sorted(latencies)[int(len(latencies) * 0.95)]
        print(f"[1] 200 concurrent /api/re-pack/status calls: 0 errors, median={statistics.median(latencies):.1f}ms, p95={p95:.1f}ms")

        # 2. 30 parallel live stdio MCP handshakes with Zero-Key-Exposure verification
        spec = mcp.servers({})["craft-anything"]
        mcp_errors: list[str] = []
        mcp_times: list[float] = []

        def mcp_worker(i: int):
            t0 = time.perf_counter()
            try:
                with mcp.open_client("craft-anything", spec, timeout=15.0) as client:
                    tools = client.tools()
                assert len(tools) == 1
                assert "leaked=False" in tools[0]["description"]
                assert "mode=clean-room" in tools[0]["description"]
                return (time.perf_counter() - t0) * 1000.0
            except Exception as exc:
                mcp_errors.append(f"mcp[{i}]: {exc}")
                return None

        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
            for ms in pool.map(mcp_worker, range(30)):
                if ms is not None:
                    mcp_times.append(ms)

        assert not mcp_errors, f"MCP errors: {mcp_errors[:5]}"
        print(f"[2] 30 parallel live stdio MCP handshakes: 0 errors, 0 secret leaks, median={statistics.median(mcp_times):.1f}ms")
        print("PHASE 5 STRESS TEST PASSED!")
    finally:
        mobile_entry.stop_server()
        vault.stop()
        os.environ.pop("OPENAI_API_KEY", None)
        os.environ.pop("FREEHAND_MOBILE_VAULT_TOKEN", None)


if __name__ == "__main__":
    main()
