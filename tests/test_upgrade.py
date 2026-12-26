"""Upgrade, rollback, drain and shrinking through the real installer (plan stage S19).

The staged box and the stand-in commands are those of ``test_installer.py``. The
stand-in ``systemctl`` here also notes, with every call, whether the drain flag
was set and which release's controller was on disk: that is the order under test.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import threading
import time

import pytest

from test_installer import VERSION, Box, step_lines

FLAG = "/run/runnerbox/drain"
MARK = "# next release\n"
INIT = "/opt/runnerbox/controller/runnerbox/__init__.py"

# Runs ahead of the shared stand-in, which then does its usual part.
SYSTEMCTL = """#!/usr/bin/env bash
drain=off files=old
[[ ! -f $RB_ROOT/run/runnerbox/drain ]] || drain=on
! grep -q "next release" "$RB_ROOT{init}" 2>/dev/null || files=new
[[ $1 == is-enabled ]] || echo "drain=$drain files=$files systemctl $*" >>"$MOCK_STATE/trace"
exec "$(dirname "$0")/box/systemctl" "$@"
"""


@pytest.fixture
def box(tmp_path) -> Box:
    """An installed box, and a next release of the installer ready to run."""
    box = Box(tmp_path)
    proc = box.install()
    assert proc.returncode == 0, proc.stderr
    (box.bin / "box").mkdir()
    (box.bin / "systemctl").rename(box.bin / "box" / "systemctl")
    (box.bin / "systemctl").write_text(SYSTEMCTL.replace("{init}", INIT))
    (box.bin / "systemctl").chmod(0o755)
    with (box.release / "controller/runnerbox/__init__.py").open("a") as module:
        module.write(MARK)
    return box


def trace(box: Box) -> list[str]:
    path = box.state / "trace"
    return path.read_text().splitlines() if path.exists() else []


def jit(box: Box, slot: int):
    return box.write(f"/run/runnerbox/drop/{slot}/jit", "x")


def slot_users(box: Box) -> list[str]:
    names = [line.split(":")[0] for line in box.read("/etc/passwd").splitlines()]
    return [name for name in names if name.startswith("rbslot")]


# --- The order ----------------------------------------------------------------


def test_order_drain_wait_replace_restart_slot_by_slot_undrain(box):
    busy = jit(box, 2)
    seen = {}

    def job_ends():
        # Only once the installer is draining, and with the old files in place.
        while not box.path(FLAG).exists():
            time.sleep(0.05)
        time.sleep(0.5)
        seen["old files while busy"] = MARK not in box.read(INIT)
        busy.unlink()

    job = threading.Thread(target=job_ends)
    job.start()
    proc = box.install()
    job.join()
    print(proc.stdout, "\n".join(trace(box)), sep="\n")
    assert proc.returncode == 0, proc.stderr
    assert seen == {"old files while busy": True}
    assert trace(box) == [
        "drain=on files=old systemctl reset-failed runnerbox-controller.service",
        "drain=on files=old systemctl try-restart runnerbox-controller.service",
        "drain=on files=new systemctl reset-failed runnerbox-controller.service",
        "drain=on files=new systemctl restart runnerbox-admin.socket runnerbox-controller.service"
        " runnerbox-nft.service runnerbox-probe.timer runnerbox-update.socket",
        "drain=on files=new systemctl restart runnerbox-slot@1.service",
        "drain=on files=new systemctl restart runnerbox-slot@2.service",
    ]
    said = [line.strip() for line in proc.stdout.splitlines()]
    order = [
        "drain on: no new jobs",
        "waiting for slot 2",
        "every slot is idle",
        "installed the controller package in /opt/runnerbox/controller",
        "drain off",
    ]
    assert [line for line in said if line in order] == order
    assert not box.path(FLAG).exists()


def test_dry_run_of_an_upgrade_changes_nothing(box):
    jit(box, 1)
    before = box.snapshot()
    proc = box.install("--dry-run")
    assert proc.returncode == 0, proc.stderr
    assert "would set the drain flag" in proc.stdout
    assert box.snapshot() == before
    assert trace(box) == []


def test_flag_is_readable_and_a_planted_link_is_not_followed(box, tmp_path):
    target = tmp_path / "target"
    target.write_text("keep")
    box.path(FLAG).symlink_to(target)
    mode = tmp_path / "mode"
    with (box.release / "install/lib/hardening.sh").open("a") as step:
        step.write(f'step_hardening() {{ stat -c "%a %F" "$RB_ROOT{FLAG}" >"{mode}"; }}\n')
    assert box.install().returncode == 0
    assert mode.read_text() == "644 regular empty file\n"
    assert target.read_text() == "keep"
    assert not box.path(FLAG).is_symlink()


# --- Every way out ends the drain ---------------------------------------------


def test_busy_slot_times_out_and_the_drain_ends(box):
    jit(box, 1)
    box.values["DRAIN_WAIT_MINUTES"] = "0"
    proc = box.install()
    print(proc.stdout, proc.stderr)
    assert proc.returncode == 1
    assert "still busy after 0 min: slot 1; nothing was replaced" in proc.stderr
    assert step_lines(proc) == [
        "preflight ok",
        "upgrade_abort changed",
        "upgrade_begin fail (exit 1)",
    ]
    assert not box.path(FLAG).exists()
    assert MARK not in box.read(INIT)
    assert box.path("/run/runnerbox/drop/1/jit").exists()  # the job goes on


def test_failure_midway_ends_the_drain(box):
    proc = box.install(MOCK_FAIL="^systemctl restart .*runnerbox-controller")
    print(proc.stdout, proc.stderr)
    assert proc.returncode == 1
    assert "units fail (exit 1)" in step_lines(proc)
    assert "upgrade_abort changed" in step_lines(proc)
    assert trace(box)[-1].startswith("drain=on files=new systemctl restart runnerbox-admin.socket")
    assert not box.path(FLAG).exists()


def test_signal_during_the_wait_ends_the_drain(box):
    jit(box, 1)
    box.write_config()
    env = {"PATH": f"{box.bin}:/usr/bin:/bin", "RB_ROOT": str(box.root)}
    proc = subprocess.Popen(
        ["bash", str(box.release / "install/install.sh"), "--config", str(box.config)],
        env={**env, "MOCK_STATE": str(box.state)},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    for line in proc.stdout:
        if "waiting for slot 1" in line:
            break
    # To the whole process group, as a dropped terminal or Ctrl-C does. Bash acts
    # on a signal sent to the installer alone only once the running step has
    # ended. Not SIGINT: a background shell starts its jobs with it ignored.
    os.killpg(proc.pid, signal.SIGHUP)
    try:
        proc.communicate(timeout=20)
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
    assert proc.returncode == 129
    assert not box.path(FLAG).exists()


def test_controller_that_does_not_restart_does_not_stop_the_upgrade(box):
    proc = box.install(MOCK_FAIL="^systemctl try-restart")
    assert proc.returncode == 0, proc.stderr
    assert "the controller did not restart" in proc.stderr


def test_slot_that_does_not_come_back_fails_the_upgrade(box):
    proc = box.install(MOCK_FAIL="^systemctl restart runnerbox-slot@1")
    assert proc.returncode == 1
    assert "slot 1 did not come back" in proc.stderr
    assert not any("slot@2" in line for line in trace(box))
    assert not box.path(FLAG).exists()


def test_quarantined_slot_does_not_stop_the_upgrade(box):
    box.path("/run/runnerbox/state/1/ready").rename(box.path("/run/runnerbox/state/1/quarantined"))
    proc = box.install(MOCK_FAIL="^systemctl restart runnerbox-slot@1")
    assert proc.returncode == 0, proc.stderr
    assert "slot 1 is quarantined" in proc.stderr
    assert trace(box)[-1].endswith("restart runnerbox-slot@2.service")


# --- A slot whose reset is still running ------------------------------------------

# The waited-for slot's restart runs the real reset, as its unit does.
RESET_ON_RESTART = """#!/usr/bin/env bash
if [[ $* == "restart runnerbox-slot@2.service" ]]; then
	exec "$RB_ROOT/opt/runnerbox/libexec/reset-slot" 2
fi
exec "$(dirname "$0")/box/systemctl" "$@"
"""
# Stops the reset in its first search of the mounts: the slot's directories and
# its JIT file are gone by then, and the reset has yet to verify that.
SLOW_FIND = """#!/usr/bin/env bash
if [[ -n ${HOLD_RESET:-} && $* == *-uid* ]]; then
	until [[ -e $HOLD_RESET ]]; do /usr/bin/sleep 0.05; done
fi
exec /usr/bin/find "$@"
"""
# Notes every round of the upgrade's wait, and makes it short.
COUNTED_SLEEP = """#!/usr/bin/env bash
echo "$*" >>"$MOCK_STATE/sleeps"
exec /usr/bin/sleep 0.1
"""


def wait_for(condition, seconds: float = 30) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "waited in vain"
        time.sleep(0.02)


# Three slots instead of two: the runtime directories are then made again as well.
@pytest.mark.parametrize("slots", ["2", "3"])
def test_the_reset_after_the_awaited_job_is_waited_for_too(box, tmp_path, slots):
    stand_ins = {
        "systemctl": RESET_ON_RESTART,
        "find": SLOW_FIND,
        "sleep": COUNTED_SLEEP,
        "setpriv": "#!/bin/sh\n",
    }
    for name, body in stand_ins.items():
        (box.bin / name).write_text(body)
        (box.bin / name).chmod(0o755)
    box.write("/proc/1/status", "State:\tS (sleeping)\nUid:\t0\t0\t0\t0\n")
    sleeps, go_on = box.state / "sleeps", tmp_path / "go-on"
    home, xdg = box.path("/srv/runnerbox/slots/2"), box.path("/run/runnerbox/xdg/2")
    busy, upgrade_over, resets = jit(box, 2), threading.Event(), []
    box.values["SLOTS"] = slots

    def rounds() -> int:
        return len(sleeps.read_text().splitlines()) if sleeps.exists() else 0

    def job_ends():
        wait_for(rounds)
        reset = subprocess.Popen(
            [str(box.path("/opt/runnerbox/libexec/reset-slot")), "2"],
            env={
                "PATH": f"{box.bin}:/usr/bin:/bin",
                "RB_ROOT": str(box.root),
                "MOCK_STATE": str(box.state),
                "HOLD_RESET": str(go_on),
            },
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        try:
            wait_for(lambda: not busy.exists())
            # Two more rounds: at least one of them looked after the JIT file went.
            seen = rounds()
            wait_for(
                lambda: (
                    rounds() >= seen + 2 or home.exists() or xdg.exists() or upgrade_over.is_set()
                )
            )
        finally:
            go_on.touch()
            resets.append((reset.communicate(timeout=30)[0], reset.returncode))

    job = threading.Thread(target=job_ends)
    job.start()
    proc = box.install()
    upgrade_over.set()
    job.join()
    print(proc.stdout, proc.stderr, resets, sep="\n")
    assert resets == [("reset-slot: slot 2: ready\n", 0)]
    assert proc.returncode == 0, proc.stderr
    states = {
        path.name: [marker.name for marker in path.iterdir()]
        for path in box.path("/run/runnerbox/state").iterdir()
    }
    assert states == {str(slot): ["ready"] for slot in range(1, int(slots) + 1)}


def test_a_reset_that_outlasts_the_wait_replaces_nothing(box):
    box.path("/run/runnerbox/state/1/ready").unlink()
    box.values["DRAIN_WAIT_MINUTES"] = "0"
    proc = box.install()
    assert proc.returncode == 1
    assert "still busy after 0 min: slot 1; nothing was replaced" in proc.stderr
    assert MARK not in box.read(INIT)
    assert not box.path(FLAG).exists()


def test_a_slot_that_never_gets_ready_does_not_block_its_repair(box):
    step = box.release / "install/lib/upgrade.sh"
    text = step.read_text()
    assert "RB_UNUSABLE_AFTER=600" in text
    step.write_text(text.replace("RB_UNUSABLE_AFTER=600", "RB_UNUSABLE_AFTER=0"))
    box.path("/run/runnerbox/state/1/ready").unlink()
    proc = box.install()
    assert proc.returncode == 0, proc.stderr
    assert "slot 1 holds no job but is not ready after 0 min" in proc.stderr
    assert box.path("/run/runnerbox/state/1/ready").exists()

    # A job is waited for, however long the slot has not been ready.
    box.path("/run/runnerbox/state/1/ready").unlink()
    jit(box, 1)
    box.values["DRAIN_WAIT_MINUTES"] = "0"
    assert box.install().returncode == 1


# --- Rollback -----------------------------------------------------------------


def test_rollback_keeps_both_runner_trees_usable(box):
    older = box.release.with_name("older")
    subprocess.run(["cp", "-r", str(box.release), str(older)], check=True)
    (older / "controller/runnerbox/__init__.py").write_text('"""The older release."""\n')
    box.pin("install/runner.pin", "2.301.0")
    link = box.path("/opt/runnerbox/runner/current")

    assert box.install().returncode == 0
    assert os.readlink(link) == "2.301.0"
    previous = box.path(f"/opt/runnerbox/runner/{VERSION}")
    assert (previous / "run.sh").read_text() == f"run.sh {VERSION}\n"
    assert os.access(previous / "run.sh", os.X_OK)

    (box.state / "trace").unlink()
    box.release = older
    proc = box.install()
    assert proc.returncode == 0, proc.stderr
    assert box.read(INIT) == '"""The older release."""\n'
    # The same path: drained first, slot by slot, drain off.
    assert [line.split()[0] for line in trace(box)] == ["drain=on"] * 6
    assert not box.path(FLAG).exists()
    # The newer box pin stays (plan D-9); runner-upgrade goes back to the older one.
    assert os.readlink(link) == "2.301.0"
    assert (previous / "run.sh").exists()


def test_a_retired_key_is_ignored_with_a_warning(box):
    reader = box.release / "install/lib/config.sh"
    text = reader.read_text()
    assert "RB_CONFIG_RETIRED_KEYS=()" in text
    text = text.replace("RB_CONFIG_RETIRED_KEYS=()", "RB_CONFIG_RETIRED_KEYS=(POLL_INTERVAL)")
    reader.write_text(text)
    proc = box.install()
    assert proc.returncode == 0, proc.stderr
    assert "POLL_INTERVAL is retired and ignored" in proc.stderr


# --- Changing the number of slots ----------------------------------------------


def test_shrinking_removes_the_surplus_slots(box):
    box.values["SLOTS"] = "3"
    assert box.install().returncode == 0
    assert slot_users(box) == ["rbslot1", "rbslot2", "rbslot3"]
    (box.state / "trace").unlink()

    box.values["SLOTS"] = "1"
    proc = box.install()
    print(proc.stdout, "\n".join(trace(box)), sep="\n")
    assert proc.returncode == 0, proc.stderr
    assert [line.split(" ", 2)[2] for line in trace(box)][-3:] == [
        "systemctl restart runnerbox-slot@1.service",
        "systemctl disable --now runnerbox-slot@2.service",
        "systemctl disable --now runnerbox-slot@3.service",
    ]
    assert trace(box)[-1].startswith("drain=on")
    assert slot_users(box) == ["rbslot1"]
    for name in ("/etc/subuid", "/etc/subgid"):
        assert box.read(name) == "rbslot1:1000000:65536\n"
    assert "rbslot2" not in box.read("/etc/group")
    runtime = [f"run/runnerbox/{name}" for name in ("state", "drop", "xdg")]
    for folder in ("srv/runnerbox/slots", *runtime):
        assert [path.name for path in box.path(folder).iterdir()] == ["1"], folder
    enabled = (box.state / "enabled").read_text().split()
    assert [unit for unit in enabled if "slot@" in unit] == ["runnerbox-slot@1.service"]
    assert not box.path(FLAG).exists()

    box.values["SLOTS"] = "2"  # and growing again makes the slot anew
    assert box.install().returncode == 0
    assert slot_users(box) == ["rbslot1", "rbslot2"]


def test_a_busy_surplus_slot_is_waited_for(box):
    jit(box, 2)
    box.values.update(SLOTS="1", DRAIN_WAIT_MINUTES="0")
    proc = box.install()
    assert proc.returncode == 1
    assert "slot 2" in proc.stderr
    assert slot_users(box) == ["rbslot1", "rbslot2"]


def test_a_failed_upgrade_removes_no_slot(box):
    box.values["SLOTS"] = "1"
    assert box.install(MOCK_FAIL="^systemctl daemon-reload|^systemctl restart").returncode == 1
    assert slot_users(box) == ["rbslot1", "rbslot2"]


def test_growing_beyond_the_maximum_names_the_fix(box):
    box.values["SLOTS"] = "5"
    before = box.snapshot()
    proc = box.install()
    assert proc.returncode == 2
    assert "SLOTS: is above SLOTS_MAX; size the box for more slots first (provisioner)" in (
        proc.stderr
    )
    assert box.snapshot() == before
    assert trace(box) == []


def test_a_second_signal_during_the_abort_still_ends_the_drain(box):
    # A closing terminal can signal the process group twice. Slow the abort down,
    # so that the second signal arrives while the flag is still there.
    with (box.release / "install/lib/upgrade.sh").open("a") as step:
        step.write(
            'step_upgrade_abort() { touch "$MOCK_STATE/aborting"; sleep 1;'
            ' drain_off; return "$(step_result)"; }\n'
        )
    jit(box, 1)
    box.write_config()
    env = {"PATH": f"{box.bin}:/usr/bin:/bin", "RB_ROOT": str(box.root)}
    proc = subprocess.Popen(
        ["bash", str(box.release / "install/install.sh"), "--config", str(box.config)],
        env={**env, "MOCK_STATE": str(box.state)},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    for line in proc.stdout:
        if "waiting for slot 1" in line:
            break
    os.killpg(proc.pid, signal.SIGHUP)
    deadline = time.monotonic() + 20
    while not (box.state / "aborting").exists():
        assert time.monotonic() < deadline, "the abort never started"
        time.sleep(0.02)
    os.killpg(proc.pid, signal.SIGHUP)
    os.killpg(proc.pid, signal.SIGTERM)
    try:
        out, _ = proc.communicate(timeout=20)
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
    assert proc.returncode == 129, out
    assert not box.path(FLAG).exists()
