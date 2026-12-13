"""Phase 2 stress test: concurrent desktop-level commands, Advanced PTY cycles, and Zero-Key-Exposure."""
from __future__ import annotations

import concurrent.futures
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from freehand import mobile_entry, terminals, toolpacks
from freehand.runtime import advanced_terminal, mobile_sandbox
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
    tmp = Path(tempfile.mkdtemp(prefix="fd_phase2_stress_"))
    home = tmp / "home"
    ws = tmp / "ws"
    home.mkdir()
    ws.mkdir()
    os.environ["FREEHAND_TOOLPACKS_DIR"] = str(home / "toolpacks")
    os.environ.pop("FREEHAND_ADVANCED_TERMINAL", None)

    secret_val = "sk-proj-phase2-stress-secret-0123456789abcdef"
    os.environ["OPENAI_API_KEY"] = secret_val
    os.environ["FREEHAND_MOBILE_VAULT_TOKEN"] = "vault-stress-secret-token"

    mobile_entry.stop_server()
    vault = _MockVaultServer(token="phase2-stress-vault")
    vault.start()
    full_url = mobile_entry.start_server(str(home), str(ws), vault.url, vault.token)
    parsed = urllib.parse.urlparse(full_url)
    token = urllib.parse.parse_qs(parsed.query)["token"][0]
    base = f"{parsed.scheme}://{parsed.netloc}"
    hdrs = {"Authorization": f"Bearer {token}"}

    try:
        # Enable Advanced Terminal Mode
        st, _, _ = _req("POST", f"{base}/api/toolpacks/flag", hdrs, {"flag": "advanced_terminal", "enabled": True})
        assert st == 200

        # 1. 200 concurrent /api/terminal/status calls across 24 threads
        latencies: list[float] = []
        http_errors: list[str] = []

        def status_worker(i: int):
            try:
                code, body, ms = _req("GET", f"{base}/api/terminal/status", hdrs)
                assert code == 200 and body["mode"] == "advanced" and body["default_timeout_s"] == 300
                return ms
            except Exception as exc:
                http_errors.append(f"status[{i}]: {exc}")
                return None

        with concurrent.futures.ThreadPoolExecutor(max_workers=24) as pool:
            for ms in pool.map(status_worker, range(200)):
                if ms is not None:
                    latencies.append(ms)

        assert not http_errors, f"HTTP errors: {http_errors[:5]}"
        p95 = sorted(latencies)[int(len(latencies) * 0.95)]
        print(f"[1] 200 concurrent /api/terminal/status ops: 0 errors, median={statistics.median(latencies):.1f}ms, p95={p95:.1f}ms")

        # 2. 40 parallel real desktop-level bash commands with Zero-Key-Exposure check
        cmd_errors: list[str] = []

        def bash_worker(i: int):
            try:
                cmd = (
                    f'set -o pipefail; items=(x{i} y{i}); '
                    f'echo "OUT:${{items[1]}}:${{FREEHAND_TERMINAL_MODE}}:${{OPENAI_API_KEY:-NONE}}:${{FREEHAND_MOBILE_VAULT_TOKEN:-NONE}}"'
                )
                argv, cwd = mobile_sandbox.build_sandbox_argv(cmd, ws)
                env = mobile_sandbox.scrub_sandbox_env(dict(os.environ))
                res = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, timeout=15)
                assert res.returncode == 0, res.stderr
                out = mobile_sandbox.redact_secrets(res.stdout, [secret_val])
                assert f"OUT:y{i}:advanced:NONE:NONE" in out, f"Unexpected out: {out}"
                assert secret_val not in out
            except Exception as exc:
                cmd_errors.append(f"cmd[{i}]: {exc}")

        with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
            list(pool.map(bash_worker, range(40)))

        assert not cmd_errors, f"Bash command errors: {cmd_errors[:5]}"
        print("[2] 40 parallel desktop bash commands: 0 errors, 0 secret leaks")

        # 3. 12 concurrent Advanced PTY lifecycle cycles (open, bashism, resize, close)
        pty_errors: list[str] = []

        def pty_worker(i: int):
            t = None
            try:
                t = terminals.Terminal(ws, f"stress-pty-{i}")
                assert t.read()["mode"] == "advanced"
                t.resize(40, 120)
                t.write(f'echo "PTY_OK_{i}_${{FREEHAND_TERMINAL_MODE}}"\n')
                deadline = time.time() + 5.0
                while time.time() < deadline:
                    if f"PTY_OK_{i}_advanced" in t.read()["output"]:
                        break
                    time.sleep(0.05)
                assert f"PTY_OK_{i}_advanced" in t.read()["output"]
            except Exception as exc:
                pty_errors.append(f"pty[{i}]: {exc}")
            finally:
                if t is not None:
                    t.close()

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(pty_worker, range(12)))

        assert not pty_errors, f"PTY errors: {pty_errors[:5]}"
        print("[3] 12 concurrent Advanced PTY sessions: 0 errors, clean close")
        print("PHASE 2 STRESS TEST PASSED!")
    finally:
        mobile_entry.stop_server()
        vault.stop()
        os.environ.pop("OPENAI_API_KEY", None)
        os.environ.pop("FREEHAND_MOBILE_VAULT_TOKEN", None)


if __name__ == "__main__":
    main()
