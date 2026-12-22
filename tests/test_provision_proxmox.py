"""The Proxmox VM provisioner without a hypervisor (design D12, stage S16).

``RB_ROOT`` is a staged host root. ``tests/mocks/qm`` and ``tests/mocks/pvesh``
log their calls; the stubs below stand in for the network and for the VM. The
``ssh`` stub runs the real remote command line through a shell and a ``sudo``
stub that maps the VM's paths into a second staged root, so quoting, file
delivery and exit codes are the script's own. The real run is the live
verification's.
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

from test_installer import KEY_BODY, pem

REPO = Path(__file__).resolve().parents[1]
PROVISIONER = REPO / "provisioners" / "proxmox-vm"
SCRIPT = PROVISIONER / "provision.sh"
IMAGE = "noble-server-cloudimg-amd64.img"
TOP = "runnerbox-0.0.1"
HOST_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFixture"
ADMIN_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIEZpeHR1cmU admin@example\n"

CONFIG = {
    "VMID": "900",
    "VM_NAME": "ci-box",
    "VM_CORES": "2",
    "VM_MEMORY_MB": "9216",
    "SYSTEM_DISK_GB": "32",
    "STORAGE": "local-zfs",
    "BRIDGE": "vmbr0",
    "VLAN_TAG": "20",
    "VM_ADDRESS": "198.51.100.10/24",
    "VM_GATEWAY": "198.51.100.1",
    "ADMIN_KEYS_SOURCE": "",
}

STUBS = {
    "id": '[ "$*" = -u ] && echo "${MOCK_UID:-0}"',
    "ip": '[ -z "$MOCK_SOURCE" ] || echo "$5 via 192.0.2.1 dev vmbr0 src $MOCK_SOURCE uid 0"',
    "findmnt": 'case "$5" in "$RB_ROOT"/run*) echo tmpfs ;; *) echo ext4 ;; esac',
    "wget": 'cp "$MOCK_STATE/web/$(basename "$4")" "$3"',
    "ssh-keygen": 'while [ "$1" != -f ]; do shift; done; echo private >"$2"; echo public >"$2.pub"',
    "systemctl": 'echo "systemctl $*" >>"$MOCK_STATE/log"',
    "netplan": 'echo "netplan $*" >>"$MOCK_STATE/log"',
    "socat": 'cp "$MOCK_STATE/console" "${3#CREATE:}"',
    "ssh": 'echo "$*" >>"$MOCK_STATE/ssh"; for last; do :; done; exec bash -c "$last"',
}
SUDO = """#!/usr/bin/env python3
import os, re, subprocess, sys
from pathlib import Path

assert sys.argv[1:4] == ["-n", "bash", "-c"], sys.argv
script, state = sys.argv[4], Path(os.environ["MOCK_STATE"])
host, vm = os.environ["RB_ROOT"], os.environ["MOCK_VM"]
with (state / "log").open("a") as log:
    log.write("vm " + script.replace("\\n", "; ") + "\\n")
    # Is the key in any file of the host at this moment, outside its tmpfs?
    for path in Path(host).rglob("*"):
        on_disk = not path.is_relative_to(Path(host, "run"))
        if on_disk and path.is_file() and os.environ["MOCK_KEY"].encode() in path.read_bytes():
            log.write(f"LEAK {path}\\n")
if "mkfs.xfs" in script:  # needs a real disk: check the syntax only
    sys.exit(subprocess.run(["bash", "-n", "-c", script]).returncode)
script = re.sub(r"(?<![\\w/])/(root|etc|run|usr)\\b", lambda m: vm + m[0], script)
sys.exit(subprocess.run(["bash", "-c", script]).returncode)
"""


class Host:
    """A staged hypervisor, a staged VM and a tiny release tarball."""

    def __init__(self, tmp: Path):
        self.root, self.vm, self.state = tmp / "host", tmp / "vm", tmp / "state"
        self.bin, self.inputs = tmp / "bin", tmp / "inputs"
        self.log = self.state / "log"
        for path in (self.bin, self.inputs, self.state / "web", self.vm / "root"):
            path.mkdir(parents=True)
        for name in ("qm", "pvesh"):
            shutil.copyfile(REPO / "tests/mocks" / name, self.bin / name)
        for name, body in STUBS.items():
            (self.bin / name).write_text(f"#!/bin/sh\n{body}\n")
        (self.bin / "sudo").write_text(SUDO)
        for path in self.bin.iterdir():
            path.chmod(0o755)

        self.write("run/.keep", "")
        self.write("sys/class/net/vmbr0/bridge/vlan_filtering", "0\n")
        self.rp_filter("all", "1")
        self.rp_filter("default", "1")
        self.write("etc/network/interfaces", "iface vmbr0 inet static\n")
        self.write("etc/pve/firewall/cluster.fw", "[OPTIONS]\n")
        self.write("etc/sysctl.d/local.conf", "")

        (self.state / "web" / IMAGE).write_text("an image")
        self.sums(hashlib.sha256(b"an image").hexdigest())
        self.console(f"root@ci-box\r\n{HOST_KEY} root@ci-box\r\n")

        self.release = self.inputs / f"{TOP}.tar.gz"
        self.installer = "exit 0"
        self.doctor = "exit 0"
        self.box_config = self.inputs / "box.env"
        sample = (REPO / "tests/box.env.sample").read_text()
        # The commented sample is the installer's own test config.
        self.box = dict(re.findall(r"^([A-Z_]+)=(.*)$", sample, flags=re.M))
        self.config = dict(CONFIG)
        self.config["ADMIN_KEYS_SOURCE"] = str(self.inputs / "admin.pub")
        (self.inputs / "admin.pub").write_text(ADMIN_KEY)
        self.key_file = self.root / "run" / "app.pem"

    def write(self, name: str, text: str) -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def rp_filter(self, name: str, value: str) -> None:
        self.write(f"proc/sys/net/ipv4/conf/{name}/rp_filter", f"{value}\n")

    def sums(self, digest: str) -> None:
        text = f"{'0' * 64} *other.img\n{digest} *{IMAGE}\n"
        (self.state / "web" / "SHA256SUMS").write_text(text)

    def console(self, keys: str) -> None:
        dashes = "-" * 5
        begin = f"{dashes}BEGIN SSH HOST KEY KEYS{dashes}"
        end = f"{dashes}END SSH HOST KEY KEYS{dashes}"
        text = f"[    0.000000] Linux\r\n{begin}\r\n{keys}{end}\r\nlogin: "
        (self.state / "console").write_text(text, newline="")

    def make_release(self) -> None:
        # The stub installer checks that everything is in place, as root would.
        body = (
            "#!/bin/sh\nset -e\n"
            f'grep -q "^SLOTS=" "$2"\n'
            f'grep -q "{KEY_BODY}" "{self.vm}/etc/runnerbox/app-key.pem"\n'
            f"echo installer ran\n{self.installer}\n"
        )
        with tarfile.open(self.release, "w:gz") as tar:
            info = tarfile.TarInfo(f"{TOP}/install/install.sh")
            info.size, info.mode = len(body), 0o755
            tar.addfile(info, io.BytesIO(body.encode()))
        command = self.vm / "usr/local/bin/runnerbox"
        command.parent.mkdir(parents=True, exist_ok=True)
        command.write_text(f'#!/bin/sh\necho "doctor: $1"\n{self.doctor}\n')
        command.chmod(0o755)

    def run(self, *args: str, key: str = "-", stdin: str | None = None, trace=False, **env: str):
        self.make_release()
        config = self.inputs / "provisioner.env"
        config.write_text("".join(f"{k}={v}\n" for k, v in self.config.items()))
        self.box_config.write_text("".join(f"{k}={v}\n" for k, v in self.box.items()))
        return subprocess.run(
            [
                "bash", *(["-x"] if trace else []), str(SCRIPT), "--config", str(config),
                "--box-config", str(self.box_config), "--release", str(self.release),
                *(["--key", key] if key else []), *args,
            ],
            input=pem() if stdin is None else stdin,
            capture_output=True,
            text=True,
            check=False,
            env={
                "PATH": f"{self.bin}:{os.environ['PATH']}",
                "RB_ROOT": str(self.root),
                "RB_WAIT_TRIES": "20",
                "RB_WAIT_SECONDS": "0.1",
                "PVE_MOCK_LOG": str(self.log),
                "MOCK_STATE": str(self.state),
                "MOCK_VM": str(self.vm),
                "MOCK_KEY": KEY_BODY,
                "MOCK_SOURCE": "192.0.2.5",
                **env,
            },
        )  # fmt: skip

    def calls(self, *names: str) -> list[str]:
        lines = self.log.read_text().splitlines() if self.log.exists() else []
        return [line for line in lines if not names or line.split()[0] in names]

    def snapshot(self) -> dict[str, bytes]:
        files = [path for path in self.root.rglob("*") if path.is_file()]
        return {str(path.relative_to(self.root)): path.read_bytes() for path in files}


@pytest.fixture
def host(tmp_path):
    return Host(tmp_path)


def pve_commands(cache: str, work: str, slot_disk: int = 40, net_tag: str = ",tag=20"):
    return [
        "pvesh get /cluster/nextid --vmid 900",
        "qm create 900 --name ci-box --ostype l26 --onboot 1 --cpu host --cores 2 --memory 9216"
        " --scsihw virtio-scsi-single"
        f" --scsi0 local-zfs:0,import-from={cache}/{IMAGE},backup=0,discard=on"
        f" --scsi1 local-zfs:{slot_disk},backup=0,discard=on"
        " --ide2 local-zfs:cloudinit --boot order=scsi0 --serial0 socket --vga serial0"
        f" --net0 virtio,bridge=vmbr0{net_tag}"
        f" --ciuser provision --sshkeys {work}/id.pub"
        " --ipconfig0 ip=198.51.100.10/24,gw=198.51.100.1 --nameserver 192.0.2.53",
        "qm disk resize 900 scsi0 32G",
        "qm start 900",
    ]


# --- Dry run and the full run ---------------------------------------------------


def test_dry_run_prints_every_command_in_order_and_changes_nothing(host):
    before = host.snapshot()
    proc = host.run("--dry-run", key="")
    print(proc.stdout, proc.stderr)
    assert proc.returncode == 0, proc.stderr
    printed = re.findall(r"^provision: would run: ((?:qm|pvesh) .*)$", proc.stdout, flags=re.M)
    cache, work = f"{host.root}/var/cache/runnerbox", f"{host.root}/run/runnerbox-provision"
    assert printed == pve_commands(cache, work)
    assert proc.stdout.endswith("provision: done (dry run, nothing changed)\n")
    assert host.calls() == []
    assert host.snapshot() == before
    assert not (host.state / "ssh").exists()


def test_dry_run_reports_preflight_problems_and_goes_on(host):
    proc = host.run("--dry-run", key="", MOCK_UID="1000")
    assert proc.returncode == 0
    assert "not running as root" in proc.stderr
    assert "a real run would stop here with exit code 3" in proc.stdout
    assert "would run: qm start 900" in proc.stdout


def test_full_run_builds_installs_and_runs_doctor(host):
    proc = host.run()
    print(proc.stdout, proc.stderr)
    assert proc.returncode == 0, proc.stderr
    work = re.search(r"--sshkeys (\S+)/id\.pub", host.log.read_text())[1]
    cache = f"{host.root}/var/cache/runnerbox"
    assert host.calls("qm", "pvesh") == pve_commands(cache, work)
    tail = [
        "installer ran", "provision: installer exit code 0",
        "doctor: doctor", "provision: doctor exit code 0",
    ]  # fmt: skip
    assert "\n".join(tail) in proc.stdout
    assert (host.vm / "etc/runnerbox/app-key.pem").read_text() == pem()
    assert (host.vm / "etc/runnerbox/app-key.pem").stat().st_mode & 0o777 == 0o600
    assert (host.vm / "etc/runnerbox/admin-keys.pub").read_text() == ADMIN_KEY
    assert not (host.vm / "run/runnerbox-staged/box.env").exists()
    # The throwaway SSH key pair and its directory are gone.
    assert not Path(work).exists()


def test_ssh_trusts_only_the_key_from_the_console_and_forwards_no_agent(host):
    seen = host.state / "known"
    stub = host.bin / "ssh"
    copy = f'for o; do case $o in UserKnownHostsFile=*) cp "${{o#*=}}" "{seen}" ;; esac; done\n'
    stub.write_text(stub.read_text().replace("#!/bin/sh\n", f"#!/bin/sh\n{copy}"))
    assert host.run().returncode == 0
    assert seen.read_text() == f"198.51.100.10 {HOST_KEY}\n"
    for option in ("StrictHostKeyChecking=yes", "ForwardAgent=no", "IdentitiesOnly=yes"):
        assert option in (host.state / "ssh").read_text()


# --- Sizes, backups, network card -------------------------------------------------


@pytest.mark.parametrize(("slots", "disk_gb", "total"), [("1", "15", 15), ("3", "15", 45)])
def test_slot_disk_follows_the_box_config(host, slots, disk_gb, total):
    host.box.update(SLOTS=slots, SLOT_DISK_GB=disk_gb)
    assert host.run().returncode == 0
    (create,) = [line for line in host.calls("qm") if line.startswith("qm create")]
    assert f" --scsi1 local-zfs:{total},backup=0" in create


def test_every_disk_is_excluded_from_backups(host):
    assert host.run().returncode == 0
    (create,) = [line for line in host.calls("qm") if line.startswith("qm create")]
    disks = re.findall(r"--(?:scsi|virtio|sata)\d+ (\S+)", create)
    assert len(disks) == 2
    assert all("backup=0" in disk.split(",") for disk in disks)


def test_no_tag_means_an_untagged_card_and_no_filter_check(host):
    host.config["VLAN_TAG"] = ""
    host.rp_filter("all", "2")
    proc = host.run()
    assert proc.returncode == 0, proc.stderr
    assert " --net0 virtio,bridge=vmbr0 " in "\n".join(host.calls("qm"))


def test_a_small_vm_is_warned_about(host):
    host.config["VM_MEMORY_MB"] = "4096"
    assert "VM_MEMORY_MB is below 9216" in host.run().stdout


# --- What the host keeps ----------------------------------------------------------


def test_the_host_network_sysctls_and_firewall_are_never_touched(host):
    before = host.snapshot()
    assert host.run().returncode == 0
    after = host.snapshot()
    ours = ("run/", "var/cache/runnerbox/", "sys/class/net/vmbr0v20/", "proc/sys/net/ipv4/conf/")
    assert {k: v for k, v in after.items() if not k.startswith(ours)} == {
        k: v for k, v in before.items() if not k.startswith(ours)
    }
    for name in ("all", "default"):
        path = f"proc/sys/net/ipv4/conf/{name}/rp_filter"
        assert after[path] == before[path]
    for call in host.calls("qm", "pvesh"):
        assert "firewall" not in call


def test_the_script_names_no_network_or_firewall_file_or_command():
    code = [line for line in SCRIPT.read_text().splitlines() if not line.lstrip().startswith("#")]
    text = "\n".join(code)
    forbidden = (
        r"/etc/network", r"/etc/pve", r"pve-firewall", r"firewall=", r"\bifreload\b", r"\bifup\b",
        r"\bbrctl\b", r"\bip link\b", r"\bbridge vlan\b", r"\biptables\b", r"\bnft\b", r"\.fw\b",
    )  # fmt: skip
    assert [pattern for pattern in forbidden if re.search(pattern, text)] == []


# --- The App key ------------------------------------------------------------------


def key_stays_off_the_host(host: Host, proc) -> None:
    assert "LEAK" not in host.log.read_text()
    for name, data in host.snapshot().items():
        assert KEY_BODY.encode() not in data, name
    logs = host.log.read_text() + (host.state / "ssh").read_text() + proc.stdout + proc.stderr
    assert KEY_BODY not in logs


def test_key_from_stdin_never_touches_the_host(host):
    proc = host.run()
    assert proc.returncode == 0, proc.stderr
    key_stays_off_the_host(host, proc)


def test_key_never_shows_in_a_bash_trace(host):
    proc = host.run(trace=True)
    assert proc.returncode == 0
    assert "+ " in proc.stderr
    key_stays_off_the_host(host, proc)


def test_key_from_a_tmpfs_is_delivered_then_shredded(host):
    host.key_file.write_text(pem())
    proc = host.run(key=str(host.key_file), stdin="")
    assert proc.returncode == 0, proc.stderr
    assert not host.key_file.exists()
    key_stays_off_the_host(host, proc)


def test_key_on_a_disk_is_refused_before_anything_is_built(host):
    staged = host.inputs / "app.pem"
    staged.write_text(pem())
    proc = host.run(key=str(staged), stdin="")
    assert proc.returncode == 2
    assert "the App key is on a disk" in proc.stderr
    assert host.calls() == []


def test_a_key_that_is_not_a_key_is_refused(host):
    proc = host.run(stdin="hello\n")
    assert proc.returncode == 2
    assert "not a PEM private key" in proc.stderr
    assert host.calls() == []


# --- Host preflight ---------------------------------------------------------------


@pytest.mark.parametrize("name", ["all", "default"])
@pytest.mark.parametrize("value", ["0", "2"])
def test_a_tagged_card_needs_strict_reverse_path_filtering(host, name, value):
    host.rp_filter(name, value)
    proc = host.run()
    print(proc.stderr)
    assert proc.returncode == 3
    assert f"reverse-path filtering is not strict: {name} reads {value}" in proc.stderr
    assert host.calls() == []


def test_a_loose_vlan_interface_after_boot_stops_the_vm(host):
    proc = host.run(PVE_MOCK_NEW_RP="2")
    assert proc.returncode == 3
    assert "vmbr0v20=2 eno1.20=2" in proc.stderr
    assert host.calls("qm")[-1] == "qm stop 900"
    # Nothing was copied to the VM; the last word to it was the SSH test.
    assert host.calls("vm") == ["vm true"]


def test_a_vlan_aware_bridge_has_no_interface_to_check(host):
    host.write("sys/class/net/vmbr0/bridge/vlan_filtering", "1\n")
    stub = host.bin / "qm"
    stub.write_text(stub.read_text().replace("if nic:", "if False:"))
    assert host.run().returncode == 0


def test_a_missing_vlan_bridge_stops_the_vm(host):
    stub = host.bin / "qm"
    stub.write_text(stub.read_text().replace("if nic:", "if False:"))
    proc = host.run()
    assert proc.returncode == 3
    assert "vmbr0v20 is missing" in proc.stderr


PREFLIGHT = {
    "not root": ({"MOCK_UID": "1000"}, "not running as root"),
    "host not trusted": ({"MOCK_SOURCE": "203.0.113.9"}, "is not in TRUSTED_SSH_CIDR"),
    "no route": ({"MOCK_SOURCE": ""}, "(unknown) is not in TRUSTED_SSH_CIDR"),
    "id taken": ({"PVE_MOCK_FAIL": "nextid"}, "VM id 900 is not free"),
}


@pytest.mark.parametrize("name", PREFLIGHT)
def test_exit_3_builds_nothing(host, name):
    env, message = PREFLIGHT[name]
    proc = host.run(**env)
    assert proc.returncode == 3
    assert message in proc.stderr
    assert host.calls("qm") == []


def test_an_unknown_bridge_is_refused(host):
    host.config["BRIDGE"] = "vmbr9"
    proc = host.run()
    assert proc.returncode == 3
    assert "vmbr9 is not a bridge" in proc.stderr


# --- Failures on the way ----------------------------------------------------------


def test_a_wrong_image_checksum_builds_nothing(host):
    host.sums("f" * 64)
    proc = host.run()
    assert proc.returncode == 1
    assert "does not match" in proc.stderr
    assert host.calls("qm") == []
    assert not list((host.root / "var/cache/runnerbox").iterdir())


def test_a_good_cached_image_is_not_downloaded_again(host):
    host.write(f"var/cache/runnerbox/{IMAGE}", "an image")
    (host.state / "web" / IMAGE).unlink()
    assert host.run().returncode == 0


@pytest.mark.parametrize("step", ["qm create", "qm disk resize", "qm start"])
def test_a_failed_qm_step_stops_the_run_and_names_the_vm(host, step):
    proc = host.run(PVE_MOCK_FAIL=step)
    assert proc.returncode == 1
    assert "qm destroy 900 --purge" in proc.stderr
    assert host.calls("qm")[-1].startswith(step)
    assert host.calls("vm") == []


def test_no_host_key_on_the_console_means_no_connection(host):
    host.console("")
    proc = host.run()
    assert proc.returncode == 1
    assert "no SSH host key on its console" in proc.stderr
    assert not (host.state / "ssh").exists()


def test_ipv6_stays_off_after_a_reboot(host):
    """networkd overrides the sysctl for a card it gives a link-local address."""
    host.run()
    netplan = host.vm / "etc/netplan/90-runnerbox-no-ipv6.yaml"
    assert netplan.read_text() == (
        "network:\n  version: 2\n  ethernets:\n    eth0:\n"
        "      link-local: []\n      accept-ra: false\n"
    )
    assert netplan.stat().st_mode & 0o777 == 0o600
    assert host.calls("netplan") == ["netplan generate"]


@pytest.mark.parametrize("installer", ["exit 0", "exit 1"])
def test_root_logs_in_on_the_serial_console_even_when_the_installer_fails(host, installer):
    host.installer = installer
    host.run()
    unit = "serial-getty@ttyS0.service"
    dropin = host.vm / f"etc/systemd/system/{unit}.d/runnerbox-autologin.conf"
    agetty = "/sbin/agetty --autologin root --keep-baud 115200,57600,38400,9600 - $TERM"
    assert dropin.read_text() == f"[Service]\nExecStart=\nExecStart=-{agetty}\n"
    assert host.calls("systemctl") == ["systemctl daemon-reload", f"systemctl restart {unit}"]


@pytest.mark.parametrize("code", [1, 2, 3])
def test_a_failing_installer_is_reported(host, code):
    host.installer = f"exit {code}"
    proc = host.run()
    print(proc.stdout, proc.stderr)
    assert proc.returncode == 5
    assert f"provision: installer exit code {code}" in proc.stdout
    assert "doctor:" not in proc.stdout


@pytest.mark.parametrize(("installer", "doctor"), [("exit 0", "exit 1"), ("exit 4", "exit 0")])
def test_a_probe_that_gets_through_fails_the_run(host, installer, doctor):
    host.installer = installer
    host.doctor = f'echo "FAIL root probe trusted-target: reached"\n{doctor}'
    proc = host.run()
    print(proc.stdout, proc.stderr)
    assert proc.returncode == 4
    assert "FAIL root probe trusted-target: reached" in proc.stdout
    assert "doctor failed: do not use this box" in proc.stderr


def test_a_doctor_that_is_not_built_yet_is_not_a_pass(host):
    host.doctor = "exit 20"
    assert host.run().returncode == 4


# --- Config and usage -------------------------------------------------------------

BAD_CONFIG = [
    ("VMID", "99"), ("VMID", "x"), ("VM_NAME", "a_b"), ("VM_CORES", "0"), ("VM_MEMORY_MB", "4G"),
    ("SYSTEM_DISK_GB", "5"), ("STORAGE", "a,b"), ("BRIDGE", "vmbr0,firewall=1"),
    ("VLAN_TAG", "4095"), ("VLAN_TAG", "0"), ("VM_ADDRESS", "198.51.100.10"),
    ("VM_ADDRESS", "198.51.100.10/33"), ("VM_ADDRESS", "198.51.100.256/24"),
    ("VM_GATEWAY", "gw"), ("ADMIN_KEYS_SOURCE", "/nonexistent"), ("VM_NAME", ""),
]  # fmt: skip
BAD_BOX = [
    ("SLOTS", "9"), ("SLOT_DISK_GB", "x"), ("SLOT_DISK_SHARED", "yes"),
    ("GITHUB_APP_KEY_FILE", "/run/key.pem"), ("ADMIN_USER", "provision"), ("DNS_RESOLVER", ""),
]  # fmt: skip


@pytest.mark.parametrize(("key", "value"), BAD_CONFIG)
def test_a_bad_provisioner_value_is_refused(host, key, value):
    host.config[key] = value
    proc = host.run()
    assert proc.returncode == 2, proc.stderr
    assert key in proc.stderr
    assert host.calls() == []


@pytest.mark.parametrize(("key", "value"), BAD_BOX)
def test_a_bad_box_value_is_refused(host, key, value):
    host.box[key] = value
    proc = host.run()
    assert proc.returncode == 2, proc.stderr
    assert key in proc.stderr
    assert host.calls() == []


def test_an_unknown_key_is_refused_by_the_shared_reader(host):
    host.config["SLOTS"] = "2"
    proc = host.run()
    assert proc.returncode == 2
    assert "unknown-key: SLOTS is not a known key" in proc.stderr


def test_a_private_key_is_never_taken_for_the_admin_keys(host):
    (host.inputs / "admin.pub").write_text(pem())
    proc = host.run()
    assert proc.returncode == 2
    assert "public keys only" in proc.stderr


def test_usage_errors():
    for args in ([], ["--config"], ["--force"]):
        proc = subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True)
        assert proc.returncode == 2
        assert "usage:" in proc.stderr


def test_example_holds_every_key_once_as_a_placeholder():
    lines = (PROVISIONER / "provisioner.env.example").read_text().splitlines()
    lines = [line for line in lines if line and not line.startswith("#")]
    keys = [re.fullmatch(r"([A-Z_]+)=\[placeholder: [^\]]+\]", line).group(1) for line in lines]
    assert keys == list(CONFIG)
