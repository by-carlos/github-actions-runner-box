"""The installer against a staged root, without root (plan stage S11).

Every test runs the real ``install.sh`` from a copy of ``install/`` and
``controller/`` whose runner pin names a tiny fixture tarball. ``RB_ROOT``
points the box paths at a staged root, and ``tests/mocks/box-command`` stands
in for the system commands. The real run is the live verification's.
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import shutil
import stat
import subprocess
import tarfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
MOCK = REPO / "tests" / "mocks" / "box-command"
MOCKED = [
    "apparmor_parser", "apt-get", "chown", "curl", "df", "dpkg-query", "findmnt", "gpasswd",
    "gpg", "groupadd", "id", "nft", "sshd", "stat", "sudo", "sync", "sysctl", "systemctl",
    "systemd-detect-virt", "systemd-tmpfiles", "uname", "useradd", "userdel", "usermod",
    "xfs_quota",
]  # fmt: skip
STEPS = [
    "preflight", "packages", "users", "runner", "controller", "hardening", "node_exporter", "units",
    "record",
]  # fmt: skip
VERSION = "2.300.0"
SSH_KEYS = "/etc/ssh/authorized_keys.d/boxadmin"  # what sshd reads for the admin
STAGED_KEY = "/run/runnerbox-staged/app.pem"
INSTALLED_KEY = "/etc/runnerbox/app-key.pem"
KEY_BODY = "x" * 48  # nothing a secret scanner could take for a key
ADMIN_KEYS = "# the admin's laptop\nssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIEZpeHR1cmU admin@example\n"

# Test values for the example's placeholders; the example itself is never edited.
VALUES = {
    "GITHUB_APP_ID": "123456",
    "GITHUB_APP_KEY_FILE": STAGED_KEY,
    "GITHUB_OWNER": "example-owner",
    "REPO_ALLOWLIST": "example-api",
    "RUNNER_LABELS": "linux,x64",
    "SLOTS": "2",
    "SLOTS_MAX": "4",
    "MAX_SLOTS_PER_REPO": "1",
    "SLOT_MEMORY_MAX": "2G",
    "SLOT_DISK_GB": "15",
    "SLOT_DISK_SHARED": "no",
    "SLOT_FS_MIN_FREE_PERCENT": "10",
    "SLOT_FS_MIN_FREE_INODES_PERCENT": "10",
    "JOB_TIMEOUT_HOURS": "6",
    "IDLE_TIMEOUT": "5min",
    "POLL_INTERVAL": "30",
    "DRAIN_WAIT_MINUTES": "30",
    "QUEUE_ALERT_MINUTES": "15",
    "QUARANTINE_ALERT_MINUTES": "60",
    "DNS_RESOLVER": "192.0.2.53",
    "ROUTER_WAN_IP": "198.51.100.1",
    "TRUSTED_SSH_CIDR": "192.0.2.0/24",
    "PROBE_TRUSTED_TARGET": "192.0.2.20:443",
    "ADMIN_USER": "boxadmin",
    "ADMIN_SSH_KEYS_FILE": "/run/runnerbox-staged/admin-keys.pub",
    "HEARTBEAT_URL": "https://hc.example.invalid/ping/test",
    "METRICS_LISTEN": "",
    "METRICS_CIDR": "",
    "NODE_EXPORTER": "no",
}
TRACE_HOOKS = """
step_upgrade_begin() { echo "hook begin" >>"$MOCK_STATE/log"; return 10; }
step_upgrade_finish() { echo "hook finish" >>"$MOCK_STATE/log"; return 10; }
step_upgrade_abort() { echo "hook abort" >>"$MOCK_STATE/log"; return 10; }
"""


def pem(body: str = KEY_BODY) -> str:
    """A key-shaped file, put together here so no key block sits in the repository."""
    dashes = "-" * 5
    return "\n".join(
        [f"{dashes}BEGIN RSA PRIVATE KEY{dashes}", body, f"{dashes}END RSA PRIVATE KEY{dashes}", ""]
    )


class Box:
    """A staged root, the mock commands and a test-only copy of the release."""

    def __init__(self, tmp: Path):
        self.root = tmp / "root"
        self.state = tmp / "state"
        self.release = tmp / "release"
        self.bin = tmp / "bin"
        self.config = tmp / "box.env"
        self.values = dict(VALUES)
        self.env: dict[str, str] = {}

        self.bin.mkdir()
        for name in MOCKED:
            shutil.copyfile(MOCK, self.bin / name)
            (self.bin / name).chmod(0o755)
        (self.state / "downloads").mkdir(parents=True)
        for name in ("log", "owners", "packages", "enabled", "quota"):
            (self.state / name).touch()
        (self.state / "downloads" / "gpg").write_text("a key\n")

        ignore = shutil.ignore_patterns("__pycache__")
        shutil.copytree(REPO / "install", self.release / "install", ignore=ignore)
        shutil.copytree(REPO / "controller", self.release / "controller", ignore=ignore)
        self.pin("install/runner.pin", VERSION)
        self.doctor(0)  # the real one is test_doctor.py's
        self.dhcp(0)

        self.write("/etc/os-release", 'NAME="Ubuntu"\nVERSION_ID="24.04"\nID=ubuntu\n')
        self.write("/etc/passwd", "root:x:0:0:root:/root:/bin/bash\n")
        self.write("/etc/group", "root:x:0:\nsudo:x:27:\nsystemd-journal:x:101:\n")
        self.write("/proc/sys/user/max_user_namespaces", "31000\n")
        for name in ("uid_map", "gid_map"):
            self.write(f"/proc/self/{name}", "         0          0 4294967295\n")
        self.path("/run/systemd/system").mkdir(parents=True)
        self.write(STAGED_KEY, pem())
        self.write(VALUES["ADMIN_SSH_KEYS_FILE"], ADMIN_KEYS)

    def path(self, name: str) -> Path:
        return self.root / name.lstrip("/")

    def write(self, name: str, text: str) -> Path:
        path = self.path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def read(self, name: str) -> str:
        return self.path(name).read_text()

    def tarball(self, version: str) -> str:
        """Make the fixture tarball of a runner version; return its SHA-256."""
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w:gz") as tar:
            for name, mode in (("run.sh", 0o775), ("bin/Runner.Listener", 0o664)):
                body = f"{name} {version}\n".encode()
                info = tarfile.TarInfo(name)
                info.size, info.mode = len(body), mode
                tar.addfile(info, io.BytesIO(body))
        name = f"actions-runner-linux-x64-{version}.tar.gz"
        (self.state / "downloads" / name).write_bytes(data.getvalue())
        return hashlib.sha256(data.getvalue()).hexdigest()

    def pin(self, where: str, version: str) -> str:
        """Write a pin: a release path, or a box path when it starts with /."""
        text = f"VERSION={version}\nSHA256={self.tarball(version)}\n"
        path = self.path(where) if where.startswith("/") else self.release / where
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return text

    def doctor(self, code: int) -> None:
        module = self.release / "controller" / "runnerbox" / "cmd_doctor.py"
        module.write_text(f"def main(argv):\n    print('doctor ran')\n    return {code}\n")

    def dhcp(self, code: int) -> None:
        """What the check for a DHCP server ends with; the real one is test_doctor.py's."""
        module = self.release / "controller" / "runnerbox" / "dhcp_check.py"
        module.write_text(f"def main(argv):\n    print('dhcp checked')\n    return {code}\n")

    def write_config(self) -> None:
        def fill(match: re.Match[str]) -> str:
            return f"{match[1]}={self.values[match[1]]}"

        example = (REPO / "install" / "box.env.example").read_text()
        text = re.sub(r"^([A-Z_]+)=\[placeholder:.*\]$", fill, example, flags=re.M)
        self.config.write_text(text)

    def install(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        self.write_config()
        (self.state / "log").write_text("")
        return subprocess.run(
            ["bash", str(self.release / "install/install.sh"), "--config", str(self.config), *args],
            capture_output=True,
            text=True,
            check=False,
            env={
                "PATH": f"{self.bin}:/usr/sbin:/usr/bin:/sbin:/bin",
                "RB_ROOT": str(self.root),
                "MOCK_STATE": str(self.state),
                **self.env,
                **env,
            },
        )

    @property
    def log(self) -> list[str]:
        return (self.state / "log").read_text().splitlines()

    def mode(self, name: str) -> str:
        """Mode and owner as the mocks recorded them, for example "400 a:b"."""
        path = self.path(name)
        info = path.stat()
        owners = dict(line.split() for line in (self.state / "owners").read_text().splitlines())
        owner = owners.get(f"{info.st_dev}:{info.st_ino}", "root:root")
        return f"{stat.S_IMODE(info.st_mode):o} {owner}"

    def account(self, name: str) -> list[str]:
        entries = [line.split(":") for line in self.read("/etc/passwd").splitlines()]
        return next(entry for entry in entries if entry[0] == name)

    def members(self, group: str) -> list[str]:
        entries = [line.split(":") for line in self.read("/etc/group").splitlines()]
        return next(entry for entry in entries if entry[0] == group)[3].split(",")

    def snapshot(self) -> dict[str, tuple[int, bytes]]:
        found = {}
        for path in sorted(self.root.rglob("*")):
            info = path.lstat()
            if path.is_symlink():
                data = os.readlink(path).encode()
            else:
                data = path.read_bytes() if path.is_file() else b""
            found[str(path.relative_to(self.root))] = (info.st_mode, data)
        return found


@pytest.fixture
def box(tmp_path: Path) -> Box:
    return Box(tmp_path)


def step_lines(proc: subprocess.CompletedProcess[str]) -> list[str]:
    lines = (proc.stdout + proc.stderr).splitlines()
    return [line.removeprefix("[step] ") for line in lines if line.startswith("[step]")]


# --- Dry run, fresh install, re-run -------------------------------------------


def test_dry_run_prints_every_step_and_changes_nothing(box):
    before = box.snapshot()
    proc = box.install("--dry-run")
    print(proc.stdout, proc.stderr)
    assert proc.returncode == 0, proc.stderr
    assert step_lines(proc) == [
        "preflight ok",
        "packages planned",
        "users planned",
        "runner planned",
        "controller planned",
        "hardening planned",
        "node_exporter ok",
        "units planned",
        "record planned",
    ]
    assert box.snapshot() == before
    assert box.log == []
    assert proc.stdout.endswith("install.sh: done (dry run, nothing changed)\n")


def test_dry_run_reports_preflight_problems_and_goes_on(box):
    proc = box.install("--dry-run", MOCK_UID="1000")
    assert proc.returncode == 0
    assert "a real run would stop here with exit code 3" in proc.stderr
    assert [line.split()[0] for line in step_lines(proc)] == STEPS


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read every file")
def test_dry_run_without_root_passes_an_unreadable_file(box):
    # Ubuntu's /etc/at.deny is root:daemon 0640.
    box.write("/etc/at.deny", "daemon\n").chmod(0)
    proc = box.install("--dry-run", MOCK_UID="1000")
    assert proc.returncode == 0, proc.stderr
    assert "would check /etc/at.deny for rbslot1" in proc.stdout


def test_fresh_install_exits_0(box):
    box.doctor(0)
    proc = box.install()
    assert proc.returncode == 0, proc.stderr
    assert step_lines(proc) == [
        "preflight ok",
        "packages changed",
        "users changed",
        "runner changed",
        "controller changed",
        "hardening changed",
        "node_exporter ok",
        "units changed",
        "record changed",
    ]
    assert "doctor ran" in proc.stdout
    assert proc.stdout.endswith("install.sh: done\n")
    assert box.mode("/etc/runnerbox") == "750 root:runnerbox"
    assert box.mode("/etc/runnerbox/box.env") == "640 root:runnerbox"
    assert box.mode("/var/lib/runnerbox") == "750 runnerbox:runnerbox"
    assert box.mode("/usr/local/bin/runnerbox") == "755 root:root"
    for script in ("reset-slot", "run-slot"):
        assert box.mode(f"/opt/runnerbox/libexec/{script}") == "755 root:root"


def test_second_run_changes_no_file(box):
    assert box.install().returncode == 0
    before = box.snapshot()
    proc = box.install()
    assert proc.returncode == 0, proc.stderr
    after = box.snapshot()
    assert after.pop("var/lib/runnerbox-update/last")  # this run is an upgrade
    assert after == before
    assert step_lines(proc) == [
        "preflight ok",
        "upgrade_begin changed",
        "packages ok",
        "users ok",
        "runner ok",
        "controller ok",
        "hardening ok",
        "node_exporter ok",
        "upgrade_finish changed",
        "units changed",  # the units are restarted
        "record changed",
    ]
    assert box.log == [
        "systemctl reset-failed runnerbox-controller.service",
        "systemctl try-restart runnerbox-controller.service",
        "systemctl reset-failed runnerbox-controller.service",
        "systemctl restart runnerbox-admin.socket runnerbox-controller.service"
        " runnerbox-nft.service runnerbox-probe.timer runnerbox-update.socket",
        "systemctl restart runnerbox-slot@1.service",
        "systemctl restart runnerbox-slot@2.service",
    ]


# --- Exit codes ---------------------------------------------------------------


def test_a_doctor_that_did_not_run_is_not_a_pass(box):
    box.doctor(20)  # the command's "not implemented"
    proc = box.install()
    assert proc.returncode == 4
    assert "not proven sound" in proc.stderr


@pytest.mark.parametrize(
    ("fails", "step"),
    [
        (r"^apt-get .* install docker-ce", "packages"),
        (r"^useradd .* rbslot1$", "users"),
        (r"^curl .*actions-runner", "runner"),
        (r"^systemd-tmpfiles ", "controller"),
        (r"^systemctl start ", "units"),
    ],
)
def test_exit_1_names_the_failed_step(box, fails, step):
    # The mock fails with 10, which must not read as the contract's "changed".
    proc = box.install(MOCK_FAIL=fails)
    assert proc.returncode == 1
    assert step_lines(proc)[-1] == f"{step} fail (exit 1)"
    assert "failed: " in proc.stderr


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("SLOTS", "two"),
        ("SLOTS", "5"),  # above SLOTS_MAX
        ("SLOT_DISK_SHARED", "maybe"),
        ("HEARTBEAT_URL", ""),
        ("SLOT_MEMORY_MAX", "2GB"),  # systemd would ignore it and leave no cap
        ("SLOT_MEMORY_MAX", "infinity"),
        ("IDLE_TIMEOUT", "5minutes"),
        ("JOB_TIMEOUT_HOURS", "0"),
        ("ADMIN_USER", "root"),
        ("ADMIN_USER", "rbslot1"),
        ("GITHUB_APP_KEY_FILE", "app.pem"),
        ("PROBE_TRUSTED_TARGET", ""),
        ("PROBE_TRUSTED_TARGET", "192.0.2.20"),
        ("PROBE_TRUSTED_TARGET", "nas.example:443"),
        ("PROBE_TRUSTED_TARGET", "192.0.2.20:70000"),
    ],
)
def test_exit_2_names_the_bad_config_key(box, key, value):
    before = box.snapshot()
    box.values[key] = value
    proc = box.install()
    assert proc.returncode == 2
    assert f"config error: {key}: " in proc.stderr
    assert box.snapshot() == before


def overwrite(name: str, text: str):
    return lambda box: box.write(name, text)


def remove(name: str):
    return lambda box: (
        box.path(name).rmdir() if box.path(name).is_dir() else box.path(name).unlink()
    )


PREFLIGHT = {
    "root": ({"MOCK_UID": "1000"}, None, "run the installer as root"),
    "os": ({}, overwrite("/etc/os-release", "ID=debian\nVERSION_ID=13\n"), "use an Ubuntu 24.04"),
    "systemd": ({}, remove("/run/systemd/system"), "booted with systemd"),
    "userns": ({}, overwrite("/proc/sys/user/max_user_namespaces", "0\n"), "max_user_namespaces"),
    "container": ({"MOCK_CONTAINER": "lxc"}, None, "ACCEPT_SHARED_HOST_KERNEL=yes"),
    "ids": ({}, overwrite("/proc/self/uid_map", "0 100000 65536\n"), "widen the idmap"),
    "disk": ({"MOCK_DISK_FREE": "100"}, None, "free at least"),
    "slot-fs-missing": ({"MOCK_SLOT_FS": "none"}, None, "SLOT_DISK_SHARED=yes"),
    "slot-fs-no-quota": ({"MOCK_SLOT_FS": "xfs rw"}, None, "SLOT_DISK_SHARED=yes"),
    "ipv6": (
        {},
        overwrite("/proc/net/if_inet6", f"2001{'0' * 28} 02 40 00 80 eth0\n"),
        "turn IPv6 off",
    ),
    "key-missing": ({}, remove(STAGED_KEY), "put the key at"),
    "admin-keys": ({}, overwrite(VALUES["ADMIN_SSH_KEYS_FILE"], "# none\n"), "public keys there"),
    "admin-keys-missing": ({}, remove(VALUES["ADMIN_SSH_KEYS_FILE"]), "public keys there"),
}


@pytest.mark.parametrize("case", PREFLIGHT)
def test_exit_3_names_the_fix_and_changes_nothing(box, case):
    env, change, fix = PREFLIGHT[case]
    if change:
        change(box)
    before = box.snapshot()
    proc = box.install(**env)
    assert proc.returncode == 3
    assert re.search(rf"^  +fix: .*{re.escape(fix)}", proc.stderr, re.M), proc.stderr
    assert step_lines(proc) == ["preflight fail (exit 3)"]
    assert box.snapshot() == before
    assert box.log == []


def test_link_local_ipv6_and_loopback_pass_preflight(box):
    zeros = "0" * 28
    box.write("/proc/net/if_inet6", f"fe80{zeros} 02 40 20 80 eth0\n0000{zeros} 01 80 10 80 lo\n")
    assert box.install().returncode == 0


def test_overrides_are_accepted(box):
    box.values["SLOT_DISK_SHARED"] = "yes"
    proc = box.install(
        MOCK_CONTAINER="lxc", ACCEPT_SHARED_HOST_KERNEL="yes", MOCK_SLOT_FS="ext4 rw"
    )
    assert proc.returncode == 0, proc.stderr
    assert "unsupported" in proc.stderr
    assert "slot 1 has no disk cap" in proc.stderr


def test_exit_4_when_doctor_fails(box):
    box.doctor(1)
    proc = box.install()
    assert proc.returncode == 4
    assert "doctor failed (exit 1)" in proc.stderr
    assert step_lines(proc)[-1] == "units fail (exit 4)"


# --- Upgrade hooks ------------------------------------------------------------


def trace(box: Box) -> list[str]:
    """The upgrade hooks the last run called, in order."""
    return [line for line in box.log if line.startswith("hook ")]


def installed_box(box: Box) -> Box:
    assert box.install().returncode == 0
    (box.release / "install/lib/upgrade.sh").write_text(TRACE_HOOKS)
    # A changed release: one unit file and one package file differ.
    with (box.release / "install/systemd/runnerbox-controller.service").open("a") as unit:
        unit.write("# next release\n")
    with (box.release / "controller/runnerbox/__init__.py").open("a") as module:
        module.write("# next release\n")
    return box


def test_fresh_box_calls_no_hook(box):
    (box.release / "install/lib/upgrade.sh").write_text(TRACE_HOOKS)
    proc = box.install()
    assert proc.returncode == 0, proc.stderr
    assert trace(box) == []
    assert "upgrade" not in proc.stdout


def test_upgrade_calls_begin_replace_finish(box):
    installed_box(box)
    proc = box.install()
    print("\n".join(box.log))
    assert proc.returncode == 0, proc.stderr
    assert box.log[0] == "hook begin"
    assert trace(box) == ["hook begin", "hook finish"]
    replaced = [
        i for i, line in enumerate(box.log) if line.startswith("chown ") and "/etc/systemd/" in line
    ]
    assert replaced and 0 < replaced[0] < box.log.index("hook finish")
    assert box.log.index("systemctl daemon-reload") < box.log.index("hook finish")
    # The package was replaced between begin and finish too.
    names = [line.split()[0] for line in step_lines(proc)]
    assert names.index("upgrade_begin") < names.index("controller") < names.index("upgrade_finish")
    assert "# next release" in box.read("/opt/runnerbox/controller/runnerbox/__init__.py")


def test_failure_midway_calls_abort(box):
    installed_box(box)
    proc = box.install(MOCK_FAIL="^systemctl daemon-reload")
    print("\n".join(box.log))
    assert proc.returncode == 1
    assert trace(box) == ["hook begin", "hook abort"]
    assert box.log[-1] == "hook abort"
    assert "units fail (exit 1)" in step_lines(proc)
    assert "upgrade_abort changed" in step_lines(proc)


@pytest.mark.parametrize("hook", ["begin", "finish"])
def test_failing_hook_calls_abort(box, hook):
    installed_box(box)
    tail = f'hook {hook}" >>"$MOCK_STATE/log"; return '
    assert tail + "10" in TRACE_HOOKS
    failing = TRACE_HOOKS.replace(tail + "10", tail + "1")
    (box.release / "install/lib/upgrade.sh").write_text(failing)
    assert box.install().returncode == 1
    assert trace(box)[-1] == "hook abort"


def test_signal_midway_calls_abort(box):
    installed_box(box)
    # The step signals the installer itself, as a service manager would.
    with (box.release / "install/lib/hardening.sh").open("a") as step:
        step.write('step_hardening() { kill -TERM "$$"; return 0; }\n')
    assert box.install().returncode == 143
    assert trace(box) == ["hook begin", "hook abort"]


def test_doctor_failure_after_finish_does_not_abort(box):
    installed_box(box)
    box.doctor(1)
    assert box.install().returncode == 4
    assert trace(box) == ["hook begin", "hook finish"]


def test_preflight_failure_on_an_installed_box_calls_no_hook(box):
    installed_box(box)
    assert box.install(MOCK_UID="1000").returncode == 3
    assert trace(box) == []


def test_an_upgrade_is_refused_while_a_dhcp_server_answers(box):
    installed_box(box)
    box.dhcp(10)
    before = box.snapshot()
    proc = box.install()
    assert proc.returncode == 3
    assert "a DHCP server answers this box: dhcp checked" in proc.stderr
    assert trace(box) == []  # no drain, nothing replaced
    assert box.snapshot() == before


@pytest.mark.parametrize("code", [1, 2])
def test_a_dhcp_check_that_could_not_be_made_does_not_refuse_an_upgrade(box, code):
    installed_box(box)
    box.dhcp(code)
    proc = box.install()
    assert proc.returncode == 0, proc.stderr
    assert "could not check for DHCP: dhcp checked" in proc.stderr


def test_a_fresh_install_does_not_ask_for_dhcp(box):
    box.dhcp(10)  # doctor's root probes judge a new box
    proc = box.install()
    assert proc.returncode == 0, proc.stderr
    assert "dhcp checked" not in proc.stdout + proc.stderr


def test_stub_hooks_restart_the_slots_plainly_and_say_so(box):
    (box.release / "install/systemd/runnerbox-slot@.service").write_text("[Service]\n[Install]\n")
    stubs = "\n".join(f"step_upgrade_{hook}() {{ return 20; }}" for hook in ("begin", "finish"))
    (box.release / "install/lib/upgrade.sh").write_text(stubs + "\n")
    assert box.install().returncode == 0
    proc = box.install()
    assert proc.returncode == 0, proc.stderr
    assert "restarting the slots plainly" in proc.stdout
    assert (
        box.log[-1] == "systemctl restart runnerbox-slot@1.service runnerbox-slot@2.service"
    )  # fmt: skip


# --- Units --------------------------------------------------------------------


def test_units_follow_from_their_files(box):
    units = box.release / "install" / "systemd"
    (units / "runnerbox-slot@.service").write_text("[Service]\n[Install]\n")
    (units / "runnerbox-probe.service").write_text("[Service]\n")
    (units / "runnerbox-probe.timer").write_text("[Timer]\n[Install]\n")
    assert box.install().returncode == 0
    enabled = (box.state / "enabled").read_text().split()
    assert enabled == [
        "runnerbox-admin.socket",
        "runnerbox-controller.service",
        "runnerbox-nft.service",
        "runnerbox-probe.timer",
        "runnerbox-update.socket",
        "runnerbox-slot@1.service",
        "runnerbox-slot@2.service",
    ]
    assert "systemctl start " + " ".join(enabled) in box.log
    assert box.mode("/etc/systemd/system/runnerbox-probe.service") == "644 root:root"


def test_slot_drop_in_carries_the_cap_and_the_timeouts(box):
    drop_in = "/etc/systemd/system/runnerbox-slot@.service.d/box.conf"
    box.values.update(SLOT_MEMORY_MAX="3G", IDLE_TIMEOUT="10min", JOB_TIMEOUT_HOURS="2")
    assert box.install().returncode == 0
    assert box.mode(drop_in) == "644 root:root"
    settings = box.read(drop_in).splitlines()[1:]
    assert settings == [
        "[Service]",
        "MemoryMax=3G",
        f"RuntimeMaxSec={86400 + 60 + 600 + 2 * 3600 + 3600}",
        "Environment=IDLE_TIMEOUT=10min",
        "Environment=JOB_TIMEOUT_HOURS=2",
    ]
    box.values["SLOT_MEMORY_MAX"] = "4G"
    assert box.install().returncode == 0
    assert "MemoryMax=4G" in box.read(drop_in)
    assert "systemctl daemon-reload" in box.log


# --- Packages -----------------------------------------------------------------


def test_packages_and_rootful_docker_off(box):
    assert box.install().returncode == 0
    packages = (box.state / "packages").read_text().split()
    for name in ("docker-ce", "docker-ce-rootless-extras", "uidmap", "python3-jwt",
                 "python3-cryptography", "jq", "git", "curl"):  # fmt: skip
        assert name in packages
    for unit in ("docker.socket", "docker.service", "containerd.service"):
        assert f"systemctl disable --now {unit}" in box.log


def test_wrong_docker_key_is_refused(box):
    proc = box.install(MOCK_FINGERPRINT="0" * 40)
    assert proc.returncode == 1
    assert "has fingerprint" in proc.stderr
    assert not box.path("/etc/apt/keyrings/docker.asc").exists()
    assert "docker-ce" not in (box.state / "packages").read_text()


# --- Users and ids ------------------------------------------------------------


def test_admin_user_has_keys_and_group_and_no_sudo(box):
    assert box.install().returncode == 0
    entry = box.account("boxadmin")
    assert entry[5:] == ["/home/boxadmin", "/bin/bash"]
    assert box.read(SSH_KEYS) == ADMIN_KEYS
    assert box.mode("/etc/ssh/authorized_keys.d") == "755 root:root"
    assert box.mode(SSH_KEYS) == "644 root:root"
    assert not box.path("/home/boxadmin/.ssh").exists()
    assert "boxadmin" in box.members("runnerbox-admin")
    assert "boxadmin" in box.members("systemd-journal")
    assert "boxadmin" not in box.members("sudo")
    sudoers = [box.path("/etc/sudoers"), *box.path("/etc").glob("sudoers.d/*")]
    assert not any("boxadmin" in path.read_text() for path in sudoers if path.exists())


def test_existing_admin_loses_root_groups_and_other_keys(box):
    admin = "boxadmin:x:1000:1000::/home/boxadmin:/bin/bash\n"
    box.write("/etc/passwd", box.read("/etc/passwd") + admin)
    groups = "root:x:0:\nsudo:x:27:other,boxadmin\ndocker:x:110:boxadmin\n"
    box.write("/etc/group", groups + "systemd-journal:x:101:\nboxadmin:x:1000:\n")
    box.write("/home/boxadmin/.ssh/authorized_keys", "ssh-ed25519 AAAAother other@example\n")
    assert box.install().returncode == 0
    assert box.members("sudo") == ["other"]
    assert box.members("docker") == [""]
    assert box.read(SSH_KEYS) == ADMIN_KEYS
    assert not box.path("/home/boxadmin/.ssh/authorized_keys").exists()


# An admin process that wins every race: each temporary file made in a home is
# a link to a system file by the time its name is used. Every name made under
# the staged root is recorded.
SWAPPING_MKTEMP = """#!/usr/bin/env bash
set -e
made=$(/usr/bin/mktemp "$@")
if [[ $made == "$RB_ROOT"/* ]]; then echo "${made#"$RB_ROOT"}" >>"$MOCK_STATE/temporaries"; fi
if [[ $made == "$RB_ROOT"/home/* ]]; then ln -sf "$RB_ROOT/etc/sudoers" "$made"; fi
echo "$made"
"""


def swap_temporaries(box) -> None:
    (box.bin / "mktemp").write_text(SWAPPING_MKTEMP)
    (box.bin / "mktemp").chmod(0o755)


def test_a_link_planted_by_the_admin_is_never_written_through(box):
    sudoers = "root ALL=(ALL:ALL) ALL\n"
    target = box.write("/etc/sudoers", sudoers)
    target.chmod(0o640)
    swap_temporaries(box)
    proc = box.install()
    assert box.read("/etc/sudoers") == sudoers
    assert proc.returncode == 0, proc.stderr
    # On a later run the admin has changed the file and planted links of its own.
    for name in ("authorized_keys", "authorized_keys2"):
        planted = box.path(f"/home/boxadmin/.ssh/{name}")
        planted.parent.mkdir(parents=True, exist_ok=True)
        planted.symlink_to(target)
    box.write(VALUES["ADMIN_SSH_KEYS_FILE"], "ssh-ed25519 AAAAnew admin@example\n")
    assert box.install().returncode == 0
    assert box.read("/etc/sudoers") == sudoers
    assert box.mode("/etc/sudoers") == "640 root:root"
    assert box.read(SSH_KEYS) == "ssh-ed25519 AAAAnew admin@example\n"


def test_a_linked_ssh_directory_of_the_admin_is_left_alone(box):
    assert box.install().returncode == 0
    box.path("/home/boxadmin/.ssh").symlink_to(box.path("/etc/ssh/authorized_keys.d"))
    assert box.install().returncode == 0
    assert box.read(SSH_KEYS) == ADMIN_KEYS
    assert box.mode("/etc/ssh/authorized_keys.d") == "755 root:root"


def test_files_are_only_written_where_root_alone_can_write(box):
    for path in box.root.rglob("*"):  # the fixture's own, whatever umask made them
        if path.is_dir():
            path.chmod(0o755)
    swap_temporaries(box)
    assert box.install().returncode == 0
    assert box.install().returncode == 0  # an upgrade, with its drain flag
    made = (box.state / "temporaries").read_text().splitlines()
    parents = {str(Path(name).parent) for name in made}
    # The controller's user can write in /run/runnerbox, but it is sticky: that
    # user cannot rename or remove a file of root's there.
    assert box.mode("/run/runnerbox") == "1775 root:runnerbox"
    parents.discard("/run/runnerbox")
    for parent in sorted(parents):
        chain = [parent, *(str(up) for up in Path(parent).parents if str(up) != "/")]
        for name in chain:
            mode, owner = box.mode(name).split()
            assert owner.startswith("root:") and not int(mode, 8) & 0o022, f"{name}: {mode} {owner}"
            assert not name.startswith(("/home", "/srv", "/var/lib/runnerbox/")), name
    assert "/etc/ssh/authorized_keys.d" in parents


@pytest.mark.parametrize("secret", [pem(), "root:*:20000:0:99999:7:::\n" * 9999])
def test_an_admin_key_file_linked_to_a_secret_is_refused(box, secret):
    box.write("/etc/secret", ADMIN_KEYS + secret)
    linked = box.path("/home/boxadmin/.ssh/authorized_keys")
    linked.parent.mkdir(parents=True)
    linked.symlink_to(box.path("/etc/secret"))
    box.values["ADMIN_SSH_KEYS_FILE"] = "/home/boxadmin/.ssh/authorized_keys"
    proc = box.install()
    assert proc.returncode == 3
    assert "has a line that is not an SSH public key" in proc.stderr
    assert not any(line in proc.stdout + proc.stderr for line in secret.splitlines())
    assert not box.path(SSH_KEYS).exists()
    assert not box.path("/etc/runnerbox/admin-keys.pub").exists()


def test_every_kind_of_public_key_line_is_taken(box):
    keys = (
        "# laptop\n\n"
        "ssh-rsa AAAAB3 a@example\n"
        "ecdsa-sha2-nistp256 AAAAE2 b@example\n"
        "sk-ssh-ed25519@openssh.com AAAAGn c@example\n"
        'from="192.0.2.0/24",no-pty ssh-ed25519 AAAAC3 d@example\n'
    )
    box.write(VALUES["ADMIN_SSH_KEYS_FILE"], keys)
    assert box.install().returncode == 0
    assert box.read(SSH_KEYS) == keys


def test_box_users_cannot_log_in_or_schedule_work(box):
    box.write("/var/lib/systemd/linger/rbslot1", "")
    assert box.install().returncode == 0
    for user in ("runnerbox", "rbslot1", "rbslot2"):
        assert box.account(user)[6] == "/usr/sbin/nologin"
        assert user in box.read("/etc/cron.deny").split()
        assert user in box.read("/etc/at.deny").split()
    assert not box.path("/var/lib/systemd/linger/rbslot1").exists()
    assert not any("rbslot3" in line for line in box.log)


def test_clean_ranges_are_written_and_disjoint(box):
    box.write("/etc/subuid", "someone:100000:65536\n")
    assert box.install().returncode == 0
    expected = "rbslot1:1000000:65536\nrbslot2:1065536:65536\n"
    assert box.read("/etc/subuid") == "someone:100000:65536\n" + expected
    assert box.read("/etc/subgid") == expected
    assert box.mode("/etc/subuid") == "644 root:root"


@pytest.mark.parametrize(
    ("name", "text", "message"),
    [
        ("/etc/subuid", "someone:1000100:10\n", "ranges overlap: someone:1000100:10 and rbslot1:"),
        ("/etc/subgid", "a:200000:65536\nb:265535:10\n", "ranges overlap: a:200000:65536 and b:"),
        ("/etc/subuid", "rbslot1:200000:65536\n", "already gives rbslot1 another range"),
        ("/etc/subuid", "someone:abc:10\n", "malformed subordinate range"),
        ("/etc/passwd", "root:x:0:0::/:/bin/sh\nx:x:1065600:1::/:/bin/sh\n", "real id 1065600"),
    ],
    ids=["with-a-slot", "between-others", "moved-slot", "malformed", "real-uid"],
)  # fmt: skip
def test_overlapping_ranges_are_refused(box, name, text, message):
    box.write(name, text)
    before = box.snapshot()
    proc = box.install()
    assert proc.returncode == 1
    assert message in proc.stderr
    assert step_lines(proc)[-1] == "users fail (exit 1)"
    after = box.snapshot()
    for path in ("etc/passwd", "etc/group", "etc/subuid", "etc/subgid"):
        assert after.get(path) == before.get(path), f"{path} changed although refused"


def test_disk_caps_are_set_and_the_slot_homes_left_to_the_reset(box):
    # Stopped before the slots start, so no reset has run yet.
    assert box.install(MOCK_FAIL="^systemctl start").returncode == 1
    slots = box.path("/srv/runnerbox/slots")
    assert box.mode("/srv/runnerbox/slots") == "711 root:root"
    assert list(slots.iterdir()) == []
    caps = [line for line in box.log if line.startswith("xfs_quota")]
    assert caps == [
        f"xfs_quota -x -c limit -p bhard=15g {project} {slots}" for project in (1001, 1002)
    ]


# --- Runner pin ---------------------------------------------------------------


def test_fresh_box_takes_the_release_pin(box):
    assert box.install().returncode == 0
    release_pin = (box.release / "install/runner.pin").read_text()
    assert box.read("/etc/runnerbox/runner.pin") == release_pin
    assert os.readlink(box.path("/opt/runnerbox/runner/current")) == VERSION
    tree = box.path(f"/opt/runnerbox/runner/{VERSION}")
    assert (tree / "run.sh").read_text() == f"run.sh {VERSION}\n"
    for path in (tree, *tree.rglob("*")):
        assert not path.stat().st_mode & 0o222, f"{path} is writable"


def test_newer_box_pin_is_kept(box):
    assert box.install().returncode == 0
    # What an emergency `runnerbox runner-upgrade` leaves; its tree is gone here.
    newer = box.pin("/etc/runnerbox/runner.pin", "2.1000.0")
    proc = box.install()
    assert proc.returncode == 0, proc.stderr
    assert box.read("/etc/runnerbox/runner.pin") == newer
    assert os.readlink(box.path("/opt/runnerbox/runner/current")) == "2.1000.0"
    assert box.path("/opt/runnerbox/runner/2.1000.0/run.sh").exists()
    assert "keeping runner 2.1000.0 from the box pin" in proc.stdout


def test_newer_release_pin_replaces_the_box_pin_and_keeps_the_old_tree(box):
    assert box.install().returncode == 0
    newer = box.pin("install/runner.pin", "2.301.0")
    assert box.install().returncode == 0
    assert box.read("/etc/runnerbox/runner.pin") == newer
    assert os.readlink(box.path("/opt/runnerbox/runner/current")) == "2.301.0"
    assert box.path(f"/opt/runnerbox/runner/{VERSION}/run.sh").exists()


def test_wrong_checksum_unpacks_nothing(box):
    name = f"actions-runner-linux-x64-{VERSION}.tar.gz"
    with (box.state / "downloads" / name).open("ab") as tarball:
        tarball.write(b"tampered")
    proc = box.install()
    assert proc.returncode == 1
    assert "does not match the pinned SHA-256" in proc.stderr
    assert list(box.path("/opt/runnerbox/runner").iterdir()) == []


# --- Key handling -------------------------------------------------------------


def test_key_is_installed_and_the_staged_copy_is_gone(box):
    proc = box.install()
    assert proc.returncode == 0, proc.stderr
    assert box.read(INSTALLED_KEY) == pem()
    assert box.mode(INSTALLED_KEY) == "400 runnerbox:runnerbox"
    assert not box.path(STAGED_KEY).exists()
    # The controller reads the key where it now is.
    assert f"GITHUB_APP_KEY_FILE={INSTALLED_KEY}\n" in box.read("/etc/runnerbox/box.env")
    output = proc.stdout + proc.stderr + "\n".join(box.log)
    assert KEY_BODY not in output
    assert "PRIVATE KEY" not in output
    # And no other copy is left in the staged root.
    copies = [p for p in box.root.rglob("*") if p.is_file() and KEY_BODY in p.read_text()]
    assert copies == [box.path(INSTALLED_KEY)]


def test_key_never_shows_in_a_bash_trace(box):
    proc = box.install(SHELLOPTS="xtrace")
    assert proc.returncode == 0, proc.stderr
    assert "+ " in proc.stderr
    assert KEY_BODY not in proc.stdout + proc.stderr


def test_key_staged_on_a_disk_is_refused_with_exit_3(box):
    box.values["GITHUB_APP_KEY_FILE"] = "/home/upload/app.pem"
    box.write("/home/upload/app.pem", pem())
    before = box.snapshot()
    proc = box.install()
    assert proc.returncode == 3
    assert "the App key is staged on ext4" in proc.stderr
    assert "fix: stage the key on a tmpfs such as /run" in proc.stderr
    assert KEY_BODY not in proc.stdout + proc.stderr
    assert box.snapshot() == before


def test_link_to_a_key_is_refused(box):
    box.path(STAGED_KEY).unlink()
    box.write("/home/upload/app.pem", pem())
    box.path(STAGED_KEY).symlink_to(box.path("/home/upload/app.pem"))
    assert box.install().returncode == 3


def test_key_streamed_into_place_gets_its_modes(box):
    box.values["GITHUB_APP_KEY_FILE"] = INSTALLED_KEY
    box.write(INSTALLED_KEY, pem()).chmod(0o600)
    assert box.install().returncode == 0
    assert box.mode(INSTALLED_KEY) == "400 runnerbox:runnerbox"


def test_new_staged_key_replaces_the_installed_one(box):
    assert box.install().returncode == 0
    box.write(STAGED_KEY, pem("cm90YXRlZA"))
    assert box.install().returncode == 0
    assert box.read(INSTALLED_KEY) == pem("cm90YXRlZA")
    assert not box.path(STAGED_KEY).exists()


# --- Runtime directories and the command --------------------------------------


def test_runtime_directories(box):
    assert box.install().returncode == 0
    assert box.mode("/run/runnerbox") == "1775 root:runnerbox"
    assert box.mode("/run/runnerbox/state/1") == "750 root:runnerbox"
    # setgid, so the jit file the controller writes belongs to the slot's group.
    assert box.mode("/run/runnerbox/drop/2") == "2750 runnerbox:rbslot2"
    assert box.mode("/run/runnerbox/xdg/2") == "700 rbslot2:rbslot2"


def test_command_ignores_the_callers_directory_and_pythonpath(box, tmp_path):
    assert box.install().returncode == 0
    planted = tmp_path / "planted"
    (planted / "runnerbox").mkdir(parents=True)
    (planted / "runnerbox" / "__init__.py").write_text("raise SystemExit('planted code ran')\n")
    proc = subprocess.run(
        [str(box.path("/usr/local/bin/runnerbox")), "--help"],
        capture_output=True,
        text=True,
        check=False,
        cwd=planted,
        env={"PATH": "/usr/bin:/bin", "PYTHONPATH": str(planted)},
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.startswith("usage: runnerbox")


# --- Running the installer again on a working box ------------------------------

INSTALLED_ADMIN_KEYS = "/etc/runnerbox/admin-keys.pub"


@pytest.mark.parametrize(
    ("values", "key"),
    [
        ({"TRUSTED_SSH_CIDR": "lan.example"}, "TRUSTED_SSH_CIDR"),
        ({"ROUTER_WAN_IP": "198.51.100.256"}, "ROUTER_WAN_IP"),
        ({"METRICS_LISTEN": "9101"}, "METRICS_LISTEN"),
        ({"METRICS_LISTEN": "0.0.0.0:9101"}, "METRICS_LISTEN"),
        ({"METRICS_LISTEN": "192.0.2.10:9100", "NODE_EXPORTER": "yes"}, "METRICS_LISTEN"),
        ({"POLL_INTERVAL": "30s"}, "POLL_INTERVAL"),
        ({"MAX_SLOTS_PER_REPO": "0"}, "MAX_SLOTS_PER_REPO"),
        ({"QUEUE_ALERT_MINUTES": "soon"}, "QUEUE_ALERT_MINUTES"),
        ({"REPO_ALLOWLIST": "a,,b"}, "REPO_ALLOWLIST"),
        ({"RUNNER_LABELS": "linux,"}, "RUNNER_LABELS"),
        ({"DRAIN_WAIT_MINUTES": "10000"}, "DRAIN_WAIT_MINUTES"),
    ],
)
def test_a_bad_value_stops_a_rerun_before_it_changes_anything(box, values, key):
    installed_box(box)
    before = box.snapshot()
    box.values.update(values)
    proc = box.install()
    assert proc.returncode == 2, proc.stderr
    assert re.search(rf"^config error: (.*: )?{key}\b", proc.stderr, re.M), proc.stderr
    assert step_lines(proc) == []
    assert box.log == []
    assert box.snapshot() == before


def test_a_failing_reset_of_the_start_limit_does_not_stop_a_rerun(box):
    assert box.install().returncode == 0
    proc = box.install(MOCK_FAIL="^systemctl reset-failed")
    assert proc.returncode == 0, proc.stderr
    assert box.log.count("systemctl reset-failed runnerbox-controller.service") == 2


def test_the_installed_config_names_the_installed_admin_keys(box):
    assert box.install().returncode == 0
    assert box.read(INSTALLED_ADMIN_KEYS) == ADMIN_KEYS
    assert box.mode(INSTALLED_ADMIN_KEYS) == "644 root:root"
    config = box.read("/etc/runnerbox/box.env")
    assert f"ADMIN_SSH_KEYS_FILE={INSTALLED_ADMIN_KEYS}\n" in config


@pytest.mark.parametrize("named", ["original", "installed"])
def test_a_rerun_works_once_the_admin_key_file_is_gone(box, named):
    # The first install removes a cloud account's own key file.
    cloud = "/home/cloud/.ssh/authorized_keys"
    box.write("/etc/passwd", box.read("/etc/passwd") + "cloud:x:1000:1000::/home/cloud:/bin/sh\n")
    box.write(cloud, ADMIN_KEYS)
    box.values["ADMIN_SSH_KEYS_FILE"] = cloud
    assert box.install().returncode == 0
    assert not box.path(cloud).exists()
    if named == "installed":  # --config /etc/runnerbox/box.env
        box.values["ADMIN_SSH_KEYS_FILE"] = INSTALLED_ADMIN_KEYS
    proc = box.install()
    assert proc.returncode == 0, proc.stderr
    assert ("using the installed copy" in proc.stderr) == (named == "original")
    assert box.read(SSH_KEYS) == ADMIN_KEYS
    assert box.read(INSTALLED_ADMIN_KEYS) == ADMIN_KEYS


def test_new_admin_keys_replace_the_installed_copy(box):
    assert box.install().returncode == 0
    keys = "ssh-ed25519 AAAAnew admin@example\n"
    box.write(VALUES["ADMIN_SSH_KEYS_FILE"], keys)
    assert box.install().returncode == 0
    assert box.read(INSTALLED_ADMIN_KEYS) == keys
    assert box.read(SSH_KEYS) == keys


def test_an_upgrade_moves_the_admin_keys_out_of_the_home(box):
    # A box of an older release: the config names the file that release kept.
    old = "/home/boxadmin/.ssh/authorized_keys"
    assert box.install().returncode == 0
    box.path(SSH_KEYS).unlink()
    box.path(INSTALLED_ADMIN_KEYS).unlink()
    box.write(old, ADMIN_KEYS)
    box.values["ADMIN_SSH_KEYS_FILE"] = old
    assert box.install().returncode == 0
    assert box.read(SSH_KEYS) == ADMIN_KEYS
    assert not box.path(old).exists()
    assert box.install().returncode == 0  # from the installed copy
    assert box.read(SSH_KEYS) == ADMIN_KEYS
