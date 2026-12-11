"""Launch-readiness regression tests for Freehand-Mobile v0.1.0."""
from __future__ import annotations

from pathlib import Path


def test_proot_exec_and_binary_detection(tmp_path, monkeypatch):
    """Verify git/gh binary detection and exec argv routing inside PRoot."""
    from freehand.runtime import mobile_sandbox

    fake_proot = tmp_path / "libproot.so"
    fake_proot.write_text("#!/bin/sh\n", encoding="utf-8")
    fake_rootfs = tmp_path / "rootfs"
    (fake_rootfs / "usr" / "bin").mkdir(parents=True)
    (fake_rootfs / "usr" / "bin" / "git").write_text("", encoding="utf-8")

    monkeypatch.setenv("FREEHAND_PROOT_BIN", str(fake_proot))
    monkeypatch.setenv("FREEHAND_PROOT_ROOTFS", str(fake_rootfs))

    assert mobile_sandbox.proot_has_binary("git") is True
    assert mobile_sandbox.proot_has_binary("nonexistent_tool_xyz") is False

    work = tmp_path / "proj"
    work.mkdir()
    snap = tmp_path / "snap.git"
    snap.mkdir()
    argv, host_cwd = mobile_sandbox.build_sandbox_exec_argv(
        ["git", "status"], work, extra_binds=[(str(snap), "/__fh_snap_git")]
    )
    assert argv[0] == str(fake_proot)
    assert f"{snap.resolve()}:/__fh_snap_git" in argv
    assert argv[-2:] == ["git", "status"]
    assert host_cwd == str(work.resolve())


def test_bang_shell_scrubs_vault_token_and_redacts_secrets(tmp_path, monkeypatch):
    """Verify !command in inputs.run_shell never leaks vault token or API keys."""
    from freehand import inputs

    dummy_vault = "dummy-vault-token-987654321"
    dummy_key = "sk-" + "proj-" + ("a" * 24)
    monkeypatch.setenv("FREEHAND_MOBILE_VAULT_TOKEN", dummy_vault)
    monkeypatch.setenv("OPENAI_API_KEY", dummy_key)
    monkeypatch.delenv("FREEHAND_PROOT_BIN", raising=False)
    monkeypatch.delenv("FREEHAND_PROOT_ROOTFS", raising=False)

    code, out = inputs.run_shell(
        f"echo VAULT=$FREEHAND_MOBILE_VAULT_TOKEN KEY={dummy_key}",
        tmp_path,
    )
    assert code == 0
    assert dummy_vault not in out
    assert dummy_key not in out
    assert "[REDACTED_SECRET]" in out


def test_android_launch_readiness_contracts():
    """Verify Android native & JS launch-readiness contracts (Back, onTimeout, rootfs persistence, clipboard)."""
    root = Path(__file__).resolve().parent.parent
    boot = (root / "android/app/src/main/java/com/freehand/mobile/RuntimeBootstrapper.kt").read_text(encoding="utf-8")
    svc = (root / "android/app/src/main/java/com/freehand/mobile/FreehandService.kt").read_text(encoding="utf-8")
    act = (root / "android/app/src/main/java/com/freehand/mobile/MainActivity.kt").read_text(encoding="utf-8")
    ui = (root / "src/freehand/web/mobile-ui.js").read_text(encoding="utf-8")
    bridge = (root / "src/freehand/web/mobile-bridge.js").read_text(encoding="utf-8")

    assert "ROOTFS_ASSET_VERSION" in boot
    assert "longVersionCode" not in boot
    assert "override fun onTimeout" in svc
    assert "R.drawable.ic_stat_freehand" in svc
    assert "onCreateWindow" in act
    assert "moveTaskToBack(true)" in act
    assert "window.__freehandMobileBack" in ui
    assert "pruneDesktopMenuItems" in ui
    assert "copyText" in bridge


def test_mobile_system_prompt_explains_terminal_vs_bash(tmp_path, monkeypatch):
    """Verify new Android sessions include the mobile & Terminal-vs-bash system prompt note."""
    from freehand import session

    monkeypatch.setenv("FREEHAND_HOME", str(tmp_path / "fh_home"))
    monkeypatch.setenv("FREEHAND_MOBILE_ANDROID", "1")
    work = tmp_path / "proj"
    work.mkdir()
    sdir = session.create(cwd=work, interactive=True, web=True)
    prompt_text = (sdir / "prompt.md").read_text(encoding="utf-8")
    assert "Freehand Mobile on Android" in prompt_text
    assert "separate from the user's interactive Terminal tab" in prompt_text
    assert "apk add --no-cache" in prompt_text
