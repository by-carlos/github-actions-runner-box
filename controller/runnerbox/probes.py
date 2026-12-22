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
from collections.abc import Callable
from dataclasses import asdict, dataclass

BLOCKED = "blocked"
REACHED = "reached"
ERROR = "error"

TIMEOUT = 3.0  # seconds; a firewall that drops costs this much per attempt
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
