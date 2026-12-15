"""Tests for the passive GitHub Releases update checker."""
from __future__ import annotations

import io
import json
from unittest import mock

from freehand import updates


def _fake_resp(payload: dict):
    raw = json.dumps(payload).encode("utf-8")
    cm = mock.MagicMock()
    cm.__enter__.return_value = io.BytesIO(raw)
    cm.__exit__.return_value = False
    return cm


def test_semver_comparison():
    assert updates.is_newer("v0.2.12", "0.2.11") is True
    assert updates.is_newer("v0.3.0", "0.2.11") is True
    assert updates.is_newer("v1.0.0", "0.9.99") is True
    assert updates.is_newer("v0.2.11", "0.2.11") is False
    assert updates.is_newer("v0.2.10", "0.2.11") is False


def test_check_for_updates_caches_24h_and_supports_force(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEHAND_HOME", str(tmp_path))
    payload = {
        "tag_name": "v0.2.12",
        "html_url": "https://github.com/ygunasekhar72-ops/FreeDroid/releases/tag/v0.2.12",
        "body": "Bug fixes and improvements.",
        "assets": [
            {
                "name": "FreeDroid-v0.2.12-release.apk",
                "browser_download_url": "https://github.com/ygunasekhar72-ops/FreeDroid/releases/download/v0.2.12/FreeDroid-v0.2.12-release.apk",
            }
        ],
    }

    with mock.patch("urllib.request.urlopen", return_value=_fake_resp(payload)) as mocked:
        first = updates.check_for_updates(force=False, current_version="0.2.11")
        assert first["available"] is True
        assert first["latest"] == "0.2.12"
        assert first["apk_url"].endswith("FreeDroid-v0.2.12-release.apk")
        assert first["cached"] is False
        assert mocked.call_count == 1

        # Second call without force uses 24-hour disk cache (zero extra HTTP requests)
        second = updates.check_for_updates(force=False, current_version="0.2.11")
        assert second["available"] is True
        assert second["cached"] is True
        assert mocked.call_count == 1

        # After user installs 0.2.12, cached result automatically reports up-to-date
        after_upgrade = updates.check_for_updates(force=False, current_version="0.2.12")
        assert after_upgrade["available"] is False
        assert mocked.call_count == 1

        # force=True bypasses cache
        forced = updates.check_for_updates(force=True, current_version="0.2.11")
        assert forced["cached"] is False
        assert mocked.call_count == 2


def test_check_for_updates_fails_silently_offline(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEHAND_HOME", str(tmp_path))
    with mock.patch("urllib.request.urlopen", side_effect=OSError("offline")):
        res = updates.check_for_updates(force=True, current_version="0.2.11")
    assert res["available"] is False
    assert "error" in res
    assert "Could not check for updates" in res["message"]
