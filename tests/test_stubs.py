"""Every stub keeps its contract until the stage that owns it replaces it.

CLI subcommands exit 20, "not implemented". Every installer step is built.
"""

from __future__ import annotations

import importlib
import subprocess
from pathlib import Path

import pytest

from runnerbox import cli

REPO = Path(__file__).resolve().parents[1]
LIB = REPO / "install" / "lib"
INSTALL = REPO / "install" / "install.sh"
SAMPLE = REPO / "tests" / "box.env.sample"

# Every step is built: tested in test_installer.py, or in a test file of its own
# (test_hardening.py, test_node_exporter.py, test_upgrade.py).
BUILT_STEPS = {
    "preflight", "packages", "users", "runner", "controller", "hardening", "node_exporter", "units",
    "upgrade",
}  # fmt: skip


def test_every_step_file_is_listed():
    on_disk = {path.stem for path in LIB.glob("*.sh")} - {"config", "common"}
    assert on_disk == BUILT_STEPS


SUBCOMMAND_STUBS = {
    "doctor": "runnerbox.cmd_doctor",
    "status": "runnerbox.cmd_status",
}


@pytest.mark.parametrize("name", SUBCOMMAND_STUBS)
def test_subcommand_stub(name, capsys):
    module = importlib.import_module(SUBCOMMAND_STUBS[name])
    assert module.main([]) == 20
    assert cli.main([name]) == 20
    assert capsys.readouterr().err == f"{name}: not implemented\n" * 2


@pytest.mark.parametrize("name", SUBCOMMAND_STUBS)
def test_runnerbox_command_runs_each_subcommand(name):
    proc = subprocess.run(
        ["python3", "-m", "runnerbox", name],
        capture_output=True,
        text=True,
        cwd=REPO / "controller",
        check=False,
    )
    assert proc.returncode == 20
    assert proc.stderr == f"{name}: not implemented\n"


def test_cli_usage_errors(capsys):
    assert cli.main([]) == 2
    assert cli.main(["no-such-command"]) == 2
    assert cli.main(["--help"]) == 0
    assert "usage: runnerbox" in capsys.readouterr().out


def run_install(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(INSTALL), *args], capture_output=True, text=True, check=False
    )


def test_installer_dry_run_skips_no_step():
    # On this machine as it is, which need not pass preflight.
    proc = run_install("--config", str(SAMPLE), "--dry-run")
    assert proc.returncode == 0, proc.stderr
    assert "skipped (not implemented)" not in proc.stdout
    assert proc.stdout.endswith("install.sh: done (dry run, nothing changed)\n")


@pytest.mark.parametrize(
    "args",
    [[], ["--config"], ["--dry-run"], ["--bogus"], ["--config", "install/box.env.example"]],
    ids=["no-args", "config-without-file", "no-config", "unknown-arg", "placeholder-config"],
)
def test_installer_usage_and_config_errors_exit_2(args):
    args = [str(REPO / a) if a.endswith(".example") else a for a in args]
    assert run_install(*args).returncode == 2
