"""The admin's requests, answered as root: a changed setting and a full doctor.

The settings tests run the real installer on the staged box of
``test_installer.py``, from the copy of the release that box kept.
"""

from __future__ import annotations

import fcntl
import socket
import threading
import time
from pathlib import Path

import pytest

from runnerbox import admin_service, cmd_doctor, cmd_status, update_state
from runnerbox.box_settings import GIB, Capacity
from runnerbox.cmd_status import FAIL, Finding
from runnerbox.slots import DiskFree
from test_doctor import FakeBox
from test_installer import VALUES
from test_installer import Box as StagedBox

FOLDER = "/var/lib/runnerbox-update"
CONFIG = "/etc/runnerbox/box.env"
SECRET = VALUES["HEARTBEAT_URL"]
FREE = DiskFree(Path("/"), 40.0, 90.0)
ROOMY = Capacity(memory=8 * GIB, slot_disk=200 * GIB, slot_disk_free=FREE)


class Service:
    """The service working on an installed staged box."""

    def __init__(self, staged: StagedBox) -> None:
        self.staged, self.capacity = staged, ROOMY
        self.box = admin_service.Box(
            staged.root,
            {
                "PATH": f"{staged.bin}:/usr/sbin:/usr/bin:/sbin:/bin",
                "RB_ROOT": str(staged.root),
                "MOCK_STATE": str(staged.state),
            },
        )
        self.box.capacity = lambda: self.capacity
        self.failing: list[Finding] = []  # what doctor finds before the change
        self.box.failures = lambda values: self.failing

    def ask(self, line: str | bytes) -> tuple[int, str]:
        """What the service ends with, and what the asker is told."""
        (self.staged.state / "log").write_text("")
        ours, theirs = socket.socketpair()
        with ours:
            ours.sendall(line if isinstance(line, bytes) else line.encode())
            code = admin_service.serve(theirs, self.box)
            told = b""
            while data := ours.recv(4096):
                told += data
        return code, told.decode()

    def refusal(self, line: str | bytes) -> str:
        """Ask for what must be refused; nothing on the box may change. The reason."""
        before = self.staged.snapshot()
        code, told = self.ask(line)
        assert code == 1
        assert told.startswith("refused: ") and told.endswith("\n") and told.count("\n") == 1
        assert SECRET not in told
        assert self.staged.snapshot() == before
        assert self.staged.log == []
        return told.removeprefix("refused: ").rstrip("\n")

    def setting(self, key: str) -> str:
        lines = self.staged.read(CONFIG).splitlines()
        return next(line for line in lines if line.startswith(f"{key}=")).split("=", 1)[1]

    @property
    def change(self) -> update_state.Change:
        return update_state.read_change(self.staged.path(FOLDER))

    def give_up_on_slots_soon(self) -> None:
        """Wait a second instead of ten minutes for a slot that does not get ready."""
        script = self.releases / "1.0.0/install/lib/upgrade.sh"
        text = script.read_text()
        assert "RB_UNUSABLE_AFTER=600\n" in text
        script.write_text(text.replace("RB_UNUSABLE_AFTER=600\n", "RB_UNUSABLE_AFTER=1\n"))

    @property
    def releases(self) -> Path:
        return self.staged.path(f"{FOLDER}/releases")


@pytest.fixture
def service(tmp_path) -> Service:
    staged = StagedBox(tmp_path)
    (staged.release / "VERSION").write_text("1.0.0\n")
    proc = staged.install()
    assert proc.returncode == 0, proc.stderr
    return Service(staged)


# --- A changed setting ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("SLOTS", "3"),
        ("MAX_SLOTS_PER_REPO", "2"),
        ("SLOT_MEMORY_MAX", "3G"),
        ("POLL_INTERVAL", "60"),
        ("SLOT_FS_MIN_FREE_PERCENT", "20"),
    ],
)
def test_each_setting_is_changed_by_the_installer(service, key, value):
    before = service.staged.read(CONFIG).splitlines()
    assert service.ask(f"set {key}={value}\n") == (0, "accepted\n")
    after = service.staged.read(CONFIG).splitlines()
    assert [line for line in after if line not in before] == [f"{key}={value}"]
    assert len(after) == len(before)
    assert service.staged.mode(CONFIG) == "640 root:runnerbox"
    # The controller reads the new value: it was restarted after the file changed.
    restarts = [line for line in service.staged.log if "runnerbox-controller" in line]
    assert restarts[-1].startswith("systemctl restart ")
    change = service.change
    assert (change.key, change.origin, change.target) == (key, VALUES[key], value)
    assert change.result == "done" and change.ended >= change.started
    assert service.staged.read(f"{FOLDER}/version") == "1.0.0\n"
    assert not service.staged.path(f"{FOLDER}/marker").exists()
    assert sorted(p.name for p in service.staged.path(FOLDER).iterdir()) == [
        "last",
        "last-change",
        "releases",
        "version",
    ]


def test_more_slots_are_made_and_fewer_removed(service):
    staged = service.staged
    assert service.ask("set SLOTS=3\n")[0] == 0
    assert staged.account("rbslot3")
    assert "systemctl restart runnerbox-slot@3.service" in staged.log
    assert service.ask("set SLOTS=1\n")[0] == 0
    names = [line.split(":")[0] for line in staged.read("/etc/passwd").splitlines()]
    assert [name for name in names if name.startswith("rbslot")] == ["rbslot1"]
    assert "systemctl disable --now runnerbox-slot@3.service" in staged.log


def test_the_memory_cap_reaches_the_slots(service):
    assert service.ask("set SLOT_MEMORY_MAX=1536M\n")[0] == 0
    drop_in = service.staged.read("/etc/systemd/system/runnerbox-slot@.service.d/box.conf")
    assert "MemoryMax=1536M\n" in drop_in


def test_a_setting_the_config_does_not_have_is_added(service):
    text = service.staged.read(CONFIG).replace("POLL_INTERVAL=30\n", "")
    service.staged.path(CONFIG).write_text(text)
    assert service.ask("set POLL_INTERVAL=60\n")[0] == 0
    assert service.staged.read(CONFIG) == text + "POLL_INTERVAL=60\n"
    assert service.change.origin == ""


def test_the_config_keeps_everything_else():
    text = "# SLOTS=9\nSLOTS_MAX=4\nSLOTS=2\nMAX_SLOTS_PER_REPO=1"
    changed = admin_service.with_change(text, "SLOTS", "3")
    assert changed == "# SLOTS=9\nSLOTS_MAX=4\nSLOTS=3\nMAX_SLOTS_PER_REPO=1"
    added = admin_service.with_change(text, "POLL_INTERVAL", "60")
    assert added == text + "\nPOLL_INTERVAL=60\n"


def test_a_running_job_is_waited_for_and_never_cut_off(service):
    """The answer comes first; the change waits until the job's slot is reset."""
    staged = service.staged
    jit = staged.write("/run/runnerbox/drop/1/jit", "x")
    ready = staged.path("/run/runnerbox/state/1/ready")
    ready.unlink()
    ours, theirs = socket.socketpair()
    codes: list[int] = []
    thread = threading.Thread(target=lambda: codes.append(admin_service.serve(theirs, service.box)))
    with ours:
        ours.settimeout(60)
        ours.sendall(b"set SLOTS=3\n")
        thread.start()
        told = b""
        while data := ours.recv(100):
            told += data
    assert told == b"accepted\n"
    deadline = time.monotonic() + 60
    while not staged.path("/run/runnerbox/drain").exists():
        assert time.monotonic() < deadline
        time.sleep(0.05)
    time.sleep(1)
    assert codes == [] and service.setting("SLOTS") == "2"
    assert service.change.result == "under-way"
    assert not any("restart runnerbox-slot@" in line for line in staged.log)
    ready.touch()
    jit.unlink()
    thread.join(60)
    assert codes == [0] and service.setting("SLOTS") == "3"


def test_a_job_that_outlasts_the_wait_leaves_everything_as_it_was(service):
    staged = service.staged
    text = staged.read(CONFIG).replace("DRAIN_WAIT_MINUTES=30", "DRAIN_WAIT_MINUTES=0")
    staged.path(CONFIG).write_text(text)
    staged.write("/run/runnerbox/drop/1/jit", "x")
    assert service.ask("set SLOTS=3\n") == (1, "accepted\n")
    assert staged.read(CONFIG) == text
    assert service.change.result == "not-started"
    assert not staged.path(f"{FOLDER}/marker").exists()
    assert not staged.path("/run/runnerbox/drain").exists()
    assert "rbslot3" not in staged.read("/etc/passwd")


def test_no_other_installer_can_come_in_between(service, monkeypatch):
    """The lock is held from the first look at the box until the end, also while the
    old settings are put back."""
    seen = []

    def busy(place: str) -> None:
        with service.box.lock.open("a") as other:
            try:
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                seen.append(place)

    install = admin_service.install

    def watched(box, release, config_file, lock):
        busy(config_file.name)
        code = install(box, release, config_file, lock)
        busy(config_file.name)
        return code

    monkeypatch.setattr(admin_service, "install", watched)
    service.box.failures = lambda values: busy("look") or []
    service.give_up_on_slots_soon()
    service.box.environment["MOCK_FAIL"] = r"^systemctl restart runnerbox-slot@3"
    assert service.ask("set SLOTS=3\n") == (1, "accepted\n")
    assert service.change.result == "put-back"
    assert seen == ["look", "new.env", "new.env", "old.env", "old.env"]
    with service.box.lock.open("a") as other:  # and it is let go
        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)


def test_a_comment_may_hold_any_byte(service):
    path = service.staged.path(CONFIG)
    odd = b"# caf\xc3\xa9 \xff\x85 \xe2\x80\xa8 SLOTS=9\n"
    path.write_bytes(odd + path.read_bytes())
    assert service.ask("set POLL_INTERVAL=60\n") == (0, "accepted\n")
    assert path.read_bytes().startswith(odd)
    assert b"\nPOLL_INTERVAL=60\n" in path.read_bytes()


def test_a_failed_change_puts_the_old_settings_back(service):
    """Slot 3 does not come up: the box goes back to two slots and takes jobs."""
    before = service.staged.read(CONFIG)
    service.give_up_on_slots_soon()
    service.box.environment["MOCK_FAIL"] = r"^systemctl restart runnerbox-slot@3"
    assert service.ask("set SLOTS=3\n") == (1, "accepted\n")
    assert service.staged.read(CONFIG) == before
    assert service.change.result == "put-back"
    assert not service.staged.path(f"{FOLDER}/marker").exists()
    assert not service.staged.path("/run/runnerbox/drain").exists()
    assert "rbslot3" not in service.staged.read("/etc/passwd")
    assert not list(service.staged.path(FOLDER).glob("new-settings.*"))


def test_a_doctor_that_fails_with_the_new_setting_puts_the_old_one_back(service):
    module = service.releases / "1.0.0/controller/runnerbox/cmd_doctor.py"
    module.write_text(
        f"def main(argv):\n    return int('SLOTS=3' in open({str(service.box.config)!r}).read())\n"
    )
    assert service.ask("set SLOTS=3\n") == (1, "accepted\n")
    assert service.setting("SLOTS") == "2"
    assert service.change.result == "put-back"
    assert not service.staged.path(f"{FOLDER}/marker").exists()


def test_when_the_old_settings_fail_too_the_box_takes_no_job(service):
    before = service.staged.read(CONFIG)
    service.give_up_on_slots_soon()
    service.box.environment["MOCK_FAIL"] = r"^systemctl restart runnerbox-slot@1"
    assert service.ask("set SLOTS=3\n") == (1, "accepted\n")
    assert service.staged.read(CONFIG) == before
    assert service.change.result == "failed"
    marker = update_state.read_marker(service.staged.path(FOLDER))
    assert marker.failed(time.time()) and marker.step == "units"
    # And the next change waits for the repair.
    del service.box.environment["MOCK_FAIL"]
    assert "an upgrade is under way or has failed" in service.refusal("set SLOTS=3\n")


# --- Refusals: nothing on the box changes ---------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        "",
        "\n",
        "doctor",
        "doctor \n",
        "doctor --root-probes\n",
        "doctor\nset SLOTS=3\n",
        "set\n",
        "set SLOTS\n",
        "set  SLOTS=3\n",
        "set SLOTS=3",
        "set SLOTS=3\r\n",
        "set SLOTS=3 MAX_SLOTS_PER_REPO=2\n",
        "set SLOTS=$(reboot)\n",
        "set SLOTS=3;reboot\n",
        "set ../../etc/passwd=3\n",
        "set HEARTBEAT_URL=https://hc.example.invalid/other\n",
        "status\n",
        b"set SLOTS=\xff\n",
        "set SLOTS=" + "9" * 100 + "\n",
    ],
)
def test_a_request_of_another_form_is_refused(service, monkeypatch, line):
    monkeypatch.setattr(admin_service, "REQUEST_WITHIN", 0.2)
    reason = service.refusal(line)
    assert reason in (
        "the request is neither `doctor` nor `set KEY=VALUE`",
        "no complete request came in time",
    )


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ("REPO_ALLOWLIST=other", "only these can be set"),
        ("SLOTS_MAX=9", "only these can be set"),
        ("SLOTS=0", "whole number from 1"),
        ("SLOTS=5", "above SLOTS_MAX, which is 4"),
        ("MAX_SLOTS_PER_REPO=5", "above SLOTS_MAX, which is 4"),
        ("SLOT_MEMORY_MAX=100M", "at least 512M"),
        ("SLOT_MEMORY_MAX=9G", "more than the box's memory"),
        ("POLL_INTERVAL=1", "from 10 to 300"),
        ("SLOT_FS_MIN_FREE_PERCENT=99", "from 1 to 50"),
        ("SLOTS=2", "SLOTS is already 2"),
    ],
)
def test_a_change_outside_the_limits_is_refused(service, change, reason):
    assert reason in service.refusal(f"set {change}\n")


def test_a_slot_count_the_slot_disk_cannot_hold_is_refused(service):
    service.capacity = Capacity(memory=8 * GIB, slot_disk=30 * GIB)
    assert "the slot disk holds 30 GB" in service.refusal("set SLOTS=3\n")


def test_nothing_is_changed_beside_an_upgrade(service):
    with service.box.lock.open("a") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        assert "ask again later" in service.refusal("set SLOTS=3\n")
    service.staged.write(f"{FOLDER}/marker", "STATE=upgrading\n")
    assert "an upgrade is under way" in service.refusal("set SLOTS=3\n")


@pytest.mark.parametrize(
    ("change", "finding"),
    [
        ("POLL_INTERVAL=60", Finding(FAIL, "health", "slot-quarantined-long")),
        ("POLL_INTERVAL=60", Finding(FAIL, "health", "disk-low")),
        ("SLOTS=3", Finding(FAIL, "root probes", "gateway DNS: could not be made: stub")),
        ("SLOT_FS_MIN_FREE_PERCENT=5", Finding(FAIL, "IPv6", "must be off")),
    ],
)
def test_a_box_whose_doctor_fails_already_is_left_as_it_is(service, change, finding):
    """That doctor would fail with the old settings too, and the box would end with a
    marker and no jobs, over a change that had nothing to do with it."""
    service.failing = [finding]
    reason = service.refusal(f"set {change}\n")
    assert reason.startswith("`doctor` fails already")
    assert reason.endswith(f"{finding.name}: {finding.text}")
    service.failing = [finding, finding]
    assert service.refusal(f"set {change}\n").endswith(" (and 1 more)")


@pytest.mark.parametrize(
    ("change", "reason"),
    [("SLOTS=3", "queue-stuck"), ("SLOT_FS_MIN_FREE_PERCENT=5", "disk-low")],
)
def test_what_the_change_itself_puts_right_does_not_stop_it(service, change, reason):
    service.failing = [Finding(FAIL, "health", reason, "docs/operations.md#x")]
    assert service.ask(f"set {change}\n") == (0, "accepted\n")


def test_a_disk_without_inodes_is_not_put_right_by_less_free_space(service):
    service.capacity = Capacity(8 * GIB, 200 * GIB, DiskFree(Path("/"), 40.0, 2.0))
    service.failing = [Finding(FAIL, "health", "disk-low")]
    assert "disk-low" in service.refusal("set SLOT_FS_MIN_FREE_PERCENT=5\n")


def test_a_quarantined_slot_is_not_removed(service):
    """Lowering SLOTS and raising it again would clear the quarantine, which is root's."""
    marker = service.staged.write("/run/runnerbox/state/2/quarantined", "")
    assert "slot 2 is quarantined" in service.refusal("set SLOTS=1\n")
    assert service.ask("set SLOTS=3\n")[0] == 0
    assert marker.exists()


def test_a_drain_set_by_hand_is_not_ended(service):
    service.staged.write("/run/runnerbox/drain", "")
    assert "the box is draining" in service.refusal("set SLOTS=3\n")


def test_what_doctor_fails_now(service, tmp_path, monkeypatch):
    """The look itself: the root probes by the box's own command, the rest here."""
    fake = FakeBox(tmp_path / "sound")
    fake.status["health"]["failing"] = [{"reason": "disk-low"}]
    fake.write_status()
    monkeypatch.setattr(cmd_doctor, "Box", lambda root, config: fake)
    box = admin_service.Box(service.staged.root, service.box.environment)
    doctor(service, 'echo "ok   a: b"; echo "FAIL root probe x: reached"; exit 1')
    found = box.failures({"ADMIN_USER": "admin"})
    assert [(f.name, f.text) for f in found] == [
        ("root probes", "root probe x: reached"),
        ("health", "disk-low"),
    ]
    assert fake.tried == []  # no probe of its own, and no slot borrowed
    doctor(service, '[[ "$*" == "doctor --root-probes" ]]')
    assert [f.text for f in box.failures({})] == ["disk-low"]
    doctor(service, "exit 2")
    assert box.failures({})[0].text == "did not run"


def test_a_box_without_a_kept_release_is_refused(service):
    version = service.staged.path(f"{FOLDER}/version")
    for recorded in ("1.0.1", "../../../tmp", "unreleased"):
        version.write_text(f"{recorded}\n")
        assert "console" in service.refusal("set SLOTS=3\n")
    version.unlink()
    assert "no recorded version" in service.refusal("set SLOTS=3\n")


def test_a_kept_release_of_another_version_is_refused(service):
    (service.releases / "1.0.0/VERSION").write_text("0.9.0\n")
    assert "kept no copy of version 1.0.0" in service.refusal("set SLOTS=3\n")


def test_a_change_the_installer_does_not_accept_is_refused(service):
    """The config was edited by hand and never installed."""
    text = service.staged.read(CONFIG).replace("QUEUE_ALERT_MINUTES=15", "QUEUE_ALERT_MINUTES=x")
    service.staged.path(CONFIG).write_text(text)
    reason = service.refusal("set SLOTS=3\n")
    assert reason.startswith("the installer does not accept the change: config error: ")
    assert "QUEUE_ALERT_MINUTES" in reason


def test_a_failure_of_the_service_itself_tells_only_its_kind(service, monkeypatch):
    def broken(*args):
        raise RuntimeError(SECRET)

    monkeypatch.setattr(admin_service, "try_out", broken)
    ours, theirs = socket.socketpair()
    with ours:
        ours.sendall(b"set SLOTS=3\n")
        with pytest.raises(RuntimeError):
            admin_service.serve(theirs, service.box)
        assert ours.recv(4096) == b"refused: the service failed: RuntimeError\n"
    assert not list(service.staged.path(FOLDER).glob("new-settings.*"))


def test_what_a_killed_run_left_is_removed(service):
    left = service.staged.write(f"{FOLDER}/new-settings.abc/new.env", SECRET)
    assert service.ask("set POLL_INTERVAL=60\n")[0] == 0
    assert not left.parent.exists()


# --- The full doctor --------------------------------------------------------------------------


def doctor(service: Service, script: str) -> None:
    command = service.staged.path("/usr/local/bin/runnerbox")
    command.write_text(f"#!/bin/bash\n{script}\n")
    command.chmod(0o755)


@pytest.mark.parametrize("code", [0, 1])
def test_a_full_doctor_is_run_and_its_result_sent(service, code):
    doctor(service, f'echo "ran $*"; echo "to stderr" >&2; exit {code}')
    assert service.ask("doctor\n") == (0, f"ran doctor\nto stderr\nexit {code}\n")


def test_no_doctor_beside_an_upgrade(service):
    """It would borrow a slot the upgrade is about to restart."""
    doctor(service, "echo ran")
    with service.box.lock.open("a") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        assert "ask again later" in service.refusal("doctor\n")
    # After one that failed it is wanted: it says what is wrong.
    service.staged.write(f"{FOLDER}/marker", "STATE=failed\n")
    assert service.ask("doctor\n") == (0, "ran\nexit 0\n")


def test_a_line_of_doctor_cannot_steer_the_terminal(service):
    doctor(service, r"printf 'a\033[2Jb\n'")
    assert service.ask("doctor\n")[1] == "a?[2Jb\nexit 0\n"


def test_doctor_runs_to_its_end_when_the_asker_is_gone(service, tmp_path):
    """It gives back the slot it borrowed only then."""
    doctor(service, f'for i in {{1..200}}; do echo "$i"; done; : >"{tmp_path}/ended"')
    ours, theirs = socket.socketpair()
    ours.sendall(b"doctor\n")
    ours.close()
    assert admin_service.serve(theirs, service.box) == 0
    assert (tmp_path / "ended").exists()


# --- What status shows ------------------------------------------------------------------------


def test_status_shows_how_a_change_went(service):
    folder = service.staged.path(FOLDER)
    assert not any("last change" in line for line in cmd_status.update_lines(folder, time.time()))
    assert service.ask("set SLOTS=3\n")[0] == 0
    line = cmd_status.update_lines(folder, time.time())[-1]
    assert line.startswith("last change: SLOTS from 2 to 3, ") and line.endswith(" UTC, done")
    assert service.staged.mode(f"{FOLDER}/last-change").startswith("644 ")


@pytest.mark.parametrize(
    ("result", "said"),
    [
        ("under-way", "started 2027-01-15 08:00 UTC, not over yet or interrupted"),
        ("not-started", "2027-01-15 08:01 UTC, did not start, nothing was changed"),
        ("put-back", "2027-01-15 08:01 UTC, failed, the settings are back as they were"),
        ("failed", "2027-01-15 08:01 UTC, failed"),
    ],
)
def test_the_other_ends_of_a_change(tmp_path, result, said):
    change = update_state.Change("SLOTS", "", "3", 1_800_000_000, 1_800_000_060, result)
    update_state.write_change(tmp_path, change)
    assert update_state.read_change(tmp_path) == change
    line = cmd_status.update_lines(tmp_path, 1_800_000_100)[-1]
    assert line == f"last change: SLOTS from not set to 3, {said}"


def test_only_root_runs_the_service(monkeypatch, capsys):
    monkeypatch.setattr(admin_service.os, "geteuid", lambda: 1000)
    assert admin_service.main([]) == 2
    assert "only the box's own unit" in capsys.readouterr().err


def test_the_boxs_size_is_read(tmp_path):
    meminfo = tmp_path / "meminfo"
    meminfo.write_text("MemTotal:        4026532 kB\nMemFree:  1 kB\n")
    found = admin_service.capacity(tmp_path, meminfo)
    assert found.memory == 4026532 * 1024 and found.slot_disk > 0
    assert 0 <= found.slot_disk_free.free_percent <= 100
    assert admin_service.capacity(tmp_path / "gone", tmp_path / "gone") == Capacity(None, None)
