"""Tests for streaming binary & ZIP file upload (/api/upload) with zip-slip/symlink protection."""
from __future__ import annotations

import io
import json
import threading
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import pytest

from freehand import server


def _make_zip_bytes(entries: list[tuple[str, bytes, int | None]]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data, ext_attr in entries:
            info = zipfile.ZipInfo(name)
            if ext_attr is not None:
                info.external_attr = ext_attr
            zf.writestr(info, data)
    return buf.getvalue()


@pytest.fixture()
def live_server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("FREEHAND_HOME", str(tmp_path / "fh_home"))
    work = tmp_path / "workspace"
    work.mkdir()
    httpd, hub = server.make_server(work, port=0)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        yield base, hub.token, work
    finally:
        httpd.shutdown()
        httpd.server_close()


def _upload(base: str, token: str, name: str, data: bytes, *, with_token: bool = True) -> dict:
    url = f"{base}/api/upload?name={urllib.parse.quote(name)}"
    headers = {"Content-Type": "application/octet-stream"}
    if with_token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def test_zip_upload_saves_and_auto_extracts(live_server) -> None:
    base, token, work = live_server
    zbytes = _make_zip_bytes([
        ("SKILL.md", b"# Photorealism Skill Pack\n", None),
        ("shaders/pbr.glsl", b"void main() {}\n", None),
        ("__MACOSX/._SKILL.md", b"junk", None),
    ])
    res = _upload(base, token, "FreeDroid_Photorealism_Master_Skill_Pack.zip", zbytes)
    assert res["ok"] is True
    assert res["is_zip"] is True
    assert res["path"] == "uploads/FreeDroid_Photorealism_Master_Skill_Pack.zip"
    assert res["extracted_dir"] == "uploads/FreeDroid_Photorealism_Master_Skill_Pack"
    assert res["extracted_files"] == 2
    assert (work / "uploads" / "FreeDroid_Photorealism_Master_Skill_Pack.zip").is_file()
    assert (work / "uploads" / "FreeDroid_Photorealism_Master_Skill_Pack" / "SKILL.md").read_text() == "# Photorealism Skill Pack\n"
    assert (work / "uploads" / "FreeDroid_Photorealism_Master_Skill_Pack" / "shaders" / "pbr.glsl").is_file()
    assert not (work / "uploads" / "FreeDroid_Photorealism_Master_Skill_Pack" / "__MACOSX").exists()


def test_zip_slip_and_symlink_blocked(live_server) -> None:
    base, token, work = live_server
    # Zip-slip traversal
    evil_zip = _make_zip_bytes([("../../pwned.txt", b"bad", None)])
    res = _upload(base, token, "evil.zip", evil_zip)
    assert res["ok"] is True
    assert "extract_warning" in res
    assert "extracted_dir" not in res
    assert not (work / "pwned.txt").exists()
    assert not (work.parent / "pwned.txt").exists()

    # Symlink inside zip
    symlink_zip = _make_zip_bytes([("link.txt", b"/etc/passwd", (0o120777 << 16))])
    res2 = _upload(base, token, "symlink.zip", symlink_zip)
    assert res2["ok"] is True
    assert "extract_warning" in res2
    assert "symlink" in res2["extract_warning"].lower()


def test_non_zip_binary_upload_and_auth_check(live_server) -> None:
    base, token, work = live_server
    glb = b"glTF\x02\x00\x00\x00\x0c\x00\x00\x00"
    res = _upload(base, token, "hero_mesh.glb", glb)
    assert res["ok"] is True
    assert res["is_zip"] is False
    assert res["path"] == "uploads/hero_mesh.glb"
    assert (work / "uploads" / "hero_mesh.glb").read_bytes() == glb

    # Missing token must be rejected with 403
    with pytest.raises(urllib.error.HTTPError) as exc_info:
        _upload(base, token, "hero_mesh.glb", glb, with_token=False)
    assert exc_info.value.code == 403


def test_app_js_uses_binary_upload_endpoint() -> None:
    app_js = Path("src/freehand/web/app.js").read_text(encoding="utf-8")
    assert "Requires a local file path" not in app_js
    assert "/api/upload?" in app_js
    assert "Uploaded ZIP archive:" in app_js
