"""Every stub keeps its contract until the stage that owns it replaces it.

Installer steps follow the step contract (install/lib/preflight.sh): with
DRY_RUN=1 and without, a stub returns 20 and prints "skipped: not
implemented". Slot scripts and CLI subcommands exit 20, "not implemented".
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

# Built steps are tested in test_installer.py, or in a test file of their own
# (test_hardening.py, test_node_exporter.py); a stage that builds one of the
# stubs below moves its name up.
BUILT_STEPS = {
    "preflight", "packages", "users", "runner", "controller", "hardening", "node_exporter", "units",
}  # fmt: skip
STEP_FUNCTIONS = {
    "upgrade": ["step_upgrade_begin", "step_upgrade_finish", "step_upgrade_abort"],
}
STUB_STEPS = [
    (step, function, dry_run)
    for step, functions in STEP_FUNCTIONS.items()
    for function in functions
    for dry_run in ("1", "0")
]


def test_every_step_file_is_listed():
    on_disk = {path.stem for path in LIB.glob("*.sh")} - {"config", "common"}
    assert on_disk == set(STEP_FUNCTIONS) | BUILT_STEPS


@pytest.mark.parametrize(("step", "function", "dry_run"), STUB_STEPS)
def test_installer_step_stub(step, function, dry_run):
    proc = subprocess.run(
        ["bash", "-c", 'set -euo pipefail; source "$1"; rc=0; "$2" || rc=$?; exit "$rc"', "d",
         str(LIB / f"{step}.sh"), function],
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin", "DRY_RUN": dry_run},
        check=False,
    )  # fmt: skip
    assert proc.returncode == 20
    assert proc.stdout == "skipped: not implemented\n"


@pytest.mark.parametrize("script", ["reset-slot", "run-slot"])
def test_slot_script_stub(script):
    path = REPO / "install" / "libexec" / script
    assert path.stat().st_mode & 0o111, f"{script} is not executable"
    proc = subprocess.run([str(path), "1"], capture_output=True, text=True, check=False)
    assert proc.returncode == 20
    assert proc.stderr == f"{script}: not implemented\n"


SUBCOMMAND_STUBS = {
    "doctor": "runnerbox.cmd_doctor",
    "status": "runnerbox.cmd_status",
    "runner-upgrade": "runnerbox.cmd_runner_upgrade",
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


def test_installer_dry_run_skips_every_stub_step():
    # On this machine as it is, which need not pass preflight.
    proc = run_install("--config", str(SAMPLE), "--dry-run")
    assert proc.returncode == 0, proc.stderr
    skipped = [line.split()[1] for line in proc.stdout.splitlines() if "[step]" in line
               and line.endswith("skipped (not implemented)")]  # fmt: skip
    assert skipped == [step for step in STEP_FUNCTIONS if step != "upgrade"]
    assert proc.stdout.endswith("install.sh: done (dry run, nothing changed)\n")


@pytest.mark.parametrize(
    "args",
    [[], ["--config"], ["--dry-run"], ["--bogus"], ["--config", "install/box.env.example"]],
    ids=["no-args", "config-without-file", "no-config", "unknown-arg", "placeholder-config"],
)
def test_installer_usage_and_config_errors_exit_2(args):
    args = [str(REPO / a) if a.endswith(".example") else a for a in args]
    assert run_install(*args).returncode == 2
