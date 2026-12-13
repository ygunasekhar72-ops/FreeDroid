"""Phase 6 stress test: parallel on-device XPBD sims, concurrent HTTP API + SSRF storm, and parallel live stdio MCP."""
from __future__ import annotations

import json
import os
import statistics
import struct
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from freehand import mcp, mobile_entry, toolpacks
from freehand.tools import nedo_solver
from test_all_features import _MockVaultServer

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="freedroid_p6_stress_") as td:
        root = Path(td)
        home = root / "home"
        ws = root / "ws"
        home.mkdir()
        ws.mkdir()
        tp_root = home / "toolpacks"
        os.environ["FREEHAND_HOME"] = str(home)
        os.environ["FREEHAND_TOOLPACKS_DIR"] = str(tp_root)
        os.environ["OPENAI_API_KEY"] = "sk-stress-phase6-never-leak-1234567890"
        os.environ["FREEHAND_MOBILE_VAULT_TOKEN"] = "vault-stress-phase6-token"
        os.environ.pop("FREEHAND_PROOT_BIN", None)
        os.environ.pop("FREEHAND_PROOT_ROOTFS", None)

        # ---- 1. 80 parallel on-device XPBD simulations across 16 threads ----
        presets = ("cloth", "flag", "cape")
        sim_times: list[float] = []
        sim_errors: list[str] = []

        def run_sim(idx: int) -> None:
            t0 = time.perf_counter()
            preset = presets[idx % len(presets)]
            sim = nedo_solver.simulate_cloth(preset=preset, nx=8, ny=8, frames=12)
            out_dir = ws / f"sim_{idx}"
            res = nedo_solver.export_simulation(sim, out_dir)
            glb = Path(res["final_glb"]).read_bytes()
            magic, ver, length = struct.unpack("<4sII", glb[:12])
            if magic != b"glTF" or ver != 2 or length != len(glb) or sim["max_displacement"] <= 0.05:
                raise RuntimeError(f"invalid sim {idx}")
            sim_times.append((time.perf_counter() - t0) * 1000.0)

        with ThreadPoolExecutor(max_workers=16) as pool:
            futs = [pool.submit(run_sim, i) for i in range(80)]
            for f in as_completed(futs):
                try:
                    f.result()
                except Exception as exc:
                    sim_errors.append(repr(exc))

        med_ms = statistics.median(sim_times) if sim_times else 0.0
        p95_ms = sorted(sim_times)[int(len(sim_times) * 0.95)] if sim_times else 0.0
        print(f"TEST 1 (80 parallel XPBD CPU sims): errors={len(sim_errors)}, median={med_ms:.1f}ms, p95={p95_ms:.1f}ms")
        assert not sim_errors, f"XPBD sim errors: {sim_errors[:3]}"

        # ---- 2. 200 concurrent HTTP /api/nedo/status + worker + SSRF attack storm ----
        mobile_entry.stop_server()
        vault = _MockVaultServer(token="p6-stress-vault")
        vault.start()
        http_errors: list[str] = []
        ssrf_blocked = 0
        ssrf_total = 0
        try:
            full_url = mobile_entry.start_server(str(home), str(ws), vault.url, vault.token)
            parsed = urllib.parse.urlparse(full_url)
            token = urllib.parse.parse_qs(parsed.query)["token"][0]
            base = f"{parsed.scheme}://{parsed.netloc}"
            hdrs = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

            # Enable flag
            req = urllib.request.Request(
                f"{base}/api/toolpacks/flag",
                data=json.dumps({"flag": "nedo_remote_gpu", "enabled": True}).encode("utf-8"),
                headers=hdrs,
                method="POST",
            )
            with _OPENER.open(req) as resp:
                assert resp.status == 200

            bad_urls = [
                "http://169.254.169.254/latest/meta-data",
                "http://metadata.google.internal/",
                "file:///etc/passwd",
                "https://admin:pass@gpu.example.com",
            ]

            def http_op(i: int) -> tuple[bool, bool]:
                kind = i % 4
                if kind == 0:
                    with _OPENER.open(urllib.request.Request(f"{base}/api/nedo/status", headers=hdrs)) as resp:
                        data = json.loads(resp.read().decode("utf-8"))
                        assert data["local_cpu_solver_ready"] is True
                    return (False, False)
                if kind == 1:
                    r = urllib.request.Request(
                        f"{base}/api/nedo/worker",
                        data=json.dumps({"url": f"https://gpu-{i}.trycloudflare.com"}).encode("utf-8"),
                        headers=hdrs,
                        method="POST",
                    )
                    with _OPENER.open(r) as resp:
                        assert resp.status == 200
                    return (False, False)
                if kind == 2:
                    r = urllib.request.Request(
                        f"{base}/api/nedo/worker",
                        data=json.dumps({"clear": True}).encode("utf-8"),
                        headers=hdrs,
                        method="POST",
                    )
                    with _OPENER.open(r) as resp:
                        assert resp.status == 200
                    return (False, False)
                # kind == 3: SSRF / unsafe URL attack
                r = urllib.request.Request(
                    f"{base}/api/nedo/worker",
                    data=json.dumps({"url": bad_urls[i % len(bad_urls)]}).encode("utf-8"),
                    headers=hdrs,
                    method="POST",
                )
                try:
                    _OPENER.open(r)
                    return (True, False)
                except urllib.error.HTTPError as exc:
                    return (True, exc.code == 400)

            with ThreadPoolExecutor(max_workers=24) as pool:
                futs = [pool.submit(http_op, i) for i in range(200)]
                for f in as_completed(futs):
                    try:
                        was_attack, blocked = f.result()
                        if was_attack:
                            ssrf_total += 1
                            if blocked:
                                ssrf_blocked += 1
                    except Exception as exc:
                        http_errors.append(repr(exc))
        finally:
            mobile_entry.stop_server()
            vault.stop()

        print(f"TEST 2 (200 concurrent HTTP ops): errors={len(http_errors)}, ssrf_blocked={ssrf_blocked}/{ssrf_total}")
        assert not http_errors, f"HTTP errors: {http_errors[:3]}"
        assert ssrf_blocked == ssrf_total and ssrf_total == 50

        # ---- 3. 20 parallel live stdio MCP `nedo` calls across 8 threads ----
        mgr = toolpacks.ToolPackManager(tp_root)
        mgr.set_flag("nedo_remote_gpu", True)
        spec = mcp.servers({})["nedo"]
        mcp_errors: list[str] = []
        leaks = 0

        def mcp_op(idx: int) -> None:
            nonlocal leaks
            out_dir = ws / f"mcp_sim_{idx}"
            with mcp.open_client("nedo", spec, timeout=15.0) as client:
                tools = client.tools()
                if len(tools) != 3:
                    raise RuntimeError(f"unexpected tool count: {len(tools)}")
                st = client.call("nedo_status", {})
                txt = st["content"][0]["text"]
                if "sk-stress-phase6" in txt or "vault-stress-phase6" in txt:
                    leaks += 1
                sim_res = client.call(
                    "nedo_simulate_local",
                    {"preset": "cloth", "nx": 6, "ny": 6, "frames": 8, "output_dir": str(out_dir)},
                )
                if sim_res.get("isError"):
                    raise RuntimeError(f"MCP sim error: {sim_res}")
                payload = json.loads(sim_res["content"][0]["text"])
                if not Path(payload["final_glb"]).is_file():
                    raise RuntimeError("missing GLB from MCP")

        with ThreadPoolExecutor(max_workers=8) as pool:
            futs = [pool.submit(mcp_op, i) for i in range(20)]
            for f in as_completed(futs):
                try:
                    f.result()
                except Exception as exc:
                    mcp_errors.append(repr(exc))

        print(f"TEST 3 (20 parallel live stdio MCP calls): errors={len(mcp_errors)}, secret_leaks={leaks}")
        assert not mcp_errors, f"MCP errors: {mcp_errors[:3]}"
        assert leaks == 0

    print("PHASE6_STRESS_ALL_PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
