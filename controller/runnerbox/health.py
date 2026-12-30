"""Is the box healthy? (design D15; plan decisions D-10, D-22 and D-26).

Healthy means, each cycle: the controller authenticated to GitHub, at least
one slot is ready or busy, and the oldest queued matching job is younger than
``QUEUE_ALERT_MINUTES``. ``evaluate`` turns what a cycle saw into the fail
reasons of design D15's fixed set, plus ``slot-quarantined-long`` (D-26) and
``upgrade-failed``.

A slot counts against ``no-usable-slots`` only once it is unusable as design
D4 defines it: quarantined, or neither ready nor busy for more than ten
minutes. A slot that is resetting between two jobs is not.

A GitHub outage is ``degraded``, never a reason to fail by itself; the box's
own problems still fail during one. GitHub can also answer every request and
still give its queued jobs to no runner: while the box's runners wait and none
runs a job, a stuck queue is ``degraded`` too, and a fail only after
``NOT_ASSIGNING_ALERT`` seconds.

``ANCHORS`` is the reason-to-anchor table of plan decision D-10. The
heartbeat, ``doctor`` and ``status`` all read it from here.

No I/O and no clock: the daemon passes everything in.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from runnerbox.slots import Slot, SlotState


class Reason(StrEnum):
    """Why a box is unhealthy; the heartbeat's fixed set."""

    OUTSIDE_LAYER_OPEN = "outside-layer-open"
    CREDENTIAL_REJECTED = "credential-rejected"
    RATE_LIMITED = "rate-limited"
    NO_USABLE_SLOTS = "no-usable-slots"
    SLOT_QUARANTINED_LONG = "slot-quarantined-long"
    DISK_LOW = "disk-low"
    QUEUE_STUCK = "queue-stuck"
    RUNNER_CUTOFF_SOON = "runner-cutoff-soon"
    UPGRADE_FAILED = "upgrade-failed"


# Findings that are not fail-ping reasons, but have an anchor too.
DEGRADED = "degraded"
DRAIN_STALE = "drain-stale"
HEARTBEAT_SILENT = "heartbeat-silent"
NOT_ASSIGNING = "github-not-assigning"

# How old the oldest queued job gets before a queue GitHub is not serving fails.
NOT_ASSIGNING_ALERT = 60 * 60.0

# Plan decision D-10: reason (or finding) to docs/operations.md anchor.
ANCHORS: dict[str, str] = {
    Reason.NO_USABLE_SLOTS: "slot-quarantined",
    Reason.QUEUE_STUCK: "jobs-queue-nothing-starts",
    DRAIN_STALE: "jobs-queue-nothing-starts",
    Reason.DISK_LOW: "disk-low",
    Reason.CREDENTIAL_REJECTED: "credential-rejected",
    Reason.RATE_LIMITED: "rate-limited",
    Reason.RUNNER_CUTOFF_SOON: "runner-cutoff-soon",
    DEGRADED: "github-outage",
    HEARTBEAT_SILENT: "box-silent",
    Reason.SLOT_QUARANTINED_LONG: "slot-quarantined",
    Reason.OUTSIDE_LAYER_OPEN: "outside-layer-open",
    Reason.UPGRADE_FAILED: "upgrade-failed",
}

OPERATIONS_DOC = "docs/operations.md"


def section(reason: str) -> str:
    """The operations section for a reason: a path inside the repository."""
    return f"{OPERATIONS_DOC}#{ANCHORS[reason]}"


@dataclass(frozen=True)
class Health:
    failing: tuple[Reason, ...] = ()
    warnings: tuple[Reason, ...] = ()
    degraded: bool = False
    not_assigning: bool = False  # jobs overdue while the box's runners wait

    @property
    def state(self) -> str:
        """``fail``, else ``degraded``, else ``warn``, else ``ok``."""
        if self.failing:
            return "fail"
        if self.degraded or self.not_assigning:
            return DEGRADED
        return "warn" if self.warnings else "ok"


class _Job(Protocol):
    repo: str
    job_id: int


class QueueAges:
    """How long each queued matching job has been waiting.

    A job's age counts from the first cycle that saw it queued, so a
    controller restart starts it over.
    """

    def __init__(self) -> None:
        self._first_seen: dict[tuple[str, int], float] = {}

    def observe(self, jobs: Iterable[_Job], now: float) -> float | None:
        """Take the jobs queued now; the oldest one's age, None when none is."""
        keys = [(job.repo, job.job_id) for job in jobs]
        self._first_seen = {key: self._first_seen.get(key, now) for key in keys}
        if not self._first_seen:
            return None
        return now - min(self._first_seen.values())


def evaluate(
    *,
    github: str,
    slots: Sequence[Slot],
    now: float,
    outside_layer: bool,
    disk_low: bool,
    quota_exhausted: bool,
    oldest_queued: float | None,
    queue_alert: float,
    quarantine_alert: float,
    cutoff: str,
    upgrade_failed: bool = False,
    runners_ignored: bool = False,
) -> Health:
    """The box's health from one cycle.

    ``github`` is the daemon's GitHub state, ``oldest_queued`` the age of the
    oldest queued matching job (None when there is none, or none was asked
    for), ``cutoff`` the runner's deprecation level (``ok``, ``warn`` or
    ``fail``), and ``upgrade_failed`` whether the box's last upgrade left a marker
    that means so (``update_state``). ``runners_ignored`` says that the box's
    runners have been waiting for a job while jobs stayed queued.
    """
    overdue = oldest_queued is not None and oldest_queued >= queue_alert
    stuck_after = max(queue_alert, NOT_ASSIGNING_ALERT) if runners_ignored else queue_alert
    found = {
        Reason.OUTSIDE_LAYER_OPEN: outside_layer,
        Reason.CREDENTIAL_REJECTED: github == Reason.CREDENTIAL_REJECTED,
        Reason.RATE_LIMITED: github == Reason.RATE_LIMITED or quota_exhausted,
        Reason.NO_USABLE_SLOTS: not any(slot.state.usable for slot in slots),
        Reason.SLOT_QUARANTINED_LONG: any(
            slot.state is SlotState.QUARANTINED and slot.age(now) > quarantine_alert
            for slot in slots
        ),
        Reason.DISK_LOW: disk_low,
        Reason.QUEUE_STUCK: oldest_queued is not None and oldest_queued >= stuck_after,
        Reason.RUNNER_CUTOFF_SOON: cutoff == "fail",
        Reason.UPGRADE_FAILED: upgrade_failed,
    }
    return Health(
        failing=tuple(reason for reason, is_found in found.items() if is_found),
        warnings=(Reason.RUNNER_CUTOFF_SOON,) if cutoff == "warn" else (),
        degraded=github == DEGRADED,
        not_assigning=runners_ignored and overdue,
    )
