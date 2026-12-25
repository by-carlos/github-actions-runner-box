"""No stub is left: every installer step and CLI subcommand is built."""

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
# (test_hardening.py, test_node_exporter.py, test_record.py, test_upgrade.py).
BUILT_STEPS = {
    "preflight", "packages", "users", "runner", "controller", "hardening", "node_exporter", "units",
    "record", "upgrade",
}  # fmt: skip


def test_every_step_file_is_listed():
    on_disk = {path.stem for path in LIB.glob("*.sh")} - {"config", "common"}
    assert on_disk == BUILT_STEPS


@pytest.mark.parametrize("name", cli.SUBCOMMANDS)
def test_every_subcommand_is_built(name):
    assert callable(importlib.import_module(cli.SUBCOMMANDS[name]).main)


def test_runnerbox_runs_as_a_module():
    proc = subprocess.run(
        ["python3", "-m", "runnerbox", "--help"],
        capture_output=True,
        text=True,
        cwd=REPO / "controller",
        check=False,
    )
    assert proc.returncode == 0
    assert proc.stdout.startswith("usage: runnerbox")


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
