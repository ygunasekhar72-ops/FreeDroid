"""Full-app concurrency & stability stress test for Freehand-Mobile."""
from __future__ import annotations

import concurrent.futures
import json
import os
import statistics
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _get(url: str, headers: dict, timeout: float = 10.0):
    t0 = time.perf_counter()
    req = urllib.request.Request(url, headers=headers)
    with _OPENER.open(req, timeout=timeout) as resp:
        body = resp.read()
        return resp.status, body, (time.perf_counter() - t0) * 1000.0


def _post(url: str, headers: dict, payload: dict, timeout: float = 10.0):
    t0 = time.perf_counter()
    data = json.dumps(payload).encode("utf-8")
    hdrs = dict(headers)
    hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdrs, method="POST")
    with _OPENER.open(req, timeout=timeout) as resp:
        body = resp.read()
        return resp.status, body, (time.perf_counter() - t0) * 1000.0


def main():
    home = Path(tempfile.mkdtemp(prefix="fh_stress_home_"))
    ws = Path(tempfile.mkdtemp(prefix="fh_stress_ws_"))

    # Create 500 workspace files to stress file listing
    for i in range(500):
        (ws / f"file_{i:03d}.txt").write_text(f"payload {i}\n")

    from test_all_features import _MockVaultServer
    from freehand import mobile_entry, terminals
    from freehand.runtime import mobile_guard, mobile_sandbox

    mobile_entry.stop_server()
    vault = _MockVaultServer(token="stress-vault-tok")
    vault.start()
    full_url = mobile_entry.start_server(str(home), str(ws), vault.url, vault.token)
    parsed = urllib.parse.urlparse(full_url)
    token = urllib.parse.parse_qs(parsed.query)["token"][0]
    base = f"{parsed.scheme}://{parsed.netloc}"
    hdrs = {"Authorization": f"Bearer {token}"}

    # Register project & create session
    st, _, _ = _post(f"{base}/api/projects", hdrs, {"path": str(ws)})
    assert st == 200
    st_t, _, _ = _post(f"{base}/api/trust", hdrs, {"cwd": str(ws), "trusted": True})
    assert st_t == 200
    st, raw, _ = _post(f"{base}/api/sessions", hdrs, {"cwd": str(ws)})
    assert st == 200
    sid = json.loads(raw)["id"]

    results = {}
    try:
        # 1. 200 concurrent HTTP requests across 20 worker threads
        endpoints = [
            "/",
            "/mobile.css",
            "/mobile-ui.js",
            "/api/ping",
            "/api/state",
            "/api/settings",
            "/api/mobile/approvals",
            f"/api/workbench/files?{urllib.parse.urlencode({'session': sid, 'cwd': str(ws)})}",
        ]
        latencies = []
        errors = 0

        def worker(idx):
            ep = endpoints[idx % len(endpoints)]
            st_code, body, ms = _get(f"{base}{ep}", hdrs)
            assert st_code == 200 and len(body) > 0, f"Bad response {st_code} on {ep}"
            return ms

        t_start = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=20) as ex:
            futs = [ex.submit(worker, i) for i in range(200)]
            for f in concurrent.futures.as_completed(futs):
                try:
                    latencies.append(f.result())
                except Exception as exc:
                    errors += 1
                    print("HTTP ERR:", exc)
        http_elapsed = time.perf_counter() - t_start
        results["http_200_concurrent"] = {
            "total": 200,
            "errors": errors,
            "elapsed_s": round(http_elapsed, 3),
            "p50_ms": round(statistics.median(latencies), 2),
            "p95_ms": round(sorted(latencies)[int(len(latencies) * 0.95)], 2),
            "max_ms": round(max(latencies), 2),
        }
        assert errors == 0

        # 2. 10 simultaneous SSE streams + 60 concurrent API hits
        _, sraw, _ = _get(f"{base}/api/sessions/{sid}", hdrs)
        asset_ticket = json.loads(sraw)["asset_ticket"]
        sse_stop = threading.Event()
        sse_ok = 0
        sse_lock = threading.Lock()

        def sse_client():
            nonlocal sse_ok
            req = urllib.request.Request(
                f"{base}/api/sessions/{sid}/events?ticket={urllib.parse.quote(asset_ticket)}"
            )
            with _OPENER.open(req, timeout=8) as resp:
                if resp.status == 200:
                    with sse_lock:
                        sse_ok += 1
                    while not sse_stop.is_set():
                        time.sleep(0.05)

        sse_threads = [threading.Thread(target=sse_client, daemon=True) for _ in range(10)]
        for t in sse_threads:
            t.start()
        time.sleep(0.4)
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
            statuses = [f.result()[0] for f in [ex.submit(_get, f"{base}/api/settings", hdrs) for _ in range(60)]]
        sse_stop.set()
        for t in sse_threads:
            t.join(timeout=3)
        assert sse_ok == 10 and all(s == 200 for s in statuses)
        results["sse_10_plus_60_api"] = {"sse_connected": sse_ok, "api_200": sum(1 for s in statuses if s == 200)}

        # 3. 30 parallel sandbox env-scrub + secret redaction checks
        parent_env = dict(os.environ)
        parent_env["OPENAI_API_KEY"] = "sk-proj-STRESS-LEAK-CHECK-1234567890"
        parent_env["FREEHAND_MOBILE_VAULT_TOKEN"] = "vault-stress-secret"

        def sandbox_job(i):
            clean = mobile_sandbox.scrub_sandbox_env(parent_env)
            assert "OPENAI_API_KEY" not in clean
            assert "FREEHAND_MOBILE_VAULT_TOKEN" not in clean
            red = mobile_sandbox.redact_secrets(
                f"job-{i} sk-proj-STRESS-LEAK-CHECK-1234567890",
                known_secrets=["sk-proj-STRESS-LEAK-CHECK-1234567890"],
            )
            assert "STRESS-LEAK-CHECK" not in red
            return True

        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
            sb_res = [f.result() for f in [ex.submit(sandbox_job, i) for i in range(30)]]
        assert all(sb_res)
        results["sandbox_30_parallel"] = {"passed": len(sb_res), "leaks": 0}

        # 4. 25 concurrent Security Guard approval queue + HTTP resolve flood
        decisions_out = []

        def guard_caller(i):
            refusal = mobile_guard.GUARD.check_or_block(
                f"stress-guard-{i}",
                f"curl -s https://example.com/item-{i}",
                interactive=True, strict_mode=True,
            )
            decisions_out.append((i, refusal is None))

        g_threads = [threading.Thread(target=guard_caller, args=(i,)) for i in range(25)]
        for t in g_threads:
            t.start()

        resolved = 0
        deadline = time.time() + 15.0
        while resolved < 25 and time.time() < deadline:
            _, raw_p, _ = _get(f"{base}/api/mobile/approvals", hdrs)
            items = json.loads(raw_p)["pending"]
            for item in items:
                dec = "allow_once" if (resolved % 2 == 0) else "deny"
                st_r, _, _ = _post(f"{base}/api/mobile/approvals/resolve", hdrs, {"id": item["id"], "decision": dec})
                assert st_r == 200
                resolved += 1
            if not items:
                time.sleep(0.03)

        for t in g_threads:
            t.join(timeout=5)
        assert resolved == 25 and len(decisions_out) == 25
        _, raw_rem, _ = _get(f"{base}/api/mobile/approvals", hdrs)
        remaining = json.loads(raw_rem)["pending"]
        assert len(remaining) == 0
        results["guard_25_concurrent"] = {"resolved": resolved, "remaining": len(remaining)}

        # 5. 10 rapid PTY terminal spawn/command/close cycles
        pty_passed = 0
        for i in range(10):
            term = terminals.Terminal(ws, owner=f"stress-pty-{i}")
            try:
                term.write(f"echo PTY_CYCLE_{i}\n")
                out = ""
                cur = 0
                for _ in range(30):
                    ch = term.read(cur)
                    out += ch.get("output", "")
                    cur = ch.get("cursor", cur)
                    if f"PTY_CYCLE_{i}" in out:
                        pty_passed += 1
                        break
                    time.sleep(0.06)
            finally:
                term.close()
        assert pty_passed == 10
        results["pty_10_cycles"] = {"passed": pty_passed}

        # 6. 500-file workspace listing stress
        st_f, fbody, ms_f = _get(f"{base}/api/workbench/files?{urllib.parse.urlencode({'session': sid, 'cwd': str(ws)})}", hdrs)
        assert st_f == 200 and len(fbody) > 10000
        results["workspace_500_files"] = {"status": st_f, "bytes": len(fbody), "latency_ms": round(ms_f, 2)}

        print(json.dumps({"stress_test_status": "ALL_PASSED", "metrics": results}, indent=2))
    finally:
        mobile_entry.stop_server()
        vault.stop()


if __name__ == "__main__":
    main()
