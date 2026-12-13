"""Phase 7 release-readiness & hardening tests for FreeDroid v0.2.0."""
from __future__ import annotations

import re
from pathlib import Path

import freehand
from freehand import toolpacks

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_v020_version_consistency():
    assert freehand.__version__ == "0.2.0"

    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'version = "0.2.0"' in pyproject

    gradle = (REPO_ROOT / "android" / "app" / "build.gradle.kts").read_text(encoding="utf-8")
    assert 'versionName = (System.getenv("ANDROID_VERSION_NAME") ?: "0.2.0")' in gradle
    assert 'versionCode = (System.getenv("ANDROID_VERSION_CODE")?.toIntOrNull() ?: 2)' in gradle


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
