"""The controller's decision logic (design D4, "The ledger and the hand-off").

Pure functions, no I/O and no clock: the daemon (stage S12) reads GitHub, the
slot files and the time, then asks these functions what to do.

* ``servable`` -- which queued jobs the box can run (label matching).
* ``shortfall`` -- how many runners each repository still needs.
* ``unassigned`` -- how many queued jobs no runner is there for.
* ``allocate`` -- which repository each free slot goes to, round-robin.
* ``idle_runners`` and ``orphan_registrations`` -- what to clean up.

Runner names are ``runnerbox-<box>-<slot>-<seq>``. The controller only ever
deletes a registration whose name parses as its own (``parse_name``); every
other runner on a repository is left alone.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

SELF_HOSTED = "self-hosted"
NAME_PREFIX = "runnerbox"


class _Job(Protocol):
    repo: str
    labels: tuple[str, ...]


class _Registration(Protocol):
    id: int
    name: str
    status: str


class _Handed(Protocol):
    name: str
    runner_id: int
    repo: str
    minted_at: float
    took_job: bool


# --- Label matching -------------------------------------------------------


def labels_match(job_labels: Iterable[str], box_labels: Iterable[str]) -> bool:
    """True when every label the job asks for is one the box carries.

    ``self-hosted`` is implied: the controller registers every runner with it
    (GitHub adds no label itself, spike §7-S2). Labels compare without case,
    as GitHub's do.
    """
    have = {SELF_HOSTED, *(label.casefold() for label in box_labels)}
    return all(label.casefold() in have for label in job_labels)


def servable(jobs: Iterable[_Job], box_labels: Iterable[str]) -> list[_Job]:
    """The queued jobs whose labels the box satisfies, in the order given."""
    labels = list(box_labels)
    return [job for job in jobs if labels_match(job.labels, labels)]


def queued_by_repo(jobs: Iterable[_Job]) -> dict[str, int]:
    """Count jobs per repository."""
    return dict(Counter(job.repo for job in jobs))


# --- Demand and allocation ------------------------------------------------


def per_repo_cap(slots: int, max_slots_per_repo: int | None = None) -> int:
    """Slots one repository may hold at once.

    ``MAX_SLOTS_PER_REPO`` when set, else ``SLOTS - 1``; never below 1, so a
    one-slot box still serves.
    """
    cap = slots - 1 if max_slots_per_repo is None else max_slots_per_repo
    return max(1, cap)


def shortfall(
    queued: Mapping[str, int],
    idle: Mapping[str, int],
    held: Mapping[str, int],
    cap: int,
) -> dict[str, int]:
    """Runners to mint per repository.

    ``queued`` counts the repository's queued matching jobs, ``idle`` its
    handed-out runners that have not taken a job yet, and ``held`` every slot
    it holds, idle or busy. The want is queued minus idle, and the repository
    never goes above ``cap`` slots. Repositories with nothing to mint are left
    out.
    """
    out: dict[str, int] = {}
    for repo, count in queued.items():
        want = min(count - idle.get(repo, 0), cap - held.get(repo, 0))
        if want > 0:
            out[repo] = want
    return out


def unassigned(queued: Mapping[str, int], idle: Mapping[str, int]) -> dict[str, int]:
    """Queued jobs per repository that no runner is there for.

    ``queued`` and ``idle`` are as for ``shortfall``. GitHub keeps a job queued
    until a runner takes it, so each idle runner covers one. No cap applies:
    this counts what waits, not what to mint.
    """
    return {repo: max(0, count - idle.get(repo, 0)) for repo, count in queued.items()}


@dataclass(frozen=True)
class Grant:
    """One free slot given to one repository."""

    repo: str
    slot: int


def allocate(
    need: Mapping[str, int],
    free_slots: Sequence[int],
    after: str | None = None,
) -> list[Grant]:
    """Give free slots to repositories round-robin, one slot per turn.

    Repositories take turns in name order, so a matrix of twenty jobs in one
    repository cannot take every slot while another repository waits.
    ``after`` is the repository served last in the previous cycle (the last
    grant's ``repo``): the turn starts with the next name, so when slots are
    scarce the repositories that missed out go first next time.
    """
    left = {repo: n for repo, n in need.items() if n > 0}
    order = sorted(left)
    if after is not None and order:
        start = next((i for i, repo in enumerate(order) if repo > after), 0)
        order = order[start:] + order[:start]
    slots = list(free_slots)
    grants: list[Grant] = []
    while slots and any(left[repo] for repo in order):
        for repo in order:
            if not slots:
                break
            if left[repo]:
                grants.append(Grant(repo, slots.pop(0)))
                left[repo] -= 1
    return grants


# --- Runner names ---------------------------------------------------------


def runner_name(box: str, slot: int, seq: int) -> str:
    return f"{NAME_PREFIX}-{box}-{slot}-{seq}"


def parse_name(name: str, box: str) -> tuple[int, int] | None:
    """``(slot, seq)`` when ``name`` is one of this box's runners, else None."""
    match = re.fullmatch(rf"{NAME_PREFIX}-{re.escape(box)}-(\d+)-(\d+)", name)
    if match is None:
        return None
    return int(match.group(1)), int(match.group(2))


def next_name(box: str, slot: int, taken: Iterable[str], last_seq: int = 0) -> str:
    """A name for a new runner in ``slot``, above every sequence number taken.

    ``taken`` holds the names in the ledger and, after a ``RunnerNameTaken``
    answer, the names registered on GitHub. ``last_seq`` is the highest number
    the controller has used, so a name does not come back once its runner is
    gone. The sequence runs per box, so a name is never reused across slots
    either.
    """
    seqs = [parsed[1] for parsed in (parse_name(n, box) for n in taken) if parsed]
    return runner_name(box, slot, max([last_seq, *seqs]) + 1)


# --- Cleanup --------------------------------------------------------------


def idle_runners(handed: Iterable[_Handed], now: float, idle_timeout: float) -> list[_Handed]:
    """Handed-out runners that took no job within ``idle_timeout`` seconds.

    Each is to be stopped, its registration deleted and its slot reset: the
    job was cancelled, or another slot took it.
    """
    return [h for h in handed if not h.took_job and now - h.minted_at >= idle_timeout]


@dataclass(frozen=True)
class Orphan:
    """An offline registration of this box's that no slot holds."""

    repo: str
    runner_id: int
    name: str


def orphan_registrations(
    registrations: Mapping[str, Iterable[_Registration]],
    held_names: Collection[str],
    box: str,
    first_seen: Mapping[tuple[str, int], float],
    now: float,
    idle_timeout: float,
) -> tuple[list[Orphan], dict[tuple[str, int], float]]:
    """Offline registrations with this box's prefix that no slot holds.

    ``registrations`` maps a repository to its registered runners (the API's
    list), ``held_names`` are the names in the ledger. An orphan is deleted
    once it has been seen for ``idle_timeout`` seconds; ``first_seen`` carries
    when each was first seen from one cycle to the next, keyed by repository
    and runner id. Returns the orphans to delete now and the ``first_seen``
    map for the next cycle, holding only orphans still waiting. A runner
    whose name is not this box's own is never returned, whatever its state.
    """
    held = set(held_names)
    due: list[Orphan] = []
    waiting: dict[tuple[str, int], float] = {}
    for repo, runners in registrations.items():
        for runner in runners:
            if runner.status != "offline" or runner.name in held:
                continue
            if parse_name(runner.name, box) is None:
                continue
            key = (repo, runner.id)
            seen = first_seen.get(key, now)
            if now - seen >= idle_timeout:
                due.append(Orphan(repo, runner.id, runner.name))
            else:
                waiting[key] = seen
    return due, waiting
