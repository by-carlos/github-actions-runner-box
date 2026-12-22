"""The heartbeat against a fake receiver on localhost (stage S15). No live calls."""

from __future__ import annotations

import logging
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from runnerbox.health import Health, Reason
from runnerbox.heartbeat import Heartbeat, fail_url, message

NOW = 1_800_000_000.0
PING_ID = "test-ping-id"


class Receiver:
    """A dead-man's-switch service: records every ping it is sent."""

    def __init__(self, status: int = 200) -> None:
        self.status = status
        self.pings: list[tuple[str, str]] = []  # (path with query, body)
        receiver = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                receiver.pings.append((self.path, self.rfile.read(length).decode()))
                self.send_response(receiver.status)
                self.send_header("Content-Length", "0")
                self.end_headers()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        host, port = self.server.server_address[:2]
        self.url = f"http://{host}:{port}/ping/{PING_ID}"

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def receiver():
    r = Receiver()
    yield r
    r.stop()


HEALTHY = Health()
UNHEALTHY = Health(failing=(Reason.DISK_LOW, Reason.QUEUE_STUCK))


def test_a_healthy_box_pings_the_url_itself(receiver):
    ping = Heartbeat().send(receiver.url, HEALTHY, NOW)
    assert receiver.pings == [(f"/ping/{PING_ID}", "healthy\n")]
    assert (ping.at, ping.kind, ping.ok) == (NOW, "success", True)


def test_an_unhealthy_box_pings_fail_with_every_reason_and_its_section(receiver, caplog):
    ping = Heartbeat().send(receiver.url, UNHEALTHY, NOW)
    assert receiver.pings == [
        (
            f"/ping/{PING_ID}/fail",
            "unhealthy\n"
            "disk-low docs/operations.md#disk-low\n"
            "queue-stuck docs/operations.md#jobs-queue-nothing-starts\n",
        )
    ]
    assert (ping.kind, ping.ok) == ("fail", True)
    assert "unhealthy: disk-low, queue-stuck" in caplog.text


def test_degraded_and_warnings_are_success_pings_that_say_so():
    assert message(Health(degraded=True)) == "degraded\ndegraded docs/operations.md#github-outage\n"
    assert message(Health(warnings=(Reason.RUNNER_CUTOFF_SOON,))) == (
        "healthy, with a warning\n"
        "warning: runner-cutoff-soon docs/operations.md#runner-cutoff-soon\n"
    )


def test_fail_url_keeps_the_query_string():
    assert fail_url("https://hc.example.invalid/ping/a/?x=1#f") == (
        "https://hc.example.invalid/ping/a/fail?x=1"
    )


def test_a_refused_ping_is_logged_and_remembered(receiver, caplog):
    receiver.status = 500
    heartbeat = Heartbeat()
    ping = heartbeat.send(receiver.url, HEALTHY, NOW)
    assert (ping.ok, ping.error, heartbeat.last) == (False, "HTTP 500", ping)
    (record,) = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert record.getMessage() == "heartbeat: the success ping was not delivered: HTTP 500"
    assert PING_ID not in caplog.text


def test_an_unreachable_receiver_is_logged_without_the_url(caplog):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]  # closed again: nothing listens there
    ping = Heartbeat(timeout=2).send(f"http://127.0.0.1:{port}/ping/{PING_ID}", UNHEALTHY, NOW)
    assert not ping.ok and ping.error == "ConnectionRefusedError"
    assert "the fail ping was not delivered" in caplog.text
    assert PING_ID not in caplog.text


@pytest.mark.parametrize(
    "url", [f"file:///tmp/{PING_ID}", f"http://host:{PING_ID}/p", f"{PING_ID}", "http://"]
)
def test_a_bad_url_is_a_failed_ping_not_a_crash(url, caplog):
    ping = Heartbeat().send(url, HEALTHY, NOW)
    assert not ping.ok
    assert PING_ID not in caplog.text and PING_ID not in ping.error


def test_no_url_sends_nothing():
    heartbeat = Heartbeat()
    assert heartbeat.send("", UNHEALTHY, NOW) is None
    assert heartbeat.last is None
