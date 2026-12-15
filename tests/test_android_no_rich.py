"""Verify Android/Chaquopy runtime paths never import desktop-only packages (rich, prompt_toolkit, markdown_it)."""
from __future__ import annotations

import ast
import pathlib
import sys
from unittest import mock

import pytest


def test_no_freehand_ui_imports_in_server_modules():
    root = pathlib.Path(__file__).resolve().parents[1] / "src" / "freehand"
    server_modules = ["connections.py", "workbench.py", "export.py", "session.py", "server.py", "web_helpers.py"]
    for name in server_modules:
        tree = ast.parse((root / name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.module == "freehand.ui":
                    pytest.fail(f"{name}:{node.lineno} imports freehand.ui (breaks Android without rich)")
                if node.module == "freehand" and any(a.name == "ui" for a in node.names):
                    pytest.fail(f"{name}:{node.lineno} imports freehand.ui (breaks Android without rich)")


def test_connections_models_works_without_rich(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEHAND_HOME", str(tmp_path))
    monkeypatch.setitem(sys.modules, "rich", None)
    monkeypatch.setitem(sys.modules, "freehand.ui", None)

    from freehand import connections, web_helpers

    with mock.patch.object(connections, "picker_config", return_value={"provider": "openai-responses", "model": "gpt-test"}), \
         mock.patch.object(web_helpers, "list_models", return_value=["gpt-test", "gpt-other"]):
        res = connections.models({"id": "c1"}, tmp_path)
    assert res["models"] == ["gpt-test", "gpt-other"]
    assert res["current"] == "gpt-test"


def test_web_helpers_plan_services_and_export_fallback(monkeypatch):
    monkeypatch.setitem(sys.modules, "markdown_it", None)
    from freehand import export, web_helpers

    assert "ChatGPT plan" in web_helpers.PLAN_SERVICES
    assert "<pre>" in export._md("hello <world>")
    assert "&lt;world&gt;" in export._md("hello <world>")
