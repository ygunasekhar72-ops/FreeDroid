"""Phase 4 stress test: 120 parallel procedural 3D GLB/OBJ exports + 160 concurrent skills API calls."""
from __future__ import annotations

import concurrent.futures
import json
import os
import statistics
import struct
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from freehand import mobile_entry
from freehand.tools import mesh3d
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
    tmp = Path(tempfile.mkdtemp(prefix="fd_phase4_stress_"))
    home = tmp / "home"
    ws = tmp / "ws"
    out_dir = tmp / "models"
    for d in (home, ws, out_dir):
        d.mkdir()
    os.environ["FREEHAND_HOME"] = str(home)
    os.environ["FREEHAND_TOOLPACKS_DIR"] = str(home / "toolpacks")

    # 1. 120 parallel 3D GLB & OBJ exports across 16 threads
    shapes = ("box", "sphere", "cylinder", "cone", "torus", "lathe", "terrain")
    mesh_errors: list[str] = []
    mesh_times: list[float] = []

    def mesh_worker(i: int):
        t0 = time.perf_counter()
        try:
            sh = shapes[i % len(shapes)]
            m1 = mesh3d.build_shape(sh, name=f"part_{i}", segments=20, color="#6333ff")
            m2 = mesh3d.build_shape("box", name=f"pedestal_{i}", position=(0.0, -0.7, 0.0), scale=(1.5, 0.2, 1.5), color="#334155")
            if i % 2 == 0:
                p = out_dir / f"model_{i}.glb"
                info = mesh3d.export_glb([m1, m2], p)
                raw = p.read_bytes()
                magic, ver, length = struct.unpack_from("<4sII", raw, 0)
                assert magic == b"glTF" and ver == 2 and length == len(raw) and info["meshes"] == 2
            else:
                p = out_dir / f"model_{i}.obj"
                info = mesh3d.export_obj([m1, m2], p)
                assert p.is_file() and info["triangles"] > 0
            return (time.perf_counter() - t0) * 1000.0
        except Exception as exc:
            mesh_errors.append(f"mesh[{i}]: {exc}")
            return None

    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        for ms in pool.map(mesh_worker, range(120)):
            if ms is not None:
                mesh_times.append(ms)

    assert not mesh_errors, f"Mesh export errors: {mesh_errors[:5]}"
    p95_m = sorted(mesh_times)[int(len(mesh_times) * 0.95)]
    print(f"[1] 120 parallel 3D GLB/OBJ exports: 0 errors, median={statistics.median(mesh_times):.1f}ms, p95={p95_m:.1f}ms")

    # 2. 160 concurrent HTTP /api/skills/builtin + flag reads across 20 threads
    mobile_entry.stop_server()
    vault = _MockVaultServer(token="phase4-stress-vault")
    vault.start()
    full_url = mobile_entry.start_server(str(home), str(ws), vault.url, vault.token)
    parsed = urllib.parse.urlparse(full_url)
    token = urllib.parse.parse_qs(parsed.query)["token"][0]
    base = f"{parsed.scheme}://{parsed.netloc}"
    hdrs = {"Authorization": f"Bearer {token}"}

    try:
        st, _, _ = _req("POST", f"{base}/api/toolpacks/flag", hdrs, {"flag": "skills_3d_game", "enabled": True})
        assert st == 200
        api_errors: list[str] = []
        api_times: list[float] = []

        def api_worker(i: int):
            try:
                code, body, ms = _req("GET", f"{base}/api/skills/builtin", hdrs)
                assert code == 200 and body["enabled"] is True and len(body["skills"]) == 3
                return ms
            except Exception as exc:
                api_errors.append(f"api[{i}]: {exc}")
                return None

        with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
            for ms in pool.map(api_worker, range(160)):
                if ms is not None:
                    api_times.append(ms)

        assert not api_errors, f"API errors: {api_errors[:5]}"
        p95_a = sorted(api_times)[int(len(api_times) * 0.95)]
        print(f"[2] 160 concurrent /api/skills/builtin calls: 0 errors, median={statistics.median(api_times):.1f}ms, p95={p95_a:.1f}ms")
        print("PHASE 4 STRESS TEST PASSED!")
    finally:
        mobile_entry.stop_server()
        vault.stop()


if __name__ == "__main__":
    main()
