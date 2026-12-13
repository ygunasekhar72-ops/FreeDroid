"""Tests for the always-on mandatory freedroid-game-quality skill pack and Android PRoot mount."""
from __future__ import annotations

from pathlib import Path

from freehand import session
from freehand.runtime import mobile_sandbox

EXPECTED_REFERENCES = {
    "animation.md",
    "assets.md",
    "atmosphere.md",
    "diagnostics.md",
    "experience.md",
    "genre-recipes.md",
    "living-worlds.md",
    "mobile-performance.md",
    "physics.md",
    "production-contract.md",
    "quality-gates.md",
    "sources.md",
    "technology-selection.md",
    "visual-fidelity.md",
    "water.md",
    "worlds.md",
}


def test_game_quality_skill_pack_files_complete():
    skill_dir = mobile_sandbox.builtin_skills_host_dir() / "core" / "freedroid-game-quality"
    skill_md = skill_dir / "SKILL.md"
    assert skill_md.is_file()
    meta = session.front_matter(skill_md.read_text(encoding="utf-8")[:8000])
    assert meta["name"] == "freedroid-game-quality"
    assert "playable games" in meta["description"].lower()

    refs_dir = skill_dir / "references"
    assert refs_dir.is_dir()
    actual_refs = {p.name for p in refs_dir.glob("*.md")}
    assert actual_refs == EXPECTED_REFERENCES
    for p in refs_dir.glob("*.md"):
        assert p.stat().st_size > 500


def test_game_quality_skill_always_loaded_and_mandatory_in_context(tmp_path: Path, monkeypatch):
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    monkeypatch.setenv("FREEHAND_HOME", str(home))
    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(home / "toolpacks"))
    monkeypatch.delenv("FREEHAND_PROOT_BIN", raising=False)
    monkeypatch.delenv("FREEHAND_PROOT_ROOTFS", raising=False)

    # Even with all opt-in flags OFF and project=False, freedroid-game-quality is present
    found = {s["name"]: s for s in session.skills(ws, project=False)}
    assert "freedroid-game-quality" in found
    assert found["freedroid-game-quality"]["model_invocation"] is True
    assert Path(found["freedroid-game-quality"]["path"]).is_file()

    ctx = session.context_block(ws, project=False)
    assert "<skills>" in ctx
    assert "freedroid-game-quality" in ctx
    assert "MANDATORY RULE FOR GAME TOPICS" in ctx
    assert "BEFORE planning or writing any code" in ctx
    assert "freedroid-game-quality/SKILL.md" in ctx
    assert "freedroid-game-quality/references" in ctx

    # System prompt also reinforces mandatory topic skills
    prompt_text = (Path(session.__file__).resolve().parent / "prompt.md").read_text(encoding="utf-8")
    assert "freedroid-game-quality" in prompt_text


def test_game_quality_skill_proot_mount_and_path_translation(tmp_path: Path, monkeypatch):
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    proot_bin = tmp_path / "proot"
    rootfs = tmp_path / "rootfs"
    home.mkdir()
    ws.mkdir()
    rootfs.mkdir()
    (rootfs / "bin").mkdir()
    (rootfs / "bin" / "sh").write_text("#!/bin/sh\n", encoding="utf-8")
    proot_bin.write_text("#!/bin/sh\n", encoding="utf-8")

    monkeypatch.setenv("FREEHAND_HOME", str(home))
    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(home / "toolpacks"))
    monkeypatch.setenv("FREEHAND_PROOT_BIN", str(proot_bin))
    monkeypatch.setenv("FREEHAND_PROOT_ROOTFS", str(rootfs))

    skills_host = str(mobile_sandbox.builtin_skills_host_dir())
    expected_bind = f"{skills_host}:{mobile_sandbox.PROOT_SKILLS_MOUNT}"

    argv, _ = mobile_sandbox.build_sandbox_argv("ls /opt/freedroid-skills", ws)
    assert expected_bind in argv

    exec_argv, _ = mobile_sandbox.build_sandbox_exec_argv(["cat", "/opt/freedroid-skills/core/freedroid-game-quality/SKILL.md"], ws)
    assert expected_bind in exec_argv

    found = {s["name"]: s for s in session.skills(ws)}
    assert found["freedroid-game-quality"]["path"] == "/opt/freedroid-skills/core/freedroid-game-quality/SKILL.md"

    ctx = session.context_block(ws)
    assert "/opt/freedroid-skills/core/freedroid-game-quality/SKILL.md" in ctx
    assert "/opt/freedroid-skills/core/freedroid-game-quality/references" in ctx


def test_user_can_still_override_game_quality_skill(tmp_path: Path, monkeypatch):
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    monkeypatch.setenv("FREEHAND_HOME", str(home))
    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(home / "toolpacks"))

    custom = home / "skills" / "freedroid-game-quality"
    custom.mkdir(parents=True)
    (custom / "SKILL.md").write_text(
        "---\nname: freedroid-game-quality\ndescription: Custom game standard\n---\n# Custom\n",
        encoding="utf-8",
    )
    found = {s["name"]: s for s in session.skills(ws)}
    assert found["freedroid-game-quality"]["description"] == "Custom game standard"
