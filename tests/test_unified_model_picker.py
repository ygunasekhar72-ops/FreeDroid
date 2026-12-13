"""Tests for unified multi-connection model picker and cross-connection session switching."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from freehand import connections, control, session


def test_existing_session_switches_across_connections_and_syncs_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fh_home = tmp_path / "fh_home"
    work = tmp_path / "workspace"
    work.mkdir()
    monkeypatch.setenv("FREEHAND_HOME", str(fh_home))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-openai-1234567890abcdef")
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-test-1234567890abcdef")

    # Configure two distinct providers (ChatGPT/OpenAI Responses + NVIDIA OpenAI-Chat)
    ov1 = connections.mutate({
        "operation": "save",
        "name": "ChatGPT",
        "default": True,
        "config": {
            "provider": "openai-responses",
            "model": "gpt-5.4",
            "api_key_env": "OPENAI_API_KEY",
        },
    })
    chatgpt_id = ov1["id"]

    ov2 = connections.mutate({
        "operation": "save",
        "name": "NVIDIA",
        "config": {
            "provider": "openai-chat",
            "model": "minimaxai/minimax-m3.1-flash",
            "api_base": "https://integrate.api.nvidia.com/v1",
            "api_key_env": "NVIDIA_API_KEY",
        },
    })
    nvidia_id = ov2["id"]

    # Start an existing chat session on ChatGPT
    sdir = session.create(work, interactive=True)
    ctl = control.Controller(sdir, work)
    assert ctl.agent.cfg.get("provider") == "openai-responses"
    assert ctl.agent.cfg.get("connection_id") == chatgpt_id

    # Switch mid-chat to NVIDIA (different provider + custom api_base + different key env)
    ctl.configure("model", "minimaxai/minimax-m3.1-flash", connection_id=nvidia_id)
    assert ctl.agent.cfg.get("provider") == "openai-chat"
    assert ctl.agent.cfg.get("model") == "minimaxai/minimax-m3.1-flash"
    assert ctl.agent.cfg.get("api_base") == "https://integrate.api.nvidia.com/v1"
    assert ctl.agent.cfg.get("api_key_env") == "NVIDIA_API_KEY"
    assert ctl.agent.cfg.get("connection_id") == nvidia_id

    # Settings -> Models must stay synced
    saved_settings = session.read_settings()
    assert saved_settings.get("active_connection") == nvidia_id

    # Switch back mid-chat to ChatGPT — stale NVIDIA api_base must NOT leak!
    ctl.configure("model", "gpt-5.4", connection_id=chatgpt_id)
    assert ctl.agent.cfg.get("provider") == "openai-responses"
    assert ctl.agent.cfg.get("model") == "gpt-5.4"
    assert ctl.agent.cfg.get("connection_id") == chatgpt_id
    assert ctl.agent.cfg.get("api_base") != "https://integrate.api.nvidia.com/v1"

    disk_cfg = json.loads((sdir / "config.json").read_text(encoding="utf-8"))
    assert disk_cfg.get("connection_id") == chatgpt_id
    assert disk_cfg.get("provider") == "openai-responses"
    assert disk_cfg.get("api_base") != "https://integrate.api.nvidia.com/v1"
    assert session.read_settings().get("active_connection") == chatgpt_id


def test_app_js_unified_picker_loads_all_connections_in_existing_chats() -> None:
    app_js = Path("src/freehand/web/app.js").read_text(encoding="utf-8")
    assert "UNIFIED_RECENT_KEY" in app_js
    assert "loadAllConnections();" in app_js
    assert 'section: "Recent"' in app_js
    assert 'section: "All models"' in app_js
    assert "connection_id: connection.id" in app_js
