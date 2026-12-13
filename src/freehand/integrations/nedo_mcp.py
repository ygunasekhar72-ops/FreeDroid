"""Built-in stdio MCP server for FreeDroid NeDO Deformable Physics (Phase 6).

Exposes three MCP tools over standard JSON-RPC 2.0 stdio:
- `nedo_status`: reports on-device XPBD readiness + optional remote CUDA worker.
- `nedo_simulate_local`: runs multi-frame deformable cloth physics 100% on-device
  (no laptop or GPU required) and writes simulation.json + final_frame.glb.
- `nedo_submit_remote`: submits a zhojyu/nedo CUDA job to the configured remote
  worker URL (e.g. free Google Colab T4 GPU) and returns the job response.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from freehand.integrations import nedo_bridge
from freehand.tools import nedo_solver

PROTOCOL_VERSION = "2025-06-18"

TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "name": "nedo_status",
        "description": "Check on-device XPBD deformable physics readiness and optional remote CUDA GPU worker status.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "nedo_simulate_local",
        "description": "Run a 100% offline on-device XPBD cloth/flag/cape simulation and export Three.js JSON + binary GLB.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "preset": {"type": "string", "enum": ["cloth", "flag", "cape"], "default": "cloth"},
                "nx": {"type": "integer", "default": 10},
                "ny": {"type": "integer", "default": 10},
                "frames": {"type": "integer", "default": 16},
                "color": {"type": "string", "default": "#6366f1"},
                "output_dir": {"type": "string", "description": "Output directory inside workspace"},
            },
            "required": ["output_dir"],
        },
    },
    {
        "name": "nedo_submit_remote",
        "description": "Dispatch a full zhojyu/nedo CUDA inference job to the configured remote/Colab GPU worker.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "config": {"type": "string", "default": "examples/configs/two-layers.yaml"},
                "weights": {"type": "string", "default": "checkpoints/2026-12-05.pt"},
            },
        },
    },
]


def _handle_tool_call(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "nedo_status":
        return {"content": [{"type": "text", "text": json.dumps(nedo_bridge.nedo_status())}]}

    if name == "nedo_simulate_local":
        out_dir = str(args.get("output_dir") or "").strip()
        if not out_dir or ".." in Path(out_dir).parts:
            return {"isError": True, "content": [{"type": "text", "text": "Invalid output_dir."}]}
        sim = nedo_solver.simulate_cloth(
            preset=str(args.get("preset") or "cloth"),
            nx=int(args.get("nx") or 10),
            ny=int(args.get("ny") or 10),
            frames=int(args.get("frames") or 16),
        )
        res = nedo_solver.export_simulation(sim, out_dir, color=str(args.get("color") or "#6366f1"))
        return {"content": [{"type": "text", "text": json.dumps(res)}]}

    if name == "nedo_submit_remote":
        st = nedo_bridge.nedo_status()
        worker_url = st.get("remote_worker_url") or ""
        if not worker_url:
            return {
                "isError": True,
                "content": [{
                    "type": "text",
                    "text": (
                        "No remote GPU worker URL configured. Use `nedo_simulate_local` for instant "
                        "offline on-device cloth simulation, or configure a free Google Colab T4 GPU "
                        "worker URL in Settings -> Extensions."
                    ),
                }],
            }
        payload = json.dumps({
            "config": str(args.get("config") or "examples/configs/two-layers.yaml"),
            "weights": str(args.get("weights") or "checkpoints/2026-12-05.pt"),
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{worker_url}/infer",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30.0) as resp:
                body = resp.read().decode("utf-8", errors="replace")[:4000]
            return {"content": [{"type": "text", "text": body}]}
        except urllib.error.URLError as exc:
            return {"isError": True, "content": [{"type": "text", "text": f"Remote GPU worker unreachable: {exc}"}]}

    return {"isError": True, "content": [{"type": "text", "text": f"Unknown tool: {name}"}]}


def main() -> int:
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        mid = msg.get("id")
        method = msg.get("method", "")
        params = msg.get("params") or {}
        if method == "initialize":
            resp = {
                "jsonrpc": "2.0",
                "id": mid,
                "result": {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "freedroid-nedo", "version": "0.2.0"},
                },
            }
            print(json.dumps(resp), flush=True)
        elif method == "tools/list":
            print(json.dumps({"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS_SCHEMA}}), flush=True)
        elif method == "tools/call":
            result = _handle_tool_call(str(params.get("name") or ""), dict(params.get("arguments") or {}))
            print(json.dumps({"jsonrpc": "2.0", "id": mid, "result": result}), flush=True)
        elif mid is not None:
            print(json.dumps({"jsonrpc": "2.0", "id": mid, "result": {}}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
