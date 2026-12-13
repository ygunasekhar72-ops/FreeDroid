"""Phase 1 concurrency, atomicity & adversarial stress test for FreeDroid ToolPackManager."""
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
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from freehand import mobile_entry, toolpacks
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
        body = resp.read()
        return resp.status, json.loads(body.decode("utf-8")), (time.perf_counter() - t0) * 1000.0


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="fd_phase1_stress_"))
    home = tmp / "home"
    ws = tmp / "ws"
    home.mkdir()
    ws.mkdir()
    os.environ["FREEHAND_TOOLPACKS_DIR"] = str(home / "toolpacks")

    # Build a verified test archive and a malicious zip-slip archive
    good_zip = tmp / "good_pack.zip"
    with zipfile.ZipFile(good_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", '{"id":"skills-3d-game","version":"0.2.0"}')
        zf.writestr("skills/threejs.md", "# Three.js Skill\n" * 20)
    good_sha = toolpacks.compute_sha256(good_zip)

    evil_zip = tmp / "evil_pack.zip"
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../../pwned.txt", "escape")
    evil_sha = toolpacks.compute_sha256(evil_zip)

    mobile_entry.stop_server()
    vault = _MockVaultServer(token="phase1-stress-vault")
    vault.start()
    full_url = mobile_entry.start_server(str(home), str(ws), vault.url, vault.token)
    parsed = urllib.parse.urlparse(full_url)
    token = urllib.parse.parse_qs(parsed.query)["token"][0]
    base = f"{parsed.scheme}://{parsed.netloc}"
    hdrs = {"Authorization": f"Bearer {token}"}

    mgr = toolpacks.ToolPackManager(home / "toolpacks")
    flags = list(toolpacks.FEATURE_FLAGS.keys())

    try:
        # 1. 240 concurrent HTTP flag flips & GET /api/toolpacks reads across 24 threads
        latencies: list[float] = []
        errors: list[str] = []

        def http_worker(i: int):
            try:
                if i % 3 == 0:
                    st, snap, ms = _req("GET", f"{base}/api/toolpacks", hdrs)
                    assert st == 200 and "flags" in snap and "packs" in snap
                    return ms
                flag = flags[i % len(flags)]
                st, snap, ms = _req(
                    "POST",
                    f"{base}/api/toolpacks/flag",
                    hdrs,
                    {"flag": flag, "enabled": bool(i % 2)},
                )
                assert st == 200 and "flag_values" in snap
                return ms
            except Exception as exc:
                errors.append(f"http[{i}]: {exc}")
                return None

        with concurrent.futures.ThreadPoolExecutor(max_workers=24) as pool:
            for ms in pool.map(http_worker, range(240)):
                if ms is not None:
                    latencies.append(ms)

        assert not errors, f"HTTP concurrency errors: {errors[:5]}"
        p95 = sorted(latencies)[int(len(latencies) * 0.95)]
        print(f"[1] 240 concurrent HTTP flag/read ops: 0 errors, median={statistics.median(latencies):.1f}ms, p95={p95:.1f}ms")

        # 2. 120 concurrent pack install / enable / disable / uninstall / adversarial storms
        pack_errors: list[str] = []
        blocked_attacks = 0

        def pack_worker(i: int):
            nonlocal blocked_attacks
            mod = i % 5
            try:
                if mod == 0:
                    mgr.install_local_archive("skills-3d-game", good_zip, good_sha)
                elif mod == 1:
                    try:
                        mgr.set_pack_enabled("skills-3d-game", bool(i % 2))
                    except toolpacks.ToolPackError:
                        pass  # Expected if racing with uninstall
                elif mod == 2:
                    mgr.uninstall_pack("skills-3d-game")
                elif mod == 3:
                    # Bad SHA-256 storm — must always fail
                    try:
                        mgr.install_local_archive("desktop-toolchain", good_zip, "f" * 64)
                        pack_errors.append(f"bad-hash accepted at {i}")
                    except toolpacks.ToolPackError:
                        blocked_attacks += 1
                else:
                    # Zip-slip traversal storm — must always fail
                    try:
                        mgr.install_local_archive("nedo-remote-bridge", evil_zip, evil_sha)
                        pack_errors.append(f"zip-slip accepted at {i}")
                    except toolpacks.ToolPackError:
                        blocked_attacks += 1
            except Exception as exc:
                pack_errors.append(f"pack[{i}]: {exc}")

        with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
            list(pool.map(pack_worker, range(120)))

        assert not pack_errors, f"Pack stress errors: {pack_errors[:5]}"
        assert blocked_attacks == 48, f"Expected 48 blocked attacks, got {blocked_attacks}"
        assert not (tmp / "pwned.txt").exists(), "Zip-slip escaped!"

        # 3. Verify atomic registry integrity and zero leaked staging/tmp files
        raw_reg = json.loads((home / "toolpacks" / "registry.json").read_text(encoding="utf-8"))
        assert raw_reg["schema_version"] == 1
        leftover_tmp = list((home / "toolpacks").glob(".registry.*.tmp"))
        leftover_stage = list((home / "toolpacks" / "staging").iterdir())
        assert not leftover_tmp, f"Leaked tmp registry files: {leftover_tmp}"
        assert not leftover_stage, f"Leaked staging dirs: {leftover_stage}"

        print(f"[2] 120 concurrent pack lifecycle + attack ops: 0 errors, {blocked_attacks}/48 attacks blocked")
        print("[3] Registry JSON intact, 0 leaked temp/staging files")
        print("PHASE 1 STRESS TEST PASSED!")
    finally:
        mobile_entry.stop_server()
        vault.stop()


if __name__ == "__main__":
    main()
