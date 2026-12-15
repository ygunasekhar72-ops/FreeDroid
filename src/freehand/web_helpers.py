"""Pure-stdlib web server helpers decoupled from desktop TUI (prompt_toolkit / rich).

Allows `freehand.server` and `freehand web` to boot on Android with Python's
standard library alone—zero prompt_toolkit or rich installation required.
"""
from __future__ import annotations

import os

import hashlib
import json
import threading
import time
from typing import Any
from urllib.parse import urlparse

from freehand import connections, session
from freehand.runtime import auth, providers
from freehand.runtime.agent import plan_signs

EFFORTS = ("low", "medium", "high", "xhigh", "max")
MODELS_FRESH_S = 600
PLAN_SERVICES = ("ChatGPT plan", "GitHub Copilot")
WARM = True
_models_seen: dict[tuple[str, ...], tuple[float, list[str]]] = {}
_models_warming: set[tuple[str, ...]] = set()
_models_lock = threading.Lock()


def urlparse_host(api_base: Any) -> str:
    return urlparse(str(api_base or "")).netloc or "the server"



def key_text(env: str) -> str:
    """The key a session signs with, named as /status lists the credentials."""
    return (
        f"{env} in the environment" if env and os.environ.get(env)
        else f"{env} saved" if env and providers.api_key(env)
        else ""
    )


def service_text(cfg: dict[str, Any], kind: str = "") -> str:
    provider = str(cfg.get("provider") or "openai-responses")
    base = str(cfg.get("api_base") or "").rstrip("/")
    try:
        own = str(getattr(providers.get(provider), "api_base", "") or "").rstrip("/")
    except Exception:  # noqa: BLE001
        own = ""
    if provider == providers.COPILOT:
        return "GitHub Copilot"
    if base and own and base != own:
        return urlparse_host(base)
    if provider == "anthropic":
        return "Anthropic API"
    if provider == "openai-chat":
        for spec in session.SERVICES.values():
            if spec["provider"] == provider and str(spec.get("api_base") or "").rstrip("/") == base:
                return f"{spec['label']} API"
        return urlparse_host(base) if base else "No service set"
    if kind == "chatgpt" or (not kind and plan_signs(cfg)):
        return "ChatGPT plan"
    return "OpenAI API"


def models_key(cfg: dict[str, Any]) -> tuple[str, ...]:
    gw = cfg.get("gateway")
    if gw:
        return (
            "gateway",
            str(gw.get("api_base") or ""),
            str(gw.get("api_key_env") or ""),
            json.dumps(gw, sort_keys=True),
        )
    return (
        str(cfg.get("provider") or "openai-responses"),
        str(cfg.get("api_base") or ""),
        str(cfg.get("api_key_env") or ""),
        str(cfg.get("auth") or "auto"),
    )


def models_scope(cfg: dict[str, Any]) -> str:
    identity = (cfg.get("connection_id") or "current", models_key(cfg))
    return hashlib.sha256(json.dumps(identity).encode("utf-8")).hexdigest()


def _fetch_models(cfg: dict[str, Any]) -> list[str]:
    provider = str(cfg.get("provider") or "openai-responses")
    if provider == providers.COPILOT:
        from freehand.runtime import copilot

        result = copilot.invoke("models")
        copilot.remember(result["status"])
        return [m["slug"] for m in result["models"]]
    gw = cfg.get("gateway")
    if gw:
        return [
            m["slug"]
            for m in auth.list_models(
                providers.api_key(str(gw.get("api_key_env") or "")),
                str(gw["api_base"]),
            )
        ]
    if cfg.get("auth") == "google":
        raise connections.DiscoveryGuidance(
            auth.google_problem()
            or "Vertex AI does not list its models here; enter a model ID, like google/gemini-4-neon."
        )
    official = str(cfg.get("api_base") or "").rstrip("/") == providers.get(providers.RESPONSES).api_base
    if provider == "openai-responses" and official and plan_signs(cfg):
        token = auth.Store().access_token()
        models = session.refresh_models(token, cfg["api_base"], timeout=5)
        return [m["slug"] for m in models if m.get("visibility", "list") == "list" and m.get("slug")]
    key = None if cfg.get("auth") == "none" else providers.api_key(str(cfg.get("api_key_env") or ""))
    if provider == "anthropic":
        if not key:
            raise connections.DiscoveryGuidance(
                f"No Anthropic API key saved yet (or set ${cfg.get('api_key_env')})."
            )
        return [m["slug"] for m in session.refresh_models(key, cfg["api_base"], provider, timeout=5)]
    can_list = key or provider == "openai-chat" or cfg.get("auth") == "none"
    return [m["slug"] for m in auth.list_models(key, cfg["api_base"])] if can_list else []


def list_models(cfg: dict[str, Any]) -> list[str]:
    got = _fetch_models(cfg)
    with _models_lock:
        _models_seen[models_key(cfg)] = (time.time(), list(got))
    return got


def warm_models(cfg: dict[str, Any]) -> None:
    key = models_key(cfg)
    with _models_lock:
        hit = _models_seen.get(key)
        if not WARM or key in _models_warming or (hit and time.time() - hit[0] < MODELS_FRESH_S):
            return
        _models_warming.add(key)

    def fetch() -> None:
        try:
            list_models(cfg)
        except Exception:  # noqa: BLE001
            pass
        finally:
            with _models_lock:
                _models_warming.discard(key)

    threading.Thread(target=fetch, name="freehand-models", daemon=True).start()


def models_now(cfg: dict[str, Any]) -> list[str]:
    hit = _models_seen.get(models_key(cfg))
    if hit is None:
        return list_models(cfg)
    warm_models(cfg)
    return list(hit[1])


def offered_models(cfg: dict[str, Any]) -> list[str]:
    saved = connections.saved_models(cfg)
    return list(saved) if saved is not None else models_now(cfg)


def models_reply(cfg: dict[str, Any]) -> dict[str, Any]:
    models = offered_models(cfg)
    return {
        "models": models,
        "current": cfg.get("model"),
        "models_scope": models_scope(cfg),
        "efforts": {name: session.model_efforts(cfg, name) for name in models if isinstance(name, str)},
    }


import re
from freehand import meter


def compaction_note(data: dict[str, Any]) -> str:
    if data.get("error"):
        return "Context compaction skipped: " + str(data["error"])
    head = "Context nearly full, compacted as a fallback" if data.get("fallback") else "Context compacted"
    return (f"{head}: {int(data.get('tokens_before') or 0):,} → "
            f"~{int(data.get('estimated_tokens_after') or 0):,} tokens; original transcript archived")

def edit_note(data: dict[str, Any]) -> str:
    """What a context edit did, in tokens: "48.2K → ≈9.6K tokens (-80%)"; in items when no request has reported
    usage yet."""
    t0, t1 = int(data.get("tokens_before") or 0), data.get("tokens_after_est")
    if t0 and t1 is not None:
        note = f"{kfmt(t0)} → ≈{kfmt(t1)} tokens ({100 * (t1 - t0) / t0:+.0f}%)"
    else:
        note = f"{data['before']} → {data['after']} items"
    images = int(data.get("images_after") or 0) - int(data.get("images_before") or 0)
    if images:
        note += f" · {images:+d} image{'s' if abs(images) != 1 else ''}"
    return note

def viewed_note(viewed: list[dict[str, Any]]) -> str:
    """The images a model put into its context to view them: "2 images · 1400×954, 1400×954"."""
    sizes = [f"{v['w']}×{v['h']}" if v.get("w") else f"{v.get('kb', 0)} KB" for v in viewed]
    shown = ", ".join(sizes[:3]) + (f", +{len(sizes) - 3}" if len(sizes) > 3 else "")
    return f"{len(viewed)} image{'s' if len(viewed) != 1 else ''} · {shown}"

def cost_text(agent: Agent, long: bool = True) -> str:
    m = agent.meta
    if not m.get("cost_known", True) or not m["input_tokens"]:
        return ""
    if m.get("auth") == "chatgpt":
        return f"≈${m['cost_usd']:.2f}" + (" at API prices" if long else "")
    return f"${m['cost_usd']:.2f}"

def context_share(agent: Agent) -> float | None:
    """The share of the context window the last request used, or None before the first one."""
    window, used = agent.cfg.get("context_window"), agent.meta.get("last_context_tokens") or 0
    return min(1.0, used / window) if window and used else None

def plan_text(agent: Agent) -> str:
    """How this session signs its requests: which credential, and the service when it is not the provider's own
    (a gateway). Its words match /status's list of credentials, so the two never seem to disagree."""
    provider = str(agent.cfg.get("provider") or "openai-responses")
    env = str(agent.cfg.get("api_key_env") or "")
    base = str(agent.cfg.get("api_base") or "").rstrip("/")
    own = str(getattr(providers.get(provider), "api_base", "") or "").rstrip("/")
    via = f" via {urlparse_host(base)}" if base and own and base != own else ""
    if provider == "anthropic":
        key = key_text(env)
        return f"Anthropic API{via} · {key}" if key else "Anthropic API · no key: freehand login anthropic"
    if provider == providers.COPILOT:
        return "Using GitHub Copilot subscription (official SDK)"
    if provider == "openai-chat":
        return f"{agent.cfg.get('api_base') or 'set api_base'} · {key_text(env) or 'no API key'}"
    kind = agent.meta.get("auth") or ""
    if kind == "chatgpt" or (not kind and plan_signs(agent.cfg)):
        return f"Using ChatGPT plan · Manage usage: {auth.USAGE_URL}"
    if key_text(env):
        return f"Using {key_text(env)}{via}"
    if kind == "api_key":
        return f"Using an API key{via}"
    return "Not signed in: /login, or set OPENAI_API_KEY"

def user_item_text(item: Any) -> str:
    """The text of a message the person sent (any provider's format); "" for other items."""
    if not isinstance(item, dict) or item.get("role") != "user":
        return ""
    content = item.get("content")
    if isinstance(content, str):
        return content
    return " ".join(str(b.get("text", "")) for b in content or [] if isinstance(b, dict))

def bash_parts(result: str) -> tuple[str, bool, str]:
    """A bash result as (output, succeeded, status such as "2.0s" or "exit 1 · 2.0s")."""
    body, _, tail = result.rpartition("\n")
    if not tail.startswith("["):
        body, tail = result, ""
    ok = tail.startswith("[exit 0")
    parts = tail.strip("[]").split(", ") if tail else ["not run"]
    return body, ok, " · ".join(parts[1:] if ok else parts)

def said_item(provider: str, text: str) -> dict[str, Any] | None:
    """What the model had written of a reply when it was stopped, as an item of its transcript in *provider*'s
    format (None for one this does not know): the model reads on from there, as the person saw it."""
    if provider == providers.RESPONSES:
        return {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}
    if provider == providers.CHAT:
        return {"role": "assistant", "content": text}
    if provider == providers.ANTHROPIC:
        return {"role": "assistant", "content": [{"type": "text", "text": text}]}
    return None

def effort_label(effort: Any, offered: list[str]) -> str:
    """How a level is called: "none" is thinking off, and a model that only turns thinking on or off has on/off."""
    if effort == "none":
        return "off"
    return "on" if offered == ["none", "high"] and effort == "high" else str(effort)

def efforts_text(offered: list[str]) -> str:
    names = [effort_label(e, offered) for e in offered]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} or {names[-1]}"
