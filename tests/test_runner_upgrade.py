"""``runnerbox runner-upgrade`` on a staged box, without root (plan stage S19).

The box is installed by the real installer (see ``test_installer.py``). Every
fixture runner is a tarball whose ``bin/Runner.Listener`` is a small script, so
its first start really runs. The stand-in ``setpriv`` runs the command as the
caller and notes the state of the box at that moment.
"""

from __future__ import annotations

import hashlib
import io
import os
import shutil
import signal
import subprocess
import tarfile
import time

import pytest

from test_installer import REPO, VERSION, Box

NEW = "2.301.0"
FLAG = "/run/runnerbox/drain"
PIN = "/etc/runnerbox/runner.pin"
LINK = "/opt/runnerbox/runner/current"

SETPRIV = """#!/usr/bin/env bash
root=$(cd "$(dirname "$0")/../root" && pwd)
drain=off args=$*
[[ ! -f $root/run/runnerbox/drain ]] || drain=on
{
	echo "options=${args%% -- *}"
	echo "drain=$drain current=$(readlink "$root/opt/runnerbox/runner/current")"
	grep VERSION "$root/etc/runnerbox/runner.pin"
} >"$(dirname "$0")/../state/first-start"
while [[ $1 != -- ]]; do shift; done
shift
exec "$@"
"""
GOOD = '#!/bin/sh\nmkdir _diag || exit 9\n[ "$1" = --version ] && echo {version}\n'


def runner_tarball(box: Box, version: str, listener: str = GOOD) -> str:
    """Put a runner in the download folder; return its SHA-256."""
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as tar:
        for name, body in (("run.sh", "#!/bin/sh\n"), ("bin/Runner.Listener", listener)):
            content = body.replace("{version}", version).encode()
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(content), 0o775
            tar.addfile(info, io.BytesIO(content))
    name = f"actions-runner-linux-x64-{version}.tar.gz"
    (box.state / "downloads" / name).write_bytes(data.getvalue())
    return hashlib.sha256(data.getvalue()).hexdigest()


@pytest.fixture
def box(tmp_path) -> Box:
    box = Box(tmp_path)
    old = runner_tarball(box, VERSION)
    (box.release / "install/runner.pin").write_text(f"VERSION={VERSION}\nSHA256={old}\n")
    proc = box.install()
    assert proc.returncode == 0, proc.stderr
    (box.state / "log").write_text("")
    (box.bin / "setpriv").write_text(SETPRIV)
    (box.bin / "setpriv").chmod(0o755)
    return box


def start(box: Box, *args: str, **env: str) -> subprocess.Popen[str]:
    return subprocess.Popen(
        ["python3", "-m", "runnerbox", "runner-upgrade", *args],
        cwd=REPO / "controller",
        env={
            "PATH": f"{box.bin}:/usr/bin:/bin",
            "RB_ROOT": str(box.root),
            "MOCK_STATE": str(box.state),
            **env,
        },
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def upgrade(box: Box, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
    proc = start(box, *args, **env)
    out, err = proc.communicate(timeout=60)
    print(out, err, sep="\n")
    return subprocess.CompletedProcess(args, proc.returncode, out, err)


def current(box: Box) -> str:
    return os.readlink(box.path(LINK))


def assert_unchanged(box: Box, pin: str) -> None:
    assert current(box) == VERSION
    assert box.read(PIN) == pin
    assert not box.path(FLAG).exists()
    left = [p.name for p in box.path("/opt/runnerbox/runner").glob(".partial.*")]
    assert left == []


def test_good_runner_is_switched_to_and_then_pinned(box):
    release_pin = (box.release / "install/runner.pin").read_text()
    sha256 = runner_tarball(box, NEW)
    proc = upgrade(box, NEW, sha256)
    assert proc.returncode == 0, proc.stderr
    # At the first start: drained, switched, and the box pin still the old one.
    assert (box.state / "first-start").read_text().splitlines() == [
        "options=--reuid=65534 --regid=65534 --clear-groups --no-new-privs",
        f"drain=on current={NEW}",
        f"VERSION={VERSION}",
    ]
    assert proc.stdout.splitlines() == [
        f"runner {NEW} downloaded, SHA-256 verified",
        "drain on: no new jobs",
        "every slot is idle",
        f"runner {NEW} unpacked",
        f"current runner is {NEW}",
        f"runner {NEW} started",
        "drain off",
        f"runner {NEW} is installed and pinned",
        f"runner {VERSION} is kept for a rollback",
    ]
    assert current(box) == NEW
    assert box.read(PIN) == f"VERSION={NEW}\nSHA256={sha256}\n"
    assert box.path(PIN).stat().st_mode & 0o777 == 0o644
    assert box.path(f"/opt/runnerbox/runner/{VERSION}/run.sh").exists()
    tree = box.path(f"/opt/runnerbox/runner/{NEW}")
    for path in (tree, *tree.rglob("*")):
        assert not path.stat().st_mode & 0o222, f"{path} is writable"
    assert (box.release / "install/runner.pin").read_text() == release_pin
    assert "systemctl try-restart runnerbox-controller.service" in box.log
    assert not box.path(FLAG).exists()


def test_wrong_checksum_is_refused_before_the_drain(box):
    pin = box.read(PIN)
    runner_tarball(box, NEW)
    proc = upgrade(box, NEW, "0" * 64)
    assert proc.returncode == 1
    assert "does not match the SHA-256 given; nothing was changed" in proc.stderr
    assert "drain on" not in proc.stdout
    assert not box.path(f"/opt/runnerbox/runner/{NEW}").exists()
    assert_unchanged(box, pin)


@pytest.mark.parametrize(
    ("listener", "cause"),
    [
        ("#!/bin/sh\necho 'libicu is missing' >&2\nexit 131\n", "exit 131: libicu is missing"),
        ("#!/bin/sh\necho 1.0.0\n", "exit 0: 1.0.0"),
        ("#!/bin/sh\n", "exit 0: no output"),
    ],
    ids=["crash", "another-version", "silent"],
)
def test_runner_that_fails_its_first_start_is_switched_back(box, listener, cause):
    pin = box.read(PIN)
    proc = upgrade(box, NEW, runner_tarball(box, NEW, listener))
    assert proc.returncode == 1
    assert proc.stderr == (
        f"runner-upgrade: runner {NEW} failed its first start ({cause});"
        f" back on runner {VERSION}, box pin unchanged\n"
    )
    assert f"current={NEW}" in (box.state / "first-start").read_text()  # it was switched
    assert_unchanged(box, pin)


def test_busy_slot_times_out_and_the_drain_ends(box):
    pin = box.read(PIN)
    config = box.path("/etc/runnerbox/box.env")
    config.write_text(config.read_text().replace("DRAIN_WAIT_MINUTES=30", "DRAIN_WAIT_MINUTES=0"))
    box.write("/run/runnerbox/drop/2/jit", "x")
    proc = upgrade(box, NEW, runner_tarball(box, NEW))
    assert proc.returncode == 1
    assert "still busy after 0 min: slot 2" in proc.stderr
    assert_unchanged(box, pin)


def test_signal_during_the_wait_ends_the_drain(box):
    pin = box.read(PIN)
    box.write("/run/runnerbox/drop/2/jit", "x")
    proc = start(box, NEW, runner_tarball(box, NEW))
    for line in proc.stdout:
        if "waiting for slot 2" in line:
            break
    assert box.path(FLAG).exists()
    proc.send_signal(signal.SIGTERM)
    _, err = proc.communicate(timeout=20)
    assert proc.returncode == 1
    assert err == "runner-upgrade: stopped by SIGTERM\n"
    assert_unchanged(box, pin)


def test_waits_for_the_job_to_end(box):
    jit = box.write("/run/runnerbox/drop/2/jit", "x")
    proc = start(box, NEW, runner_tarball(box, NEW))
    for line in proc.stdout:
        if "waiting for slot 2" in line:
            break
    assert current(box) == VERSION
    jit.unlink()
    proc.communicate(timeout=30)
    assert proc.returncode == 0
    assert current(box) == NEW


def test_going_back_to_the_kept_tree(box):
    old_sha = box.read(PIN).split("SHA256=")[1].strip()
    assert upgrade(box, NEW, runner_tarball(box, NEW)).returncode == 0
    proc = upgrade(box, VERSION, old_sha)
    assert proc.returncode == 0, proc.stderr
    assert f"runner {VERSION} is already unpacked" in proc.stdout
    assert current(box) == VERSION
    assert box.read(PIN) == f"VERSION={VERSION}\nSHA256={old_sha}\n"
    assert box.path(f"/opt/runnerbox/runner/{NEW}/run.sh").exists()


def trees(box: Box) -> list[str]:
    """Every name beside the ``current`` link, hidden leftovers included."""
    return sorted(
        p.name for p in box.path("/opt/runnerbox/runner").iterdir() if p.name != "current"
    )


def test_only_the_current_tree_and_the_one_before_it_stay(box):
    old_sha = box.read(PIN).split("SHA256=")[1].strip()
    newer = "2.302.0"
    shas = {NEW: runner_tarball(box, NEW), newer: runner_tarball(box, newer), VERSION: old_sha}
    assert upgrade(box, NEW, shas[NEW]).returncode == 0
    assert trees(box) == [VERSION, NEW]
    proc = upgrade(box, newer, shas[newer])
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.splitlines()[-2:] == [
        f"runner {NEW} is kept for a rollback",
        f"old runner {VERSION} deleted",
    ]
    assert trees(box) == [NEW, newer]
    # Going back: "previous" is the version in use before, not the next lower one.
    assert upgrade(box, VERSION, shas[VERSION]).returncode == 0
    assert (current(box), trees(box)) == (VERSION, [VERSION, newer])
    assert upgrade(box, NEW, shas[NEW]).returncode == 0
    assert (current(box), trees(box)) == (NEW, [VERSION, NEW])


def test_a_failed_or_repeated_upgrade_deletes_no_tree(box):
    assert upgrade(box, NEW, runner_tarball(box, NEW)).returncode == 0
    pin = box.read(PIN)
    broken = runner_tarball(box, "2.303.0", "#!/bin/sh\nexit 1\n")
    assert upgrade(box, "2.303.0", broken).returncode == 1
    assert {VERSION, NEW} <= set(trees(box))
    before = trees(box)
    # The same version again, with its pin to repair: no switch, so no way back is lost.
    box.path(PIN).write_text(pin.replace(NEW, "2.200.0"))
    assert upgrade(box, NEW, runner_tarball(box, NEW)).returncode == 0
    assert trees(box) == before


def test_a_tree_that_cannot_be_deleted_does_not_fail_the_upgrade(box):
    assert upgrade(box, NEW, runner_tarball(box, NEW)).returncode == 0
    (box.bin / "rm").write_text("#!/bin/sh\necho 'rm: no' >&2\nexit 1\n")
    (box.bin / "rm").chmod(0o755)
    proc = upgrade(box, "2.302.0", runner_tarball(box, "2.302.0"))
    assert proc.returncode == 0, proc.stderr
    assert f"old runner {VERSION} was not deleted: rm failed: rm: no" in proc.stdout
    # Half gone, it no longer passes for a whole runner.
    assert trees(box) == [f".partial.{VERSION}", NEW, "2.302.0"]


def test_an_installer_run_that_switches_deletes_the_older_trees(box):
    assert upgrade(box, NEW, runner_tarball(box, NEW)).returncode == 0
    newer = "2.302.0"
    sha256 = runner_tarball(box, newer)
    (box.release / "install/runner.pin").write_text(f"VERSION={newer}\nSHA256={sha256}\n")
    dry = box.install("--dry-run")
    assert dry.returncode == 0, dry.stderr
    assert trees(box) == [VERSION, NEW]
    proc = box.install()
    assert proc.returncode == 0, proc.stderr
    assert f"old runner {VERSION} deleted" in proc.stdout
    assert (current(box), trees(box)) == (newer, [NEW, newer])
    proc = box.install()  # a re-run switches nothing and deletes nothing
    assert proc.returncode == 0, proc.stderr
    assert trees(box) == [NEW, newer]


def leave_partial(box: Box, version: str) -> None:
    """What a deletion that was stopped halfway leaves behind."""
    part = box.path(f"/opt/runnerbox/runner/.partial.{version}")
    part.mkdir()
    (part / "run.sh").write_text("")


def test_a_signal_during_the_deletion_stops_it_and_the_next_switch_finishes_it(box):
    assert upgrade(box, NEW, runner_tarball(box, NEW)).returncode == 0
    box.path("/opt/runnerbox/runner/2.302.9").mkdir()  # a second old one, for later
    began = box.state / "rm-began"
    (box.bin / "rm").write_text(f"#!/bin/sh\n: >'{began}'\nexec sleep 30\n")
    (box.bin / "rm").chmod(0o755)
    newer = "2.303.0"
    proc = start(box, newer, runner_tarball(box, newer))
    deadline = time.monotonic() + 30
    while not began.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    proc.send_signal(signal.SIGTERM)
    _, err = proc.communicate(timeout=20)
    assert proc.returncode == 1
    assert err == (
        f"runner-upgrade: stopped by SIGTERM; runner {newer} is installed and pinned,"
        " but old runners are left; the next change of version deletes them\n"
    )
    assert current(box) == newer
    assert not box.path(FLAG).exists()
    assert trees(box) == [f".partial.{VERSION}", NEW, "2.302.9", newer]
    (box.bin / "rm").unlink()
    # The leftover does not block its version from being deleted under its own name.
    box.path(f"/opt/runnerbox/runner/{VERSION}").mkdir()
    proc = upgrade(box, "2.304.0", runner_tarball(box, "2.304.0"))
    assert proc.returncode == 0, proc.stderr
    assert "not deleted" not in proc.stdout
    assert trees(box) == [newer, "2.304.0"]


def test_an_installer_run_that_switches_clears_a_stopped_deletion(box):
    assert upgrade(box, NEW, runner_tarball(box, NEW)).returncode == 0
    newer = "2.302.0"
    sha256 = runner_tarball(box, newer)
    # Already unpacked, so only the deletion can clear the leftover.
    box.path(f"/opt/runnerbox/runner/{newer}").mkdir()
    leave_partial(box, VERSION)
    (box.release / "install/runner.pin").write_text(f"VERSION={newer}\nSHA256={sha256}\n")
    before = trees(box)
    dry = box.install("--dry-run")
    assert dry.returncode == 0, dry.stderr
    assert trees(box) == before
    proc = box.install()
    assert proc.returncode == 0, proc.stderr
    assert (current(box), trees(box)) == (newer, [NEW, newer])


def test_an_installer_rerun_keeps_the_newer_box_pin(box):
    assert upgrade(box, NEW, runner_tarball(box, NEW)).returncode == 0
    pin = box.read(PIN)
    proc = box.install()
    assert proc.returncode == 0, proc.stderr
    assert f"keeping runner {NEW} from the box pin" in proc.stdout
    assert box.read(PIN) == pin
    assert current(box) == NEW


def test_the_installed_version_again_does_nothing(box):
    sha256 = box.read(PIN).split("SHA256=")[1].strip()
    proc = upgrade(box, VERSION, sha256)
    assert proc.returncode == 0
    assert "already installed and pinned" in proc.stdout
    assert box.log == []


@pytest.mark.parametrize(
    "args",
    [[], [NEW], ["2.301", "0" * 64], ["../2.301.0", "0" * 64], [NEW, "abc"]],
    ids=["none", "no-checksum", "short-version", "path", "short-checksum"],
)
def test_usage_errors_exit_2(box, args):
    before = box.snapshot()
    assert upgrade(box, *args).returncode == 2
    assert box.snapshot() == before


@pytest.mark.skipif(os.geteuid() == 0, reason="root may run it")
def test_needs_root(box):
    proc = upgrade(box, NEW, "0" * 64, RB_ROOT="")
    assert proc.returncode == 2
    assert proc.stderr == "runner-upgrade: run as root\n"


def test_the_start_limit_is_cleared_before_the_restart_and_a_failure_is_ignored(box):
    good = runner_tarball(box, NEW)
    proc = upgrade(box, NEW, good, MOCK_FAIL="^systemctl reset-failed")
    assert proc.returncode == 0, proc.stderr
    unit = "runnerbox-controller.service"
    calls = [line for line in box.log if unit in line]
    assert calls == [f"systemctl reset-failed {unit}", f"systemctl try-restart {unit}"]


# --- One upgrade at a time ----------------------------------------------------

REFUSAL = "another install.sh or runner-upgrade is running on this box"


def installer(box: Box) -> subprocess.Popen[str]:
    box.write_config()
    return subprocess.Popen(
        ["bash", str(box.release / "install/install.sh"), "--config", str(box.config)],
        env={
            "PATH": f"{box.bin}:/usr/bin:/bin",
            "RB_ROOT": str(box.root),
            "MOCK_STATE": str(box.state),
        },
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def wait_for(proc: subprocess.Popen[str], text: str) -> None:
    for line in proc.stdout:
        if text in line:
            return
    pytest.fail(f"never said {text!r}")


def test_runner_upgrade_refuses_while_the_installer_runs(box):
    box.values["DRAIN_WAIT_MINUTES"] = "1"  # a missing lock fails, not hangs
    box.write_config()
    shutil.copyfile(box.config, box.path("/etc/runnerbox/box.env"))
    sha256 = runner_tarball(box, NEW)
    jit = box.write("/run/runnerbox/drop/1/jit", "x")
    holder = installer(box)
    try:
        wait_for(holder, "waiting for slot 1")
        proc = upgrade(box, NEW, sha256)
        assert proc.returncode == 1
        assert proc.stdout == ""
        assert REFUSAL in proc.stderr
        assert box.path(FLAG).exists()  # the installer's drain goes on
        jit.unlink()
        out, _ = holder.communicate(timeout=30)
        assert holder.returncode == 0, out
    finally:
        holder.kill()
    assert upgrade(box, NEW, sha256).returncode == 0  # the lock went with it


def test_the_installer_refuses_while_runner_upgrade_runs(box):
    box.values["DRAIN_WAIT_MINUTES"] = "1"  # a missing lock fails, not hangs
    box.write_config()
    shutil.copyfile(box.config, box.path("/etc/runnerbox/box.env"))
    jit = box.write("/run/runnerbox/drop/2/jit", "x")
    holder = start(box, NEW, runner_tarball(box, NEW))
    try:
        wait_for(holder, "waiting for slot 2")
        (box.state / "log").write_text("")
        proc = box.install()
        assert proc.returncode == 1
        assert REFUSAL in proc.stderr
        assert box.log == []
        assert box.path(FLAG).exists()  # runner-upgrade's drain goes on
        dry = box.install("--dry-run")
        assert dry.returncode == 0, dry.stderr
        jit.unlink()
        holder.communicate(timeout=30)
        assert holder.returncode == 0
    finally:
        holder.kill()
    assert not box.path(FLAG).exists()
