"""Regression tests for deleting the sole/default connection and ChatGPT OAuth cleanup."""
from __future__ import annotations

from pathlib import Path
from freehand import connections, session
from freehand.runtime import auth


def test_delete_active_and_last_connection_clears_chatgpt_login(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("FREEHAND_HOME", str(tmp_path))
    monkeypatch.delenv("FREEHAND_MOBILE_VAULT_URL", raising=False)
    monkeypatch.delenv("FREEHAND_MOBILE_VAULT_TOKEN", raising=False)
    monkeypatch.delenv("FREEHAND_MOBILE_ANDROID", raising=False)

    # Seed a ChatGPT OAuth login in auth.Store()
    store = auth.Store()
    store.save({
        "active": "acct1",
        "accounts": {
            "acct1": {
                "client_id": "cid-1",
                "access_token": "tok-access",
                "refresh_token": "tok-refresh",
                "plan_usage": {"plan": "plus"},
            }
        },
    })
    assert store.has_login() is True

    # Seed two connections: one ChatGPT (active) and one Ollama
    session.write_settings({
        "active_connection": "gpt1",
        "provider": "openai-responses",
        "auth": "chatgpt",
        "connections": {
            "gpt1": {
                "name": "ChatGPT",
                "config": {"provider": "openai-responses", "auth": "chatgpt"},
            },
            "local1": {
                "name": "Ollama",
                "config": {
                    "provider": "openai-chat",
                    "api_base": "http://localhost:11434/v1",
                    "auth": "none",
                },
            },
        },
    })

    # 1. Deleting the active ChatGPT connection promotes Ollama and clears ChatGPT login
    res1 = connections.mutate({"operation": "delete", "id": "gpt1", "confirm": True})
    assert res1["ok"] is True
    ov1 = connections.overview()
    assert ov1["active"] == "local1"
    assert [item["id"] for item in ov1["items"]] == ["local1"]
    assert auth.Store().has_login() is False

    # 2. Deleting the last remaining connection leaves 0 connections cleanly (no ghost "current")
    res2 = connections.mutate({"operation": "delete", "id": "local1", "confirm": True})
    assert res2["ok"] is True
    ov2 = connections.overview()
    assert ov2["active"] is None
    assert ov2["items"] == []
