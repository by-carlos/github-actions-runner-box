"""The DHCP probe against a fake packet socket: no frame leaves this machine."""

from __future__ import annotations

import socket
import struct
from pathlib import Path

import pytest

from runnerbox import probes
from runnerbox.probes import BLOCKED, ERROR, REACHED, Probe

SYSTEMD = Path(__file__).resolve().parents[1] / "install/systemd"
MAC = bytes.fromhex("020000000010")
PROBE = Probe("DHCP server", "dhcp", "192.0.2.20", 67, "eth0", source="192.0.2.10")


def relayed(request: bytes) -> bool:
    return request[14 + 20 + 8 + 24 : 14 + 20 + 8 + 28] != bytes(4)


def reply(request: bytes, **changes) -> bytes:
    """The frame a server would answer ``request`` with, offering 192.0.2.100."""
    sent = request[14 + 20 + 8 :]
    xid = changes.get("xid", sent[4:8])
    dhcp = bytes([changes.get("op", 2), 1, 6, 0]) + xid + bytes(8)
    dhcp += socket.inet_aton("192.0.2.100") + bytes(8) + MAC.ljust(16, b"\0") + bytes(192)
    dhcp += bytes.fromhex("63825363") + bytes([53, 1, 2, 255])
    to = changes.get("to", 67 if relayed(request) else 68)
    udp = struct.pack(">4H", changes.get("port", 67), to, 8 + len(dhcp), 0) + dhcp
    ip = struct.pack(">BBHHHBBH", 0x45, 0, 20 + len(udp), 0, 0, 64, 17, 0)
    ip += socket.inet_aton("192.0.2.1") + socket.inet_aton("255.255.255.255")
    return b"\xff" * 6 + MAC[::-1] + b"\x08\x00" + ip + udp


class FakeSocket:
    def __init__(self, answers, refuse=None):
        self.answers = answers  # request -> the frames to receive
        self.refuse = refuse
        self.sent: list[bytes] = []
        self.queued: list[bytes] = []
        self.bound = None

    def __call__(self, *args):
        if self.refuse:
            raise self.refuse
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def bind(self, address):
        self.bound = address

    def getsockname(self):
        return ("eth0", 0x0800, 0, 1, MAC)

    def settimeout(self, seconds):
        assert seconds > 0

    def send(self, frame):
        self.sent.append(frame)
        self.queued += self.answers(frame)

    def recv(self, size):
        if self.queued:
            return self.queued.pop(0)
        raise TimeoutError


@pytest.fixture
def network(monkeypatch):
    monkeypatch.setattr(probes, "DHCP_WAIT", 0.05)
    monkeypatch.setattr(probes, "DHCP_RESEND", 0.02)

    def use(answers=lambda frame: [], refuse=None) -> FakeSocket:
        fake = FakeSocket(answers, refuse)
        monkeypatch.setattr(probes.socket, "socket", fake)
        return fake

    return use


def test_an_offer_means_the_box_is_heard(network):
    fake = network(lambda frame: [reply(frame)])
    result = probes.attempt(PROBE)
    assert (result.outcome, result.detail) == (REACHED, "192.0.2.1 offered 192.0.2.100")
    assert fake.bound[0] == "eth0"


def test_an_offer_to_the_relayed_request_alone_counts(network):
    network(lambda frame: [reply(frame)] if relayed(frame) else [])
    result = probes.attempt(PROBE)
    assert result.outcome == REACHED
    assert result.detail == "192.0.2.1 offered 192.0.2.100 to a relayed request"


def test_silence_is_blocked_after_it_asked_both_ways_more_than_once(network):
    fake = network()
    assert probes.attempt(PROBE).outcome == BLOCKED
    assert [relayed(frame) for frame in fake.sent[:4]] == [False, True, False, True]


@pytest.mark.parametrize("changes", [{"xid": b"\0\0\0\0"}, {"op": 1}, {"port": 53}])
def test_other_traffic_is_not_an_offer(network, changes):
    network(lambda frame: [b"short", reply(frame, **changes)])
    assert probes.attempt(PROBE).outcome == BLOCKED


def test_it_asks_for_a_lease_and_names_nothing(network):
    fake = network()
    probes.attempt(PROBE)
    frame, other = fake.sent[0], fake.sent[1]
    assert frame[:14] == b"\xff" * 6 + MAC + b"\x08\x00"
    header = frame[14:34]
    assert sum(struct.unpack(">10H", header)) % 0xFFFF == 0  # the IP checksum holds
    assert frame[34:38] == struct.pack(">2H", 68, 67)
    # One option, the message type DISCOVER: no host name and no request.
    assert frame[14 + 20 + 8 + 236 :] == bytes.fromhex("63825363") + bytes([53, 1, 1, 255])
    assert frame[26:30] == bytes(4)  # from no address, as a new client
    # As relayed: from the box's address, which is also where the answer is to
    # go (giaddr), for the trusted side's subnet (option 118).
    box, trusted = socket.inet_aton("192.0.2.10"), socket.inet_aton("192.0.2.20")
    assert other[:6] == b"\xff" * 6
    assert other[26:30] == other[14 + 20 + 8 + 24 : 14 + 20 + 8 + 28] == box
    assert other[34:38] == struct.pack(">2H", 68, 67)
    assert other[14 + 20 + 8 + 240 :] == bytes([53, 1, 1, 118, 4]) + trusted + b"\xff"
    assert sum(struct.unpack(">10H", other[14:34])) % 0xFFFF == 0


@pytest.mark.parametrize("error", [PermissionError(1, "Operation not permitted"), OSError(19, "x")])
def test_a_socket_that_cannot_be_used_is_never_blocked(network, error):
    network(refuse=error)
    assert probes.attempt(PROBE).outcome == ERROR


def test_the_timer_unit_allows_the_packet_socket():
    unit = (SYSTEMD / "runnerbox-probe.service").read_text()
    assert "RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK AF_PACKET\n" in unit
