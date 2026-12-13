"""Phase 2 tests: Advanced Terminal Mode, PRoot bash selection, toolpack binds, security & API."""
from __future__ import annotations

import json
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import pytest

from freehand import mobile_entry, terminals, toolpacks
from freehand.runtime import advanced_terminal, mobile_sandbox

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def test_standard_mode_unchanged_by_default(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(tmp_path / "toolpacks"))
    monkeypatch.delenv("FREEHAND_ADVANCED_TERMINAL", raising=False)

    assert advanced_terminal.is_advanced_terminal_enabled() is False
    assert advanced_terminal.default_bash_timeout_s(120) == 120
    assert advanced_terminal.pty_paste_limit_bytes() == 65_536
    assert advanced_terminal.advanced_prompt_addendum() == ""

    fake_proot = tmp_path / "libproot.so"
    fake_proot.write_bytes(b"ELF")
    rootfs = tmp_path / "rootfs"
    (rootfs / "bin").mkdir(parents=True)
    (rootfs / "bin" / "bash").write_bytes(b"ELF")
    ws = tmp_path / "ws"
    ws.mkdir()

    monkeypatch.setenv("FREEHAND_PROOT_BIN", str(fake_proot))
    monkeypatch.setenv("FREEHAND_PROOT_ROOTFS", str(rootfs))

    # Even if /bin/bash exists in rootfs, Standard Mode MUST stay on /bin/sh
    argv, _ = mobile_sandbox.build_sandbox_argv("echo hi", ws)
    assert "/bin/sh" in argv
    assert "/bin/bash" not in argv


def test_advanced_mode_enables_bash_toolpack_binds_and_300s_timeout(tmp_path: Path, monkeypatch):
    tp_root = tmp_path / "toolpacks"
    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(tp_root))
    monkeypatch.delenv("FREEHAND_ADVANCED_TERMINAL", raising=False)

    mgr = toolpacks.ToolPackManager(tp_root)
    mgr.set_flag("advanced_terminal", True)

    # Install a verified toolpack with a bin/ directory
    pack_zip = tmp_path / "craft.zip"
    with zipfile.ZipFile(pack_zip, "w") as zf:
        zf.writestr("bin/craft-anything-cli", "#!/bin/sh\necho ok\n")
    mgr.install_local_archive("craft-anything", pack_zip, toolpacks.compute_sha256(pack_zip))

    fake_proot = tmp_path / "libproot.so"
    fake_proot.write_bytes(b"ELF")
    rootfs = tmp_path / "rootfs"
    (rootfs / "bin").mkdir(parents=True)
    (rootfs / "bin" / "bash").write_bytes(b"ELF")
    ws = tmp_path / "ws"
    ws.mkdir()

    monkeypatch.setenv("FREEHAND_PROOT_BIN", str(fake_proot))
    monkeypatch.setenv("FREEHAND_PROOT_ROOTFS", str(rootfs))

    assert advanced_terminal.is_advanced_terminal_enabled() is True
    assert advanced_terminal.default_bash_timeout_s(120) == 300
    assert advanced_terminal.pty_paste_limit_bytes() == 262_144

    argv, _ = mobile_sandbox.build_sandbox_argv("set -o pipefail && echo ok", ws)
    assert "/bin/bash" in argv
    assert any(a.endswith(":/opt/freedroid/packs/craft-anything") for a in argv)

    # Zero-Key-Exposure MUST still hold in Advanced Mode!
    scrubbed = mobile_sandbox.scrub_sandbox_env({
        "OPENAI_API_KEY": "sk-secret-1234567890123456789012",
        "FREEHAND_MOBILE_VAULT_TOKEN": "vault-tok",
        "MY_CUSTOM_SECRET": "hidden",
        "NORMAL_VAR": "kept",
    })
    assert "OPENAI_API_KEY" not in scrubbed
    assert "FREEHAND_MOBILE_VAULT_TOKEN" not in scrubbed
    assert "MY_CUSTOM_SECRET" not in scrubbed
    assert scrubbed["NORMAL_VAR"] == "kept"
    assert scrubbed["FREEHAND_TERMINAL_MODE"] == "advanced"
    assert scrubbed["PAGER"] == "cat"
    assert scrubbed["GIT_TERMINAL_PROMPT"] == "0"
    assert scrubbed["SHELL"] == "/bin/bash"
    assert "/opt/freedroid/packs/craft-anything/bin" in scrubbed["PATH"]

    # Fallback to /bin/sh when /bin/bash is NOT installed yet in rootfs
    (rootfs / "bin" / "bash").unlink()
    argv_fallback, _ = mobile_sandbox.build_sandbox_argv("echo ok", ws)
    assert "/bin/sh" in argv_fallback


def test_apk_install_command_blocks_shell_injection():
    cmd = advanced_terminal.build_toolchain_install_command(["bash", "git", "py3-pip"])
    assert cmd == "apk update && apk add --no-cache bash git py3-pip"

    for evil in ["bash; rm -rf /", "$(whoami)", "git|cat", "", "bad/pkg", "UPPER"]:
        with pytest.raises(ValueError):
            advanced_terminal.build_toolchain_install_command([evil])


def test_live_http_terminal_status_and_advanced_pty(tmp_path: Path, monkeypatch):
    from test_all_features import _MockVaultServer

    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(home / "toolpacks"))
    monkeypatch.delenv("FREEHAND_ADVANCED_TERMINAL", raising=False)

    mobile_entry.stop_server()
    vault = _MockVaultServer(token="phase2-vault-tok")
    vault.start()
    try:
        full_url = mobile_entry.start_server(str(home), str(ws), vault.url, vault.token)
        parsed = urllib.parse.urlparse(full_url)
        token = urllib.parse.parse_qs(parsed.query)["token"][0]
        base = f"{parsed.scheme}://{parsed.netloc}"
        hdrs = {"Authorization": f"Bearer {token}"}

        # Unauthenticated blocked (403)
        with pytest.raises(urllib.error.HTTPError) as exc:
            _OPENER.open(urllib.request.Request(f"{base}/api/terminal/status"))
        assert exc.value.code == 403

        # Standard mode initially
        with _OPENER.open(urllib.request.Request(f"{base}/api/terminal/status", headers=hdrs)) as resp:
            st1 = json.loads(resp.read().decode("utf-8"))
            assert st1["enabled"] is False
            assert st1["mode"] == "standard"
            assert st1["default_timeout_s"] == 120

        # Flip flag on via API
        req = urllib.request.Request(
            f"{base}/api/toolpacks/flag",
            data=json.dumps({"flag": "advanced_terminal", "enabled": True}).encode("utf-8"),
            headers={**hdrs, "Content-Type": "application/json"},
            method="POST",
        )
        with _OPENER.open(req) as resp:
            assert resp.status == 200

        with _OPENER.open(urllib.request.Request(f"{base}/api/terminal/status", headers=hdrs)) as resp:
            st2 = json.loads(resp.read().decode("utf-8"))
            assert st2["enabled"] is True
            assert st2["mode"] == "advanced"
            assert st2["default_timeout_s"] == 300
            assert st2["pty_paste_limit_bytes"] == 262_144

        # Spawn live PTY in Advanced Mode and verify bashism works cleanly
        t = terminals.Terminal(ws, "phase2-test")
        try:
            assert t.read()["mode"] == "advanced"
            t.write("set -o pipefail; arr=(alpha beta); echo \"RES:${arr[1]}:${FREEHAND_TERMINAL_MODE}\"\n")
            import time
            deadline = time.time() + 5.0
            out = ""
            while time.time() < deadline:
                out = t.read()["output"]
                if "RES:beta:advanced" in out:
                    break
                time.sleep(0.05)
            assert "RES:beta:advanced" in out
        finally:
            t.close()
    finally:
        mobile_entry.stop_server()
        vault.stop()
