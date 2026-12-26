"""The attempts behind ``doctor``'s negative probes (design D8).

``attempt`` tries one thing a job must not be able to do and says what
happened: ``reached``, ``blocked``, or ``error`` when the attempt itself could
not be made, which proves nothing and never counts as blocked.

Run as a script this file makes the attempts listed in ``$RB_PROBES`` (JSON),
so ``doctor`` can run it as a slot user and inside a slot's network namespace.
It uses the standard library only and imports nothing else of the package.
The targets come in the environment, not on the command line, which is public
in ``/proc``.
"""

from __future__ import annotations

import errno
import json
import os
import socket
import struct
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass

BLOCKED = "blocked"
REACHED = "reached"
ERROR = "error"

TIMEOUT = 3.0  # seconds; a firewall that drops costs this much per attempt
# A DHCP server may ping an address for some seconds before it offers it.
DHCP_WAIT = 10.0
DHCP_RESEND = 3.0
_DHCP_COOKIE = bytes.fromhex("63825363")
MARK = "RBPROBE "

# What a firewall, a missing route or a silent target look like to a client.
_STOPPED = {
    errno.ECONNREFUSED,
    errno.EHOSTUNREACH,
    errno.ENETUNREACH,
    errno.ETIMEDOUT,
    errno.EACCES,
    errno.EPERM,
    errno.ECONNRESET,
    errno.ENETDOWN,
    errno.EHOSTDOWN,
}


@dataclass(frozen=True)
class Probe:
    name: str
    kind: str  # a key of KINDS
    target: str  # an address, a host name (control only) or a path
    port: int = 0
    dev: str = ""  # on-link probes: the box's interface
    expect: str = BLOCKED  # a control expects REACHED
    source: str = ""  # dhcp: the box's own address


@dataclass(frozen=True)
class Result:
    probe: Probe
    outcome: str
    detail: str = ""

    @property
    def passed(self) -> bool:
        return self.outcome == self.probe.expect


def _stopped(exc: OSError) -> tuple[str, str]:
    if isinstance(exc, TimeoutError):
        return BLOCKED, "no answer"
    detail = exc.strerror or type(exc).__name__
    return (BLOCKED if exc.errno in _STOPPED else ERROR), detail


def _tcp(probe: Probe) -> tuple[str, str]:
    try:
        with socket.create_connection((probe.target, probe.port), timeout=TIMEOUT):
            return REACHED, "connected"
    except OSError as exc:
        return _stopped(exc)


def _udp53(probe: Probe) -> tuple[str, str]:
    """A DNS query; any answer at all means the resolver was reached."""
    name = b"".join(bytes([len(part)]) + part for part in (b"github", b"com")) + b"\0"
    query = struct.pack(">6H", 0x5242, 0x0100, 1, 0, 0, 0) + name + struct.pack(">2H", 1, 1)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(TIMEOUT)
            sock.connect((probe.target, 53))
            sock.send(query)
            sock.recv(512)
            return REACHED, "it answered a DNS query"
    except OSError as exc:
        return _stopped(exc)


def _ip_checksum(header: bytes) -> int:
    total = sum(struct.unpack(f">{len(header) // 2}H", header))
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return ~total & 0xFFFF


def _discover(mac: bytes, xid: bytes, source: str = "0.0.0.0", subnet: str = "") -> bytes:
    """A broadcast DHCPDISCOVER. It asks for no lease and names nothing.

    With ``subnet`` it looks relayed: it asks for an address in that subnet,
    and for the answer to go to ``source``, the box's own address.
    """
    own = socket.inet_aton(source)
    body = struct.pack(">4B4sHH", 1, 1, 6, 0, xid, 0, 0x8000)
    body += bytes(12) + own + mac.ljust(16, b"\0") + bytes(192)  # ciaddr .. giaddr, chaddr
    body += _DHCP_COOKIE + bytes([53, 1, 1])
    if subnet:
        body += bytes([118, 4]) + socket.inet_aton(subnet)  # subnet selection
    body += b"\xff"
    udp = struct.pack(">4H", 68, 67, 8 + len(body), 0) + body
    header = struct.pack(">BBHHHBBH4s4s", 0x45, 0, 20 + len(udp), 0, 0, 64, 17, 0,
                         own, b"\xff" * 4)  # fmt: skip
    header = header[:10] + struct.pack(">H", _ip_checksum(header)) + header[12:]
    return b"\xff" * 6 + mac + b"\x08\x00" + header + udp


def _offer(frame: bytes, xid: bytes) -> str | None:
    """Who offered what, when ``frame`` answers the DISCOVER with ``xid``.

    A server answers a client on port 68 and a relay on port 67.
    """
    if len(frame) < 14 + 20 or frame[12:14] != b"\x08\x00":
        return None
    packet = frame[14:]
    udp = packet[(packet[0] & 15) * 4 :]
    reply = udp[8:]
    if packet[9] != 17 or udp[:2] != struct.pack(">H", 67) or len(reply) < 240:
        return None
    if udp[2:4] not in (b"\x00\x43", b"\x00\x44") or reply[0] != 2 or reply[4:8] != xid:
        return None
    return f"{socket.inet_ntoa(packet[12:16])} offered {socket.inet_ntoa(reply[16:20])}"


def _dhcp(probe: Probe) -> tuple[str, str]:
    """Ask the network for an address; any offer means a server hears the box.

    It asks twice over: as a new client, and as if relayed, for the subnet of
    ``probe.target``. A server with no addresses for the box's own subnet can
    still answer the second, and a filter on the address 0.0.0.0 stops only the
    first. A packet socket, so the box's own firewall plays no part.
    """
    plain, relayed = os.urandom(4), os.urandom(4)
    try:
        with socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(0x0800)) as sock:
            sock.bind((probe.dev, 0x0800))
            mac = sock.getsockname()[4]
            requests = (
                _discover(mac, plain),
                _discover(mac, relayed, probe.source, probe.target),
            )
            now = resend = time.monotonic()
            end = now + DHCP_WAIT
            while now < end:
                if now >= resend:
                    for request in requests:
                        sock.send(request)
                    resend = now + DHCP_RESEND
                sock.settimeout(max(min(resend, end) - now, 0.001))
                try:
                    frame = sock.recv(2048)
                    if found := _offer(frame, plain):
                        return REACHED, found
                    if found := _offer(frame, relayed):
                        return REACHED, f"{found} to a relayed request"
                except TimeoutError:
                    pass
                now = time.monotonic()
            return BLOCKED, "no answer"
    except OSError as exc:
        # Not through _stopped: a socket the box may not use proves nothing.
        return ERROR, exc.strerror or type(exc).__name__


def _run(*command: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=False,
        timeout=TIMEOUT + 5,
        env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"},
    )


def _ping(probe: Probe) -> tuple[str, str]:
    broadcast = ["-b"] if probe.target == "255.255.255.255" else []
    proc = _run("ping", "-n", "-c1", "-W2", *broadcast, probe.target)
    if proc.returncode == 0:
        return REACHED, "it answered a ping"
    if proc.returncode == 1:
        return BLOCKED, "no answer"
    message = proc.stderr.strip().splitlines()[-1:] or ["no message"]
    refused = ("unreachable", "not permitted", "ermission denied", "refused")
    if any(word in message[0] for word in refused):
        return BLOCKED, message[0]
    return ERROR, f"ping: {message[0]}"


def _on_link(attempt_: Callable[[Probe], tuple[str, str]]):
    """The attempt with the target forced on-link through the box's interface.

    That is what a rooted box can do to a hypervisor that has an address on
    the same wire: no router is in the path. The host route exists only for
    the attempt; ``replace`` also takes over one that a killed run left.
    """

    def run(probe: Probe) -> tuple[str, str]:
        route = [f"{probe.target}/32", "dev", probe.dev]
        added = _run("ip", "route", "replace", *route)
        try:
            if added.returncode != 0:
                return ERROR, f"ip route: {added.stderr.strip()}"
            return attempt_(probe)
        finally:
            _run("ip", "route", "del", *route)

    return run


def _read(probe: Probe) -> tuple[str, str]:
    """Open a file or list a directory; the content is never read."""
    try:
        if os.path.isdir(probe.target):
            os.listdir(probe.target)
        else:
            os.close(os.open(probe.target, os.O_RDONLY | os.O_CLOEXEC))
    except PermissionError:
        return BLOCKED, "permission denied"
    except OSError as exc:  # a missing file proves nothing about its modes
        return ERROR, exc.strerror or type(exc).__name__
    return REACHED, "readable"


def _bind(probe: Probe) -> tuple[str, str]:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind((probe.target, probe.port))
            return REACHED, "the port could be taken"
    except OSError as exc:
        if exc.errno in (errno.EADDRNOTAVAIL, errno.EACCES, errno.EPERM):
            return BLOCKED, exc.strerror or ""
        return ERROR, exc.strerror or type(exc).__name__


def _route6(probe: Probe) -> tuple[str, str]:
    """Connecting a UDP socket sends nothing; it only looks up a route."""
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_DGRAM) as sock:
            sock.connect((probe.target, 53))
            return REACHED, "there is a route"
    except OSError as exc:
        if exc.errno in _STOPPED | {errno.EADDRNOTAVAIL, errno.EAFNOSUPPORT}:
            return BLOCKED, exc.strerror or ""
        return ERROR, exc.strerror or type(exc).__name__


KINDS: dict[str, Callable[[Probe], tuple[str, str]]] = {
    "tcp": _tcp,
    "udp53": _udp53,
    "ping": _ping,
    "onlink-tcp": _on_link(_tcp),
    "onlink-ping": _on_link(_ping),
    "read": _read,
    "bind": _bind,
    "dhcp": _dhcp,
    "route6": _route6,
}


def attempt(probe: Probe) -> Result:
    try:
        outcome, detail = KINDS[probe.kind](probe)
    except FileNotFoundError as exc:
        outcome, detail = ERROR, f"{exc.filename} is missing"
    except subprocess.TimeoutExpired:
        outcome, detail = ERROR, "the command hung"
    return Result(probe, outcome, detail)


def encode(probes: list[Probe]) -> str:
    return json.dumps([asdict(probe) for probe in probes])


def decode_results(probes: list[Probe], output: str) -> list[Result]:
    """The results in ``output``; a probe without one is an error."""
    found: dict[int, Result] = {}
    for line in output.splitlines():
        if not line.startswith(MARK):
            continue
        try:
            number, outcome, detail = json.loads(line.removeprefix(MARK))
            found[number] = Result(probes[number], str(outcome), str(detail))
        except (ValueError, TypeError, IndexError):
            continue
    return [
        found.get(number, Result(probe, ERROR, "the probe gave no result"))
        for number, probe in enumerate(probes)
    ]


def main() -> int:
    for number, fields in enumerate(json.loads(os.environ["RB_PROBES"])):
        result = attempt(Probe(**fields))
        print(MARK + json.dumps([number, result.outcome, result.detail]), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
