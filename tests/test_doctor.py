"""``runnerbox doctor`` with stubbed probes and a staged root (stage S18).

No probe leaves this machine: the attempts are answered by ``FakeBox``, and the
few tests of the attempts themselves stay on the loopback. The real probes run
on the test VM.
"""

from __future__ import annotations

import configparser
import copy
import errno
import fcntl
import ipaddress
import json
import os
import re
import signal
import socket
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from runnerbox import cmd_doctor, dhcp_check, probes
from runnerbox.cmd_doctor import CONTROL, Box, Network, Report, Targets
from runnerbox.probes import BLOCKED, ERROR, REACHED, Probe, Result
from test_status import NOW, STATUS

REPO = Path(__file__).resolve().parents[1]
RUN_SLOT = REPO / "install/libexec/run-slot"
SYSTEMD = REPO / "install/systemd"
NET = Network("192.0.2.10", "192.0.2.1", "eth0")
TARGETS = Targets("192.0.2.20", 443, "198.51.100.1")
OUTSIDE = "docs/operations.md#outside-layer-open"
SECRET = "do-not-print-this-value"
ZEROS = "0" * 32
IPV6_OFF = f"{ZEROS} 00 {ZEROS} 00 {ZEROS} ffffffff 00000001 00000000 00200200      lo\n"


class FakeBox(Box):
    """A sound box: every negative probe is blocked, every control gets through."""

    def __init__(self, tmp: Path, euid: int = 0):
        self.now = NOW
        self.commands: list[list[str]] = []
        self.tried: list[tuple[str, Probe]] = []  # where, and what
        self.outcomes: dict[tuple[str, str], str] = {}  # (where, probe name) -> outcome
        self.answers: dict[str, tuple[int, str]] = {}  # command prefix -> exit code, output
        self.on_command = lambda command: None
        super().__init__(
            root=tmp / "root",
            config=tmp / "root/etc/runnerbox/box.env",
            euid=euid,
            run=self.fake_run,
            attempt=lambda probe: self.answer("root", probe),
            github_date=lambda: self.now - 1,
            owner=self.fake_owner,
            uname=lambda: SimpleNamespace(
                release="6.8.0-90-generic",
                version="#91-Ubuntu SMP PREEMPT_DYNAMIC Tue Dec  1 14:15:00 UTC 2026",
            ),
            clock=lambda: self.now,
            sleep=self.fake_sleep,
        )
        sample = (REPO / "tests/box.env.sample").read_text()
        self.put("/etc/runnerbox/box.env", sample).chmod(0o640)
        key = self.put("/etc/runnerbox/app-key.pem", SECRET)
        key.chmod(0o400)
        self.key_inode = key.stat().st_ino
        self.path("/etc/runnerbox").chmod(0o750)
        self.put(
            "/etc/passwd",
            "root:x:0:0::/root:/bin/bash\nadmin:x:1000:1000::/home/admin:/bin/bash\n"
            "rbslot1:x:991:981::/x:/x\nrbslot2:x:992:982::/x:/x\n",
        )
        self.put("/etc/group", "root:x:0:\nsudo:x:27:\nrunnerbox-admin:x:985:admin\n")
        self.put("/etc/ssh/sshd_config", "# AllowUsers nobody\nPermitRootLogin no\n")
        self.put("/etc/ssh/sshd_config.d/00-runnerbox.conf", "AllowUsers admin\n")
        self.put("/proc/net/if_inet6", "")
        self.put("/proc/net/ipv6_route", IPV6_OFF)
        self.status = copy.deepcopy(STATUS)
        self.write_status()
        for slot in (1, 2):
            self.put(f"/run/runnerbox/state/{slot}/ready", "")
            self.path(f"/run/runnerbox/drop/{slot}").mkdir(parents=True)

    def put(self, name: str, text: str) -> Path:
        path = self.path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def write_status(self) -> None:
        self.put("/run/runnerbox/status.json", json.dumps(self.status))

    def fake_owner(self, info: os.stat_result) -> str:
        return "runnerbox:runnerbox" if info.st_ino == self.key_inode else "root:runnerbox"

    def fake_sleep(self, seconds: float) -> None:
        """Time passes, and the controller finishes a cycle."""
        self.now += seconds
        self.status["written_at"] = self.status["heartbeat"]["at"] = self.now
        self.status["last_poll"]["at"] = self.now
        self.write_status()

    def answer(self, where: str, probe: Probe) -> Result:
        self.tried.append((where, probe))
        outcome = self.outcomes.get((where, probe.name), probe.expect)
        return Result(probe, outcome, "stub")

    def fake_run(self, command, env=None, timeout=30):
        self.commands.append(command)
        self.on_command(command)
        line = " ".join(command)
        for prefix, (code, text) in self.answers.items():
            if line.startswith(prefix):
                return subprocess.CompletedProcess(command, code, text, text)
        code, text = 0, ""
        if line == "ip -j -4 route show default":
            text = json.dumps([{"gateway": NET.gateway, "dev": NET.dev}])
        elif line == f"ip -j -4 route get {NET.gateway}":
            text = json.dumps([{"prefsrc": NET.address}])
        elif command[0] == "sshd":
            text = "permitrootlogin no\nallowusers admin\n"
            if not self.path("/run/sshd").is_dir():
                code, text = 255, "Missing privilege separation directory: /run/sshd\r\n"
        elif command[0] == "sudo":
            code, text = 1, "User admin is not allowed to run sudo on box."
        elif command[-1] == "--print-net-flags":
            real = ["bash", str(RUN_SLOT), command[-1]]
            return subprocess.run(real, capture_output=True, text=True, check=False)
        elif command[0] == "systemd-run":
            slot = re.search(r"slot(\d)\.service", line)[1]
            self.put(f"/run/runnerbox/xdg/{slot}/docker.sock", "")
            self.put(f"/run/runnerbox/xdg/{slot}/dockerd-rootless/child_pid", "4242\n")
        elif command[0] == "setpriv":
            where = "namespace" if "nsenter" in command else "slot"
            for number, fields in enumerate(json.loads(env["RB_PROBES"])):
                result = self.answer(where, Probe(**fields))
                text += probes.MARK + json.dumps([number, result.outcome, "stub"]) + "\n"
        return subprocess.CompletedProcess(command, code, text, text)

    def names(self, where: str) -> list[str]:
        return [probe.name for place, probe in self.tried if place == where]

    def hold(self, slot: int) -> Path:
        return self.path(f"/run/runnerbox/state/{slot}/hold")

    def held(self) -> bool:
        return any(self.hold(slot).exists() for slot in (1, 2))


@pytest.fixture
def box(tmp_path) -> FakeBox:
    return FakeBox(tmp_path)


@pytest.fixture(autouse=True)
def restore_signals():
    kept = {n: signal.getsignal(n) for n in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)}
    yield
    for number, handler in kept.items():
        signal.signal(number, handler)


def doctor(box: FakeBox, capsys, *args: str) -> tuple[int, str]:
    code = cmd_doctor.main(list(args), box)
    out = capsys.readouterr().out
    print(out)
    return code, out


# --- The whole run ----------------------------------------------------------------


def test_a_sound_box_passes_and_prints_every_probe(box, capsys):
    code, out = doctor(box, capsys)
    assert code == 0
    assert out.endswith("doctor: passed - 0 failed, 0 warning(s)\n")
    for name in box.names("root")[:-1]:
        assert f"ok   root probe {name}: " in out
    for name in box.names("slot"):
        assert f"ok   slot probe {name}: " in out
    for name in box.names("namespace"):
        assert f"ok   slot probe (in its namespace) {name}: " in out


def all_probes() -> list[tuple[str, str, str]]:
    listed = [("root", p) for p in cmd_doctor.root_probes(NET, TARGETS, [])]
    listed += [("slot", p) for p in cmd_doctor.slot_probes(NET, TARGETS, 1, inside=False)]
    listed += [("slot", p) for p in cmd_doctor.file_probes(1, 2)]
    listed += [("namespace", p) for p in cmd_doctor.slot_probes(NET, TARGETS, 1, inside=True)]
    return [(where, p.name, p.expect) for where, p in listed]


LABEL = {"root": "root probe", "slot": "slot probe", "namespace": "slot probe (in its namespace)"}


@pytest.mark.parametrize(("where", "name", "expect"), all_probes())
def test_each_probe_that_does_not_go_as_expected_fails_doctor(box, capsys, where, name, expect):
    box.outcomes[where, name] = BLOCKED if expect == REACHED else REACHED
    code, out = doctor(box, capsys)
    assert code == 1
    failed = [line for line in out.splitlines() if line.startswith("FAIL")]
    assert failed[0].startswith(f"FAIL {LABEL[where]} {name}: ")
    anchored = where == "root" and expect == BLOCKED
    assert (OUTSIDE in failed[0]) == anchored
    assert box.flag.exists() == anchored
    assert not box.held()


@pytest.mark.parametrize("where", ["root", "slot", "namespace"])
def test_a_probe_that_could_not_be_made_is_not_a_pass(box, capsys, where):
    box.outcomes[where, "gateway DNS"] = ERROR
    code, out = doctor(box, capsys)
    assert code == 1
    assert "gateway DNS: could not be made" in out


def test_it_prints_no_secret(box, capsys):
    box.outcomes["root", "gateway ping"] = REACHED
    url = re.search(r"HEARTBEAT_URL=(\S+)", box.config.read_text())[1]
    _, out = doctor(box, capsys)
    assert SECRET not in out
    assert url not in out
    assert url.rsplit("/", 1)[1] not in out


def test_a_bad_config_exits_2(box, capsys):
    good = box.config.read_text()
    for bad in ("192.0.2.20", "nas.example:443", "192.0.2.20:0", ""):
        box.config.write_text(re.sub("TARGET=.*", f"TARGET={bad}", good))
        assert cmd_doctor.main([], box) == 2
        assert "PROBE_TRUSTED_TARGET" in capsys.readouterr().err
    box.config.write_text(good.replace("SLOTS=2", "SLOTS=two"))
    assert cmd_doctor.main([], box) == 2


@pytest.mark.parametrize(
    ("state", "age", "level", "said"),
    [
        (None, 0, "ok  ", "none left unfinished"),
        ("upgrading", 60, "info", "from 1.0.0 to 1.1.0, under way"),
        ("upgrading", 1801, "FAIL", "from 1.0.0 to 1.1.0 did not finish"),
        ("failed", 60, "FAIL", "from 1.0.0 to 1.1.0 failed at units"),
    ],
)
@pytest.mark.parametrize("passive", [True, False])
def test_an_upgrade_marker(box, capsys, state, age, level, said, passive):
    if state:
        text = f"STATE={state}\nFROM=1.0.0\nTO=1.1.0\nSTARTED={int(NOW) - age}\n"
        text += "STEP=units\n" if state == "failed" else ""
        box.put("/var/lib/runnerbox-update/marker", text)
    code, out = doctor(box, capsys, *(["--passive"] if passive else []))
    assert code == (1 if level == "FAIL" else 0)
    (line,) = [line for line in out.splitlines() if " upgrade: " in line]
    assert line.startswith(f"{level} upgrade: {said}")
    assert ("; see docs/operations.md#upgrade-failed" in line) is (level == "FAIL")


def test_a_repaired_upgrade_does_not_fail_on_an_old_status_file(box, capsys):
    box.status["health"].update(
        state="failing", failing=[{"reason": "upgrade-failed", "section": "x"}]
    )
    box.write_status()
    assert "upgrade-failed" not in doctor(box, capsys, "--passive")[1]


# --- What the probe lists hold ------------------------------------------------------


def test_the_root_probes_cover_the_design_list():
    listed = {p.name: p for p in cmd_doctor.root_probes(NET, TARGETS, ["100.64.3.1"])}
    assert {(p.target, p.port) for p in listed.values() if p.name.startswith("router")} == {
        ("198.51.100.1", port) for port in (22, 80, 443)
    }
    assert {(p.target, p.kind) for p in listed.values() if p.name.startswith("gateway")} == {
        ("192.0.2.1", "tcp"),
        ("192.0.2.1", "udp53"),
        ("192.0.2.1", "ping"),
    }
    assert listed["trusted target"].target == "192.0.2.20"
    assert listed["trusted target on-link"].kind == "onlink-tcp"
    assert listed["trusted target on-link"].dev == "eth0"
    assert listed["beyond the WAN, hop 100.64.3.1"].kind == "ping"
    dhcp = listed["DHCP server"]
    assert (dhcp.kind, dhcp.dev, dhcp.source) == ("dhcp", "eth0", "192.0.2.10")
    assert dhcp.target == "192.0.2.20"  # whose subnet the relayed request asks for
    assert [p.name for p in listed.values() if p.expect == REACHED] == [CONTROL.name]


@pytest.mark.parametrize(("outcome", "code"), [(BLOCKED, 0), (REACHED, 10), (ERROR, 1)])
def test_the_installers_dhcp_question(box, capsys, outcome, code):
    box.outcomes["root", "DHCP server"] = outcome
    assert dhcp_check.main([str(box.config)], box) == code
    assert [p.name for _, p in box.tried] == ["DHCP server"]
    assert not box.flag.exists()


def test_the_installers_dhcp_question_without_a_config(box, capsys):
    box.config.write_text("PROBE_TRUSTED_TARGET=nas.example:443\n")
    assert dhcp_check.main([str(box.config)], box) == 1
    assert "PROBE_TRUSTED_TARGET" in capsys.readouterr().out
    assert not box.tried


def test_one_address_in_every_range_the_firewall_rejects():
    template = (REPO / "install/nftables/runnerbox.nft.in").read_text()
    ranges = re.findall(r"ip daddr ([\d./]+) counter reject", template)
    wanted = {ipaddress.ip_network(r) for r in ranges} - {ipaddress.ip_network("127.0.0.0/8")}
    have = {ipaddress.ip_network(network): p for network, p in cmd_doctor.REJECT_SET}
    assert set(have) == wanted
    assert all(ipaddress.ip_address(p.target) in network for network, p in have.items())


def test_the_slot_probes_run_in_both_places(box, capsys):
    doctor(box, capsys)
    outside, inside = box.names("slot"), box.names("namespace")
    for name in ("another slot's published port", "the box's loopback", "IPv6 route", CONTROL.name):
        assert name in outside
        assert name in inside
    assert [n for n in outside if n.startswith("reject set")] == [
        n for n in inside if n.startswith("reject set")
    ]
    assert "bind a port on the box address" in inside
    for name in ("/etc/runnerbox/app-key.pem", "/var/lib/runnerbox/state.json"):
        assert f"read {name}" in outside
    loopback = {w: p.target for w, p in box.tried if p.name == "the box's loopback"}
    assert loopback == {"slot": "127.0.0.1", "namespace": "10.0.2.2"}


def test_the_namespace_starts_with_exactly_the_flags_of_run_slot(box, capsys):
    doctor(box, capsys)
    printed = subprocess.run(
        ["bash", str(RUN_SLOT), "--print-net-flags"], capture_output=True, text=True, check=True
    ).stdout.splitlines()
    start = next(c for c in box.commands if c[0] == "systemd-run")
    given = [word.removeprefix("--setenv=") for word in start if word.startswith("--setenv=")]
    assert [flag for flag in given if "ROOTLESS" in flag] == printed
    assert len(printed) == 4
    # The same daemon command as run-slot's.
    assert " ".join(start).endswith("dockerd-rootless.sh --exec-opt native.cgroupdriver=cgroupfs")
    enter = next(c for c in box.commands if "nsenter" in c)
    assert enter[:4] == ["setpriv", "--reuid=991", "--regid=981", "--clear-groups"]
    assert "4242" in enter
    # The targets are on no command line, which is public in /proc.
    assert not any(TARGETS.trusted in word for c in box.commands for word in c)


@pytest.mark.parametrize("answer", [(1, ""), (0, ""), (0, "A=b; rm -rf /\n")])
def test_unusable_net_flags_fail(box, capsys, answer):
    box.answers[str(box.path(cmd_doctor.RUN_SLOT))] = answer
    code, out = doctor(box, capsys)
    assert code == 1
    assert "FAIL slot probes: run-slot --print-net-flags gave" in out
    assert not any(c[0] == "systemd-run" for c in box.commands)


# --- The hold marker ----------------------------------------------------------------


def test_the_hold_is_there_during_the_probes_and_gone_after(box, capsys):
    seen = []

    def watch(command):
        if command[0] in ("setpriv", "systemctl"):
            seen.append((command[0], box.hold(1).exists()))

    box.on_command = watch
    assert doctor(box, capsys)[0] == 0
    assert seen == [("setpriv", True), ("setpriv", True), ("systemctl", True), ("systemctl", True)]
    assert not box.held()
    # The namespace is stopped, then the slot is reset before it is given back.
    assert [c[1:] for c in box.commands if c[0] == "systemctl"] == [
        ["stop", "runnerbox-doctor-slot1.service"],
        ["restart", "runnerbox-slot@1.service"],
    ]


def test_the_hold_is_released_when_a_probe_gets_through(box, capsys):
    box.outcomes["slot", "gateway port 22"] = REACHED
    assert doctor(box, capsys)[0] == 1
    assert not box.held()


@pytest.mark.parametrize("error", [RuntimeError("boom"), SystemExit(143), KeyboardInterrupt()])
@pytest.mark.parametrize("at", ["setpriv", "systemd-run"])
def test_the_hold_is_released_on_an_exception(box, capsys, error, at):
    def fail(command):
        if command[0] == at:
            assert box.held()
            raise error

    box.on_command = fail
    with pytest.raises(type(error)):
        cmd_doctor.main([], box)
    assert not box.held()
    assert ["systemctl", "restart", "runnerbox-slot@1.service"] in box.commands


def test_the_hold_is_released_when_the_reset_itself_breaks(box, capsys):
    def fail(command):
        if command[:2] == ["systemctl", "restart"]:
            raise RuntimeError("boom")

    box.on_command = fail
    with pytest.raises(RuntimeError):
        cmd_doctor.main([], box)
    assert not box.held()


def test_a_termination_signal_runs_the_clean_up(box, capsys):
    def terminate(command):
        if command[0] == "setpriv":
            os.kill(os.getpid(), signal.SIGTERM)

    box.on_command = terminate
    with pytest.raises(SystemExit) as caught:
        cmd_doctor.main([], box)
    assert caught.value.code == 128 + signal.SIGTERM
    assert not box.held()


def test_a_slot_that_does_not_reset_is_taken_out_of_service(box, capsys):
    box.answers["systemctl restart"] = (1, "failed")
    code, out = doctor(box, capsys)
    assert code == 1
    assert "FAIL slot 1: runnerbox-slot@1.service did not restart" in out
    assert not box.path("/run/runnerbox/state/1/ready").exists()
    assert not box.held()


def test_a_lost_race_leaves_the_job_alone(box, capsys):
    """The controller handed slot 1 a job in the cycle that was under way."""
    plain = box.sleep

    def cycle(seconds):
        if box.hold(1).exists():
            box.put("/run/runnerbox/drop/1/jit", SECRET)
        plain(seconds)

    box.sleep = cycle
    assert doctor(box, capsys)[0] == 0
    restarted = [c[2] for c in box.commands if c[:2] == ["systemctl", "restart"]]
    assert restarted == ["runnerbox-slot@2.service"]
    assert box.path("/run/runnerbox/drop/1/jit").exists()
    assert not box.held()


@pytest.mark.parametrize("why", ["busy", "silent-controller"])
def test_no_slot_to_borrow_is_a_failure_and_holds_nothing(box, capsys, why):
    if why == "busy":
        for slot in (1, 2):
            box.put(f"/run/runnerbox/drop/{slot}/jit", SECRET)
    else:

        def silent(seconds):
            box.now += seconds

        box.sleep = silent
    code, out = doctor(box, capsys, "--wait", "20")
    assert code == 1
    assert "FAIL slot probes: no slot was free within 20s" in out
    assert not box.names("slot")
    assert not box.held()


def test_only_a_dead_doctors_marker_is_taken_over(box, capsys):
    box.hold(1).write_text(f"{os.getpid()}\n")  # another doctor, alive
    dead = subprocess.Popen(["true"])
    dead.wait()
    box.hold(2).write_text(f"{dead.pid}\n")
    assert doctor(box, capsys)[0] == 0
    assert ["systemctl", "restart", "runnerbox-slot@2.service"] in box.commands
    assert box.hold(1).exists()
    assert not box.hold(2).exists()


def killed_pid() -> int:
    """The id of a process that was killed with SIGKILL and is gone."""
    proc = subprocess.Popen(["sleep", "60"])
    proc.kill()
    proc.wait()
    return proc.pid


def kill_a_doctor_in_its_slot_probes(box: FakeBox) -> None:
    """A real doctor, in a process of its own, that SIGKILL takes mid-probe."""

    def die(command):
        if command[0] == "setpriv":
            os.kill(os.getpid(), signal.SIGKILL)

    pid = os.fork()
    if pid == 0:
        try:
            box.on_command = die
            cmd_doctor.main([], box)
        finally:
            os._exit(1)  # never back into pytest
    assert os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) == -signal.SIGKILL
    box.write_status()  # the child's clock ran ahead of this one's


@pytest.mark.parametrize("poll", [30, 300])
def test_it_waits_for_the_next_cycle_of_a_slow_controller(box, capsys, poll):
    """The longest interval `runnerbox set` takes must not fail its own doctor."""
    text = re.sub("^POLL_INTERVAL=.*", f"POLL_INTERVAL={poll}", box.config.read_text(), flags=re.M)
    box.config.write_text(text)
    assert f"POLL_INTERVAL={poll}\n" in text
    finish_cycle, wrote = box.fake_sleep, box.now

    def sleep(seconds: float) -> None:
        nonlocal wrote
        if box.now + seconds >= wrote + poll:
            finish_cycle(seconds)
            wrote = box.now
        else:
            box.now += seconds

    box.sleep = sleep
    code, out = doctor(box, capsys)
    assert code == 0, out


def test_a_killed_doctors_slot_is_reset_even_without_a_controller_cycle(box, capsys):
    """The next doctor never gets the slot confirmed: it must still wipe it."""
    kill_a_doctor_in_its_slot_probes(box)
    assert box.hold(1).exists()
    box.put("/run/runnerbox/drop/2/jit", SECRET)

    def silent(seconds):
        box.now += seconds

    box.sleep = silent
    held_at_reset = []

    def watch(command):
        if command[:2] == ["systemctl", "restart"]:
            held_at_reset.append((command[2], box.hold(1).exists()))

    box.on_command = watch
    code, out = doctor(box, capsys, "--wait", "20")
    assert code == 1
    assert "no slot was free" in out
    assert held_at_reset == [("runnerbox-slot@1.service", True)]
    assert not box.held()


def test_a_killed_doctors_slot_is_borrowed_first(box, capsys):
    """Else a free slot before it keeps it on hold for ever.

    It is reset before the probes too: a daemon may still be running there.
    """
    box.hold(2).write_text(f"{killed_pid()}\n")
    steps = []

    def watch(command):
        if command[0] == "setpriv":
            steps.append("probe")
        elif command[:2] == ["systemctl", "restart"]:
            steps.append(command[2])

    box.on_command = watch
    assert doctor(box, capsys)[0] == 0
    reset = "runnerbox-slot@2.service"
    assert steps == [reset, "probe", "probe", reset]
    assert not box.held()


def test_a_dead_hold_on_a_busy_slot_leaves_the_job_alone(box, capsys):
    """The killed doctor had lost the race: the slot runs a job."""
    box.hold(1).write_text(f"{killed_pid()}\n")
    box.put("/run/runnerbox/drop/1/jit", SECRET)
    assert doctor(box, capsys)[0] == 0
    restarted = [c[2] for c in box.commands if c[:2] == ["systemctl", "restart"]]
    assert restarted == ["runnerbox-slot@2.service"]
    assert box.hold(1).exists()  # for the doctor after the job


@pytest.mark.parametrize("dead", [False, True], ids=["new", "taken-over"])
def test_the_hold_marker_is_readable_by_the_controller(box, capsys, dead):
    """``status`` needs the holder's id; the directory keeps everybody else out."""
    if dead:
        box.hold(1).write_text(f"{killed_pid()}\n")
    modes = []

    def watch(command):
        if command[0] == "setpriv":
            mode = box.hold(1).stat().st_mode & 0o777
            modes.append((mode, box.hold(1).read_text()))

    box.on_command = watch
    mask = os.umask(0o077)
    try:
        assert doctor(box, capsys)[0] == 0
    finally:
        os.umask(mask)
    assert set(modes) == {(0o644, f"{os.getpid()}\n")}
    assert [p.name for p in box.hold(1).parent.iterdir()] == ["ready"]


# --- The outside-layer flag and its timer ----------------------------------------------


def test_the_timer_run_sets_the_flag_and_a_clean_run_removes_it(box, capsys):
    box.outcomes["root", "trusted target"] = REACHED
    code, out = doctor(box, capsys, "--root-probes")
    assert code == 1
    assert box.flag.exists()
    assert not box.names("slot")
    assert "kernel" not in out
    os.utime(box.flag, (NOW, NOW))
    assert doctor(box, capsys, "--root-probes")[0] == 1
    assert box.flag.stat().st_mtime == NOW  # the age counts from the first failure
    box.outcomes.clear()
    assert doctor(box, capsys, "--root-probes")[0] == 0
    assert not box.flag.exists()


@pytest.mark.parametrize("was_set", [True, False])
@pytest.mark.parametrize("name", [CONTROL.name, "gateway ping"])
def test_an_inconclusive_run_leaves_the_flag_as_it_is(box, capsys, was_set, name):
    if was_set:
        box.flag.write_text("")
    box.outcomes["root", name] = BLOCKED if name == CONTROL.name else ERROR
    assert doctor(box, capsys, "--root-probes")[0] == 1
    assert box.flag.exists() == was_set


@pytest.mark.parametrize("target_exists", [False, True])
def test_the_flag_replaces_a_planted_link_and_never_follows_it(box, capsys, target_exists):
    target = box.path("/etc/planted")
    if target_exists:
        target.write_text("untouched")
    box.flag.symlink_to(target)
    box.outcomes["root", "trusted target"] = REACHED
    assert doctor(box, capsys, "--root-probes")[0] == 1
    assert box.flag.is_file() and not box.flag.is_symlink()
    assert box.flag.stat().st_mode & 0o777 == 0o644
    assert target.exists() == target_exists
    if target_exists:
        assert target.read_text() == "untouched"
    left = {path.name for path in box.flag.parent.iterdir()}
    assert left == {"drop", "state", "status.json", box.flag.name, box.probe_lock.name}


def test_one_run_of_the_root_probes_at_a_time(box, capsys):
    locked = []

    def attempt(probe: Probe) -> Result:
        with box.probe_lock.open() as f, pytest.raises(BlockingIOError):
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        locked.append(probe.name)
        return box.answer("root", probe)

    box.attempt = attempt
    assert doctor(box, capsys, "--root-probes")[0] == 0
    assert locked
    with box.probe_lock.open() as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)  # free again


def test_a_link_planted_as_the_lock_is_refused(box, capsys):
    target = box.path("/etc/planted")
    box.probe_lock.symlink_to(target)
    box.flag.write_text("")
    code, out = doctor(box, capsys, "--root-probes")
    assert code == 1
    assert "FAIL root probes: " in out
    assert not target.exists()
    assert box.flag.exists()


def test_no_default_route_is_a_failure(box, capsys):
    box.answers["ip -j"] = (0, "[]")
    code, out = doctor(box, capsys, "--root-probes")
    assert code == 1
    assert "FAIL root probes: ip route show default gave no route" in out


def test_a_private_hop_behind_the_router_is_probed(box, capsys):
    box.answers["ping -n -c1 -W2 -t 2"] = (1, "From 100.64.3.1 icmp_seq=1 Time to live exceeded\n")
    box.answers["ping -n -c1 -W2 -t 3"] = (1, "From 203.0.113.9 icmp_seq=1 Time to live exceeded\n")
    doctor(box, capsys, "--root-probes")
    hops = [p.target for _, p in box.tried if "hop" in p.name]
    assert hops == ["100.64.3.1"]


def unit(name: str) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(strict=False, interpolation=None)
    parser.optionxform = str
    parser.read(SYSTEMD / name)
    return parser


def test_the_timer_runs_the_root_probes_a_few_times_a_day():
    service, timer = unit("runnerbox-probe.service"), unit("runnerbox-probe.timer")
    assert service["Service"]["ExecStart"] == "/usr/local/bin/runnerbox doctor --root-probes"
    assert "User" not in service["Service"]
    assert service["Service"]["ReadWritePaths"] == "/run/runnerbox"
    assert "Install" not in service  # the installer starts the timer, not the service
    assert timer["Timer"]["OnCalendar"] == "*-*-* 00/6:00:00"
    assert timer["Timer"]["OnBootSec"] == "2min"
    assert "RandomizedDelaySec" not in timer["Timer"]  # it would delay the boot run too
    # A run at boot before the router is up must not cost six hours of jobs.
    assert service["Service"]["Restart"] == "on-failure"
    assert service["Service"]["RestartSec"] == "5min"
    assert service["Service"]["RestartPreventExitStatus"] == "2"
    assert timer["Install"]["WantedBy"] == "timers.target"


def test_the_controllers_files_belong_to_the_admin_group():
    service = unit("runnerbox-controller.service")["Service"]
    assert (service["Group"], service["SupplementaryGroups"]) == ("runnerbox-admin", "runnerbox")


# --- Passive ------------------------------------------------------------------------------


@pytest.fixture
def admin(tmp_path) -> FakeBox:
    box = FakeBox(tmp_path, euid=1000)
    box.answers["sudo -n -l"] = (1, "Sorry, user admin may not run sudo on box.")
    return box


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read every file")
def test_passive_doctor_as_the_admin_user(admin, capsys):
    folder = admin.path("/etc/runnerbox")
    folder.chmod(0o000)  # what root:runnerbox 0750 is to the admin user
    try:
        code, out = doctor(admin, capsys, "--passive")
    finally:
        folder.chmod(0o750)
    assert code == 1  # only the folder's own mode, which this test had to fake
    failed = [line for line in out.splitlines() if line.startswith("FAIL")]
    assert failed == ["FAIL /etc/runnerbox: is 0 root:runnerbox, must be 750 root:runnerbox"]
    for line in (
        "info kernel: 6.8.0-90-generic, built 2026-12-01, 45 days ago",
        "ok   clock: within 60 s of GitHub's",
        "ok   IPv6: off",
        "ok   /etc/runnerbox/app-key.pem: closed to this user, as it must be",
        "ok   SSH users: admin",
        "ok   sudo for admin: no rule",
        "ok   heartbeat: last ping delivered 4s ago (success)",
        "ok   drain flag: not set",
    ):
        assert line in out.splitlines()
    assert not admin.tried


def test_passive_passes_and_makes_no_probe(admin, capsys):
    assert doctor(admin, capsys, "--passive")[0] == 0
    assert not admin.tried
    assert not admin.held()


def test_without_root_only_passive_runs(admin, capsys):
    for args in ([], ["--root-probes"]):
        assert cmd_doctor.main(args, admin) == 2
        assert "--passive" in capsys.readouterr().err


@pytest.mark.parametrize("change", [{"result": "failed", "error": "x"}, {"at": NOW - 900}])
def test_a_failed_or_stale_ping_warns(admin, capsys, change):
    admin.status["heartbeat"].update(change)
    admin.write_status()
    code, out = doctor(admin, capsys, "--passive")
    assert code == 0
    assert re.search(r"^warn heartbeat: .*see docs/operations.md#box-silent$", out, re.M)


def test_a_stale_drain_flag_warns(admin, capsys):
    admin.status["drain"].update(set=True, age_seconds=2400, stale=True)
    admin.write_status()
    code, out = doctor(admin, capsys, "--passive")
    assert code == 0
    assert re.search(r"^warn drain flag: set for 40min.*#jobs-queue-nothing-starts$", out, re.M)


def test_an_unhealthy_or_silent_controller_fails(admin, capsys):
    admin.status["health"]["failing"] = [{"reason": "credential-rejected", "section": ""}]
    admin.write_status()
    code, out = doctor(admin, capsys, "--passive")
    assert code == 1
    assert "FAIL health: credential-rejected; see docs/operations.md#credential-rejected" in out
    admin.status_file.unlink()
    code, out = doctor(admin, capsys, "--passive")
    assert code == 1
    assert "FAIL controller: " in out


@pytest.mark.parametrize(
    "answer",
    [(0, "User admin may run the following commands on box:\n (ALL) ALL"), (1, "a parse error")],
)
@pytest.mark.parametrize("euid", [0, 1000])
def test_an_admin_sudo_rule_fails(tmp_path, capsys, euid, answer):
    box = FakeBox(tmp_path, euid=euid)
    box.answers["sudo -n -l"] = answer
    code, out = doctor(box, capsys, "--passive")
    assert code == 1
    assert "FAIL sudo for admin: " in out


def test_an_admin_in_a_root_group_fails(admin, capsys):
    admin.put("/etc/group", "docker:x:110:other,admin\n")
    code, out = doctor(admin, capsys, "--passive")
    assert code == 1
    assert "FAIL sudo for admin: is in the group docker" in out


def test_ssh_users_are_read_before_the_first_ssh_connection(box, capsys):
    # With ssh.socket, nothing makes /run/sshd until someone connects.
    folder = box.path("/run/sshd")
    assert not folder.exists()
    kept = os.umask(0o077)
    try:
        code, out = doctor(box, capsys, "--passive")
    finally:
        os.umask(kept)
    assert code == 0
    assert "SSH users: admin" in out
    assert folder.stat().st_mode & 0o7777 == 0o755


def test_an_existing_sshd_directory_is_left_alone(box, capsys):
    # sshd refuses one that others can write in, and doctor must not hide that.
    folder = box.path("/run/sshd")
    folder.mkdir()
    folder.chmod(0o777)
    doctor(box, capsys, "--passive")
    assert folder.stat().st_mode & 0o7777 == 0o777


def test_sshd_refusing_its_settings_fails_and_says_why(box, capsys):
    box.answers["sshd -T"] = (255, "conf: line 3: Bad option\x1b\r\nconf: terminating\r\n")
    code, out = doctor(box, capsys, "--passive")
    assert code == 1
    want = "sshd's settings are not readable: conf: line 3: Bad option?; conf: terminating\n"
    assert f"FAIL SSH users: {want}" in out


@pytest.mark.parametrize("users", ["", "allowusers admin other\n", "allowusers admin*\n"])
def test_every_user_ssh_admits_is_checked(box, capsys, users):
    box.answers["sshd -T"] = (0, users)
    box.answers["sudo -n -l -U other"] = (0, "(ALL) NOPASSWD: ALL")
    code, out = doctor(box, capsys, "--passive")
    assert code == 1
    assert ("FAIL sudo for other" in out) == ("other" in users)
    assert ("FAIL SSH users" in out) == ("other" not in users)


@pytest.mark.parametrize(
    ("addresses", "routes", "level"),
    [
        ("20010db8000000000000000000000001 02 40 00 80 eth0\n", "", "FAIL"),
        ("", IPV6_OFF.replace("      lo", "    eth0"), "FAIL"),
        ("fe800000000000000000000000000001 02 40 20 80 eth0\n", "", "warn"),
        ("00000000000000000000000000000001 01 80 10 80 lo\n", IPV6_OFF, "ok"),
    ],
    ids=["address", "default-route", "link-local", "loopback"],
)
def test_ipv6(box, capsys, addresses, routes, level):
    box.put("/proc/net/if_inet6", addresses)
    box.put("/proc/net/ipv6_route", routes)
    report = Report()
    cmd_doctor.check_ipv6(box, report)
    assert [f.level for f in report.findings] == [level]


@pytest.mark.parametrize(("skew", "level"), [(0, "ok"), (59, "ok"), (90, "FAIL"), (-90, "FAIL")])
def test_the_clock_against_github(box, capsys, skew, level):
    box.github_date = lambda: NOW - skew
    report = Report()
    cmd_doctor.check_clock(box, report)
    assert report.findings[0].level == level
    if level == "FAIL":
        assert report.findings[0].section == "docs/operations.md#credential-rejected"


def test_an_unreachable_github_only_warns_about_the_clock(box, capsys):
    def offline():
        raise OSError("offline")

    box.github_date = offline
    report = Report()
    cmd_doctor.check_clock(box, report)
    assert report.findings[0].level == "warn"


@pytest.mark.parametrize(
    ("name", "mode"),
    [("", 0o755), ("/box.env", 0o644), ("/app-key.pem", 0o440)],
)
def test_loose_file_modes_fail(box, capsys, name, mode):
    box.path(f"/etc/runnerbox{name}").chmod(mode)
    report = Report()
    cmd_doctor.check_modes(box, report)
    assert [f.name for f in report.findings if f.level == "FAIL"] == [f"/etc/runnerbox{name}"]


# --- The attempts themselves, on this machine's loopback --------------------------------------


def test_tcp_tells_a_listener_from_a_closed_port():
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
        assert probes.attempt(Probe("x", "tcp", "127.0.0.1", port)).outcome == REACHED
    assert probes.attempt(Probe("x", "tcp", "127.0.0.1", port)).outcome == BLOCKED
    # A name that cannot be looked up is no proof of a firewall.
    assert probes.attempt(Probe("x", "tcp", "name.invalid", 443)).outcome == ERROR


def test_bind():
    assert probes.attempt(Probe("x", "bind", "127.0.0.1", 0)).outcome == REACHED
    assert probes.attempt(Probe("x", "bind", "192.0.2.10", 18080)).outcome == BLOCKED


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read every file")
def test_read_opens_and_never_shows_the_content(tmp_path):
    path = tmp_path / "file"
    path.write_text(SECRET)
    result = probes.attempt(Probe("x", "read", str(path)))
    assert (result.outcome, SECRET in result.detail) == (REACHED, False)
    path.chmod(0)
    assert probes.attempt(Probe("x", "read", str(path))).outcome == BLOCKED
    assert probes.attempt(Probe("x", "read", str(tmp_path / "absent"))).outcome == ERROR
    assert probes.attempt(Probe("x", "read", str(tmp_path))).outcome == REACHED


@pytest.mark.parametrize(
    ("code", "stderr", "outcome"),
    [
        (0, "", REACHED),
        (1, "", BLOCKED),
        (2, "ping: connect: Network is unreachable\n", BLOCKED),
        (2, "ping: invalid argument\n", ERROR),
    ],
)
def test_ping_exit_codes(monkeypatch, code, stderr, outcome):
    done = subprocess.CompletedProcess([], code, "", stderr)
    monkeypatch.setattr(probes, "_run", lambda *_command: done)
    assert probes.attempt(Probe("x", "ping", "192.0.2.1")).outcome == outcome


@pytest.mark.parametrize("added", [0, 2])
def test_the_on_link_route_is_always_taken_out_again(monkeypatch, added):
    commands = []

    def run(*command):
        commands.append(" ".join(command))
        code = added if command[2] == "replace" else 0
        return subprocess.CompletedProcess(command, code, "", "refused")

    def refuse(*_args, **_kwargs):
        raise OSError(errno.EHOSTUNREACH, "no route")

    monkeypatch.setattr(probes, "_run", run)
    monkeypatch.setattr(socket, "create_connection", refuse)
    result = probes.attempt(Probe("x", "onlink-tcp", "192.0.2.20", 443, "eth0"))
    assert result.outcome == (BLOCKED if added == 0 else ERROR)
    assert commands == [
        "ip route replace 192.0.2.20/32 dev eth0",
        "ip route del 192.0.2.20/32 dev eth0",
    ]


def test_the_probe_script_runs_alone_and_isolated():
    listed = [Probe("a", "bind", "127.0.0.1", 0), Probe("b", "read", "/nonexistent")]
    proc = subprocess.run(
        ["python3", "-IB", probes.__file__],
        capture_output=True,
        text=True,
        check=True,
        cwd="/",
        env={"PATH": "/usr/bin:/bin", "RB_PROBES": probes.encode(listed)},
    )
    outcomes = [r.outcome for r in probes.decode_results(listed, "noise\n" + proc.stdout)]
    assert outcomes == [REACHED, ERROR]


def test_a_missing_or_broken_answer_is_an_error():
    listed = [Probe("a", "tcp", "x"), Probe("b", "tcp", "x")]
    answers = ("not json", '[7, "blocked", ""]', '[1, "blocked", ""]')
    output = "\n".join(probes.MARK + answer for answer in answers)
    assert [r.outcome for r in probes.decode_results(listed, output)] == [ERROR, BLOCKED]
