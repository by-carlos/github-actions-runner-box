"""The check entry point names what is missing before it runs anything."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("repo_check", REPO / "tools" / "check.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


@pytest.mark.parametrize("module", ["jwt", "cryptography"])
def test_a_missing_module_is_named_with_the_apt_command(module, monkeypatch, capsys):
    real = importlib.util.find_spec
    monkeypatch.setattr(check.shutil, "which", lambda tool: f"/usr/bin/{tool}")
    monkeypatch.setattr(
        check.importlib.util,
        "find_spec",
        lambda name, *args: None if name == module else real(name, *args),
    )
    # A missing module must stop the run: nothing may be started.
    monkeypatch.setattr(check, "run", lambda *args: pytest.fail("a check was run"))
    monkeypatch.setattr(check, "shell_files", lambda: [])

    assert check.full_check() == 1
    output = capsys.readouterr().out
    assert f"check: missing module: {module}" in output
    assert "apt install python3-jwt python3-cryptography" in output
