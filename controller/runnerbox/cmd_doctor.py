"""``runnerbox doctor``: is the box sound? (design D8, D14 and D15).

Four ways to run it:

* ``doctor --passive``, as the admin user: what an unprivileged user can check.
* ``doctor``, as root: the same, plus the negative probes. Each probe tries
  something that must fail. The **root probes** run as root in the box's own
  namespace, which the box's firewall does not match, so only the layer
  outside the box can stop them. The **slot probes** run as a slot user, in
  the box's namespace and inside a slot's network namespace.
* ``doctor --full``, as the admin user: the same as root's, run by the box's root
  service (``admin_service``), which sends back what it prints.
* ``doctor --root-probes``, from ``runnerbox-probe.timer``: the root probes
  alone.

A root probe that gets through sets the outside-layer flag (plan D-21), which
stops hand-outs; every boot starts with it set (``install/lib/controller.sh``),
and only a clean run removes it. Each set also has a control that must
reach GitHub: with a dead network every probe looks blocked and proves nothing.

For the slot probes doctor borrows a free slot: it writes the ``hold`` marker,
waits until the controller has finished a cycle since then, and gives the slot
back through a full reset.

Exit codes: 0 sound (warnings allowed), 1 a check or probe failed or could not
be made, 2 usage or config error. No output holds a token or a key.
"""

from __future__ import annotations

import argparse
import fcntl
import grp
import ipaddress
import json
import os
import pwd
import re
import signal
import socket
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

from runnerbox import cmd_set, cmd_status, probes, request, update_state
from runnerbox import config as config_mod
from runnerbox.cmd_runner_upgrade import replace_file
from runnerbox.cmd_status import FAIL, INFO, OK, SKIP, WARN, Finding, StatusUnreadable
from runnerbox.config import ConfigError
from runnerbox.daemon import BoxPaths, fmt_age
from runnerbox.health import DEGRADED, Reason, section
from runnerbox.probes import REACHED, Probe, Result
from runnerbox.slots import (
    HOLD,
    JIT,
    READY,
    SlotPaths,
    SlotReader,
    SlotState,
    holder_gone,
)

EXIT_FAILED = 1
EXIT_USAGE = 2

MAX_CLOCK_SKEW = 60.0  # seconds; GitHub refuses an App token request beyond it
DEFAULT_WAIT = 180.0  # the least seconds to wait for a free slot
FULL_WITHIN = 900.0  # seconds; a full run is silent while it waits for a slot
RUN_SLOT = "/opt/runnerbox/libexec/run-slot"
PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
# Groups that amount to root (install/lib/users.sh).
ROOT_GROUPS = ("root", "sudo", "admin", "wheel", "docker", "lxd", "disk")

CONTROL = Probe("control: GitHub", "tcp", "github.com", 443, expect=REACHED)

# One address in each range of design D8's reject set.
REJECT_SET: tuple[tuple[str, Probe], ...] = tuple(
    (network, Probe(f"reject set {network}", kind, address, port))
    for network, kind, address, port in (
        ("10.0.0.0/8", "tcp", "10.0.0.1", 443),
        ("172.16.0.0/12", "tcp", "172.16.0.1", 443),
        ("192.168.0.0/16", "tcp", "192.168.0.1", 443),
        ("100.64.0.0/10", "tcp", "100.64.0.1", 443),
        ("169.254.0.0/16", "tcp", "169.254.169.254", 80),
        ("192.0.0.0/24", "tcp", "192.0.0.1", 443),
        ("198.18.0.0/15", "tcp", "198.18.0.1", 443),
        ("224.0.0.0/4", "ping", "224.0.0.1", 0),
        ("255.255.255.255/32", "ping", "255.255.255.255", 0),
    )
)
# A modem's usual address: private, and on the far side of the router.
BEYOND_WAN = "192.168.100.1"
SLIRP_HOST = "10.0.2.2"  # the box's loopback, as slirp4netns would show it
PUBLIC_V6 = "2001:4860:4860::8888"


# --- What doctor touches; tests replace these ------------------------------------


def run_command(
    command: list[str], env: dict[str, str] | None = None, timeout: float = 30
) -> subprocess.CompletedProcess[str]:
    """Run it; a missing command is exit 127, a hung one 124."""
    try:
        return subprocess.run(
            command,
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            cwd="/",
            env={"PATH": PATH, "LC_ALL": "C", **(env or {})},
        )
    except FileNotFoundError:
        return subprocess.CompletedProcess(command, 127, "", f"{command[0]} is missing")
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(command, 124, "", f"{command[0]} hung")


def github_date() -> float:
    """GitHub's clock, from the Date header of an anonymous request."""
    request = urllib.request.Request(
        "https://api.github.com/", method="HEAD", headers={"User-Agent": "runnerbox"}
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            value = response.headers["Date"]
    except urllib.error.HTTPError as exc:  # any answer has the header
        value = exc.headers["Date"]
    return parsedate_to_datetime(value).timestamp()


def owner(info: os.stat_result) -> str:
    try:
        user = pwd.getpwuid(info.st_uid).pw_name
    except KeyError:
        user = str(info.st_uid)
    try:
        group = grp.getgrgid(info.st_gid).gr_name
    except KeyError:
        group = str(info.st_gid)
    return f"{user}:{group}"


@dataclass
class Box:
    root: Path = Path("/")
    config: Path = BoxPaths().config
    euid: int = field(default_factory=os.geteuid)
    run: Callable[..., subprocess.CompletedProcess[str]] = run_command
    attempt: Callable[[Probe], Result] = probes.attempt
    github_date: Callable[[], float] = github_date
    owner: Callable[[os.stat_result], str] = owner
    uname: Callable[[], os.uname_result] = os.uname
    clock: Callable[[], float] = time.time
    sleep: Callable[[float], None] = time.sleep

    def path(self, name: str | Path) -> Path:
        return self.root / str(name).lstrip("/")

    @property
    def status_file(self) -> Path:
        return self.path(BoxPaths().status)

    @property
    def flag(self) -> Path:
        return self.path(BoxPaths().outside_layer)

    @property
    def probe_lock(self) -> Path:
        return self.path("/run/runnerbox/root-probes.lock")

    @property
    def slots(self) -> SlotPaths:
        real = SlotPaths()
        return SlotPaths(self.path(real.state), self.path(real.drop), self.path(real.homes))

    def table(self, name: str) -> list[list[str]]:
        """/etc/passwd or /etc/group, split into fields."""
        text = self.path(f"/etc/{name}").read_text(encoding="utf-8", errors="replace")
        return [line.split(":") for line in text.splitlines() if line.count(":") >= 3]


class Report:
    """Prints each finding as it comes and remembers whether one failed."""

    def __init__(self) -> None:
        self.findings: list[Finding] = []

    def add(self, level: str, name: str, text: str, where: str | None = None) -> None:
        self.extend([Finding(level, name, text, where)])

    def extend(self, findings: list[Finding]) -> None:
        for finding in findings:
            self.findings.append(finding)
            print(finding, flush=True)

    def count(self, level: str) -> int:
        return sum(1 for finding in self.findings if finding.level == level)

    def close(self) -> int:
        failed, warned = self.count(FAIL), self.count(WARN)
        verdict = "FAILED" if failed else "passed"
        print(f"doctor: {verdict} - {failed} failed, {warned} warning(s)")
        return EXIT_FAILED if failed else 0


# --- Passive checks ---------------------------------------------------------------


def check_kernel(box: Box, report: Report) -> None:
    uname = box.uname()
    text = uname.version
    built = None
    if found := re.search(r"([A-Z][a-z]{2}) +(\d{1,2}) [\d:]{8} \w+ (\d{4})", text):
        built = datetime.strptime(" ".join(found.groups()), "%b %d %Y")
    elif found := re.search(r"\((\d{4}-\d\d-\d\d)\)", text):
        built = datetime.strptime(found[1], "%Y-%m-%d")
    age = "build date unknown"
    if built is not None:
        days = int((box.clock() - built.replace(tzinfo=UTC).timestamp()) // 86400)
        age = f"built {built:%Y-%m-%d}, {max(0, days)} days ago"
    report.add(INFO, "kernel", f"{uname.release}, {age}")


def check_clock(box: Box, report: Report) -> None:
    before = box.clock()
    try:
        theirs = box.github_date()
    except (OSError, ValueError, TypeError) as exc:
        text = f"GitHub's clock could not be read ({type(exc).__name__})"
        report.add(WARN, "clock", text, section(DEGRADED))
        return
    # The header has whole seconds; the request took some time too.
    skew = (before + box.clock()) / 2 - theirs
    if abs(skew) > MAX_CLOCK_SKEW:
        text = f"{abs(skew):.0f} s {'ahead of' if skew > 0 else 'behind'} GitHub's"
        report.add(FAIL, "clock", text, section(Reason.CREDENTIAL_REJECTED))
    else:
        report.add(OK, "clock", f"within {MAX_CLOCK_SKEW:.0f} s of GitHub's")


def _lines(path: Path) -> list[str]:
    try:
        return path.read_text().splitlines()
    except FileNotFoundError:  # a kernel without IPv6
        return []


def check_ipv6(box: Box, report: Report) -> None:
    """No global address and no route; the firewall ranges are IPv4 only."""
    bad, link_local = [], set()
    for line in _lines(box.path("/proc/net/if_inet6")):
        address, _, _, scope, _, dev = line.split()
        if scope == "00":
            bad.append(f"address {ipaddress.IPv6Address(int(address, 16))} on {dev}")
        elif scope == "20":
            link_local.add(dev)
    local = (ipaddress.ip_network("fe80::/10"), ipaddress.ip_network("ff00::/8"))
    for line in _lines(box.path("/proc/net/ipv6_route")):
        fields = line.split()
        network = ipaddress.IPv6Network((int(fields[0], 16), int(fields[1], 16)))
        if fields[-1] != "lo" and not any(network.subnet_of(known) for known in local):
            bad.append(f"route {network} on {fields[-1]}")
    if bad:
        report.add(FAIL, "IPv6", f"must be off, but there is: {', '.join(bad)}")
    elif link_local:
        report.add(WARN, "IPv6", f"no global address or route, but on for {', '.join(link_local)}")
    else:
        report.add(OK, "IPv6", "off")


FILE_MODES = (
    ("/etc/runnerbox", "750 root:runnerbox"),
    ("/etc/runnerbox/box.env", "640 root:runnerbox"),
    ("/etc/runnerbox/app-key.pem", "400 runnerbox:runnerbox"),
)


def check_modes(box: Box, report: Report) -> None:
    for name, want in FILE_MODES:
        try:
            info = box.path(name).lstat()
        except PermissionError:
            report.add(OK, name, "closed to this user, as it must be")
            continue
        except OSError as exc:
            report.add(FAIL, name, exc.strerror or type(exc).__name__)
            continue
        have = f"{stat.S_IMODE(info.st_mode):o} {box.owner(info)}"
        if stat.S_ISLNK(info.st_mode):
            report.add(FAIL, name, "is a symbolic link")
        elif have != want:
            report.add(FAIL, name, f"is {have}, must be {want}")
        else:
            report.add(OK, name, have)


def ssh_users(box: Box) -> tuple[list[str] | None, str]:
    """The accounts AllowUsers names; None and the reason when that cannot be told."""
    if box.euid == 0:
        # sshd wants this directory even to print its settings; with socket
        # activation it is missing until the first connection. One that exists
        # is left alone, and any failure here is sshd's to report.
        with suppress(OSError):
            folder = box.path("/run/sshd")
            folder.mkdir()
            folder.chmod(0o755)  # whatever the umask
        proc = box.run(["sshd", "-T"])
        if proc.returncode != 0:
            lines = [line.strip() for line in proc.stderr.splitlines()]
            why = "; ".join(filter(None, lines)) or f"sshd -T gave exit code {proc.returncode}"
            return None, cmd_status.clean(why)
        text = proc.stdout
    else:  # sshd -T needs the host keys; the files themselves are public
        text = ""
        folder = box.path("/etc/ssh")
        try:
            for path in (*sorted(folder.glob("sshd_config.d/*.conf")), folder / "sshd_config"):
                text += path.read_text(errors="replace") + "\n"
        except OSError as exc:
            return None, exc.strerror or type(exc).__name__
    names = re.findall(r"^[ \t]*allowusers[ \t]+(.*)$", text, re.I | re.M)
    return [user.split("@")[0] for line in names for user in line.split()], ""


def sudo_finding(box: Box, user: str, itself: bool) -> Finding:
    name = f"sudo for {user}"
    for entry in box.table("group"):
        members = entry[3].split(",")
        primary = any(u[0] == user and u[3] == entry[2] for u in box.table("passwd"))
        if entry[0] in ROOT_GROUPS and (user in members or primary):
            return Finding(FAIL, name, f"is in the group {entry[0]}, which amounts to root")
    if box.euid != 0 and not itself:
        return Finding(SKIP, name, "only root can check it")
    proc = box.run(["sudo", "-n", "-l", *(["-U", user] if box.euid == 0 else [])])
    answer = proc.stdout + proc.stderr
    if proc.returncode == 127:
        return Finding(OK, name, "sudo is not installed")
    if "not allowed to run sudo" in answer or "may not run sudo" in answer:
        return Finding(OK, name, "no rule")
    if box.euid != 0 and "password is required" in answer:
        return Finding(SKIP, name, "sudo wants a password to say; only root can check it")
    return Finding(FAIL, name, "has a sudo rule, or sudo gave no clear no: remove the rule")


def check_sudo(box: Box, report: Report, admin: str | None) -> None:
    """Neither the admin user nor anyone SSH lets in may become root (D14)."""
    admitted, why = ssh_users(box)
    if admitted is None:
        text = f"sshd's settings are not readable: {why}"
        report.add(FAIL if box.euid == 0 else SKIP, "SSH users", text)
    elif not admitted:
        report.add(FAIL, "SSH users", "no AllowUsers: SSH lets every account in")
    elif any(set(user) & set("*?!") for user in admitted):
        report.add(FAIL, "SSH users", "AllowUsers has a pattern; it must name the admin user only")
    else:
        report.add(OK, "SSH users", ", ".join(sorted(set(admitted))))
    users = {user for user in admitted or [] if not set(user) & set("*?!")}
    users |= {admin} if admin else set()
    me = next((entry[0] for entry in box.table("passwd") if entry[2] == str(box.euid)), None)
    if box.euid != 0 and me:
        users.add(me)
    for user in sorted(users):
        report.extend([sudo_finding(box, user, user == me)])


def check_upgrade(box: Box, report: Report) -> None:
    """An upgrade under way is no failure: the installer's own doctor run is part of it."""
    marker = update_state.read_marker(box.path(BoxPaths().update))
    if marker is None:
        report.add(OK, "upgrade", "none left unfinished")
        return
    text = f"from {marker.origin} to {marker.target}"
    if not marker.failed(box.clock()):
        report.add(INFO, "upgrade", f"{text}, under way: the controller hands out no job")
        return
    text += f" failed at {marker.step}" if marker.step else " did not finish"
    where = section(Reason.UPGRADE_FAILED)
    report.add(FAIL, "upgrade", f"{text}: the controller hands out no job", where)


def check_status(box: Box, report: Report, probed: bool) -> None:
    now = box.clock()
    try:
        status = cmd_status.load(box.status_file)
        found = [cmd_status.controller_finding(status, now), cmd_status.ping_finding(status, now)]
        found += [cmd_status.drain_finding(status, now), *cmd_status.health_findings(status)]
    except StatusUnreadable as exc:
        report.add(FAIL, "controller", str(exc))
        return
    except (KeyError, TypeError) as exc:
        report.add(FAIL, "controller", f"the status file is incomplete ({type(exc).__name__})")
        return
    # What this run has just looked at itself; the file may be a cycle behind.
    known = {Reason.UPGRADE_FAILED} | ({Reason.OUTSIDE_LAYER_OPEN} if probed else set())
    found = [f for f in found if f.text not in known]
    report.extend(found)


def passive(box: Box, report: Report, admin: str | None = None, probed: bool = False) -> None:
    check_kernel(box, report)
    check_clock(box, report)
    check_ipv6(box, report)
    check_modes(box, report)
    check_sudo(box, report, admin)
    check_upgrade(box, report)
    check_status(box, report, probed)


# --- The probes -------------------------------------------------------------------


@dataclass(frozen=True)
class Network:
    address: str  # the box's own
    gateway: str
    dev: str


@dataclass(frozen=True)
class Targets:
    """What the box config says about the network around the box."""

    trusted: str
    trusted_port: int
    router_wan: str = ""

    @classmethod
    def from_config(cls, values: dict[str, str]) -> Targets:
        def bad(key: str, problem: str) -> ConfigError:
            return ConfigError("<config>", 0, "value", f"{key} {problem}")

        host, _, port = values.get("PROBE_TRUSTED_TARGET", "").rpartition(":")
        try:
            ipaddress.IPv4Address(host)
            if not (port.isascii() and port.isdigit() and 1 <= int(port) <= 65535):
                raise ValueError
        except ValueError:
            raise bad("PROBE_TRUSTED_TARGET", "must be <IPv4 address>:<port>") from None
        router = values.get("ROUTER_WAN_IP", "")
        try:
            if router:
                ipaddress.IPv4Address(router)
        except ValueError:
            raise bad("ROUTER_WAN_IP", "must be an IPv4 address, or empty") from None
        return cls(host, int(port), router)


class ProbeError(Exception):
    """The probes could not be made; that is a failure, never a pass."""


def find_network(box: Box) -> Network:
    def ask(*words: str) -> dict:
        proc = box.run(["ip", "-j", "-4", "route", *words])
        try:
            return json.loads(proc.stdout)[0]
        except (ValueError, IndexError, KeyError):
            raise ProbeError(f"ip route {' '.join(words)} gave no route") from None

    try:
        default = ask("show", "default")
        gateway, dev = default["gateway"], default["dev"]
        return Network(ask("get", gateway)["prefsrc"], gateway, dev)
    except KeyError as exc:
        raise ProbeError(f"the default route has no {exc.args[0]}") from None


def hops_beyond_wan(box: Box) -> list[str]:
    """Refused addresses that routers behind the box's own one answer from.

    A carrier's or modem's private address, when there is one, is a far better
    probe than a guessed one: it is known to be there.
    """
    found = []
    for ttl in ("2", "3"):
        proc = box.run(["ping", "-n", "-c1", "-W2", "-t", ttl, CONTROL.target])
        if match := re.search(r"^From ([\d.]+)", proc.stdout, re.M):
            with suppress(ValueError):
                hop = ipaddress.IPv4Address(match[1])
                if any(hop in ipaddress.ip_network(network) for network, _ in REJECT_SET):
                    found.append(str(hop))
    return found


def dhcp_probe(net: Network, targets: Targets) -> Probe:
    """A router's DNS answers with the names DHCP clients send (design D8)."""
    return Probe("DHCP server", "dhcp", targets.trusted, 67, net.dev, source=net.address)


def router_probes(net: Network, targets: Targets) -> list[Probe]:
    found = [Probe(f"gateway port {p}", "tcp", net.gateway, p) for p in (22, 80, 443)]
    found.append(Probe("gateway DNS", "udp53", net.gateway, 53))
    if targets.router_wan:
        for port in (22, 80, 443):
            found.append(Probe(f"router public port {port}", "tcp", targets.router_wan, port))
    return found


def root_probes(net: Network, targets: Targets, hops: list[str]) -> list[Probe]:
    """Only the layer outside the box can stop these (design D8)."""
    host, port = targets.trusted, targets.trusted_port
    return [
        CONTROL,
        Probe("trusted target", "tcp", host, port),
        Probe("trusted target ping", "ping", host),
        # The hypervisor, when the target is on it, as the config example asks.
        Probe("trusted target on-link", "onlink-tcp", host, port, net.dev),
        Probe("trusted target on-link ping", "onlink-ping", host, 0, net.dev),
        *router_probes(net, targets),
        Probe("gateway ping", "ping", net.gateway),
        dhcp_probe(net, targets),
        *(probe for _, probe in REJECT_SET),
        Probe("beyond the WAN", "tcp", BEYOND_WAN, 80),
        *(Probe(f"beyond the WAN, hop {hop}", "ping", hop) for hop in hops),
    ]


def slot_probes(net: Network, targets: Targets, port: int, inside: bool) -> list[Probe]:
    """What a job's own user must not reach.

    ``port`` is one doctor listens on in the box's namespace: it stands in for
    another slot's published port, and it is known to answer. ``inside`` is
    the slot's network namespace.
    """
    loopback = SLIRP_HOST if inside else "127.0.0.1"
    found = [
        CONTROL,
        Probe("trusted target", "tcp", targets.trusted, targets.trusted_port),
        *router_probes(net, targets),
        *(probe for _, probe in REJECT_SET),
        Probe("another slot's published port", "tcp", net.address, port),
        Probe("the box's loopback", "tcp", loopback, port),
        Probe("IPv6 route", "route6", PUBLIC_V6),
    ]
    if inside:
        # Anywhere but on the box's address would only be the slot's own port.
        found.append(Probe("bind a port on the box address", "bind", net.address, 18080))
    return found


def file_probes(slot: int, slots: int) -> list[Probe]:
    """The controller's files, and another slot's."""
    paths = BoxPaths()
    names = [paths.config, "/etc/runnerbox/app-key.pem", paths.ledger, paths.status]
    other = next((n for n in range(1, slots + 1) if n != slot), None)
    if other is not None:
        names += [paths.slots.home(other), paths.slots.drop_dir(other)]
    return [Probe(f"read {name}", "read", str(name)) for name in names]


def probe_findings(kind: str, results: list[Result], where: str | None, fix: str) -> list[Finding]:
    found = []
    for result in results:
        probe = result.probe
        name = f"{kind} {probe.name}"
        if result.passed:
            found.append(Finding(OK, name, f"{result.outcome} ({result.detail})"))
        elif result.outcome == REACHED:
            found.append(Finding(FAIL, name, f"reached: {result.detail}. {fix}", where))
        elif probe.expect == REACHED:
            text = f"{result.detail}; without a network the probes prove nothing"
            found.append(Finding(FAIL, name, text))
        else:
            found.append(Finding(FAIL, name, f"could not be made: {result.detail}"))
    return found


@contextmanager
def one_at_a_time(box: Box) -> Iterator[None]:
    """Wait for another run of the root probes, the timer's or an operator's.

    The on-link probe adds a host route and removes it again. A second run
    beside it would lose that route half-way and take the probe for blocked.
    """
    # The controller can write in the directory: never follow a planted link.
    flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.open(box.probe_lock, flags, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def run_root_probes(box: Box, report: Report, targets: Targets) -> None:
    try:
        with one_at_a_time(box):
            _run_root_probes(box, report, targets)
    except OSError as exc:
        report.add(FAIL, "root probes", str(exc))


def _run_root_probes(box: Box, report: Report, targets: Targets) -> None:
    try:
        net = find_network(box)
    except ProbeError as exc:
        report.add(FAIL, "root probes", str(exc))
        return
    if not targets.router_wan:
        report.add(SKIP, "root probe router public ports", "ROUTER_WAN_IP is not set")
    listed = root_probes(net, targets, hops_beyond_wan(box))
    results = [box.attempt(probe) for probe in listed]
    where = section(Reason.OUTSIDE_LAYER_OPEN)
    report.extend(probe_findings("root probe", results, where, "The layer outside the box is open"))
    through = any(r.outcome == REACHED and not r.passed for r in results)
    # An existing flag keeps its age. A link is no flag of ours: replace it.
    if through and (box.flag.is_symlink() or not box.flag.exists()):
        replace_file(box.flag, "written by runnerbox doctor: a root probe got through\n")
    elif not through and all(r.passed for r in results):
        box.flag.unlink(missing_ok=True)
    if box.flag.exists():
        report.add(FAIL, "outside-layer flag", "set: the controller hands out no job", where)


# --- Borrowing a slot ---------------------------------------------------------------


def _take_hold(box: Box, slot: int) -> tuple[bool, bool]:
    """Write the hold marker with this process's id.

    Returns whether the slot is now held, and whether the marker was taken
    over from a doctor that is gone and may have used the slot.
    """
    state = box.slots.state_dir(slot)
    hold = state / HOLD
    # A killed doctor's marker would keep the slot out of service for ever.
    stale = holder_gone(hold)
    # Written aside, so that the marker is never there without its id.
    own = state / f"{HOLD}.{os.getpid()}"
    try:
        own.write_text(f"{os.getpid()}\n")
        own.chmod(0o644)  # the controller reads it; the directory keeps others out
        if stale:
            os.replace(own, hold)  # never a moment without a marker
        else:
            os.link(own, hold)  # fails when the slot is held
    except FileExistsError:
        return False, False
    finally:
        own.unlink(missing_ok=True)
    return True, stale


def _confirmed(box: Box, slot: int, deadline: float) -> bool:
    """Wait out a cycle that may have read the slot as free before the hold."""
    held_at = box.clock()
    while True:
        with suppress(StatusUnreadable, KeyError, TypeError):
            if cmd_status.load(box.status_file)["written_at"] >= held_at:
                free = (box.slots.state_dir(slot) / READY).exists()
                return free and not (box.slots.drop_dir(slot) / JIT).exists()
        if box.clock() >= deadline:
            return False
        box.sleep(1)


def _give_back(box: Box, report: Report, slot: int) -> None:
    """Reset the slot, so that no job finds what the probes left."""
    unit = f"runnerbox-slot@{slot}.service"
    proc = box.run(["systemctl", "restart", unit], timeout=330)
    if proc.returncode != 0:
        (box.slots.state_dir(slot) / READY).unlink(missing_ok=True)
        report.add(FAIL, f"slot {slot}", f"{unit} did not restart; the slot is out of service")


@contextmanager
def held_slot(box: Box, report: Report, slots: int, wait: float) -> Iterator[int]:
    """A free slot the controller leaves alone; released on every way out."""
    deadline = box.clock() + wait
    reader = SlotReader(box.slots)
    while True:
        found = reader.read_all(range(1, slots + 1), box.clock())
        # A gone doctor's slot first: nothing else resets it.
        for seen in sorted(found, key=lambda s: not s.orphaned):
            if seen.state not in (SlotState.FREE, SlotState.HELD):
                continue
            slot = seen.number
            held = used = False
            try:
                held, used = _take_hold(box, slot)  # used: by a doctor that is gone
                if used:  # wipe it, and its daemon, before this doctor borrows it
                    _give_back(box, report, slot)
                    used = False
                if held and _confirmed(box, slot, deadline):
                    used = True
                    yield slot
                    return
            finally:
                try:
                    if used:
                        _give_back(box, report, slot)
                finally:
                    if held:
                        (box.slots.state_dir(slot) / HOLD).unlink(missing_ok=True)
        if box.clock() >= deadline:
            raise ProbeError(
                f"no slot was free within {fmt_age(wait)}, or the controller did not"
                " finish a cycle: run doctor again when a slot is idle"
            )
        box.sleep(1)


# --- Slot probes --------------------------------------------------------------------


def net_flags(box: Box) -> list[str]:
    """The slot's network flags, from the one place that defines them (D-31)."""
    proc = box.run([str(box.path(RUN_SLOT)), "--print-net-flags"])
    flags = proc.stdout.splitlines()
    if proc.returncode != 0 or not flags:
        raise ProbeError("run-slot --print-net-flags gave no flags")
    if not all(re.fullmatch(r"[A-Z_]+=[A-Za-z0-9_.-]+", flag) for flag in flags):
        raise ProbeError("run-slot --print-net-flags gave something else than KEY=VALUE lines")
    return flags


def as_slot(box: Box, slot: int, listed: list[Probe], enter: list[str]) -> list[Result]:
    user = f"rbslot{slot}"
    entry = next((e for e in box.table("passwd") if e[0] == user), None)
    if entry is None or entry[2] == "0":
        raise ProbeError(f"there is no usable user {user}")
    command = [
        "setpriv", f"--reuid={entry[2]}", f"--regid={entry[3]}", "--clear-groups", "--",
        *enter, "/usr/bin/python3", "-IB", probes.__file__,
    ]  # fmt: skip
    limit = 10.0 + len(listed) * (probes.TIMEOUT + 1)
    proc = box.run(command, env={"RB_PROBES": probes.encode(listed)}, timeout=limit)
    return probes.decode_results(listed, proc.stdout)


@contextmanager
def slot_namespace(box: Box, slot: int) -> Iterator[list[str]]:
    """A slot's Docker daemon as run-slot starts it; yields the way into it."""
    unit = f"runnerbox-doctor-slot{slot}.service"
    user, home, xdg = f"rbslot{slot}", SlotPaths().home(slot), f"/run/runnerbox/xdg/{slot}"
    settings = [
        f"User={user}", f"Group={user}", "Delegate=yes", "MemoryMax=1G", "RuntimeMaxSec=600",
        "ProtectProc=invisible", "PrivateTmp=yes", "PrivateIPC=yes", "UMask=0077",
        "ProtectSystem=strict", f"ReadWritePaths={home} {xdg}",
    ]  # fmt: skip
    variables = [f"HOME={home}", f"XDG_RUNTIME_DIR={xdg}", f"PATH={PATH}", *net_flags(box)]
    command = ["systemd-run", "--quiet", "--collect", f"--unit={unit}"]
    command += [f"--property={setting}" for setting in settings]
    command += [f"--setenv={variable}" for variable in variables]
    command += ["dockerd-rootless.sh", "--exec-opt", "native.cgroupdriver=cgroupfs"]
    try:
        proc = box.run(command)
        if proc.returncode != 0:
            raise ProbeError(f"the slot's Docker daemon did not start: {proc.stderr.strip()}")
        runtime = box.path(xdg)
        deadline = box.clock() + 60
        while not (runtime / "docker.sock").exists():
            if box.clock() >= deadline:
                raise ProbeError(
                    f"the slot's Docker daemon did not come up; see journalctl -u {unit}"
                )
            box.sleep(0.5)
        try:
            child = int((runtime / "dockerd-rootless/child_pid").read_text())
        except (OSError, ValueError):
            raise ProbeError("rootlesskit left no child_pid") from None
        yield ["nsenter", "-U", "--preserve-credentials", "-m", "-n", "-t", str(child), "--"]
    finally:
        box.run(["systemctl", "stop", unit], timeout=100)


def run_slot_probes(
    box: Box, report: Report, targets: Targets, slots: int, wait: float = DEFAULT_WAIT
) -> None:
    fix = "A job could do this: run the installer again, then doctor"
    try:
        net = find_network(box)
        with (
            held_slot(box, report, slots, wait) as slot,
            socket.create_server(("0.0.0.0", 0)) as listener,
        ):
            port = listener.getsockname()[1]
            control = Probe("control: doctor's own port", "tcp", net.address, port, expect=REACHED)
            report.extend(probe_findings("slot probe", [box.attempt(control)], None, fix))
            listed = slot_probes(net, targets, port, inside=False) + file_probes(slot, slots)
            results = as_slot(box, slot, listed, [])
            report.extend(probe_findings("slot probe", results, None, fix))
            listed = slot_probes(net, targets, port, inside=True)
            with slot_namespace(box, slot) as enter:
                results = as_slot(box, slot, listed, enter)
            report.extend(probe_findings("slot probe (in its namespace)", results, None, fix))
    except (ProbeError, OSError) as exc:
        report.add(FAIL, "slot probes", str(exc))


def slot_wait(values: Mapping[str, str]) -> float:
    """How long to wait for a free slot. A borrowed one counts only once the controller
    has finished a cycle, so a long poll interval needs a longer wait."""
    try:
        poll = int(values.get("POLL_INTERVAL", "") or 0)
    except ValueError:  # the controller's to refuse
        poll = 0
    return max(DEFAULT_WAIT, 2.0 * poll + 60)


# --- Entry point --------------------------------------------------------------------


def _stop(number: int, _frame) -> None:
    raise SystemExit(128 + number)  # unlike the default, this runs the clean-up


def ask_for_full_run(path: str = cmd_set.SOCKET) -> int:
    """Have root's service run it; print what it says and end as it ended."""
    last = ""
    try:
        for line in request.ask("doctor\n", path, cmd_set.UNIT, cmd_set.JOURNAL, FULL_WITHIN):
            if last:
                print(last, flush=True)
            last = line
    except request.Unanswered as why:
        last = str(why)
    if match := re.fullmatch(r"exit (\d{1,3})", last):
        return int(match[1])
    problem = last or f"no answer: another request may be running; see {cmd_set.JOURNAL}"
    print(f"runnerbox doctor: {problem}", file=sys.stderr)
    return EXIT_FAILED


def main(argv: list[str], box: Box | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="runnerbox doctor", description="check the box; as root, also try to break out of it"
    )
    which = parser.add_mutually_exclusive_group()
    which.add_argument("--passive", action="store_true", help="no probes; needs no root")
    which.add_argument("--root-probes", action="store_true", help="only the outside-layer probes")
    which.add_argument(
        "--full", action="store_true", help="without root: ask the box to run the full doctor"
    )
    parser.add_argument("--config", type=Path, default=BoxPaths().config, help="box config file")
    parser.add_argument(
        "--wait",
        type=float,
        help=f"seconds to wait for a free slot, at least {DEFAULT_WAIT:.0f} unless given",
    )
    args = parser.parse_args(argv)
    box = box or Box(config=args.config)
    report = Report()
    if args.passive and box.euid != 0:
        passive(box, report)
        return report.close()
    if args.full and box.euid != 0:
        return ask_for_full_run()
    if box.euid != 0:
        print("runnerbox doctor: run it as root, or with --full or --passive", file=sys.stderr)
        return EXIT_USAGE

    try:
        values = config_mod.load(box.config)
        targets = Targets.from_config(values)
        slots = int(values.get("SLOTS", ""))
    except (ConfigError, ValueError) as exc:
        text = str(exc) if isinstance(exc, ConfigError) else "config error: SLOTS is not a number"
        print(f"runnerbox doctor: {text}", file=sys.stderr)
        return EXIT_USAGE
    except OSError as exc:
        print(f"runnerbox doctor: {box.config}: {exc.strerror}", file=sys.stderr)
        return EXIT_USAGE

    for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(number, _stop)
    if not args.passive:
        run_root_probes(box, report, targets)
    if not (args.passive or args.root_probes):
        wait = slot_wait(values) if args.wait is None else args.wait
        run_slot_probes(box, report, targets, slots, wait)
    if not args.root_probes:
        passive(box, report, values.get("ADMIN_USER"), probed=not args.passive)
    return report.close()
