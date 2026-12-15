"""Passive GitHub Releases update checker for FreeDroid (24-hour cached, stdlib-only)."""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from freehand import __version__
from freehand.runtime import auth

GITHUB_OWNER = "ygunasekhar72-ops"
GITHUB_REPO = "FreeDroid"
LATEST_RELEASE_API = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
RELEASES_PAGE_URL = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
CACHE_TTL_S = 24 * 60 * 60  # 24 hours
REQUEST_TIMEOUT_S = 6.0


def parse_version(raw: str) -> tuple[int, ...]:
    """Parse a tag or version string like 'v0.2.11' into a comparable integer tuple."""
    cleaned = str(raw or "").strip().lstrip("vV")
    nums = [int(n) for n in re.findall(r"\d+", cleaned.split("-", 1)[0])]
    return tuple(nums) if nums else (0,)


def is_newer(latest: str, current: str) -> bool:
    """Return True if *latest* is strictly newer than *current*."""
    lv = parse_version(latest)
    cv = parse_version(current)
    width = max(len(lv), len(cv))
    return lv + (0,) * (width - len(lv)) > cv + (0,) * (width - len(cv))


def _cache_path() -> Path:
    return auth.home() / "update_check.json"


def _read_cache() -> dict[str, Any] | None:
    try:
        data = json.loads(_cache_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _write_cache(payload: dict[str, Any]) -> None:
    try:
        path = _cache_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(path)
    except Exception:
        pass


def _extract_release(data: dict[str, Any], current: str, now: float) -> dict[str, Any]:
    tag = str(data.get("tag_name") or "").strip()
    latest = tag.lstrip("vV") or current
    release_url = str(data.get("html_url") or RELEASES_PAGE_URL).strip() or RELEASES_PAGE_URL
    apk_url = release_url
    apk_name = ""
    for asset in data.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "")
        url = str(asset.get("browser_download_url") or "")
        if name.lower().endswith(".apk") and url.startswith("https://"):
            apk_url = url
            apk_name = name
            break
    raw_notes = " ".join(str(data.get("body") or "").split())
    notes = raw_notes[:280] + ("…" if len(raw_notes) > 280 else "")
    available = bool(tag) and is_newer(latest, current)
    message = (
        f"Update available: v{latest} (you're on v{current})."
        if available
        else f"FreeDroid v{current} is up to date."
    )
    return {
        "available": available,
        "current": current,
        "latest": latest,
        "tag": tag or f"v{latest}",
        "apk_url": apk_url,
        "apk_name": apk_name,
        "release_url": release_url,
        "notes": notes,
        "checked_at": int(now),
        "cached": False,
        "channel": "android",
        "message": message,
    }


def check_for_updates(force: bool = False, current_version: str | None = None) -> dict[str, Any]:
    """Check GitHub Releases for a newer FreeDroid version with a 24-hour local cache."""
    current = str(current_version or __version__).strip().lstrip("vV")
    now = time.time()

    if not force:
        cached = _read_cache()
        if cached and isinstance(cached.get("checked_at"), (int, float)):
            age = now - float(cached["checked_at"])
            if 0 <= age < CACHE_TTL_S and cached.get("latest"):
                latest = str(cached["latest"]).lstrip("vV")
                available = is_newer(latest, current)
                return {
                    **cached,
                    "current": current,
                    "available": available,
                    "cached": True,
                    "message": (
                        f"Update available: v{latest} (you're on v{current})."
                        if available
                        else f"FreeDroid v{current} is up to date."
                    ),
                }

    req = urllib.request.Request(
        LATEST_RELEASE_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"FreeDroid/{current}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_S) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
        if not isinstance(data, dict):
            raise ValueError("unexpected GitHub release payload")
        result = _extract_release(data, current, now)
        _write_cache(result)
        return result
    except Exception as exc:
        return {
            "available": False,
            "current": current,
            "latest": current,
            "tag": f"v{current}",
            "apk_url": RELEASES_PAGE_URL,
            "apk_name": "",
            "release_url": RELEASES_PAGE_URL,
            "notes": "",
            "checked_at": int(now),
            "cached": False,
            "channel": "android",
            "error": f"{exc.__class__.__name__}: {exc}"[:200],
            "message": "Could not check for updates right now. Check your connection and try again.",
        }
