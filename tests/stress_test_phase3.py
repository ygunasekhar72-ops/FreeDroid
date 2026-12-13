"""Phase 3 concurrency & adversarial stress test for permission-gated Android Storage."""
from __future__ import annotations

import concurrent.futures
import json
import os
import statistics
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from freehand import mobile_entry
from freehand.runtime import android_storage, mobile_guard
from test_all_features import _MockVaultServer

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
    tmp = Path(tempfile.mkdtemp(prefix="fd_phase3_stress_"))
    home = tmp / "home"
    ws = tmp / "ws"
    saf1 = tmp / "saf_docs"
    saf2 = tmp / "saf_projects"
    for d in (home, ws, saf1, saf2):
        d.mkdir()

    os.environ["FREEHAND_HOME"] = str(home)
    os.environ["FREEHAND_TOOLPACKS_DIR"] = str(home / "toolpacks")
    os.environ["FREEHAND_STORAGE_PERMISSION_GRANTED"] = "0"

    mobile_entry.stop_server()
    vault = _MockVaultServer(token="phase3-stress-vault")
    vault.start()
    full_url = mobile_entry.start_server(str(home), str(ws), vault.url, vault.token)
    parsed = urllib.parse.urlparse(full_url)
    token = urllib.parse.parse_qs(parsed.query)["token"][0]
    base = f"{parsed.scheme}://{parsed.netloc}"
    hdrs = {"Authorization": f"Bearer {token}"}

    try:
        st, _, _ = _req("POST", f"{base}/api/toolpacks/flag", hdrs, {"flag": "android_storage_saf", "enabled": True})
        assert st == 200

        # 1. 200 concurrent HTTP storage status + SAF folder register/clear ops across 24 threads
        latencies: list[float] = []
        errors: list[str] = []

        def worker(i: int):
            try:
                if i % 4 == 0:
                    code, body, ms = _req("POST", f"{base}/api/storage/saf", hdrs, {"path": str(saf1 if i % 8 == 0 else saf2), "label": f"Folder{i}"})
                    assert code == 200 and body["saf_enabled"] is True
                    return ms
                if i % 4 == 1:
                    code, body, ms = _req("POST", f"{base}/api/storage/saf", hdrs, {"clear": True})
                    assert code == 200
                    return ms
                code, body, ms = _req("GET", f"{base}/api/storage/status", hdrs)
                assert code == 200 and "active_mounts" in body
                return ms
            except Exception as exc:
                errors.append(f"worker[{i}]: {exc}")
                return None

        with concurrent.futures.ThreadPoolExecutor(max_workers=24) as pool:
            for ms in pool.map(worker, range(200)):
                if ms is not None:
                    latencies.append(ms)

        assert not errors, f"HTTP storage stress errors: {errors[:5]}"
        p95 = sorted(latencies)[int(len(latencies) * 0.95)]
        print(f"[1] 200 concurrent HTTP storage ops: 0 errors, median={statistics.median(latencies):.1f}ms, p95={p95:.1f}ms")

        # 2. 100 concurrent adversarial private-path mount attempts — 100/100 must be blocked
        evil_targets = [
            "/data/data/com.freehand.mobile",
            "/data/user/0/com.freehand.mobile/shared_prefs",
            "/proc/self/environ",
            str(home),
            f"{tmp}/../../etc",
        ]
        blocked = 0
        attack_errors: list[str] = []

        def attack_worker(i: int):
            nonlocal blocked
            target = evil_targets[i % len(evil_targets)]
            try:
                android_storage.register_saf_folder(target, "evil", home / "toolpacks")
                attack_errors.append(f"Accepted unsafe path: {target}")
            except android_storage.StoragePermissionError:
                blocked += 1
            # Also verify hard-block guard still blocks private data access
            dec = mobile_guard.evaluate_command(f"cat {target}/auth.json")
            if dec.action != "block":
                attack_errors.append(f"Guard failed to block: {target}")

        with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
            list(pool.map(attack_worker, range(100)))

        assert not attack_errors, f"Security errors: {attack_errors[:5]}"
        assert blocked == 100, f"Expected 100 blocked attempts, got {blocked}"

        leftover_tmp = list((home / "toolpacks").glob(".storage.*.tmp"))
        assert not leftover_tmp, f"Leaked tmp files: {leftover_tmp}"
        print(f"[2] 100 concurrent adversarial mount attempts: {blocked}/100 blocked, 0 leaked tmp files")
        print("PHASE 3 STRESS TEST PASSED!")
    finally:
        mobile_entry.stop_server()
        vault.stop()


if __name__ == "__main__":
    main()
