"""Tests for multi-account Sign in with ChatGPT (new_account + prompt=login + account switching)."""
from __future__ import annotations

import base64
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

from freehand import connections, mobile_entry
from freehand.runtime import auth

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _fake_jwt(claims: dict) -> str:
    header = base64.urlsafe_b64encode(json.dumps({"alg": "RS256"}).encode()).rstrip(b"=").decode()
    payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    return f"{header}.{payload}.sig"


def _seed_two_accounts(store: auth.Store) -> None:
    store.save({
        "active": "sub-1",
        "accounts": {
            "sub-1": {
                "subject": "sub-1",
                "email": "first@example.com",
                "client_id": "issued-client-1",
                "access_token": "tok-1",
                "refresh_token": "ref-1",
                "expires_at": time.time() + 3600,
                "plan_usage": True,
                "scopes": ["openid", "profile", "email", "offline_access", "resource.invoke", auth.PLAN_SCOPE],
            },
            "sub-2": {
                "subject": "sub-2",
                "email": "second@example.com",
                "client_id": "issued-client-2",
                "access_token": "tok-2",
                "refresh_token": "ref-2",
                "expires_at": time.time() + 3600,
                "plan_usage": True,
                "scopes": ["openid", "profile", "email", "offline_access", "resource.invoke", auth.PLAN_SCOPE],
            },
        },
    })


def test_login_new_account_forces_prompt_login_and_dynamic_client(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("FREEHAND_MOBILE_VAULT_URL", raising=False)
    monkeypatch.delenv("FREEHAND_MOBILE_VAULT_TOKEN", raising=False)
    monkeypatch.delenv("FREEHAND_MOBILE_ANDROID", raising=False)
    store = auth.Store(tmp_path)
    store.save({
        "active": "sub-1",
        "accounts": {
            "sub-1": {
                "subject": "sub-1",
                "email": "first@example.com",
                "client_id": "issued-client-1",
                "access_token": "tok-1",
                "refresh_token": "ref-1",
                "expires_at": time.time() + 3600,
                "plan_usage": True,
            }
        },
    })

    captured: dict[str, str] = {}

    def fake_open_browser(url: str) -> None:
        captured["url"] = url
        parsed = urllib.parse.urlsplit(url)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
        captured["params"] = json.dumps(q)
        cb_url = f"{q['redirect_uri']}?code=auth-code-2&state={urllib.parse.quote(q['state'])}&client_id=issued-client-2"
        _OPENER.open(cb_url, timeout=5).read()

    def fake_post_form(url: str, fields: dict[str, str], timeout: float = 60) -> dict:
        params = json.loads(captured["params"])
        return {
            "access_token": "tok-2",
            "refresh_token": "ref-2",
            "expires_in": 3600,
            "scope": auth.SCOPE,
            "id_token": _fake_jwt({
                "iss": auth.auth_base(),
                "aud": "issued-client-2",
                "exp": time.time() + 3600,
                "nonce": params["nonce"],
                "sub": "sub-2",
                "email": "second@example.com",
            }),
        }

    monkeypatch.setattr(auth, "post_form", fake_post_form)
    acct, first = auth.login(store, new_account=True, port=0, open_browser=fake_open_browser, notify=lambda _: None)

    params = json.loads(captured["params"])
    assert params["client_id"] == auth.DYNAMIC_CLIENT_ID
    assert params["prompt"] == "login"
    assert params["agent_name_hint"] == auth.AGENT_NAME
    assert "login_hint" not in params

    assert first is True
    assert acct["subject"] == "sub-2"
    assert acct["email"] == "second@example.com"
    # Second account cleanly replaces the first account in the store
    listed = store.accounts_list()
    assert len(listed) == 1
    assert listed[0]["subject"] == "sub-2"
    assert listed[0]["email"] == "second@example.com"
    assert listed[0]["active"] is True


def test_store_and_http_switch_chatgpt_account(tmp_path: Path, monkeypatch):
    from test_all_features import _MockVaultServer

    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    monkeypatch.setenv("FREEHAND_HOME", str(home))
    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(home / "toolpacks"))
    monkeypatch.delenv("FREEHAND_MOBILE_VAULT_URL", raising=False)
    monkeypatch.delenv("FREEHAND_MOBILE_VAULT_TOKEN", raising=False)
    monkeypatch.delenv("FREEHAND_MOBILE_ANDROID", raising=False)

    store = auth.Store(home)
    _seed_two_accounts(store)
    ov = connections.overview()
    assert len(ov["chatgpt_accounts"]) == 2
    assert ov["chatgpt_accounts"][0]["email"] == "first@example.com"
    assert ov["chatgpt_accounts"][0]["active"] is True

    mobile_entry.stop_server()
    vault = _MockVaultServer(token="multi-acct-tok")
    vault.start()
    try:
        # Mirror accounts into mock vault state
        vault_state = store.load()
        full_url = mobile_entry.start_server(str(home), str(ws), vault.url, vault.token)
        # Seed accounts via active store (vault-backed once server started)
        auth.Store(home).save(vault_state)

        parsed = urllib.parse.urlparse(full_url)
        token = urllib.parse.parse_qs(parsed.query)["token"][0]
        base = f"{parsed.scheme}://{parsed.netloc}"
        hdrs = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

        req = urllib.request.Request(
            f"{base}/api/chatgpt/account",
            data=json.dumps({"subject": "sub-2"}).encode("utf-8"),
            headers=hdrs,
            method="POST",
        )
        with _OPENER.open(req) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        assert body["chatgpt_accounts"][0]["subject"] == "sub-2"
        assert body["chatgpt_accounts"][0]["active"] is True
    finally:
        mobile_entry.stop_server()
        vault.stop()
