"""The health test and the fail pings, through the daemon (stage S15).

The daemon runs against the fake GitHub server, the fake heartbeat receiver
and slot files under a temp dir. No live calls.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import os

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from runnerbox import cmd_status
from runnerbox.health import ANCHORS, QueueAges, Reason
from runnerbox.slots import SlotState
from test_daemon import INSTALL, NOW, REPO, RUNNERS, Box, iso, mark_upgrade
from test_heartbeat import PING_ID, Receiver

VERSION = "2.339.1"
DEPRECATIONS = f"/repos/{REPO}/actions/runners/deprecations/{VERSION}"
SUCCESS = f"/ping/{PING_ID}"
FAIL = f"/ping/{PING_ID}/fail"
DAY = 86400


@pytest.fixture(scope="module")
def pem():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()


def dates(runtime_in_days: float | None = None):
    runtime = None if runtime_in_days is None else iso(NOW + runtime_in_days * DAY)
    return (
        200,
        {
            "runner_version": VERSION,
            "registration_deprecates_at": None,
            "runtime_deprecates_at": runtime,
        },
    )


@pytest.fixture
def make(tmp_path, pem):
    """A box with a heartbeat receiver, an App key and an installed runner."""
    made = []
    receiver = Receiver()

    def build(**settings) -> Box:
        b = Box(tmp_path, pem, **{"heartbeat_url": receiver.url, **settings})
        made.append(b)
        key_file = tmp_path / "app-key.pem"
        key_file.write_text(pem)
        tree = tmp_path / "runner" / VERSION
        tree.mkdir(parents=True)
        (tree.parent / "current").symlink_to(tree)
        b.daemon.settings = dataclasses.replace(b.daemon.settings, key_file=key_file)
        b.daemon.paths = dataclasses.replace(
            b.paths,
            status=tmp_path / "status.json",
            runner_current=tree.parent / "current",
            runner_pin=tmp_path / "runner.pin",
        )
        b.fake.route("GET", DEPRECATIONS, dates())
        b.receiver = receiver
        return b

    yield build
    for b in made:
        b.fake.stop()
    receiver.stop()


def beat(b: Box):
    """One cycle and its report, as the service loop does them."""
    report = b.daemon.cycle()
    return b.daemon.report_health(report)


def quarantine(b: Box, slot: int, seconds_ago: float) -> None:
    marker = b.paths.slots.state_dir(slot) / "quarantined"
    marker.write_text("")
    os.utime(marker, (NOW - seconds_ago, NOW - seconds_ago))


# --- one set-up per fail reason ------------------------------------------


def credential_rejected(b):
    b.ready(1, 2)
    b.fake.route("POST", f"/app/installations/{INSTALL}/access_tokens", (401, {"message": "Bad"}))


def rate_limited(b):
    b.ready(1, 2)
    headers = {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(int(NOW + 900))}
    b.fake.route("GET", "/installation/repositories", (403, {"message": "rate"}, headers))


def no_usable_slots(b):
    quarantine(b, 1, 0)
    quarantine(b, 2, 0)


def queue_stuck(b):
    b.jit(1).write_text("a")  # both slots busy: the job has to wait
    b.jit(2).write_text("b")
    b.queue()
    beat(b)
    b.clock.now += 15 * 60


def runner_cutoff_soon(b):
    b.ready(1, 2)
    b.fake.route("GET", DEPRECATIONS, dates(runtime_in_days=2))


def disk_low(b):
    b.ready(1, 2)
    b.free["bavail"] = 50  # 5% free, threshold 10%


def outside_layer_open(b):
    b.ready(1, 2)
    b.paths.outside_layer.write_text("")


def slot_quarantined_long(b):
    b.ready(1)
    quarantine(b, 2, 3601)


def upgrade_failed(b):
    b.ready(1, 2)
    mark_upgrade(b, NOW - 60, "failed")


CASES = [
    (Reason.CREDENTIAL_REJECTED, credential_rejected, "credential-rejected"),
    (Reason.RATE_LIMITED, rate_limited, "rate-limited"),
    (Reason.NO_USABLE_SLOTS, no_usable_slots, "slot-quarantined"),
    (Reason.QUEUE_STUCK, queue_stuck, "jobs-queue-nothing-starts"),
    (Reason.RUNNER_CUTOFF_SOON, runner_cutoff_soon, "runner-cutoff-soon"),
    (Reason.DISK_LOW, disk_low, "disk-low"),
    (Reason.OUTSIDE_LAYER_OPEN, outside_layer_open, "outside-layer-open"),
    (Reason.SLOT_QUARANTINED_LONG, slot_quarantined_long, "slot-quarantined"),
    (Reason.UPGRADE_FAILED, upgrade_failed, "upgrade-failed"),
]


def test_every_reason_has_a_case():
    assert {reason for reason, _, _ in CASES} == set(Reason)


@pytest.mark.parametrize(("reason", "setup", "anchor"), CASES, ids=[c[0].value for c in CASES])
def test_each_reason_sends_a_fail_ping_with_its_section(make, reason, setup, anchor):
    b = make()
    setup(b)
    health = beat(b)
    assert health.failing == (reason,)
    path, body = b.receiver.pings[-1]
    assert path == FAIL
    assert body == f"unhealthy\n{reason.value} docs/operations.md#{anchor}\n"


def test_the_anchor_table_is_the_frozen_one():
    assert {str(k): v for k, v in ANCHORS.items()} == {
        "no-usable-slots": "slot-quarantined",
        "queue-stuck": "jobs-queue-nothing-starts",
        "drain-stale": "jobs-queue-nothing-starts",
        "disk-low": "disk-low",
        "credential-rejected": "credential-rejected",
        "rate-limited": "rate-limited",
        "runner-cutoff-soon": "runner-cutoff-soon",
        "degraded": "github-outage",
        "heartbeat-silent": "box-silent",
        "slot-quarantined-long": "slot-quarantined",
        "outside-layer-open": "outside-layer-open",
        "upgrade-failed": "upgrade-failed",
    }


# --- healthy and degraded ------------------------------------------------


def test_a_healthy_box_sends_a_success_ping(make):
    b = make()
    b.ready(1, 2)
    health = beat(b)
    assert (health.state, health.failing) == ("ok", ())
    assert b.receiver.pings == [(SUCCESS, "healthy\n")]


def test_a_busy_box_with_a_young_queued_job_is_healthy(make):
    b = make()
    b.jit(1).write_text("a")
    b.jit(2).write_text("b")
    b.queue()
    beat(b)
    b.clock.now += 15 * 60 - 1
    assert beat(b).state == "ok"


@pytest.mark.parametrize("status", [500, 502, "drop"])
def test_a_github_outage_is_degraded_and_does_not_fail(make, status):
    b = make()
    b.ready(1, 2)
    b.fake.route("GET", "/installation/repositories", (status, {"message": "oops"}))
    health = beat(b)
    assert (health.state, health.failing) == ("degraded", ())
    assert b.receiver.pings == [(SUCCESS, "degraded\ndegraded docs/operations.md#github-outage\n")]


def test_the_boxs_own_problems_still_fail_during_an_outage(make):
    b = make()
    b.ready(1, 2)
    b.free["bavail"] = 50
    b.fake.route("GET", "/installation/repositories", (500, {"message": "oops"}))
    assert beat(b).failing == (Reason.DISK_LOW,)
    assert b.receiver.pings[-1][0] == FAIL


# --- an upgrade marker ------------------------------------------------------


@pytest.mark.parametrize(("seconds", "fails"), [(0, False), (1800, False), (1801, True)])
def test_a_fresh_upgrade_marker_is_no_failure_and_an_old_one_is(make, seconds, fails):
    b = make()
    b.ready(1, 2)
    mark_upgrade(b, NOW - seconds)
    assert beat(b).failing == ((Reason.UPGRADE_FAILED,) if fails else ())
    assert b.receiver.pings[-1][0] == (FAIL if fails else SUCCESS)


# --- quarantine ------------------------------------------------------------


@pytest.mark.parametrize(("seconds", "fails"), [(3599, False), (3600, False), (3601, True)])
def test_the_quarantine_alert_time_while_another_slot_is_ready(make, seconds, fails):
    b = make()
    b.ready(1)
    quarantine(b, 2, seconds)
    health = beat(b)
    assert health.failing == ((Reason.SLOT_QUARANTINED_LONG,) if fails else ())
    path, body = b.receiver.pings[-1]
    assert path == (FAIL if fails else SUCCESS)
    assert ("#slot-quarantined" in body) is fails


# --- slots, disk and quota -------------------------------------------------


def test_slots_that_are_resetting_are_not_unusable_until_ten_minutes(make):
    b = make()
    assert beat(b).failing == ()  # both starting
    b.clock.now += 601
    assert beat(b).failing == (Reason.NO_USABLE_SLOTS,)
    assert {s.state for s in b.daemon.last_report.slots} == {SlotState.UNUSABLE}


def test_a_held_slot_is_usable(make):
    b = make(slots=1)
    b.ready(1)
    (b.paths.slots.state_dir(1) / "hold").write_text("")
    assert beat(b).failing == ()


def test_low_disk_is_seen_when_every_slot_is_busy(make):
    b = make()
    b.jit(1).write_text("a")
    b.jit(2).write_text("b")
    b.free["bavail"] = 50
    assert beat(b).failing == (Reason.DISK_LOW,)


def test_a_spent_quota_is_rate_limited_before_a_request_is_refused(make):
    b = make()
    b.ready(1, 2)
    b.client.rate_limit.remaining = 0
    b.client.rate_limit.reset_at = NOW + 60
    assert beat(b).failing == (Reason.RATE_LIMITED,)
    b.clock.now += 61  # the window has reset
    assert beat(b).failing == ()


def test_the_next_healthy_cycle_sends_success_again(make, caplog):
    b = make()
    b.ready(1, 2)
    b.paths.outside_layer.write_text("")
    caplog.set_level(logging.INFO)
    beat(b)
    b.paths.outside_layer.unlink()
    beat(b)
    assert [path for path, _ in b.receiver.pings] == [FAIL, SUCCESS]


def test_a_jobs_age_counts_from_when_it_was_first_seen():
    @dataclasses.dataclass
    class Job:
        repo: str
        job_id: int

    ages = QueueAges()
    assert ages.observe([], 0) is None
    assert ages.observe([Job("a/b", 1)], 10) == 0
    assert ages.observe([Job("a/b", 1), Job("a/b", 2)], 70) == 60
    assert ages.observe([Job("a/b", 2)], 100) == 30  # job 1 was taken
    assert ages.observe([Job("a/b", 1)], 130) == 0  # a new wait


# --- GitHub not giving queued jobs to waiting runners --------------------


def waiting_runners(b, busy=False, status="online"):
    """A handed-out runner as GitHub lists it, with its job still queued."""
    b.ready(1, 2)
    b.queue(jobs=2)
    beat(b)
    names = [entry.name for entry in b.daemon.ledger]
    b.fake.route(
        "GET",
        RUNNERS,
        (200, {"runners": [
            {"id": 40 + n, "name": name, "status": status, "busy": busy, "labels": []}
            for n, name in enumerate(names)
        ]}),
    )  # fmt: skip
    for n in (1, 2):
        (b.paths.slots.state_dir(n) / "ready").unlink()


def later(b, seconds):
    b.clock.now += seconds
    return beat(b)


def test_jobs_left_queued_beside_waiting_runners_are_githubs_fault_for_an_hour(make):
    b = make()
    waiting_runners(b)
    later(b, 30)
    health = later(b, 15 * 60)
    assert (health.state, health.failing) == ("degraded", ())
    assert b.receiver.pings[-1] == (
        SUCCESS,
        "degraded\ngithub-not-assigning docs/operations.md#github-outage\n",
    )
    health = later(b, 45 * 60)
    assert health.failing == (Reason.QUEUE_STUCK,)
    assert b.receiver.pings[-1][0] == FAIL
    assert "github-not-assigning" in b.receiver.pings[-1][1]


@pytest.mark.parametrize("runners", [{"busy": True}, {"status": "offline"}])
def test_a_stuck_queue_fails_at_once_without_a_waiting_runner(make, runners):
    b = make()
    waiting_runners(b, **runners)
    later(b, 30)
    assert later(b, 15 * 60).failing == (Reason.QUEUE_STUCK,)


def test_a_runner_that_only_just_started_waiting_excuses_nothing(make):
    b = make()
    waiting_runners(b)
    b.clock.now += 15 * 60
    assert beat(b).failing == (Reason.QUEUE_STUCK,)


@pytest.mark.parametrize(("busy", "word"), [(False, "waiting for"), (True, "running")])
def test_status_tells_a_waiting_runner_from_a_running_one(make, busy, word):
    b = make()
    waiting_runners(b, busy=busy)
    later(b, 30)
    lines = cmd_status.lines(json.loads(b.daemon.paths.status.read_text()), b.clock.now, "box1")
    assert f"slot 1: busy, {word} a job" in lines
