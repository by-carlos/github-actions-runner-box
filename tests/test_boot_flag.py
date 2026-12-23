"""Every boot starts with the outside-layer flag set (issue #46).

The installer's ``tmpfiles.d`` file sets it, the controller obeys it and only a
clean root probe run clears it; here the three real parts meet.
"""

from __future__ import annotations

import dataclasses
import os
import shutil
import subprocess

import pytest

import test_daemon
from runnerbox.daemon import BoxPaths
from runnerbox.probes import BLOCKED, REACHED
from test_daemon import key  # noqa: F401 (a fixture)
from test_doctor import CONTROL, FakeBox, doctor, restore_signals  # noqa: F401 (a fixture)
from test_installer import Box as InstallerBox

TMPFILES = "/etc/tmpfiles.d/runnerbox.conf"
FLAG = str(BoxPaths().outside_layer)


@pytest.fixture
def installed(tmp_path) -> InstallerBox:
    (tmp_path / "installer").mkdir()
    box = InstallerBox(tmp_path / "installer")
    proc = box.install()
    assert proc.returncode == 0, proc.stderr
    return box


def test_no_job_after_a_reboot_before_a_clean_probe_run(installed, tmp_path, key, capsys):  # noqa: F811
    probing = FakeBox(tmp_path / "box")
    probing.put(TMPFILES, installed.read(TMPFILES))
    subprocess.run(
        [str(installed.bin / "systemd-tmpfiles"), "--create", "--remove", "--boot", TMPFILES],
        env={**os.environ, "RB_ROOT": str(probing.root), "MOCK_STATE": str(installed.state)},
        check=True,
    )
    (tmp_path / "daemon").mkdir()
    b = test_daemon.Box(tmp_path / "daemon", key)
    try:
        b.daemon.paths = dataclasses.replace(b.paths, outside_layer=probing.flag)
        b.ready(1)
        b.queue()

        def minted() -> int:
            b.daemon.cycle()
            return len(b.mints())

        assert minted() == 0  # the first cycle after the boot
        probing.outcomes["root", CONTROL.name] = BLOCKED  # the router is not up yet
        assert doctor(probing, capsys, "--root-probes")[0] == 1
        assert minted() == 0
        probing.outcomes = {("root", "trusted target"): REACHED}
        assert doctor(probing, capsys, "--root-probes")[0] == 1
        assert minted() == 0
        probing.outcomes = {}
        assert doctor(probing, capsys, "--root-probes")[0] == 0
        assert minted() == 1
    finally:
        b.fake.stop()


def test_an_installer_run_does_not_set_the_flag(installed):
    assert not installed.path(FLAG).exists()
    assert not [line for line in installed.log if "--boot" in line]


@pytest.mark.skipif(not shutil.which("systemd-tmpfiles"), reason="needs systemd-tmpfiles")
def test_the_real_systemd_tmpfiles_sets_the_flag_at_boot_only(installed, tmp_path):
    (line,) = [line for line in installed.read(TMPFILES).splitlines() if FLAG in line]
    conf = tmp_path / "flag.conf"
    conf.write_text(line.replace(" root root ", " - - ") + "\n")  # no chown without root
    root = tmp_path / "root"
    (root / "run/runnerbox").mkdir(parents=True)
    flag = root / FLAG.lstrip("/")
    command = ["systemd-tmpfiles", f"--root={root}", "--create", str(conf)]
    subprocess.run(command, check=True)
    assert not flag.exists()
    subprocess.run([*command, "--boot"], check=True)
    assert flag.read_text() == "set at boot: no clean root probe run yet"
    assert flag.stat().st_mode & 0o777 == 0o644
