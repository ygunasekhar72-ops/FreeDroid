"""MCP servers, reached from the command line: `freehand mcp tools <server>`, `freehand mcp call <server> <tool>`.

Freehand gives the model one tool, bash, and that does not change here. A session whose person has set up MCP
servers is told their names and these two commands in its first message; the model lists a server's tools when it
wants them and calls one like any other command. No tool schema is in the context until the model asks for it.

Servers are named under "mcp_servers" in ~/.freehand/config.json:

    {"mcp_servers": {"files": {"command": "npx", "args": ["-y", "some-mcp-server"], "env": {"TOKEN": "${MY_TOKEN}"}},
                     "docs":  {"url": "https://example.com/mcp", "headers": {"Authorization": "Bearer ${DOCS_TOKEN}"}}}}

A server with "command" is started for each call and spoken to over its standard input and output; one with "url" is
spoken to over HTTP (the streamable HTTP transport: a POST per message, answered as JSON or as an event stream).
`${NAME}` in env and headers is taken from the environment, so no secret has to be in the file. A repository cannot
add servers: like every setting, they are the person's own.

Standard library only. This client asks for tools and nothing else: a server's own requests (sampling, roots,
elicitation) are answered "not supported".
"""
from __future__ import annotations

import hashlib
import importlib
import json
import shlex
import os
import queue
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from pathlib import Path
from typing import Any

from freehand import __version__
from freehand.runtime import auth

PROTOCOL = "2025-06-18"
TIMEOUT_S = 120.0
DAEMON_IDLE_S = 300.0
_SAFE_EXT = re.compile(r"^[a-z0-9]{1,10}$")


class McpError(Exception):
    """What went wrong with a server, in words for whoever ran the command."""


def expand(value: Any) -> str:
    """`${NAME}` from the environment; a name that is not set becomes nothing."""
    return re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", lambda m: os.environ.get(m.group(1), ""), str(value))


def servers(settings: dict[str, Any]) -> dict[str, dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    try:
        from freehand.integrations import nedo_bridge
        merged.update(nedo_bridge.builtin_nedo_mcp_servers())
    except Exception:
        pass
    found = settings.get("mcp_servers")
    if isinstance(found, dict):
        for k, v in found.items():
            if isinstance(v, dict) and (v.get("command") or v.get("url")):
                clean = {sk: sv for sk, sv in v.items() if sk not in ("_inprocess", "_builtin")}
                merged[str(k)] = clean
    return merged


def describe(spec: dict[str, Any]) -> str:
    if spec.get("_inprocess"):
        return "built-in (on-device)"
    if spec.get("url"):
        return str(spec["url"])
    return " ".join([str(spec["command"]), *map(str, spec.get("args") or [])])


# ---- transports --------------------------------------------------------------------------------------------------- #
class Stdio:
    """A server started as a process: one JSON message per line, in and out."""

    def __init__(self, spec: dict[str, Any]) -> None:
        value = str if spec.get("_literal") else expand
        from freehand.runtime import mobile_sandbox as _ms
        env = {**_ms.scrub_sandbox_env(dict(os.environ)), **{str(k): value(v) for k, v in (spec.get("env") or {}).items()}}
        if not str(env.get("PATH") or "").strip():
            env["PATH"] = _ms.ALPINE_PATH
        cmd0 = str(spec["command"])
        if "app_process" in cmd0:
            cmd0 = "python3"
        argv = [cmd0, *map(str, spec.get("args") or [])]
        _mcp_cwd = spec.get("cwd") or None
        if _ms.is_proot_configured():
            from freehand.runtime import advanced_terminal as _at
            argv, _mcp_cwd = _ms.build_sandbox_exec_argv(
                argv, _mcp_cwd or Path.cwd(), extra_binds=_at.enabled_toolpack_binds()
            )
        try:
            self.proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                         env=env, cwd=_mcp_cwd)
        except OSError as exc:
            raise McpError(f"could not start `{' '.join(argv)}` ({exc.strerror or exc})") from None
        self.inbox: queue.Queue[Any] = queue.Queue()
        self.errors: deque[str] = deque(maxlen=40)
        self._broken = False
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._drain, daemon=True).start()

    def _read(self) -> None:
        assert self.proc.stdout is not None
        for raw in self.proc.stdout:
            line = raw.decode("utf-8", "replace").strip()
            if not line:
                continue
            try:
                message = json.loads(line)
                if isinstance(message, dict):
                    self.inbox.put(message)
                else:
                    self.errors.append(line)
            except ValueError:                       # a server that prints something else on stdout: not a message
                self.errors.append(line)
        self._broken = True
        self.inbox.put(None)

    def _drain(self) -> None:
        assert self.proc.stderr is not None
        for raw in self.proc.stderr:
            self.errors.append(raw.decode("utf-8", "replace").rstrip())

    def said(self) -> str:
        tail = "\n".join(self.errors).strip()
        return f"; it said:\n{tail[-2000:]}" if tail else ""

    def alive(self) -> bool:
        return self.proc.poll() is None and not self._broken

    def send(self, message: dict[str, Any]) -> None:
        assert self.proc.stdin is not None
        try:
            self.proc.stdin.write((json.dumps(message) + "\n").encode("utf-8"))
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError):
            self._broken = True
            raise McpError("the server stopped" + self.said()) from None

    def receive(self, timeout: float) -> dict[str, Any]:
        try:
            message = self.inbox.get(timeout=timeout)
        except queue.Empty:
            raise McpError(f"no answer from the server in {timeout:g} seconds" + self.said()) from None
        if message is None:
            self.inbox.put(None)
            try:
                self.proc.wait(min(timeout, 0.1))
            except subprocess.TimeoutExpired:
                raise McpError("the server closed its output before replying" + self.said()) from None
            raise McpError(f"the server stopped (exit status {self.proc.returncode})" + self.said())
        return message

    def close(self) -> None:
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
            self.proc.wait(3)
        except (OSError, subprocess.TimeoutExpired):
            self.proc.kill()


class Http:
    """A server at a URL: each message is a POST; its answer is one JSON message, or an event stream of them."""

    def __init__(self, spec: dict[str, Any]) -> None:
        self.url = str(spec["url"])
        value = str if spec.get("_literal") else expand
        self.headers = {str(k): value(v) for k, v in (spec.get("headers") or {}).items()}
        self.session: str | None = None
        self.version: str | None = None
        self.inbox: deque[dict[str, Any]] = deque()
        self.timeout = TIMEOUT_S

    def send(self, message: dict[str, Any]) -> None:
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                   "User-Agent": f"freehand/{__version__}", **self.headers}
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        if self.version:
            headers["MCP-Protocol-Version"] = self.version
        req = urllib.request.Request(self.url, data=json.dumps(message).encode("utf-8"), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                self.session = resp.headers.get("Mcp-Session-Id") or self.session
                kind = (resp.headers.get("Content-Type") or "").split(";")[0].strip()
                if kind == "text/event-stream":
                    data: list[str] = []
                    wanted = message.get("id") if "method" in message else None
                    for raw in resp:
                        line = raw.decode("utf-8", "replace").rstrip("\r\n")
                        if line.startswith("data:"):
                            data.append(line[5:].lstrip())
                        elif not line and data:
                            self._take("\n".join(data))
                            data = []
                            if wanted is not None and any(m.get("id") == wanted and "method" not in m
                                                         and ("result" in m or "error" in m) for m in self.inbox):
                                break
                    if data:
                        self._take("\n".join(data))
                else:
                    body = resp.read()
                    if body.strip():
                        self._take(body.decode("utf-8", "replace"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:500].strip()
            raise McpError(f"the server answered HTTP {exc.code}" + (f": {detail}" if detail else "")) from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise McpError(f"could not reach {self.url} ({getattr(exc, 'reason', exc)})") from None

    def _take(self, text: str) -> None:
        try:
            parsed = json.loads(text)
        except ValueError:
            return
        self.inbox.extend(m for m in (parsed if isinstance(parsed, list) else [parsed]) if isinstance(m, dict))

    def receive(self, timeout: float) -> dict[str, Any]:
        if not self.inbox:
            raise McpError("the server's answer did not hold the reply that was asked for")
        return self.inbox.popleft()

    def close(self) -> None:
        pass


class InProcess:
    """In-process JSON-RPC 2.0 transport for built-in Python MCP servers (zero subprocess/PRoot overhead)."""

    _ALLOWED_PREFIX = "freehand.integrations."

    def __init__(self, spec: dict[str, Any], *, workdir: str | None = None) -> None:
        mod_name = str(spec.get("_inprocess") or "")
        if not mod_name.startswith(self._ALLOWED_PREFIX):
            raise McpError(f"built-in MCP module not allowed: {mod_name!r}")
        try:
            self._module = importlib.import_module(mod_name)
        except Exception as exc:  # noqa: BLE001
            raise McpError(f"could not load built-in MCP server {mod_name}: {exc}") from None
        if not callable(getattr(self._module, "handle_request", None)):
            raise McpError(f"built-in MCP module {mod_name} has no handle_request()")
        self.workdir = workdir
        env = spec.get("env") if isinstance(spec.get("env"), dict) else {}
        self.toolpacks_root = str(env.get("FREEHAND_TOOLPACKS_DIR") or "") or None
        self.inbox: deque[dict[str, Any]] = deque()

    def alive(self) -> bool:
        return True

    def send(self, message: dict[str, Any]) -> None:
        try:
            resp = self._module.handle_request(
                message,
                workdir=self.workdir,
                toolpacks_root=self.toolpacks_root,
            )
        except Exception as exc:  # noqa: BLE001
            raise McpError(f"built-in server error: {exc}") from None
        if isinstance(resp, dict):
            self.inbox.append(resp)

    def receive(self, timeout: float) -> dict[str, Any]:
        if not self.inbox:
            raise McpError("the built-in server did not return a reply")
        return self.inbox.popleft()

    def close(self) -> None:
        self.inbox.clear()


# ---- client ------------------------------------------------------------------------------------------------------- #
class Client:
    def __init__(
        self,
        name: str,
        spec: dict[str, Any],
        timeout: float = TIMEOUT_S,
        *,
        workdir: str | None = None,
    ) -> None:
        self.name, self.timeout, self.n = name, timeout, 0
        if spec.get("_inprocess"):
            self.transport: Any = InProcess(spec, workdir=workdir)
        elif spec.get("url"):
            self.transport = Http(spec)
        else:
            self.transport = Stdio(spec)
        if isinstance(self.transport, Http):
            self.transport.timeout = timeout

    def __enter__(self) -> "Client":
        try:
            hello = self.request("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                                "clientInfo": {"name": "freehand", "version": __version__}})
            if isinstance(self.transport, Http):
                self.transport.version = str(hello.get("protocolVersion") or PROTOCOL)
            self.transport.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except BaseException:
            self.transport.close()
            raise
        return self

    def __exit__(self, *exc: Any) -> None:
        self.transport.close()

    def request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self.n += 1
        wanted = self.n
        self.transport.send({"jsonrpc": "2.0", "id": wanted, "method": method,
                             **({"params": params} if params else {})})
        while True:
            message = self.transport.receive(self.timeout)
            if "method" in message:                  # the server's own request or notification, not our answer
                if "id" in message:
                    reply = ({"result": {}} if message["method"] == "ping" else
                             {"error": {"code": -32601, "message": "not supported by this client"}})
                    self.transport.send({"jsonrpc": "2.0", "id": message["id"], **reply})
                continue
            if message.get("id") != wanted:
                continue
            if message.get("error"):
                err = message["error"]
                raise McpError(str(err.get("message") if isinstance(err, dict) else err))
            result = message.get("result")
            return result if isinstance(result, dict) else {}

    def tools(self) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        cursor = None
        cursors: set[str] = set()
        for _ in range(50):                          # pages; no real server has this many
            page = self.request("tools/list", {"cursor": cursor} if cursor else None)
            found += [t for t in page.get("tools") or [] if isinstance(t, dict) and t.get("name")]
            cursor = page.get("nextCursor")
            if not cursor:
                break
            if not isinstance(cursor, str) or cursor in cursors:
                raise McpError("the server returned an invalid or repeated tools/list cursor")
            cursors.add(cursor)
        else:
            raise McpError("the server's tool list exceeded 50 pages; the list is incomplete")
        return found

    def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return self.request("tools/call", {"name": tool, "arguments": arguments})


def _socket_path(name: str, spec: dict[str, Any]) -> Path:
    """Stable Unix socket path for a persistent stdio server (changes when its command, args or env change)."""
    sig = hashlib.sha256(json.dumps({
        "command": spec.get("command"), "args": spec.get("args") or [],
        "cwd": spec.get("cwd"), "env": {str(k): expand(v) for k, v in sorted((spec.get("env") or {}).items())},
    }, sort_keys=True).encode("utf-8")).hexdigest()[:12]
    root = auth.home() / "mcp"
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Unix socket paths are limited (~104 bytes on macOS), so keep the basename short.
    short = re.sub(r"[^A-Za-z0-9_.-]", "_", name)[:20]
    path = root / f"{short}-{sig}.sock"
    if len(os.fsencode(path)) > 96:
        path = Path(tempfile.gettempdir()) / f"fh-mcp-{os.getuid() if hasattr(os, 'getuid') else 0}-{sig}.sock"
    return path


def _sock_call(sock_path: Path, payload: dict[str, Any], timeout: float) -> dict[str, Any]:
    if isinstance(timeout, bool) or not (0 < timeout < float("inf")):
        raise McpError("timeout must be a positive finite number")
    body = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
    buf = bytearray()
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        try:
            s.connect(str(sock_path))
            s.sendall(body)
            s.shutdown(socket.SHUT_WR)
            while chunk := s.recv(65536):
                buf.extend(chunk)
        except TimeoutError:
            raise McpError(f"no answer from the server in {timeout:g} seconds") from None
        except OSError as exc:
            raise McpError(f"the persistent MCP proxy could not be reached ({exc.strerror or exc})") from None
    raw = buf.decode("utf-8", "replace").strip()
    if not raw:
        raise McpError("the persistent MCP proxy closed without answering")
    try:
        data = json.loads(raw)
    except ValueError:
        raise McpError("the persistent MCP proxy returned an invalid reply") from None
    if not isinstance(data, dict):
        raise McpError("the persistent MCP proxy returned an invalid reply")
    if data.get("error"):
        raise McpError(str(data["error"]))
    return data


def _client_alive(client: Client) -> bool:
    return client.transport.alive() if isinstance(client.transport, Stdio) else True


def _socket_id(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_dev, st.st_ino)


def _unlink_socket(path: Path, ident: tuple[int, int] | None) -> None:
    # Match device and inode so a dying daemon or racing client never removes a fresh daemon's socket.
    if ident is not None and _socket_id(path) == ident:
        path.unlink(missing_ok=True)


def serve_daemon(name: str, spec: dict[str, Any], idle_s: float = DAEMON_IDLE_S) -> int:
    """Keep one stdio MCP server alive behind a 0600 Unix domain socket until idle for *idle_s* seconds."""
    if not hasattr(socket, "AF_UNIX"):
        return 1
    sock_path = _socket_path(name, spec)
    sock_path.unlink(missing_ok=True)
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock_id: tuple[int, int] | None = None
    old_umask = os.umask(0o177)
    try:
        srv.bind(str(sock_path))
        sock_id = _socket_id(sock_path)
        os.chmod(sock_path, 0o600)
    finally:
        os.umask(old_umask)
    srv.listen(16)
    srv.settimeout(1.0)
    lock = threading.Lock()
    last_active = time.time()

    def _release_socket() -> None:
        try:
            srv.close()
        except OSError:
            pass
        _unlink_socket(sock_path, sock_id)

    try:
        with Client(name, {**spec, "persistent": False}) as client:
            while time.time() - last_active < idle_s and _client_alive(client):
                try:
                    conn, _ = srv.accept()
                except socket.timeout:
                    continue
                last_active = time.time()
                with conn:
                    conn.settimeout(TIMEOUT_S)
                    buf = b""
                    while not buf.endswith(b"\n"):
                        chunk = conn.recv(65536)
                        if not chunk:
                            break
                        buf += chunk
                    try:
                        req = json.loads(buf.decode("utf-8", "replace") or "{}")
                        op = req.get("op")
                        req_timeout = req.get("timeout")
                        with lock:
                            client.timeout = (float(req_timeout)
                                              if isinstance(req_timeout, (int, float))
                                              and not isinstance(req_timeout, bool)
                                              and 0 < req_timeout < float("inf")
                                              else TIMEOUT_S)
                            if op == "ping":
                                reply: dict[str, Any] = (
                                    {"ok": True} if _client_alive(client) else {"error": "the server stopped"}
                                )
                            elif op == "tools":
                                reply = {"tools": client.tools()}
                            elif op == "call":
                                reply = {"result": client.call(str(req.get("tool") or ""),
                                                               dict(req.get("arguments") or {}))}
                            elif op == "stop":
                                _release_socket()
                                conn.sendall(b'{"ok":true}\n')
                                break
                            else:
                                reply = {"error": f"unknown op {op!r}"}
                    except Exception as exc:  # noqa: BLE001
                        reply = {"error": str(exc) or exc.__class__.__name__}
                    dead = not _client_alive(client)
                    if dead:
                        # Release the path before replying so the next call starts a fresh daemon right away.
                        _release_socket()
                    try:
                        conn.sendall((json.dumps(reply, ensure_ascii=False) + "\n").encode("utf-8"))
                    except OSError:
                        pass
                    if dead:
                        break
                last_active = time.time()
    finally:
        _release_socket()
    return 0


class PersistentClient:
    """Talks to a persistent stdio MCP daemon (starting it on demand); same interface as Client."""

    def __init__(self, name: str, spec: dict[str, Any], timeout: float = TIMEOUT_S) -> None:
        self.name, self.spec, self.timeout = name, spec, timeout
        self.sock = _socket_path(name, spec)

    def _ensure(self) -> None:
        if self.sock.exists():
            sock_id = _socket_id(self.sock)
            try:
                _sock_call(self.sock, {"op": "ping"}, timeout=2.0)
                return
            except (OSError, McpError, ValueError):
                _unlink_socket(self.sock, sock_id)
        # The desktop app's bundled CLI is a frozen binary that takes Freehand's arguments, not Python's -m.
        prefix = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "freehand"]
        subprocess.Popen([*prefix, "mcp", "_daemon", self.name],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        deadline = time.time() + min(15.0, self.timeout)
        while time.time() < deadline:
            if self.sock.exists():
                try:
                    _sock_call(self.sock, {"op": "ping"}, timeout=2.0)
                    return
                except (OSError, McpError, ValueError):
                    pass
            time.sleep(0.05)
        raise McpError("the persistent server did not start in time")

    def __enter__(self) -> "PersistentClient":
        self._ensure()
        return self

    def __exit__(self, *exc: Any) -> None:
        pass

    def tools(self) -> list[dict[str, Any]]:
        return list(_sock_call(self.sock, {"op": "tools", "timeout": self.timeout}, self.timeout).get("tools") or [])

    def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        payload = {"op": "call", "tool": tool, "arguments": arguments, "timeout": self.timeout}
        return dict(_sock_call(self.sock, payload, self.timeout).get("result") or {})


def _is_android_embedded() -> bool:
    return os.environ.get("FREEHAND_MOBILE_ANDROID") == "1" or "app_process" in str(sys.executable or "")


def open_client(
    name: str,
    spec: dict[str, Any],
    timeout: float = TIMEOUT_S,
    *,
    workdir: str | None = None,
) -> Any:
    """Select InProcess, ACP Remote, PersistentClient, or fresh Client for *spec*."""
    if spec.get("_inprocess"):
        return Client(name, spec, timeout=timeout, workdir=workdir)
    if "_acp_socket" in spec:
        from freehand.acp_mcp import Remote
        return Remote(name, spec, timeout)
    if (
        spec.get("persistent")
        and not spec.get("url")
        and hasattr(socket, "AF_UNIX")
        and not _is_android_embedded()
    ):
        return PersistentClient(name, spec, timeout=timeout)
    return Client(name, spec, timeout=timeout, workdir=workdir)


def result_text(result: dict[str, Any], save_dir: Path | None = None) -> str:
    """A tool's result as text: its text parts, and for anything else (an image, a resource) where it was saved or
    what it is."""
    import base64
    out: list[str] = []
    for part in result.get("content") or []:
        if not isinstance(part, dict):
            continue
        kind = part.get("type")
        if kind == "text":
            out.append(str(part.get("text", "")))
        elif kind in ("image", "audio") and part.get("data"):
            mime = str(part.get("mimeType") or "application/octet-stream")
            subtype = mime.split("/", 1)[1] if "/" in mime else mime
            raw_ext = subtype.split("+", 1)[0].split(";", 1)[0].strip().lower()
            ext = raw_ext if _SAFE_EXT.fullmatch(raw_ext) else "bin"
            folder = save_dir or Path(tempfile.mkdtemp(prefix="freehand-mcp-"))
            path = folder / f"{kind}-{len(out) + 1}.{ext}"
            try:
                path.write_bytes(base64.b64decode(part["data"]))
                out.append(f"[{kind} ({mime}) saved to {path}]")
            except (OSError, ValueError) as exc:
                out.append(f"[{kind} ({mime}) could not be saved: {exc}]")
        elif kind == "resource" and isinstance(part.get("resource"), dict):
            res = part["resource"]
            out.append(str(res.get("text")) if res.get("text") is not None else f"[resource {res.get('uri')}]")
        elif kind == "resource_link":
            out.append(f"[resource {part.get('uri')}]")
        else:
            out.append(json.dumps(part, ensure_ascii=False))
    if not out and result.get("structuredContent") is not None:
        out.append(json.dumps(result["structuredContent"], ensure_ascii=False, indent=1))
    return "\n".join(out)


def note(names: list[str], command: str) -> str:
    """What a session's first message says about the servers: their names, and how bash reaches them."""
    return ("<mcp_servers>\nMCP servers the person has set up, reached from bash: "
            f"`{command} tools <server>` lists a server's tools, `{command} tools <server> <tool>` shows one with its "
            f"input schema, and `{command} call <server> <tool> '<JSON arguments>'` calls it.\n"
            + "\n".join(f"- {n}" for n in names) + "\n</mcp_servers>")


_SHELL_META = ("&&", "||", ";", "|", ">", "<", "`", "$(", "\n")


def _extract_mcp_tokens(cmd: str) -> list[str] | None:
    """If *cmd* is a clean single `freehand mcp ...` invocation, return the args after `mcp`."""
    raw = (cmd or "").strip()
    if not raw:
        return None
    # Allow harmless trailing `2>&1` redirection commonly appended by models
    cleaned = re.sub(r"\s+2>&1\s*$", "", raw)
    # Reject compound shell pipelines/chains so bash handles those normally
    try:
        tokens = shlex.split(cleaned)
    except ValueError:
        return None
    if not tokens:
        return None
    # Check for unquoted shell control operators outside quotes
    in_sq = False
    in_dq = False
    i = 0
    while i < len(cleaned):
        ch = cleaned[i]
        if ch == "'" and not in_dq:
            in_sq = not in_sq
        elif ch == '"' and not in_sq:
            in_dq = not in_dq
        elif ch == "\\" and not in_sq:
            i += 2
            continue
        elif not in_sq and not in_dq:
            for meta in _SHELL_META:
                if cleaned.startswith(meta, i):
                    return None
        i += 1

    # Match: `freehand mcp ...`
    if tokens[0] in ("freehand", "freedroid") and len(tokens) >= 2 and tokens[1] == "mcp":
        return tokens[2:]
    # Match: `<python|app_process64> -m freehand mcp ...`
    if len(tokens) >= 4 and tokens[1] == "-m" and tokens[2] == "freehand" and tokens[3] == "mcp":
        return tokens[4:]
    return None


def dispatch_cli_command(
    cmd: str,
    *,
    workdir: str | None = None,
    session_dir: Path | None = None,
    timeout: float = TIMEOUT_S,
) -> tuple[int, str] | None:
    """Execute `freehand mcp list|tools|call` directly in-process (essential on Android PRoot).

    Returns `(exit_code, output)` when *cmd* is a supported `freehand mcp` command,
    or `None` to fall back to normal shell execution.
    """
    args = _extract_mcp_tokens(cmd)
    if args is None:
        return None

    action = args[0] if args else "list"
    if action not in ("list", "tools", "call"):
        return None

    from freehand import session as _session
    settings = _session.read_settings()
    known = servers(settings)
    if session_dir is not None:
        try:
            from freehand import acp_mcp
            known = acp_mcp.servers(settings, Path(session_dir))
        except McpError as exc:
            return 1, f"{exc}\n"
        except Exception:
            pass

    if action == "list":
        if not known:
            return 0, (
                "No MCP servers. Add one in Settings -> MCP servers or with "
                "`freehand mcp add NAME -- COMMAND [ARGS...]`.\n"
            )
        lines = []
        for name, spec in known.items():
            tag = " (persistent)" if spec.get("persistent") else ""
            label = "ACP session server" if "_acp_socket" in spec else describe(spec)
            lines.append(f"{name}  {label}{tag}")
        return 0, "\n".join(lines) + "\n"

    rest = list(args[1:])
    as_json = False
    call_timeout = float(timeout)
    positional: list[str] = []
    idx = 0
    while idx < len(rest):
        tok = rest[idx]
        if tok == "--json":
            as_json = True
            idx += 1
        elif tok in ("--timeout", "-t") and idx + 1 < len(rest):
            try:
                call_timeout = max(1.0, float(rest[idx + 1]))
            except ValueError:
                return 2, f"Invalid timeout value: {rest[idx + 1]!r}\n"
            idx += 2
        elif tok.startswith("--timeout="):
            try:
                call_timeout = max(1.0, float(tok.split("=", 1)[1]))
            except ValueError:
                return 2, f"Invalid timeout value: {tok!r}\n"
            idx += 1
        else:
            positional.append(tok)
            idx += 1

    if not positional:
        return 2, f"Usage: freehand mcp {action} <server> ...\n"
    server_name = positional[0]
    spec = known.get(server_name)
    if spec is None:
        avail = f"; available: {', '.join(known)}." if known else "; none configured."
        return 2, f"No MCP server is called {server_name!r}{avail}\n"

    if action == "tools":
        wanted_tool = positional[1] if len(positional) >= 2 else None
        try:
            with open_client(server_name, spec, timeout=call_timeout, workdir=workdir) as client:
                found_tools = client.tools()
        except McpError as exc:
            return 1, f"{server_name}: {exc}\n"
        if as_json:
            return 0, json.dumps(found_tools, ensure_ascii=False, indent=1) + "\n"
        if wanted_tool:
            tool = next((t for t in found_tools if t.get("name") == wanted_tool), None)
            if tool is None:
                names_str = ", ".join(str(t.get("name") or "") for t in found_tools)
                return 1, f"{server_name} has no tool {wanted_tool!r}; it has: {names_str}.\n"
            desc = str(tool.get("description") or "").strip()
            schema = json.dumps(tool.get("inputSchema") or {}, ensure_ascii=False, indent=1)
            return 0, f"{tool['name']}\n{desc}\n\nInput schema:\n{schema}\n"
        if not found_tools:
            return 0, f"{server_name} offers no tools.\n"
        lines = []
        for t in found_tools:
            first = (str(t.get("description") or "").strip().splitlines() or [""])[0]
            lines.append(f"{t['name']}  {first[:160]}")
        return 0, "\n".join(lines) + "\n"

    # action == "call"
    if len(positional) < 2:
        return 2, "Usage: freehand mcp call <server> <tool> ['<JSON arguments>']\n"
    tool_name = positional[1]
    raw_args = positional[2] if len(positional) >= 3 else "{}"
    try:
        arguments = json.loads(raw_args or "{}")
    except ValueError as exc:
        return 2, f"The arguments are not valid JSON ({exc}).\n"
    if not isinstance(arguments, dict):
        return 2, 'The arguments must be a JSON object, e.g. \'{"path": "README.md"}\'.\n'
    try:
        with open_client(server_name, spec, timeout=call_timeout, workdir=workdir) as client:
            result = client.call(tool_name, arguments)
            out_text = result_text(result)
            rc = 1 if result.get("isError") else 0
            return rc, (out_text + "\n") if out_text and not out_text.endswith("\n") else out_text
    except McpError as exc:
        return 1, f"{server_name}: {exc}\n"
