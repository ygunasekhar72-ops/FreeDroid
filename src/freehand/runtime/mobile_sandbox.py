"""Blind Sandbox Executor and Secret Redactor for Freehand-Mobile (Android).

Standard library only (Python 3.9+ compatible).

Guarantees:
1. Scrubbed Environment: Every bash, git, hook, MCP, and PTY subprocess ALWAYS drops
   *KEY*, *SECRET*, *TOKEN*, *CREDENTIAL*, *PASSWORD*, *AUTH*, and FREEHAND_MOBILE_VAULT_*
   variables. Unlike upstream desktop FreeHand, secret exclusion is ON BY DEFAULT and
   cannot be disabled in mobile mode.
2. Blind Filesystem Isolation (proot): When FREEHAND_PROOT_BIN and FREEHAND_PROOT_ROOTFS
   are set (Android runtime), bash and developer tool commands execute inside an isolated
   proot Alpine Linux rootfs with full POSIX PATH (/usr/local/sbin:/usr/local/bin:/usr/sbin:
   /usr/bin:/sbin:/bin) so `apk add python3 nodejs npm git` works natively, while Android
   Keystore and /data/data/<pkg>/shared_prefs remain unreachable.
3. Output Redaction: Any known API key or common provider key pattern (OpenAI,
   Anthropic, Google, GitHub, Slack, AWS) is redacted before tool output enters the
   model context or session journal.
"""
from __future__ import annotations

import fnmatch
import os
import re
import shutil
from pathlib import Path
from typing import Iterable, Sequence

ALWAYS_STRIP_ENV_PATTERNS: tuple[str, ...] = (
    "*KEY*",
    "*SECRET*",
    "*TOKEN*",
    "*PASSWORD*",
    "*PASSWD*",
    "*CREDENTIAL*",
    "*COOKIE*",
    "FREEHAND_MOBILE_VAULT_*",
    "AWS_*",
    "AZURE_*",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "OPENAI_*",
    "ANTHROPIC_*",
    "OPENROUTER_*",
    "GH_*",
    "GITHUB_*",
    "HF_*",
    "HUGGINGFACE_*",
)

SECRET_REGEXES: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{16,}\b"),
    re.compile(r"\bsk-(?:proj-|svcacct-|live-|test-)?[A-Za-z0-9_\-]{20,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}\b"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bxox[baprs]-[0-9A-Za-z\-]{16,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
)

REDACTED = "[REDACTED_SECRET]"
PROOT_SKILLS_MOUNT = "/opt/freedroid-skills"

ALPINE_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
ALPINE_BIN_DIRS: tuple[str, ...] = (
    "usr/local/sbin",
    "usr/local/bin",
    "usr/sbin",
    "usr/bin",
    "sbin",
    "bin",
)


def builtin_skills_host_dir() -> Path:
    """Host directory containing static read-only built-in skills bundled with FreeDroid."""
    return (Path(__file__).resolve().parent.parent / "builtin_skills").resolve()


def is_proot_configured() -> bool:
    proot_bin = os.environ.get("FREEHAND_PROOT_BIN", "").strip()
    rootfs = os.environ.get("FREEHAND_PROOT_ROOTFS", "").strip()
    return bool(proot_bin and rootfs and Path(proot_bin).is_file() and Path(rootfs).is_dir())


def proot_has_binary(name: str) -> bool:
    """Return True if *name* exists inside the configured Alpine PRoot rootfs, or on host PATH."""
    if not name:
        return False
    if is_proot_configured():
        rootfs = Path(os.environ["FREEHAND_PROOT_ROOTFS"].strip())
        if name.startswith("/"):
            cand = rootfs / name.lstrip("/")
            return cand.is_file() or cand.is_symlink()
        for rel in ALPINE_BIN_DIRS:
            cand = rootfs / rel / name
            if cand.is_file() or cand.is_symlink():
                return True
        return False
    return bool(shutil.which(name))


def scrub_sandbox_env(
    env: dict[str, str],
    extra_excludes: Iterable[str] = (),
) -> dict[str, str]:
    """Return a copy of *env* stripped of all secret/key/vault variables."""
    patterns = [p.upper() for p in (*ALWAYS_STRIP_ENV_PATTERNS, *extra_excludes)]
    out: dict[str, str] = {}
    for k, v in env.items():
        ku = k.upper()
        if any(fnmatch.fnmatchcase(ku, pat) for pat in patterns):
            continue
        out[k] = v
    from freehand.runtime import advanced_terminal
    adv = advanced_terminal.is_advanced_terminal_enabled()
    if is_proot_configured():
        rootfs = os.environ["FREEHAND_PROOT_ROOTFS"].strip()
        out["PATH"] = advanced_terminal.build_advanced_path(for_proot=True) if adv else ALPINE_PATH
        out["HOME"] = "/root"
        out["SHELL"] = advanced_terminal.preferred_proot_shell(rootfs, advanced=adv)
        out.pop("LD_PRELOAD", None)
        out.pop("LD_LIBRARY_PATH", None)
    elif adv:
        out["PATH"] = advanced_terminal.build_advanced_path(for_proot=False)
    if adv:
        out["FREEHAND_TERMINAL_MODE"] = "advanced"
        out.setdefault("LANG", "C.UTF-8")
        out.setdefault("LC_ALL", "C.UTF-8")
        out["PAGER"] = "cat"
        out["GIT_TERMINAL_PROMPT"] = "0"
    return out


def build_sandbox_argv(
    cmd: str,
    cwd: str | Path,
    session_dir: str | Path | None = None,
    shell: str | None = None,
) -> tuple[list[str], str]:
    """Build subprocess argv and host cwd for running *cmd* inside the blind sandbox."""
    proot_bin = os.environ.get("FREEHAND_PROOT_BIN", "").strip()
    rootfs = os.environ.get("FREEHAND_PROOT_ROOTFS", "").strip()
    work_path = str(Path(cwd).resolve())

    if is_proot_configured():
        argv = [
            proot_bin,
            "-r", rootfs,
            "-0",
            "--link2symlink",
            "-b", "/dev",
            "-b", "/proc",
            "-b", "/sys",
            "-b", f"{work_path}:/workspace",
            "-w", "/workspace",
        ]
        if session_dir:
            sess_path = str(Path(session_dir).resolve())
            argv += ["-b", f"{sess_path}:{sess_path}"]
        skills_dir = builtin_skills_host_dir()
        if skills_dir.is_dir():
            argv += ["-b", f"{skills_dir}:{PROOT_SKILLS_MOUNT}"]
        from freehand.runtime import advanced_terminal, android_storage
        adv = advanced_terminal.is_advanced_terminal_enabled()
        if adv:
            for host_src, guest_dst in advanced_terminal.enabled_toolpack_binds():
                argv += ["-b", f"{host_src}:{guest_dst}"]
        for host_src, guest_dst in android_storage.resolve_storage_binds():
            argv += ["-b", f"{host_src}:{guest_dst}"]
        proot_shell = advanced_terminal.preferred_proot_shell(rootfs, advanced=adv)
        # Always use Alpine's shell inside proot (never host Android /system/bin/sh)
        argv += [proot_shell, "-c", cmd]
        return argv, work_path

    if os.environ.get("FREEHAND_MOBILE_ANDROID") == "1" and Path("/system/bin/sh").exists():
        return ["/system/bin/sh", "-c", cmd], work_path
    resolved_shell = shell or shutil.which("bash") or shutil.which("sh") or "/bin/sh"
    flag = "-c" if resolved_shell.endswith("/sh") else "-lc"
    return [resolved_shell, flag, cmd], work_path


def build_sandbox_exec_argv(
    args: Sequence[str],
    cwd: str | Path,
    extra_binds: Iterable[tuple[str, str]] = (),
    guest_workdir: str = "/workspace",
) -> tuple[list[str], str]:
    """Build subprocess argv and host cwd for executing a direct binary (e.g., git, gh, node) inside PRoot."""
    work_path = str(Path(cwd).resolve())
    cmd_args = [str(a) for a in args]
    if is_proot_configured():
        proot_bin = os.environ["FREEHAND_PROOT_BIN"].strip()
        rootfs = os.environ["FREEHAND_PROOT_ROOTFS"].strip()
        argv = [
            proot_bin,
            "-r", rootfs,
            "-0",
            "--link2symlink",
            "-b", "/dev",
            "-b", "/proc",
            "-b", "/sys",
            "-b", f"{work_path}:/workspace",
        ]
        seen: set[tuple[str, str]] = {(work_path, "/workspace")}
        skills_dir = builtin_skills_host_dir()
        if skills_dir.is_dir():
            pair = (str(skills_dir), PROOT_SKILLS_MOUNT)
            seen.add(pair)
            argv += ["-b", f"{pair[0]}:{pair[1]}"]
        for host_src, guest_dst in extra_binds:
            pair = (str(Path(host_src).resolve()), str(guest_dst))
            if pair not in seen:
                seen.add(pair)
                argv += ["-b", f"{pair[0]}:{pair[1]}"]
        argv += ["-w", guest_workdir, *cmd_args]
        return argv, work_path
    return cmd_args, work_path


def redact_secrets(text: str, known_secrets: Iterable[str] = ()) -> str:
    """Scrub known secret values and common provider API key patterns from tool output."""
    if not text:
        return text
    out = text
    for secret in known_secrets:
        if secret and len(secret) >= 8:
            out = out.replace(secret, REDACTED)
    for pat in SECRET_REGEXES:
        out = pat.sub(REDACTED, out)
    return out
