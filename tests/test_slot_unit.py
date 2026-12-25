"""The slot's unit file: the hardening set, the firewall gate, restart pacing."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
UNIT = REPO / "install" / "systemd" / "runnerbox-slot@.service"
LIBEXEC = REPO / "install" / "libexec"

# What the isolation spike ran every probe under (design D4), and since issue #45
# the capped temporary directories and the hidden bus and journal.
HARDENING = {
    "User": ["rbslot%i"],
    "Group": ["rbslot%i"],
    "ProtectProc": ["invisible"],
    "PrivateIPC": ["yes"],
    "RemoveIPC": ["yes"],
    "TemporaryFileSystem": ["/dev/shm /run/lock"],
    "ProtectSystem": ["strict"],
    "ReadWritePaths": ["-/srv/runnerbox/slots/%i"],
    "BindPaths": [
        "-/srv/runnerbox/slots/%i/tmp:/tmp -/srv/runnerbox/slots/%i/var-tmp:/var/tmp",
        "-/srv/runnerbox/slots/%i/xdg:/run/runnerbox/xdg/%i",
    ],
    "InaccessiblePaths": ["-/run/dbus /run/systemd/journal"],
    "UMask": ["0077"],
    "Delegate": ["yes"],
}
BREAKS_ROOTLESS_DOCKER = {"ProcSubset", "NoNewPrivileges", "DynamicUser", "PrivateDevices"}
# systemd.exec(5): for a unit with User=, each of these implies NoNewPrivileges=.
IMPLIES_NO_NEW_PRIVILEGES = {
    "LockPersonality", "MemoryDenyWriteExecute", "PrivateDevices", "ProtectClock",
    "ProtectHostname", "ProtectKernelLogs", "ProtectKernelModules", "ProtectKernelTunables",
    "RestrictAddressFamilies", "RestrictNamespaces", "RestrictRealtime", "RestrictSUIDSGID",
    "SystemCallArchitectures", "SystemCallFilter", "SystemCallLog",
}  # fmt: skip


def parse(text: str) -> dict[str, dict[str, list[str]]]:
    sections: dict[str, dict[str, list[str]]] = {}
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            current = sections.setdefault(line.strip("[]"), {})
            continue
        key, value = line.split("=", 1)
        current.setdefault(key, []).append(value)
    return sections


@pytest.fixture(scope="module")
def unit():
    return parse(UNIT.read_text())


def seconds(value: str) -> int:
    number, suffix = re.fullmatch(r"(\d+)(s|min)?", value).groups()
    return int(number) * (60 if suffix == "min" else 1)


def test_sets_every_hardening_option_of_the_spike(unit):
    service = unit["Service"]
    assert {key: service.get(key) for key in HARDENING} == HARDENING


def test_temporary_directories_have_no_uncapped_fallback(unit):
    """systemd would make PrivateTmp='s directories on the root filesystem, which
    has no quota."""
    assert "PrivateTmp" not in unit["Service"]


def test_sets_none_that_breaks_rootless_docker(unit):
    assert not (BREAKS_ROOTLESS_DOCKER | IMPLIES_NO_NEW_PRIVILEGES) & set(unit["Service"])


def test_memory_cap_is_there_without_the_drop_in(unit):
    assert unit["Service"]["MemoryMax"] == ["2G"]
    assert unit["Service"]["OOMPolicy"] == ["continue"]


def test_restarts_for_ever_and_never_waits_long(unit):
    assert unit["Unit"]["StartLimitIntervalSec"] == ["0"]
    service = unit["Service"]
    assert service["Restart"] == ["always"]
    assert int(service["RestartSteps"][0]) > 0
    # Successful jobs count as restarts too: this is also a busy slot's pause.
    assert seconds(service["RestartSec"][0]) < seconds(service["RestartMaxDelaySec"][0]) <= 30


def test_runtime_limit_is_the_scripts_own_default(unit):
    proc = subprocess.run(
        [str(LIBEXEC / "run-slot"), "--print-runtime-max"],
        capture_output=True,
        text=True,
        check=True,
        env={"PATH": "/usr/bin:/bin"},
    )
    assert unit["Service"]["RuntimeMaxSec"] == [proc.stdout.strip()]


def test_needs_the_firewall_unit(unit):
    assert unit["Unit"]["Requires"] == ["runnerbox-nft.service"]
    assert "runnerbox-nft.service" in unit["Unit"]["After"][0].split()


def test_commands_and_their_order(unit):
    service = unit["Service"]
    assert service["ExecStartPre"] == [
        "+/opt/runnerbox/libexec/reset-slot --check-table %i",
        "+/usr/bin/nsenter --target 1 --mount -- /opt/runnerbox/libexec/reset-slot %i",
    ]
    assert service["ExecStart"] == ["/opt/runnerbox/libexec/run-slot %i"]
    # It would apply to the reset, which deletes and recreates the slot home.
    assert "WorkingDirectory" not in service
    for script in ("reset-slot", "run-slot"):
        assert os.access(LIBEXEC / script, os.X_OK)


def test_reset_runs_in_the_hosts_mount_namespace(unit):
    """A "+" command still gets ReadWritePaths= and TemporaryFileSystem= (systemd
    255, apply_mount_namespace). The slot's directories would be mount points,
    which cannot be deleted, and the host's /dev/shm and /run/lock out of sight.
    """
    reset = unit["Service"]["ExecStartPre"][-1]
    assert reset.startswith("+/usr/bin/nsenter --target 1 --mount -- ")


def test_a_missing_slot_directory_does_not_stop_the_reset(unit):
    """A reset killed halfway leaves them missing; without "-" no command starts."""
    paths = unit["Service"]["ReadWritePaths"][0].split()
    assert paths and all(path.startswith("-/") for path in paths)


@pytest.mark.parametrize(("table_loaded", "code"), [(False, 1), (True, 0)])
def test_first_start_command_fails_without_the_table(unit, tmp_path, table_loaded, code):
    """Runs the unit's own ExecStartPre= line, with nft answering for the table."""
    for kind in ("state", "drop"):
        (tmp_path / "root/run/runnerbox" / kind / "1").mkdir(parents=True)
    ready = tmp_path / "root/run/runnerbox/state/1/ready"
    ready.touch()
    nft = tmp_path / "nft"
    nft.write_text(f'#!/bin/sh\n[ "$*" = "list table inet runnerbox" ] && exit {code}\nexit 9\n')
    nft.chmod(0o755)
    command = unit["Service"]["ExecStartPre"][0].removeprefix("+").replace("%i", "1")
    program, *args = command.replace("/opt/runnerbox/libexec", str(LIBEXEC)).split()
    proc = subprocess.run(
        [program, *args],
        capture_output=True,
        text=True,
        check=False,
        env={"PATH": f"{tmp_path}:/usr/bin:/bin", "RB_ROOT": str(tmp_path / "root")},
    )
    assert proc.returncode == code, proc.stderr
    assert not ready.exists()
