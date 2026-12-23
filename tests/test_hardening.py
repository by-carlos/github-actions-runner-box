"""The box hardening step against a staged root (plan stage S13).

The step runs through the real installer, with the stand-in commands and the
``Box`` of ``test_installer.py``. Where the machine has nft and unprivileged
user namespaces, the rendered table is also loaded into a throwaway network
namespace, so the kernel itself accepts it; the box's own table is never
touched.
"""

from __future__ import annotations

import configparser
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from test_installer import ADMIN_KEYS, REPO, SSH_KEYS, Box, step_lines

NFT_FILE = "/etc/runnerbox/runnerbox.nft"
SSHD_FILE = "/etc/ssh/sshd_config.d/00-runnerbox.conf"
CLOUD_SUDOERS = "/etc/sudoers.d/90-cloud-init-users"
# Design D8's reject set, in its order.
REJECT_SET = [
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16",
    "192.0.0.0/24", "198.18.0.0/15", "224.0.0.0/4", "255.255.255.255",
]  # fmt: skip
SLOT_RULE = re.compile(r"^meta skuid @slot_ids (.*) counter reject$")


@pytest.fixture
def box(tmp_path: Path) -> Box:
    return Box(tmp_path)


def install(box, **values: str):
    box.values.update(values)
    proc = box.install()
    assert proc.returncode == 0, proc.stderr
    return proc


def rules(text: str, chain: str) -> list[str]:
    """The rules of one chain of the rendered table, comments left out."""
    body = re.search(rf"^\tchain {chain} {{\n(.*?)^\t}}$", text, re.M | re.S)
    assert body, f"no chain {chain}"
    lines = (line.strip() for line in body[1].splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def elements(text: str, name: str) -> str:
    found = re.search(rf"^\tset {name} {{.*?elements = {{ (.*?) }}", text, re.M | re.S)
    assert found, f"no set {name}"
    return found[1]


def hardening_log(proc) -> str:
    """The step's own lines: those between the step before it and its result."""
    lines = proc.stdout.splitlines()
    end = next(i for i, line in enumerate(lines) if line.startswith("[step] hardening"))
    start = max(i for i, line in enumerate(lines[:end]) if line.startswith("[step]"))
    return "\n".join(lines[start + 1 : end + 1])


# --- The rendered table -------------------------------------------------------


def test_one_reject_rule_per_range_and_the_router_on_every_slot_id(box):
    install(box)
    table = box.read(NFT_FILE)
    print(table)
    assert "table inet runnerbox {" in table  # the name of D-21
    assert "@" not in re.sub(r"@(slot_ids|trusted)\b", "", table), "a placeholder is left"

    refused = [m[1] for rule in rules(table, "output") if (m := SLOT_RULE.match(rule))]
    addresses = [r.removeprefix("ip daddr ") for r in refused if r.startswith("ip daddr ")]
    assert addresses == ["127.0.0.0/8", *REJECT_SET, "198.51.100.1"]
    assert {"fib daddr type local", "meta nfproto ipv6", "ct direction reply"} <= set(refused)

    uids = [box.account(f"rbslot{slot}")[2] for slot in (1, 2)]
    assert elements(table, "slot_ids") == ", ".join([*uids, "1000000-1065535", "1065536-1131071"])
    assert box.mode(NFT_FILE) == "644 root:root"


def test_no_router_address_leaves_its_rule_out(box):
    install(box, ROUTER_WAN_IP="")
    text = box.read(NFT_FILE)
    assert "ROUTER_WAN_IP" not in text
    assert rules(text, "output")[-1].startswith("meta skuid @slot_ids ip daddr 255.255.255.255 ")


def test_the_only_accept_for_slots_is_the_dns_stub(box):
    install(box)
    hook, *found = rules(box.read(NFT_FILE), "output")
    assert hook == "type filter hook output priority filter; policy accept;"
    assert all(rule.startswith("meta skuid @slot_ids ") for rule in found)
    accepts = [rule for rule in found if not SLOT_RULE.match(rule)]
    assert accepts == [
        "meta skuid @slot_ids ip daddr 127.0.0.53 meta l4proto { tcp, udp } th dport 53 accept"
    ]


def test_slot_rejects_come_before_any_established_accept(box):
    install(box)
    lines = [line.strip() for line in box.read(NFT_FILE).splitlines()]
    rejects = [i for i, line in enumerate(lines) if SLOT_RULE.match(line)]
    accepts = [i for i, line in enumerate(lines) if re.match(r"ct state .*accept", line)]
    assert rejects and accepts
    assert max(rejects) < min(accepts)
    # And none in the slots' own chain, where the order decides.
    assert not any("ct state" in rule for rule in rules(box.read(NFT_FILE), "output"))


@pytest.mark.parametrize(
    ("listen", "exporter", "ports"),
    [
        ("", "no", None),
        ("192.0.2.10:9101", "no", "9101"),
        ("", "yes", "9100"),
        ("192.0.2.10:9101", "yes", "9101, 9100"),
        ("192.0.2.10:9100", "no", "9100"),
    ],
)
def test_input_admits_ssh_and_metrics_from_the_trusted_range_only(box, listen, exporter, ports):
    trusted = "192.0.2.0/24,203.0.113.7"
    box.values.update(METRICS_LISTEN=listen, NODE_EXPORTER=exporter, TRUSTED_SSH_CIDR=trusted)
    # The node_exporter step comes later and may fail on its own download.
    assert "hardening changed" in step_lines(box.install())
    text = box.read(NFT_FILE)
    expected = [
        "type filter hook input priority filter; policy drop;",
        'iif "lo" accept',
        "ct state established,related accept",
        "ip saddr @trusted tcp dport 22 accept",
    ]
    if ports:
        expected.append(f"ip saddr @scrapers tcp dport {{ {ports} }} accept")
    assert rules(text, "input") == expected
    assert elements(text, "trusted") == "192.0.2.0/24, 203.0.113.7"
    assert elements(text, "scrapers") == elements(text, "trusted")


def test_a_scraper_of_its_own_gets_the_metrics_ports_and_no_ssh(box):
    box.values.update(
        METRICS_LISTEN="192.0.2.10:9101",
        TRUSTED_SSH_CIDR="192.0.2.0/24",
        METRICS_CIDR="198.51.100.7,203.0.113.0/28",
    )
    install(box)
    text = box.read(NFT_FILE)
    assert elements(text, "trusted") == "192.0.2.0/24"
    assert elements(text, "scrapers") == "198.51.100.7, 203.0.113.0/28"
    assert rules(text, "input")[-2:] == [
        "ip saddr @trusted tcp dport 22 accept",
        "ip saddr @scrapers tcp dport { 9101 } accept",
    ]


def test_slots_of_an_earlier_larger_size_stay_covered(box):
    install(box, SLOTS="3")
    before = elements(box.read(NFT_FILE), "slot_ids")
    install(box, SLOTS="1")
    assert elements(box.read(NFT_FILE), "slot_ids") == before


def namespace_nft(*args: str) -> subprocess.CompletedProcess[str]:
    path = f"{os.environ['PATH']}:/usr/sbin:/sbin"
    return subprocess.run(
        ["unshare", "-rn", "sh", "-c", *args],
        capture_output=True,
        text=True,
        check=False,
        env={"PATH": path},
    )


@pytest.mark.parametrize("optional", [True, False], ids=["all-values", "no-optional-values"])
def test_the_kernel_accepts_the_table(box, optional):
    if not shutil.which("unshare") or namespace_nft("nft list tables").returncode != 0:
        pytest.skip("no nft in an unprivileged network namespace on this machine")
    if optional:
        # Overlapping trusted ranges are fine too.
        install(
            box,
            METRICS_LISTEN="192.0.2.10:9101",
            TRUSTED_SSH_CIDR="192.0.2.0/24,192.0.2.7",
            METRICS_CIDR="198.51.100.7,198.51.100.0/28",
        )
    else:
        install(box, ROUTER_WAN_IP="")
    file = str(box.path(NFT_FILE))
    # Checked, then loaded twice: the second load replaces the table.
    script = 'nft -c -f "$1" && nft -f "$1" && nft -f "$1" && nft list ruleset'
    proc = namespace_nft(script, "sh", file)
    print(proc.stdout)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.count("table inet runnerbox") == 1
    assert len(re.findall(r"meta skuid @slot_ids .* reject", proc.stdout)) == 13 + optional


# --- Config values ------------------------------------------------------------


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("TRUSTED_SSH_CIDR", ""),
        ("TRUSTED_SSH_CIDR", "192.0.2.0/33"),
        ("TRUSTED_SSH_CIDR", "192.0.2.0/24,"),
        ("TRUSTED_SSH_CIDR", "lan.example"),  # nft would look it up in DNS
        ("METRICS_CIDR", "198.51.100.7/33"),
        ("METRICS_CIDR", ",198.51.100.7"),
        ("METRICS_CIDR", "scraper.example"),
        ("ROUTER_WAN_IP", "198.51.100.256"),
        ("ROUTER_WAN_IP", "0.0.0.0/0"),
        ("METRICS_LISTEN", "9101"),
        ("METRICS_LISTEN", "192.0.2.10:65536"),
    ],
)
def test_a_bad_network_value_changes_nothing(box, key, value):
    box.values[key] = value
    before = box.snapshot()
    proc = box.install()
    assert proc.returncode == 2
    assert f"config error: {key}: " in proc.stderr
    assert step_lines(proc) == []
    assert box.snapshot() == before


# --- Applying it, and running again -------------------------------------------


def test_second_run_reports_no_change(box):
    first = install(box)
    print(hardening_log(first))
    assert "hardening changed" in step_lines(first)
    second = install(box)
    print(hardening_log(second))
    assert hardening_log(second) == "[step] hardening ok"


def test_everything_is_applied_once(box):
    install(box)
    commands = [line.replace(str(box.root), "") for line in box.log]
    wanted = [
        "sysctl -q -e -p /etc/sysctl.d/zz-runnerbox.conf",
        "apparmor_parser -r /etc/apparmor.d/usr.bin.rootlesskit",
        "systemctl restart systemd-journald.service",
        f"nft -f {NFT_FILE}",
        "systemctl try-reload-or-restart ssh.service",
    ]
    assert [line for line in commands if line in wanted] == wanted
    # The table is in the kernel before any unit starts.
    start = next(i for i, line in enumerate(commands) if line.startswith("systemctl start "))
    assert commands.index(f"nft -f {NFT_FILE}") < start


@pytest.mark.parametrize(
    ("fails", "name"),
    [
        ("^sysctl ", "/etc/sysctl.d/zz-runnerbox.conf"),
        ("^apparmor_parser ", "/etc/apparmor.d/usr.bin.rootlesskit"),
        ("^systemctl restart systemd-journald", "/etc/systemd/journald.conf.d/runnerbox.conf"),
        ("^nft -f", NFT_FILE),
        ("^systemctl try-reload-or-restart ssh", SSHD_FILE),
    ],
)
def test_a_file_that_was_not_applied_is_applied_by_the_next_run(box, fails, name):
    proc = box.install(MOCK_FAIL=fails)
    assert proc.returncode == 1
    assert step_lines(proc)[-1] == "hardening fail (exit 1)"
    assert not box.path(name).exists()
    install(box)
    assert box.path(name).exists()
    assert any(re.search(fails, line) for line in box.log)


def test_a_table_removed_from_the_kernel_is_loaded_again(box):
    install(box)
    (box.state / "table").unlink()
    proc = install(box)
    assert "hardening changed" in step_lines(proc)
    assert (box.state / "table").read_text() == box.read(NFT_FILE)


def test_ipv6_off_and_journal_capped(box):
    install(box)
    sysctl = box.read("/etc/sysctl.d/zz-runnerbox.conf")
    for scope in ("all", "default"):
        assert f"net.ipv6.conf.{scope}.disable_ipv6 = 1\n" in sysctl
    journal = box.read("/etc/systemd/journald.conf.d/runnerbox.conf").splitlines()
    assert journal[1:] == ["[Journal]", "Storage=persistent", "SystemMaxUse=1G"]


# --- The boot unit ------------------------------------------------------------


def test_boot_unit_is_enabled_and_loads_the_table_before_the_slots(box):
    install(box)
    assert "runnerbox-nft.service" in (box.state / "enabled").read_text().split()

    unit = configparser.ConfigParser(strict=False, interpolation=None)
    unit.optionxform = str
    unit.read_string(box.read("/etc/systemd/system/runnerbox-nft.service"))
    # A unit cannot be ordered before a template (runnerbox-slot@.service), so
    # it is ordered before sysinit.target: systemd starts every unit with
    # default dependencies, the slots included, after that target.
    assert unit["Unit"]["DefaultDependencies"] == "no"
    assert "sysinit.target" in unit["Unit"]["Before"].split()
    assert unit["Install"]["WantedBy"] == "sysinit.target"

    command = unit["Service"]["ExecStart"].split()
    assert command == ["/usr/sbin/nft", "-f", NFT_FILE]
    assert "table inet runnerbox {" in box.read(command[-1])
    assert unit["Service"]["RemainAfterExit"] == "yes"
    assert "ExecStop" not in unit["Service"]


def test_slot_units_keep_the_default_dependencies():
    # The other half of the ordering above, for units of later stages too.
    for path in (REPO / "install" / "systemd").glob("*"):
        if path.name != "runnerbox-nft.service":
            assert "DefaultDependencies" not in path.read_text(), path.name


# --- Access -------------------------------------------------------------------


def test_sshd_admits_the_admin_only_and_keys_only(box):
    # What Ubuntu's cloud image has; sshd takes the first value it reads.
    box.write("/etc/ssh/sshd_config.d/50-cloud-init.conf", "PasswordAuthentication yes\n")
    install(box)
    files = sorted(path.name for path in box.path("/etc/ssh/sshd_config.d").iterdir())
    assert files[0] == Path(SSHD_FILE).name
    settings = box.read(SSHD_FILE).splitlines()
    for line in ("AllowUsers boxadmin", "AuthenticationMethods publickey", "PermitRootLogin no",
                 "PasswordAuthentication no", "KbdInteractiveAuthentication no",
                 "AuthorizedKeysFile /etc/ssh/authorized_keys.d/%u"):  # fmt: skip
        assert line in settings


def test_another_file_that_admits_more_users_is_refused(box):
    box.write("/etc/ssh/sshd_config.d/60-other.conf", "AllowUsers ubuntu\n")
    proc = box.install()
    assert proc.returncode == 1
    assert "sshd does not use exactly 'allowusers boxadmin'" in proc.stderr


def test_another_file_that_names_other_key_files_is_refused(box):
    box.write("/etc/ssh/sshd_config.d/00-a.conf", "AuthorizedKeysFile .ssh/authorized_keys\n")
    proc = box.install()
    assert proc.returncode == 1
    assert "sshd does not use exactly 'authorizedkeysfile " in proc.stderr


def tree(box) -> list[str]:
    """The files that grant access, as paths under the staged root."""
    found = [*box.path("/etc/sudoers.d").glob("*"), *box.root.rglob("authorized_keys*")]
    found += box.path("/etc/ssh/authorized_keys.d").glob("*")
    return sorted("/" + str(path.relative_to(box.root)) for path in found if path.is_file())


def test_provisioning_access_is_removed(box):
    accounts = "ubuntu:x:1000:1000::/home/ubuntu:/bin/bash\n"
    box.write("/etc/passwd", box.read("/etc/passwd") + accounts)
    box.write("/etc/group", box.read("/etc/group") + "ubuntu:x:1000:\n")
    box.write("/etc/sudoers", "root ALL=(ALL:ALL) ALL\n%sudo ALL=(ALL:ALL) ALL\n")
    box.write(CLOUD_SUDOERS, "ubuntu ALL=(ALL) NOPASSWD:ALL\n")
    other = "ssh-ed25519 AAAAother provisioning@example\n"
    for name in ("/root/.ssh/authorized_keys", "/home/ubuntu/.ssh/authorized_keys",
                 "/home/ubuntu/.ssh/authorized_keys2",
                 "/home/boxadmin/.ssh/authorized_keys",
                 "/home/boxadmin/.ssh/authorized_keys2"):  # fmt: skip
        box.write(name, other)
    print("before:", *tree(box), sep="\n  ")
    proc = install(box)
    print("after:", *tree(box), sep="\n  ")
    print(re.sub(re.escape(str(box.root)), "", hardening_log(proc)))

    assert tree(box) == [SSH_KEYS]
    assert box.read(SSH_KEYS) == ADMIN_KEYS
    assert "boxadmin" not in box.read("/etc/sudoers")
    assert "boxadmin" not in box.members("sudo")


def test_admin_that_is_the_cloud_user_loses_sudo_and_keeps_the_key(box):
    box.write(CLOUD_SUDOERS, "boxadmin ALL=(ALL) NOPASSWD:ALL\n")
    install(box)
    assert tree(box) == [SSH_KEYS]


def test_admin_with_another_sudo_rule_fails_the_step(box):
    box.write("/etc/sudoers.d/50-site", "boxadmin ALL=(ALL) NOPASSWD:ALL\n")
    proc = box.install()
    assert proc.returncode == 1
    assert "the admin user boxadmin may use sudo" in proc.stderr
    assert step_lines(proc)[-1] == "hardening fail (exit 1)"
