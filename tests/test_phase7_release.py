"""Phase 7 release-readiness, hardening & v0.2.2 one-click UX tests for FreeDroid."""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

import freehand
from freehand import mobile_entry, toolpacks

REPO_ROOT = Path(__file__).resolve().parent.parent
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def test_v021_version_consistency():
    assert freehand.__version__ == "0.2.2"

    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'version = "0.2.2"' in pyproject

    gradle = (REPO_ROOT / "android" / "app" / "build.gradle.kts").read_text(encoding="utf-8")
    assert 'versionName = (System.getenv("ANDROID_VERSION_NAME") ?: "0.2.2")' in gradle
    assert 'versionCode = (System.getenv("ANDROID_VERSION_CODE")?.toIntOrNull() ?: 4)' in gradle


def test_third_party_notices_cover_all_v020_integrations():
    notices = (REPO_ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    for required in (
        "storytold/craft-anything",
        "morluto/rea",
        "zhojyu/nedo",
        "non-commercial",
        "Apache License, Version 2.0",
        "MIT License",
    ):
        assert required in notices, f"Missing required notice entry: {required}"


def test_all_v020_feature_flags_default_off_and_catalog_complete(tmp_path: Path):
    mgr = toolpacks.ToolPackManager(tmp_path / "tp")
    snap = mgr.snapshot()
    assert len(snap["flag_values"]) == 7
    assert all(v is False for v in snap["flag_values"].values())
    assert len(snap["packs"]) == 5
    # Built-in packs report builtin status (not misleading not_installed)
    by_id = {p["id"]: p for p in snap["packs"]}
    assert by_id["skills-3d-game"]["builtin"] is True
    assert by_id["skills-3d-game"]["status"] == "builtin"
    assert by_id["nedo-remote-bridge"]["builtin"] is True
    assert by_id["nedo-remote-bridge"]["status"] == "builtin"


def test_one_click_activate_all_install_and_storage_offload(tmp_path: Path, monkeypatch):
    from test_all_features import _MockVaultServer

    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    monkeypatch.setenv("FREEHAND_HOME", str(home))
    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(home / "toolpacks"))

    mobile_entry.stop_server()
    vault = _MockVaultServer(token="v021-vault-tok")
    vault.start()
    try:
        full_url = mobile_entry.start_server(str(home), str(ws), vault.url, vault.token)
        parsed = urllib.parse.urlparse(full_url)
        token = urllib.parse.parse_qs(parsed.query)["token"][0]
        base = f"{parsed.scheme}://{parsed.netloc}"
        hdrs = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

        # 1-click Activate All
        req = urllib.request.Request(
            f"{base}/api/toolpacks/flags/all",
            data=json.dumps({"enabled": True}).encode("utf-8"),
            headers=hdrs,
            method="POST",
        )
        with _OPENER.open(req) as resp:
            snap = json.loads(resp.read().decode("utf-8"))
            assert snap["summary"]["flags_enabled"] == 7
            by_id = {p["id"]: p for p in snap["packs"]}
            assert by_id["skills-3d-game"]["status"] == "builtin_active"
            assert by_id["nedo-remote-bridge"]["status"] == "builtin_active"

        # 1-click Install All (dry run shell mode)
        req = urllib.request.Request(
            f"{base}/api/toolpacks/install",
            data=json.dumps({"id": "all", "run_shell": False}).encode("utf-8"),
            headers=hdrs,
            method="POST",
        )
        with _OPENER.open(req) as resp:
            res = json.loads(resp.read().decode("utf-8"))
            assert res["ok"] is True
            assert set(res["results"].keys()) == set(toolpacks.PACK_CATALOG.keys())

        # Storage offload policy toggle + validation
        req = urllib.request.Request(
            f"{base}/api/toolpacks/storage",
            data=json.dumps({"location": "shared", "overflow_threshold_gb": 10}).encode("utf-8"),
            headers=hdrs,
            method="POST",
        )
        with _OPENER.open(req) as resp:
            snap = json.loads(resp.read().decode("utf-8"))
            assert snap["storage"]["location"] == "shared"
            assert snap["storage"]["overflow_threshold_gb"] == 10
            assert snap["storage"]["projects_stay_in_app"] is True

        # Invalid storage threshold rejected with 400
        bad_req = urllib.request.Request(
            f"{base}/api/toolpacks/storage",
            data=json.dumps({"overflow_threshold_gb": 99}).encode("utf-8"),
            headers=hdrs,
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc:
            _OPENER.open(bad_req)
        assert exc.value.code == 400

        # 1-click Reset All (Off)
        req = urllib.request.Request(
            f"{base}/api/toolpacks/flags/all",
            data=json.dumps({"enabled": False}).encode("utf-8"),
            headers=hdrs,
            method="POST",
        )
        with _OPENER.open(req) as resp:
            snap = json.loads(resp.read().decode("utf-8"))
            assert snap["summary"]["flags_enabled"] == 0
    finally:
        mobile_entry.stop_server()
        vault.stop()


def test_v021_ui_discovery_and_device_storage_contracts():
    app_js = (REPO_ROOT / "src" / "freehand" / "web" / "app.js").read_text(encoding="utf-8")
    wb_js = (REPO_ROOT / "src" / "freehand" / "web" / "workbench.js").read_text(encoding="utf-8")
    assert "welcome-ext-notice" in app_js
    assert "Quick Setup" in app_js
    assert "(${f.phase})" not in app_js
    assert "live-installer-card" in app_js
    assert "Tool Pack Storage & Offload" in app_js
    assert "Built-in · Active" in app_js
    assert "free on device" in wb_js


def test_no_hardcoded_secrets_or_tokens_in_source():
    src_root = REPO_ROOT / "src" / "freehand"
    secret_patterns = [
        re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
        re.compile(r"ghp_[A-Za-z0-9]{20,}"),
        re.compile(r"sk-[A-Za-z0-9]{32,}"),
    ]
    for path in src_root.rglob("*"):
        if not path.is_file() or path.suffix not in (".py", ".js", ".css", ".html", ".md"):
            continue
        content = path.read_text(encoding="utf-8", errors="replace")
        for pat in secret_patterns:
            assert not pat.search(content), f"Potential hardcoded secret found in {path}"


def test_live_async_install_job_progress_and_logs(tmp_path: Path):
    import time
    mgr = toolpacks.ToolPackManager(tmp_path / "tp")
    job = mgr.start_install_job("all", run_shell=False)
    assert job["total_steps"] == 5
    for _ in range(40):
        st = mgr.get_install_job_status()
        if not st["active"]:
            break
        time.sleep(0.05)
    final = mgr.get_install_job_status()
    assert final["active"] is False
    assert final["status"] == "done"
    assert final["percent"] == 100
    assert len(final["logs"]) >= 5
    assert set(final["results"].keys()) == set(toolpacks.PACK_CATALOG.keys())
