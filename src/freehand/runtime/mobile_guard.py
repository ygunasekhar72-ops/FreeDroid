"""Interactive pre_bash Exfiltration & Security Guard for Freehand-Mobile (Android).

Standard library only (Python 3.9+ compatible).

Defense-in-depth layer on top of Keystore isolation and proot sandboxing:
1. Hard-blocks attempts to read Android private app data, Keystore files, auth.json,
   or parent process environment (/proc/*/environ).
2. Flags high-risk exfiltration or remote-write commands (curl, wget, nc, ssh, scp,
   git push, raw socket one-liners, reading ~/.ssh or ~/.aws) and pauses execution
   until the user taps Allow / Allow for Session / Deny on the Android mobile UI.
"""
from __future__ import annotations

import os
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

# Commands that are ALWAYS blocked in mobile mode (zero legitimate reason in a workspace).
HARD_BLOCK_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "Access to Android private app storage is blocked",
        re.compile(r"(?:/data/(?:data|user/\d+)/|shared_prefs|keystore)", re.IGNORECASE),
    ),
    (
        "Direct access to FreeHand credential files (auth.json) is blocked",
        re.compile(r"(?:^|[\s/'\"~])auth\.json\b", re.IGNORECASE),
    ),
    (
        "Reading process environment memory (/proc/*/environ) is blocked",
        re.compile(r"/proc/(?:self|\d+|[^/\s]+)/environ\b", re.IGNORECASE),
    ),
    (
        "Querying the internal Keystore vault broker is blocked",
        re.compile(r"(?:FREEHAND_MOBILE_VAULT|/vault/(?:state|api-key))", re.IGNORECASE),
    ),
)

# Commands that require explicit tap-to-approve on mobile unless pre-approved for the session.
APPROVAL_RULES: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "outbound_http",
        "Outbound network request (curl/wget/fetch)",
        re.compile(r"\b(?:curl|wget|http|xh)\b", re.IGNORECASE),
    ),
    (
        "raw_network",
        "Raw network / remote shell command (nc/ssh/scp/rsync/socat)",
        re.compile(r"\b(?:nc|ncat|netcat|socat|ssh|scp|sftp|rsync|telnet|ftp)\b", re.IGNORECASE),
    ),
    (
        "git_remote_write",
        "Remote Git write / GitHub CLI action (git push / gh)",
        re.compile(r"\bgit\s+(?:push|remote\s+set-url)\b|\bgh\s+(?:pr|issue|api|release|auth)\b", re.IGNORECASE),
    ),
    (
        "script_network",
        "Inline script opening network connections",
        re.compile(
            r"\b(?:python3?|node|perl|ruby|php)\b[^\n]*(?:urllib|requests|httpx|http\.client|socket\.create_connection|fetch\()",
            re.IGNORECASE,
        ),
    ),
    (
        "sensitive_dotfiles",
        "Accessing sensitive credential directories (~/.ssh, ~/.aws, ~/.gnupg)",
        re.compile(r"(?:~|\$HOME|/root|/home/[^/\s]+)/\.(?:ssh|aws|gnupg|kube|docker|netrc)\b", re.IGNORECASE),
    ),
)


@dataclass
class GuardDecision:
    action: str          # "allow", "approve", "block"
    rule_id: str = ""
    reason: str = ""


@dataclass
class PendingApproval:
    id: str
    session_id: str
    command: str
    rule_id: str
    reason: str
    created_at: float = field(default_factory=time.time)
    event: threading.Event = field(default_factory=threading.Event)
    decision: str | None = None  # "allow_once", "allow_session", "deny"

    def to_public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "session_id": self.session_id,
            "command": self.command,
            "rule_id": self.rule_id,
            "reason": self.reason,
            "created_at": self.created_at,
        }


def evaluate_command(command: str) -> GuardDecision:
    """Classify *command* as 'allow', 'approve', or 'block'."""
    if not command or not command.strip():
        return GuardDecision("allow")
    for reason, pat in HARD_BLOCK_RULES:
        if pat.search(command):
            return GuardDecision("block", rule_id="hard_block", reason=reason)
    for rule_id, reason, pat in APPROVAL_RULES:
        if pat.search(command):
            return GuardDecision("approve", rule_id=rule_id, reason=reason)
    return GuardDecision("allow")


class MobileGuardManager:
    """Coordinates interactive tap-to-approve prompts between bash execution and the mobile UI."""

    def __init__(self, timeout_s: float = 120.0) -> None:
        self.timeout_s = timeout_s
        self._lock = threading.Lock()
        self._pending: dict[str, PendingApproval] = {}
        self._session_allows: dict[str, set[str]] = {}
        self._listeners: list[Callable[[dict[str, Any]], None]] = []

    def add_listener(self, fn: Callable[[dict[str, Any]], None]) -> None:
        with self._lock:
            self._listeners.append(fn)

    def remove_listener(self, fn: Callable[[dict[str, Any]], None]) -> None:
        with self._lock:
            if fn in self._listeners:
                self._listeners.remove(fn)

    def _emit(self, event: dict[str, Any]) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for fn in listeners:
            try:
                fn(event)
            except Exception:  # noqa: BLE001
                pass

    def list_pending(self, session_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            items = [
                p.to_public()
                for p in self._pending.values()
                if session_id is None or p.session_id == session_id
            ]
        return sorted(items, key=lambda x: x["created_at"])

    def resolve(self, approval_id: str, decision: str) -> bool:
        """Resolve a pending approval with 'allow_once', 'allow_session', or 'deny'."""
        if decision not in ("allow_once", "allow_session", "deny"):
            raise ValueError("Decision must be 'allow_once', 'allow_session', or 'deny'.")
        with self._lock:
            item = self._pending.get(approval_id)
            if item is None:
                return False
            item.decision = decision
            if decision == "allow_session" and item.rule_id:
                self._session_allows.setdefault(item.session_id, set()).add(item.rule_id)
            item.event.set()
        self._emit({"type": "guard_resolved", "id": approval_id, "decision": decision})
        return True

    def check_or_block(
        self,
        session_id: str,
        command: str,
        *,
        interactive: bool = True,
        strict_mode: bool | None = None,
    ) -> str | None:
        """Return None if command is allowed, or a refusal reason string if blocked/denied."""
        verdict = evaluate_command(command)
        if verdict.action == "allow":
            return None
        if verdict.action == "block":
            return f"Security policy: {verdict.reason}."

        if strict_mode is None:
            strict_mode = os.environ.get("FREEHAND_MOBILE_GUARD", "1") != "0"
        if not strict_mode:
            return None

        with self._lock:
            if verdict.rule_id in self._session_allows.get(session_id, set()):
                return None
            if not interactive:
                return f"Security policy requires interactive approval: {verdict.reason}."
            item = PendingApproval(
                id=uuid.uuid4().hex[:12],
                session_id=session_id,
                command=command,
                rule_id=verdict.rule_id,
                reason=verdict.reason,
            )
            self._pending[item.id] = item

        self._emit({"type": "guard_approval_needed", "approval": item.to_public()})
        try:
            resolved = item.event.wait(timeout=self.timeout_s)
            if not resolved:
                return f"Timed out waiting for mobile approval ({verdict.reason})."
            if item.decision in ("allow_once", "allow_session"):
                return None
            return f"Denied by user on device ({verdict.reason})."
        finally:
            with self._lock:
                self._pending.pop(item.id, None)


# Process-wide default guard manager used by server.py and runtime/agent.py.
GUARD = MobileGuardManager()
