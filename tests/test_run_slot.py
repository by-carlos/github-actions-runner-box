"""run-slot against a staged root, with stand-ins for Docker and the runner.

The stand-in for ``nsenter`` logs what would run inside the slot's namespaces
and starts a fake runner in place of the real one. Namespaces, the overlay and
a real job were proven by the runner spike and are the live verification's.
"""

from __future__ import annotations

import base64
import json
import os
import re
import signal
import subprocess
import time
from pathlib import Path

import pytest

from runnerbox.daemon import DEFAULT_IDLE_TIMEOUT, parse_duration

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "install" / "libexec" / "run-slot"
NET_FLAGS = [
    "DOCKERD_ROOTLESS_ROOTLESSKIT_NET=slirp4netns",
    "DOCKERD_ROOTLESS_ROOTLESSKIT_PORT_DRIVER=none",
    "DOCKERD_ROOTLESS_ROOTLESSKIT_DISABLE_HOST_LOOPBACK=true",
    "DOCKERD_ROOTLESS_ROOTLESSKIT_DETACH_NETNS=false",
]
LOG = '#!/bin/bash\necho "$(basename "$0") $*" >>"$STUBS/log"\n'
STUBS = {
    "dockerd-rootless.sh": """
env >"$STUBS/dockerd.env"
[[ ! -e $STUBS/docker-broken ]] || exit 1
mkdir "$XDG_RUNTIME_DIR/dockerd-rootless"
echo 4242 >"$XDG_RUNTIME_DIR/dockerd-rootless/child_pid"
echo "the daemon's log"
touch "$XDG_RUNTIME_DIR/docker.sock"
exec sleep 60""",
    "docker": "[[ -e $XDG_RUNTIME_DIR/docker.sock ]]",
    "nsenter": '[[ $* == *" /run/runner/run.sh" ]] || exit 0\nexec "$STUBS/runner"',
}
# What the fake runner always does: note its environment and every process's
# command line, as another user on the box could read them.
RUNNER = """#!/bin/bash
env >"$STUBS/runner.env"
umask >"$STUBS/umask"
cat /proc/[0-9]*/cmdline 2>/dev/null | tr '\\0' ' ' >"$STUBS/cmdlines"
diag=$HOME/runner-upper/_diag
mkdir "$diag"
echo "listener log" >"$diag/Runner_20261222-020400-utc.log"
"""
JOB = "echo '2026-12-22 02:04:29Z: Running job: build & test'\n"


def b64(value: object) -> str:
    return base64.b64encode(json.dumps(value).encode()).decode()


class Slot:
    def __init__(self, tmp: Path):
        self.root, self.stubs, self.bin = tmp / "root", tmp / "stubs", tmp / "bin"
        self.stubs.mkdir()
        self.bin.mkdir()
        for name, body in STUBS.items():
            (self.bin / name).write_text(LOG + body + "\n")
            (self.bin / name).chmod(0o755)
        self.home = self.root / "srv/runnerbox/slots/1"
        self.drop = self.root / "run/runnerbox/drop/1"
        tree = self.root / "opt/runnerbox/runner"
        for path in (self.home, self.drop, self.root / "run/runnerbox/xdg", tree / "2.300.0"):
            path.mkdir(parents=True)
        (tree / "current").symlink_to("2.300.0")
        # What the reset makes and the unit mounts over the box's own.
        (self.root / "var").mkdir()
        for name, target in (
            ("tmp", "tmp"),
            ("var-tmp", "var/tmp"),
            ("xdg", "run/runnerbox/xdg/1"),
        ):
            (self.home / name).mkdir()
            (self.root / target).symlink_to(self.home / name)
        settings = {
            "AgentName": "runnerbox-box-1-7",
            "GitHubUrl": "https://github.com/example-owner/example-api",
        }
        self.jit = b64({".runner": b64(settings), ".credentials": b64({"Scheme": "none"})})
        self.runner("exit 0\n")
        self.env = {
            "PATH": f"{self.bin}:/usr/bin:/bin",
            "RB_ROOT": str(self.root),
            "STUBS": str(self.stubs),
        }
        self.proc: subprocess.Popen[str] | None = None

    def runner(self, body: str) -> None:
        (self.stubs / "runner").write_text(RUNNER + body)
        (self.stubs / "runner").chmod(0o755)

    def hand_off(self) -> None:
        (self.drop / "jit").write_text(self.jit)

    def start(self, **env: str) -> subprocess.Popen[str]:
        self.proc = subprocess.Popen(
            [str(SCRIPT), "1"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=self.env | env,
            start_new_session=True,
        )
        return self.proc

    def finish(self) -> tuple[int, str]:
        output, _ = self.proc.communicate(timeout=30)
        print(output)
        return self.proc.returncode, output

    def run(self, **env: str) -> tuple[int, str]:
        self.hand_off()
        self.start(**env)
        return self.finish()

    def stop_all(self) -> None:
        """What systemd does with the rest of the unit's processes."""
        if self.proc is not None:
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                return
            self.proc.wait()

    @property
    def log(self) -> list[str]:
        path = self.stubs / "log"
        return path.read_text().splitlines() if path.exists() else []


@pytest.fixture
def slot(tmp_path: Path):
    slot = Slot(tmp_path)
    yield slot
    slot.stop_all()


def ask(*args: str, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
        env={"PATH": "/usr/bin:/bin"} | env,
    )


# --- Network flags ----------------------------------------------------------------


def test_print_net_flags():
    proc = ask("--print-net-flags")
    assert proc.returncode == 0
    assert proc.stdout.splitlines() == NET_FLAGS


def test_dockerd_starts_with_the_printed_flags(slot):
    code, _ = slot.run()
    assert code == 0
    env = (slot.stubs / "dockerd.env").read_text().splitlines()
    assert set(NET_FLAGS) <= set(env)
    assert "dockerd-rootless.sh --exec-opt native.cgroupdriver=cgroupfs" in slot.log


# --- The hand-off -----------------------------------------------------------------


def test_waits_for_the_complete_jit_file(slot):
    (slot.drop / "jit.tmp").write_text(slot.jit[:10])
    proc = slot.start()
    time.sleep(1.5)
    assert proc.poll() is None
    assert slot.log == []  # no daemon yet either
    slot.hand_off()
    code, output = slot.finish()
    assert code == 0
    assert "runner runnerbox-box-1-7 for example-owner/example-api" in output


def test_configuration_is_in_the_environment_and_on_no_command_line(slot):
    code, output = slot.run()
    assert code == 0
    env = (slot.stubs / "runner.env").read_text().splitlines()
    assert f"ACTIONS_RUNNER_INPUT_JITCONFIG={slot.jit}" in env
    cmdlines = (slot.stubs / "cmdlines").read_text()
    assert "run-slot 1" in cmdlines  # control: the scan sees this slot
    assert slot.jit not in cmdlines
    assert slot.jit not in "\n".join(slot.log)
    assert slot.jit not in output
    # Only the runner gets it, not the daemon.
    assert slot.jit not in (slot.stubs / "dockerd.env").read_text()


def test_runner_starts_as_the_runner_spike_proved(slot):
    slot.run()
    enter = "nsenter -U --preserve-credentials -m -n -t 4242 -- "
    inside = [line.removeprefix(enter) for line in slot.log if line.startswith(enter)]
    socket = slot.root / "run/runnerbox/xdg/1/docker.sock"
    tree = slot.root / "opt/runnerbox/runner/2.300.0"
    assert inside == [
        f"ln -sfn {socket} /run/docker.sock",
        "mkdir -m 0755 /run/runner",
        f"mount -t overlay overlay -o lowerdir={tree},upperdir={slot.home}/runner-upper,"
        f"workdir={slot.home}/runner-work,userxattr /run/runner",
        "unshare --pid --fork --kill-child --mount-proc /run/runner/run.sh",
    ]
    env = (slot.stubs / "runner.env").read_text().splitlines()
    assert "RUNNER_ALLOW_RUNASROOT=1" in env
    assert f"DOCKER_HOST=unix://{socket}" in env
    assert (slot.stubs / "umask").read_text() == "0022\n"


def test_broken_docker_fails_and_never_starts_the_runner(slot):
    (slot.stubs / "docker-broken").touch()
    code, output = slot.run()
    assert code == 1
    assert "<3>run-slot: slot 1: the Docker daemon did not start" in output
    assert not any(line.startswith("nsenter") for line in slot.log)


def test_runner_exit_code_is_passed_on(slot):
    slot.runner("exit 7\n")
    assert slot.run()[0] == 7


# --- Timeouts ---------------------------------------------------------------------


def test_idle_runner_is_stopped(slot):
    slot.runner("sleep 50\n")
    begin = time.monotonic()
    code, output = slot.run(IDLE_TIMEOUT="1s")
    assert code == 0
    assert "no job arrived in 1 s" in output
    assert time.monotonic() - begin < 20


def test_job_timeout_counts_from_the_start_of_the_job(slot):
    # The job starts after 2 s; its limit of 3 s outlasts the idle limit of 4 s.
    slot.runner(f"sleep 2\n{JOB}date +%s.%N >$STUBS/began\nsleep 50\n")
    code, output = slot.run(IDLE_TIMEOUT="4", JOB_TIMEOUT_HOURS="3", RB_SECONDS_PER_HOUR="1")
    lasted = time.time() - float((slot.stubs / "began").read_text())
    assert code == 124
    assert "<3>run-slot: slot 1: job build___test of example-owner/example-api reached" in output
    assert "no job arrived" not in output
    assert 2 <= lasted < 20


def test_stop_ends_the_runner_and_copies_the_logs(slot):
    slot.runner(JOB + "trap 'touch $STUBS/terminated; exit' TERM\nsleep 50 & wait\n")
    slot.hand_off()
    proc = slot.start()
    deadline = time.monotonic() + 15
    while "Running job" not in (
        (slot.home / "runner.log").read_text() if (slot.home / "runner.log").exists() else ""
    ):
        assert time.monotonic() < deadline
        time.sleep(0.1)
    proc.send_signal(signal.SIGTERM)
    code, output = slot.finish()
    assert code == 0
    assert (slot.stubs / "terminated").exists()
    assert "] listener log" in output


@pytest.mark.parametrize("value", ["", "300", "300s", "45sec", "5m", "5min", "1h", "2hr", "010"])
def test_idle_timeout_is_read_as_the_controller_reads_it(value):
    base = int(ask("--print-runtime-max", IDLE_TIMEOUT="0").stdout)
    proc = ask("--print-runtime-max", IDLE_TIMEOUT=value)
    assert int(proc.stdout) - base == parse_duration("IDLE_TIMEOUT", value, DEFAULT_IDLE_TIMEOUT)


@pytest.mark.parametrize(
    ("key", "value"),
    [("IDLE_TIMEOUT", "5 min"), ("IDLE_TIMEOUT", "-1"), ("IDLE_TIMEOUT", "a[$(id)]"),
     ("JOB_TIMEOUT_HOURS", "0"), ("JOB_TIMEOUT_HOURS", "1.5")],
)  # fmt: skip
def test_bad_timeouts_exit_2(key, value):
    proc = ask("--print-runtime-max", **{key: value})
    assert proc.returncode == 2
    assert proc.stderr.startswith(f"config error: {key}: ")


@pytest.mark.parametrize("args", [(), ("0",), ("1/../2",), ("1", "2"), ("--help",)])
def test_usage_errors_exit_2(args):
    assert ask(*args).returncode == 2


# --- Logs to the journal ------------------------------------------------------------


def test_log_tail_is_capped_and_marked_untrusted(slot):
    lines = 5000
    slot.runner(
        JOB
        + f"for ((i = 1; i <= {lines}; i++)); do\n"
        + "  printf '<3>forged error \\033[31m line %05d of the worker log\\n' $i\n"
        + 'done >"$diag/Worker_20261222-020430-utc.log"\n'
        + 'echo "an older job" >"$diag/Worker_20261222-010000-utc.log"\n'
        + 'ln -s /etc/passwd "$diag/Worker_99999999-000000-utc.log.txt"\n'
        + "sleep 2\n"
    )
    code, output = slot.run()
    assert code == 0
    mark = "[untrusted job=build___test repo=example-owner/example-api log="
    copied = [line for line in output.splitlines() if line.startswith(mark)]
    logs = {re.match(r".* log=([^\]]+)\]", line)[1] for line in copied}
    assert logs == {
        "runner.log",
        "Runner_20261222-020400-utc.log",
        "Worker_20261222-020430-utc.log",
        "dockerd.log",
    }
    worker = [line.split("] ", 1)[1] for line in copied if "log=Worker_" in line]
    size = len("\n".join(worker))
    print(f"worker log: {lines} lines written, {len(worker)} copied, {size} bytes")
    assert 60_000 < size <= 65_536
    assert worker[-1].endswith(f"line {lines:05d} of the worker log")
    assert "line 00001 " not in output
    # Nothing a job wrote starts a line, and no control character gets through.
    assert "\x1b" not in output
    trusted = [line for line in output.splitlines() if line and not line.startswith(mark)]
    assert all(line.startswith("run-slot: slot 1: ") for line in trusted)


def test_a_linked_log_is_not_copied(slot):
    secret = slot.stubs / "secret"
    secret.write_text("not a log")
    slot.runner(f'ln -s {secret} "$diag/Worker_20261222-020430-utc.log"\n')
    code, output = slot.run()
    assert code == 0
    assert "not a log" not in output


def test_unreadable_configuration_still_runs_with_unknown_tags(slot):
    slot.jit = "not-base64"
    code, output = slot.run()
    assert code == 0
    assert "[untrusted job=none repo=unknown log=dockerd.log] the daemon's log" in output


@pytest.mark.parametrize("name", ["tmp", "var/tmp", "run/runnerbox/xdg/1"])
def test_refuses_to_start_on_the_hosts_own_directories(slot, name):
    """systemd skips a bind mount whose source is missing, and then leaves the
    host's own directory in place, writable (issue #45)."""
    (slot.root / name).unlink()
    (slot.root / name).mkdir()
    code, output = slot.run()
    assert code == 1
    assert f"/{name} is not the slot's own" in output
    assert slot.log == []
