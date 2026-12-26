"""The installed version and the upgrade marker, through the real installer.

``install/lib/record.sh`` against the staged box of ``test_installer.py``: what
each way out of the installer leaves in ``/var/lib/runnerbox-update``.
"""

from __future__ import annotations

import configparser
import contextlib
import os
import signal
import subprocess
import time
from pathlib import Path

import pytest

from runnerbox import update_state
from test_installer import Box, step_lines

REPO = Path(__file__).resolve().parents[1]
SYSTEMD = REPO / "install/systemd"
FOLDER = "/var/lib/runnerbox-update"
UPDATER = "/opt/runnerbox/libexec/update-box"
FLAG = "/run/runnerbox/drain"
OLD_MARKER = "STATE=failed\nFROM=1.0.0\nTO=1.0.9\nSTARTED=1700000000\nSTEP=users\n"


@pytest.fixture
def box(tmp_path) -> Box:
    """A box with version 1.0.0, and version 1.1.0 ready to run."""
    box = Box(tmp_path)
    (box.release / "VERSION").write_text("1.0.0\n")
    proc = box.install()
    assert proc.returncode == 0, proc.stderr
    (box.release / "VERSION").write_text("1.1.0\n")
    with (box.release / "install/updater/update-box").open("a") as updater:
        updater.write("# next release\n")
    return box


def record(box: Box, name: str) -> dict[str, str] | None:
    path = box.path(f"{FOLDER}/{name}")
    if not path.exists():
        return None
    return dict(line.split("=", 1) for line in path.read_text().splitlines())


def version(box: Box) -> str:
    return box.read(f"{FOLDER}/version")


def assert_failed_at(box: Box, step: str) -> None:
    """The marker, the record and the version after a failure that replaced files."""
    marker, last = record(box, "marker"), record(box, "last")
    assert (marker["STATE"], marker["STEP"]) == ("failed", step)
    assert (last["RESULT"], last["STEP"]) == ("failed", step)
    for found in (marker, last):
        assert (found["FROM"], found["TO"]) == ("1.0.0", "1.1.0")
        assert abs(time.time() - int(found["STARTED"])) < 120
    assert int(last["ENDED"]) >= int(last["STARTED"])
    assert version(box) == "1.0.0\n"
    # What the controller makes of it.
    read = update_state.read_marker(box.path(FOLDER))
    assert read.failed(time.time()) and read.step == step
    assert not box.path(FLAG).exists()


def signalled(box: Box, number: int, until: str) -> int:
    """Run the installer and send its whole process group a signal at a line."""
    box.write_config()
    proc = subprocess.Popen(
        ["bash", str(box.release / "install/install.sh"), "--config", str(box.config)],
        env={
            "PATH": f"{box.bin}:/usr/bin:/bin",
            "RB_ROOT": str(box.root),
            "MOCK_STATE": str(box.state),
        },
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    try:
        for line in proc.stdout:
            if until in line:
                break
        os.killpg(proc.pid, number)
        proc.communicate(timeout=20)
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
    return proc.returncode


# --- The first install -------------------------------------------------------------


def test_the_first_install_records_the_version_and_no_upgrade(box):
    assert version(box) == "1.0.0\n"
    assert record(box, "marker") is None
    assert record(box, "last") is None
    assert box.mode(FOLDER) == "750 root:runnerbox-admin"
    assert box.mode(f"{FOLDER}/version") == "644 root:root"
    assert box.mode(UPDATER) == "755 root:root"


def test_a_first_install_whose_doctor_fails_records_no_version(tmp_path):
    box = Box(tmp_path)
    box.doctor(1)
    assert box.install().returncode == 4
    assert [path.name for path in box.path(FOLDER).iterdir()] == []
    assert not box.path(UPDATER).exists()


@pytest.mark.parametrize("text", [None, "", "../../etc\n", "1.2\n"])
def test_a_release_without_a_proper_version_file_is_unreleased(tmp_path, text):
    box = Box(tmp_path)
    if text is not None:
        (box.release / "VERSION").write_text(text)
    assert box.install().returncode == 0
    assert version(box) == "unreleased\n"


# --- Every way out of an upgrade ----------------------------------------------------


def test_success_records_the_version_and_removes_the_marker(box):
    # What the steps in between saw.
    with (box.release / "install/lib/hardening.sh").open("a") as step:
        step.write(
            f'step_hardening() {{ cat "$RB_ROOT{FOLDER}/marker" >"$MOCK_STATE/seen"; return 0; }}\n'
        )
    proc = box.install()
    assert proc.returncode == 0, proc.stderr
    seen = (box.state / "seen").read_text().splitlines()
    assert seen[:3] == ["STATE=upgrading", "FROM=1.0.0", "TO=1.1.0"]
    assert version(box) == "1.1.0\n"
    assert record(box, "marker") is None
    last = record(box, "last")
    assert (last["RESULT"], last["FROM"], last["TO"]) == ("done", "1.0.0", "1.1.0")
    assert "# next release" in box.read(UPDATER)
    names = sorted(path.name for path in box.path(FOLDER).iterdir())
    assert names == ["last", "releases", "version"]  # no temporary file


def test_doctor_runs_with_a_fresh_marker(box):
    module = box.release / "controller/runnerbox/cmd_doctor.py"
    module.write_text(
        "import os, pathlib, time\n"
        "from runnerbox import update_state\n"
        "def main(argv):\n"
        f"    folder = pathlib.Path(os.environ['RB_ROOT'] + '{FOLDER}')\n"
        "    marker = update_state.read_marker(folder)\n"
        "    return 1 if marker is None or marker.failed(time.time()) else 0\n"
    )
    proc = box.install()
    assert proc.returncode == 0, proc.stderr
    assert record(box, "marker") is None


@pytest.mark.parametrize(
    ("fails", "step"),
    [
        ("^chown .*libexec/run-slot", "controller"),
        ("^systemctl daemon-reload", "units"),
        ("^systemctl restart runnerbox-slot@2", "units"),
    ],
)
def test_a_failed_step_leaves_a_failed_marker(box, fails, step):
    with (box.release / "install/systemd/runnerbox-controller.service").open("a") as unit:
        unit.write("# next release\n")
    with (box.release / "install/libexec/run-slot").open("a") as script:
        script.write("# next release\n")
    proc = box.install(MOCK_FAIL=fails)
    assert proc.returncode == 1
    assert_failed_at(box, step)
    assert "docs/operations.md#upgrade-failed" in proc.stderr
    assert "# next release" not in box.read(UPDATER)  # it is replaced last


def test_a_failed_doctor_leaves_a_failed_marker(box):
    box.doctor(1)
    assert box.install().returncode == 4
    assert_failed_at(box, "doctor")
    assert "# next release" not in box.read(UPDATER)


def test_a_failed_record_leaves_a_failed_marker(box):
    (box.release / "install/updater/update-box").unlink()
    assert box.install().returncode == 1
    assert_failed_at(box, "record")


@pytest.mark.parametrize("number", [signal.SIGHUP, signal.SIGTERM])
def test_a_signal_leaves_a_failed_marker(box, number):
    with (box.release / "install/lib/hardening.sh").open("a") as step:
        step.write("step_hardening() { say reached; sleep 30 >/dev/null 2>&1; }\n")
    assert signalled(box, number, "reached") == 128 + number
    assert_failed_at(box, "hardening")


def test_a_killed_installer_leaves_the_marker_which_ages_into_a_failure(box):
    with (box.release / "install/lib/hardening.sh").open("a") as step:
        step.write("step_hardening() { say reached; sleep 30 >/dev/null 2>&1; }\n")
    signalled(box, signal.SIGKILL, "reached")  # as a power cut
    marker = update_state.read_marker(box.path(FOLDER))
    assert (marker.state, marker.origin, marker.target) == ("upgrading", "1.0.0", "1.1.0")
    assert not marker.failed(time.time())
    assert marker.failed(time.time() + 1801)


@pytest.mark.parametrize("earlier", [None, OLD_MARKER])
def test_a_wait_that_runs_out_leaves_the_marker_as_it_was(box, earlier):
    if earlier:
        box.write(f"{FOLDER}/marker", earlier)
    box.write("/run/runnerbox/drop/1/jit", "x")
    box.values["DRAIN_WAIT_MINUTES"] = "0"
    assert box.install().returncode == 1
    marker = box.path(f"{FOLDER}/marker")
    assert (marker.read_text() if marker.exists() else None) == earlier
    last = record(box, "last")
    assert (last["RESULT"], last["STEP"]) == ("not-started", "upgrade_begin")
    assert version(box) == "1.0.0\n"


def test_a_signal_during_the_wait_leaves_no_marker(box):
    box.write("/run/runnerbox/drop/1/jit", "x")
    assert signalled(box, signal.SIGHUP, "waiting for slot 1") == 129
    assert record(box, "marker") is None
    assert record(box, "last")["RESULT"] == "not-started"


def test_a_failed_preflight_records_nothing(box):
    before = box.snapshot()
    assert box.install(MOCK_UID="1000").returncode == 3
    assert box.snapshot() == before


def test_a_dry_run_records_nothing(box):
    before = box.snapshot()
    proc = box.install("--dry-run")
    assert proc.returncode == 0
    assert "would mark the upgrade as under way" in proc.stdout
    assert "would record version 1.1.0" in proc.stdout
    assert box.snapshot() == before


def test_the_drain_ends_only_after_the_failure_is_marked(box):
    """No moment in between when the controller could hand out a job."""
    with (box.release / "install/lib/upgrade.sh").open("a") as step:
        step.write(
            f'step_upgrade_abort() {{ cp "$RB_ROOT{FOLDER}/marker" "$MOCK_STATE/seen";'
            ' drain_off; return "$(step_result)"; }\n'
        )
    assert box.install(MOCK_FAIL="^systemctl restart .*runnerbox-controller").returncode == 1
    assert "STATE=failed\n" in (box.state / "seen").read_text()


def test_running_the_installer_again_repairs_a_failed_upgrade(box):
    assert box.install(MOCK_FAIL="^systemctl restart runnerbox-slot@1").returncode == 1
    assert_failed_at(box, "units")
    proc = box.install()
    assert proc.returncode == 0, proc.stderr
    assert step_lines(proc)[-1] == "record changed"
    assert record(box, "marker") is None
    assert record(box, "last")["RESULT"] == "done"
    assert version(box) == "1.1.0\n"


# --- The units ----------------------------------------------------------------------


def unit(path: Path) -> configparser.SectionProxy:
    parser = configparser.ConfigParser(strict=False, interpolation=None, delimiters=("=",))
    parser.optionxform = str
    parser.read_string(path.read_text())
    return parser


@pytest.mark.parametrize("name", ["runnerbox-update.socket", "runnerbox-admin.socket"])
def test_only_the_admin_can_ask(box, name):
    socket = unit(SYSTEMD / name)["Socket"]
    assert socket["SocketMode"] == "0600"
    assert socket["ListenStream"].startswith("/run/")
    assert not socket["ListenStream"].startswith("/run/runnerbox/")  # the controller's
    assert (socket["Accept"], socket["MaxConnections"]) == ("yes", "1")
    drop_in = f"/etc/systemd/system/{name}.d/box.conf"
    assert unit(box.path(drop_in))["Socket"]["SocketUser"] == "boxadmin"
    assert box.mode(drop_in) == "644 root:root"


@pytest.mark.parametrize(
    ("name", "program"),
    [("update", UPDATER), ("admin", "/usr/local/bin/runnerbox admin-service")],
)
def test_each_socket_starts_one_fixed_program(name, program):
    service = unit(SYSTEMD / f"runnerbox-{name}@.service")["Service"]
    assert service["ExecStart"] == program
    assert (service["StandardInput"], service["StandardOutput"]) == ("socket", "journal")
    assert "User" not in service


# --- The kept release ----------------------------------------------------------------


def test_the_installed_release_is_kept_on_the_box(box):
    releases = box.path(f"{FOLDER}/releases")
    assert [p.name for p in releases.iterdir()] == ["1.0.0"]
    assert box.install().returncode == 0
    assert sorted(p.name for p in releases.iterdir()) == ["1.0.0", "1.1.0"]
    kept = releases / "1.1.0"
    assert sorted(p.name for p in kept.iterdir()) == ["VERSION", "controller", "install"]
    assert (kept / "VERSION").read_text() == "1.1.0\n"
    assert "# next release" in (kept / "install/updater/update-box").read_text()
    assert (kept / "install/install.sh").stat().st_mode & 0o100
    assert releases.stat().st_mode & 0o777 == 0o700


def test_a_changed_build_of_the_same_version_replaces_the_copy(box):
    assert box.install().returncode == 0
    (box.release / "install/new-file").write_text("x\n")
    left = box.path(f"{FOLDER}/releases/.partial.abc")
    left.mkdir()
    assert box.install().returncode == 0
    assert box.path(f"{FOLDER}/releases/1.1.0/install/new-file").exists()
    assert not left.exists()


def test_a_run_from_the_kept_copy_leaves_it_alone(box):
    assert box.install().returncode == 0
    box.release = box.path(f"{FOLDER}/releases/1.1.0")
    before = {str(p): p.stat().st_ino for p in box.release.rglob("*") if p.is_file()}
    assert box.install().returncode == 0
    after = {str(p): p.stat().st_ino for p in box.release.rglob("*") if p.is_file()}
    assert after == before


def test_a_build_without_a_version_is_not_kept(box):
    (box.release / "VERSION").unlink()
    assert box.install().returncode == 0
    assert [p.name for p in box.path(f"{FOLDER}/releases").iterdir()] == ["1.0.0"]


# --- The lock, handed down by the admin service ----------------------------------------


@pytest.mark.parametrize("fd", ["1", "99", "x", "-1"])
def test_a_lock_that_is_not_the_boxs_is_refused(box, fd):
    before = box.snapshot()
    proc = box.install(RB_LOCK_FD=fd)
    assert proc.returncode == 1
    assert "RB_LOCK_FD does not hold the lock" in proc.stderr
    assert box.snapshot() == before
