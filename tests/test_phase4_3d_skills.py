"""Phase 4 tests: Built-in 3D & Game Skills, skill override precedence, mesh3d GLB/OBJ generation & API."""
from __future__ import annotations

import json
import struct
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

from freehand import mobile_entry, session, toolpacks
from freehand.tools import mesh3d

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _validate_glb(path: Path) -> dict:
    raw = path.read_bytes()
    assert len(raw) >= 28
    magic, version, total_len = struct.unpack_from("<4sII", raw, 0)
    assert magic == b"glTF"
    assert version == 2
    assert total_len == len(raw)
    json_len, json_type = struct.unpack_from("<II", raw, 12)
    assert json_type == 0x4E4F534A
    doc = json.loads(raw[20:20 + json_len].decode("utf-8"))
    assert doc["asset"]["version"] == "2.0"
    assert len(doc["meshes"]) >= 1
    assert len(doc["accessors"]) >= 3
    return doc


def test_builtin_3d_skills_gated_by_flag_and_user_override(tmp_path: Path, monkeypatch):
    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    monkeypatch.setenv("FREEHAND_HOME", str(home))
    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(home / "toolpacks"))

    # Default Off -> zero built-in 3D skills injected
    names_off = {s["name"] for s in session.skills(ws)}
    assert "3d-world-builder" not in names_off
    assert "3d-game-engine" not in names_off
    assert "3d-procedural-modeling" not in names_off

    # Turn flag On -> all 3 built-in skills discovered & included in context_block
    mgr = toolpacks.ToolPackManager(home / "toolpacks")
    mgr.set_flag("skills_3d_game", True)
    names_on = {s["name"] for s in session.skills(ws)}
    assert {"3d-world-builder", "3d-game-engine", "3d-procedural-modeling"}.issubset(names_on)
    ctx = session.context_block(ws)
    assert "3d-world-builder" in ctx
    assert "3d-procedural-modeling" in ctx

    # User custom skill with same name MUST override built-in skill cleanly
    custom = home / "skills" / "3d-world-builder"
    custom.mkdir(parents=True)
    (custom / "SKILL.md").write_text(
        "---\nname: 3d-world-builder\ndescription: Custom user override\n---\n# Custom\n",
        encoding="utf-8",
    )
    by_name = {s["name"]: s for s in session.skills(ws)}
    assert by_name["3d-world-builder"]["description"] == "Custom user override"


def test_mesh3d_all_shapes_glb_and_obj_export(tmp_path: Path):
    for shape in ("box", "sphere", "cylinder", "cone", "torus", "lathe", "terrain"):
        m = mesh3d.build_shape(shape, color="#3b82f6", metallic=0.4, roughness=0.35, segments=16)
        assert len(m.positions) >= 8
        assert len(m.indices) >= 12
        assert len(m.normals) == len(m.positions)

        glb = tmp_path / f"{shape}.glb"
        info = mesh3d.export_glb([m], glb)
        assert info["triangles"] > 0
        doc = _validate_glb(glb)
        assert doc["meshes"][0]["name"] == shape

        obj = tmp_path / f"{shape}.obj"
        obj_info = mesh3d.export_obj([m], obj)
        assert obj_info["triangles"] == info["triangles"]
        txt = obj.read_text(encoding="utf-8")
        assert f"o {shape}" in txt and "v " in txt and "vn " in txt and "f " in txt


def test_mesh3d_cli_multipart_scene_glb(tmp_path: Path):
    scene_json = tmp_path / "pagoda.json"
    scene_json.write_text(json.dumps({
        "parts": [
            {"name": "base", "shape": "box", "scale": [2.0, 0.4, 2.0], "color": "#57534e"},
            {"name": "pillar", "shape": "cylinder", "position": [0, 0.9, 0], "scale": [0.4, 1.4, 0.4], "color": "#b91c1c"},
            {"name": "roof", "shape": "cone", "position": [0, 1.9, 0], "scale": [2.2, 0.9, 2.2], "color": "#1e293b"},
        ]
    }), encoding="utf-8")
    out_glb = tmp_path / "pagoda.glb"
    res = subprocess.run(
        [sys.executable, "-m", "freehand.tools.mesh3d", "--scene", str(scene_json), "--output", str(out_glb)],
        capture_output=True, text=True, check=True,
    )
    meta = json.loads(res.stdout)
    assert meta["meshes"] == 3
    doc = _validate_glb(out_glb)
    assert len(doc["meshes"]) == 3
    assert len(doc["materials"]) == 3


def test_http_api_builtin_skills_endpoint(tmp_path: Path, monkeypatch):
    from test_all_features import _MockVaultServer

    home = tmp_path / "home"
    ws = tmp_path / "ws"
    home.mkdir()
    ws.mkdir()
    monkeypatch.setenv("FREEHAND_HOME", str(home))
    monkeypatch.setenv("FREEHAND_TOOLPACKS_DIR", str(home / "toolpacks"))

    mobile_entry.stop_server()
    vault = _MockVaultServer(token="phase4-vault-tok")
    vault.start()
    try:
        full_url = mobile_entry.start_server(str(home), str(ws), vault.url, vault.token)
        parsed = urllib.parse.urlparse(full_url)
        token = urllib.parse.parse_qs(parsed.query)["token"][0]
        base = f"{parsed.scheme}://{parsed.netloc}"
        hdrs = {"Authorization": f"Bearer {token}"}

        with pytest.raises(urllib.error.HTTPError) as exc:
            _OPENER.open(urllib.request.Request(f"{base}/api/skills/builtin"))
        assert exc.value.code == 403

        with _OPENER.open(urllib.request.Request(f"{base}/api/skills/builtin", headers=hdrs)) as resp:
            d0 = json.loads(resp.read().decode("utf-8"))
            assert d0["enabled"] is False
            assert d0["skills"] == []

        req = urllib.request.Request(
            f"{base}/api/toolpacks/flag",
            data=json.dumps({"flag": "skills_3d_game", "enabled": True}).encode("utf-8"),
            headers={**hdrs, "Content-Type": "application/json"},
            method="POST",
        )
        with _OPENER.open(req) as resp:
            assert resp.status == 200

        with _OPENER.open(urllib.request.Request(f"{base}/api/skills/builtin", headers=hdrs)) as resp:
            d1 = json.loads(resp.read().decode("utf-8"))
            assert d1["enabled"] is True
            assert len(d1["skills"]) == 3
            assert "freehand.tools.mesh3d" in d1["tools"]
    finally:
        mobile_entry.stop_server()
        vault.stop()
