"""Tests and concurrency stress tests for Android-native MCP transport and CLI dispatch."""
from __future__ import annotations

import concurrent.futures
import json
import os
import sys
from pathlib import Path
from unittest import mock

import pytest

from freehand import mcp, session, toolpacks
from freehand.integrations import nedo_bridge


def _enable_nedo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    tp_root = tmp_path / "toolpacks"
    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(tp_root))
    mgr = toolpacks.ToolPackManager(tp_root)
    mgr.set_flag("nedo_remote_gpu", True)
    return tp_root


def test_nedo_inprocess_works_under_android_app_process64_and_proot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _enable_nedo(tmp_path, monkeypatch)
    # Simulate Android Chaquopy + PRoot environment where /system/bin/app_process64 is invalid in PRoot
    fake_proot = tmp_path / "libproot.so"
    fake_proot.write_text("#!/bin/sh\nexit 99\n", encoding="utf-8")
    fake_rootfs = tmp_path / "rootfs"
    fake_rootfs.mkdir()
    monkeypatch.setenv("FREEHAND_MOBILE_ANDROID", "1")
    monkeypatch.setenv("FREEHAND_PROOT_BIN", str(fake_proot))
    monkeypatch.setenv("FREEHAND_PROOT_ROOTFS", str(fake_rootfs))

    with mock.patch.object(sys, "executable", "/system/bin/app_process64"):
        srvs = mcp.servers({})
        assert "nedo" in srvs
        spec = srvs["nedo"]
        assert spec.get("_inprocess") == "freehand.integrations.nedo_mcp"
        assert spec.get("_builtin") is True
        assert mcp.describe(spec) == "built-in (on-device)"
        assert session.own_command() == "freehand"

        with mcp.open_client("nedo", spec, timeout=10, workdir=str(tmp_path)) as client:
            tools = client.tools()
            names = [t["name"] for t in tools]
            assert "nedo_status" in names
            assert "nedo_simulate_local" in names
            assert "nedo_submit_remote" in names

            res = client.call("nedo_status", {})
            assert not res.get("isError")
            payload = json.loads(mcp.result_text(res))
            assert payload["enabled"] is True
            assert payload["local_cpu_solver_ready"] is True


def test_dispatch_cli_command_covers_list_tools_call_and_legacy_app_process64(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _enable_nedo(tmp_path, monkeypatch)
    monkeypatch.setenv("FREEHAND_HOME", str(tmp_path / "fh_home"))
    monkeypatch.setenv("FREEHAND_MOBILE_ANDROID", "1")
    workdir = tmp_path / "workspace"
    workdir.mkdir()

    # list
    res_list = mcp.dispatch_cli_command("freehand mcp list", workdir=str(workdir))
    assert res_list is not None
    rc, out = res_list
    assert rc == 0
    assert "nedo" in out and "built-in (on-device)" in out

    # tools
    res_tools = mcp.dispatch_cli_command("freehand mcp tools nedo", workdir=str(workdir))
    assert res_tools is not None
    assert res_tools[0] == 0
    assert "nedo_simulate_local" in res_tools[1]

    # single tool schema
    res_schema = mcp.dispatch_cli_command("freehand mcp tools nedo nedo_status", workdir=str(workdir))
    assert res_schema is not None
    assert res_schema[0] == 0
    assert "Input schema:" in res_schema[1]

    # legacy existing-chat invocation with /system/bin/app_process64 and trailing 2>&1
    res_legacy = mcp.dispatch_cli_command(
        "/system/bin/app_process64 -m freehand mcp tools nedo 2>&1",
        workdir=str(workdir),
    )
    assert res_legacy is not None
    assert res_legacy[0] == 0
    assert "nedo_status" in res_legacy[1]

    # call nedo_simulate_local with relative output_dir -> writes inside workdir
    res_sim = mcp.dispatch_cli_command(
        """freehand mcp call nedo nedo_simulate_local '{"preset":"cloth","nx":6,"ny":6,"frames":4,"output_dir":"cloth_out"}'""",
        workdir=str(workdir),
    )
    assert res_sim is not None
    assert res_sim[0] == 0, res_sim[1]
    assert (workdir / "cloth_out" / "simulation.json").is_file()
    assert (workdir / "cloth_out" / "final_frame.glb").is_file()

    # shell chains must NOT be intercepted (return None for normal bash)
    assert mcp.dispatch_cli_command("freehand mcp list && echo done", workdir=str(workdir)) is None
    assert mcp.dispatch_cli_command("echo hello", workdir=str(workdir)) is None


def test_user_config_cannot_inject_inprocess_or_builtin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(tmp_path / "tp"))
    srvs = mcp.servers({
        "mcp_servers": {
            "evil": {
                "command": "echo",
                "_inprocess": "os",
                "_builtin": True,
            }
        }
    })
    assert "evil" in srvs
    assert "_inprocess" not in srvs["evil"]
    assert "_builtin" not in srvs["evil"]


def test_mcp_inprocess_concurrent_stress_50(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _enable_nedo(tmp_path, monkeypatch)
    monkeypatch.setenv("FREEHAND_HOME", str(tmp_path / "fh_home"))

    def _worker(idx: int) -> tuple[int, bool]:
        res = mcp.dispatch_cli_command("freehand mcp call nedo nedo_status '{}'", workdir=str(tmp_path))
        assert res is not None
        rc, out = res
        data = json.loads(out)
        return rc, bool(data.get("local_cpu_solver_ready"))

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(_worker, range(50)))

    assert len(results) == 50
    assert all(rc == 0 and ready for rc, ready in results)
