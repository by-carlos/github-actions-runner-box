"""Demand logic: label matching, shortfall, round-robin, cleanup (stage S9)."""

from __future__ import annotations

from collections import Counter

import pytest

from runnerbox.demand import (
    Grant,
    Orphan,
    allocate,
    idle_runners,
    labels_match,
    next_name,
    orphan_registrations,
    parse_name,
    per_repo_cap,
    queued_by_repo,
    runner_name,
    servable,
    shortfall,
)
from runnerbox.github import Job, Runner
from runnerbox.ledger import Entry

BOX = "box1"

# --- labels ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("job", "box", "ok"),
    [
        (["self-hosted"], [], True),  # self-hosted is implied
        (["self-hosted", "linux"], ["linux", "x64"], True),
        (["Self-Hosted", "LINUX"], ["linux"], True),  # no case
        (["linux"], ["linux"], True),  # self-hosted not asked for
        ([], ["linux"], True),
        (["self-hosted", "gpu"], ["linux", "x64"], False),
        (["ubuntu-latest"], ["linux"], False),  # a hosted label
        (["windows"], [], False),
    ],
)
def test_labels_match(job, box, ok):
    assert labels_match(job, box) is ok


def test_servable_keeps_matching_jobs_in_order_and_counts_per_repo():
    jobs = [
        Job("o/a", 1, 1, "build", ("self-hosted", "linux")),
        Job("o/a", 1, 2, "gpu", ("self-hosted", "gpu")),
        Job("o/b", 2, 3, "test", ("self-hosted",)),
        Job("o/a", 3, 4, "lint", ("linux",)),
    ]
    kept = servable(jobs, ["linux"])
    assert [j.job_id for j in kept] == [1, 3, 4]
    assert queued_by_repo(kept) == {"o/a": 2, "o/b": 1}


# --- per-repo cap ---------------------------------------------------------


@pytest.mark.parametrize(
    ("slots", "configured", "cap"),
    [
        (4, None, 3),  # default SLOTS - 1
        (2, None, 1),
        (1, None, 1),  # minimum 1
        (4, 2, 2),  # MAX_SLOTS_PER_REPO wins
        (4, 4, 4),
        (4, 0, 1),  # never below 1
    ],
)
def test_per_repo_cap(slots, configured, cap):
    assert per_repo_cap(slots, configured) == cap


# --- shortfall ------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "queued", "idle", "held", "cap", "want"),
    [
        ("no idle runners", {"a": 2}, {}, {}, 3, {"a": 2}),
        ("idle runners cover part", {"a": 3}, {"a": 1}, {"a": 1}, 3, {"a": 2}),
        ("idle runners cover all", {"a": 2}, {"a": 2}, {"a": 2}, 3, {}),
        ("more idle than queued", {"a": 1}, {"a": 2}, {"a": 2}, 3, {}),
        ("busy runners do not cover demand", {"a": 2}, {}, {"a": 1}, 3, {"a": 2}),
        ("cap limits a burst", {"a": 20}, {}, {}, 3, {"a": 3}),
        ("cap counts busy slots", {"a": 20}, {}, {"a": 2}, 3, {"a": 1}),
        ("cap already reached", {"a": 5}, {}, {"a": 3}, 3, {}),
        ("idle and cap together", {"a": 5}, {"a": 1}, {"a": 2}, 3, {"a": 1}),
        ("repos are independent", {"a": 4, "b": 1}, {"b": 1}, {"b": 1}, 2, {"a": 2}),
        ("nothing queued", {}, {"a": 1}, {"a": 1}, 3, {}),
    ],
)
def test_shortfall(name, queued, idle, held, cap, want):
    assert shortfall(queued, idle, held, cap) == want, name


# --- allocation -----------------------------------------------------------


def test_round_robin_three_repos_two_slots():
    need = {"o/a": 2, "o/b": 2, "o/c": 2}
    first = allocate(need, [1, 2])
    assert first == [Grant("o/a", 1), Grant("o/b", 2)]
    # The next cycle starts after the repo served last, so o/c goes first.
    second = allocate(need, [1, 2], after=first[-1].repo)
    assert second == [Grant("o/c", 1), Grant("o/a", 2)]
    third = allocate(need, [1, 2], after=second[-1].repo)
    assert third == [Grant("o/b", 1), Grant("o/c", 2)]


def test_matrix_burst_cannot_starve_a_second_repo():
    slots = 4
    cap = per_repo_cap(slots)
    need = shortfall({"o/matrix": 20, "o/small": 1}, {}, {}, cap)
    grants = allocate(need, [1, 2, 3, 4])
    assert Counter(g.repo for g in grants) == {"o/matrix": 3, "o/small": 1}
    # With only two free slots the small repo still gets one.
    grants = allocate(need, [1, 2])
    assert Counter(g.repo for g in grants) == {"o/matrix": 1, "o/small": 1}


@pytest.mark.parametrize(
    ("need", "free", "after", "grants"),
    [
        ({}, [1, 2], None, []),
        ({"o/a": 1}, [], None, []),
        ({"o/a": 0, "o/b": 1}, [1, 2], None, [("o/b", 1)]),
        ({"o/a": 3}, [5, 6], None, [("o/a", 5), ("o/a", 6)]),
        ({"o/a": 1, "o/b": 3}, [1, 2, 3], None, [("o/a", 1), ("o/b", 2), ("o/b", 3)]),
        ({"o/a": 1, "o/b": 1}, [1], "o/a", [("o/b", 1)]),
        ({"o/a": 1, "o/b": 1}, [1], "o/b", [("o/a", 1)]),  # wraps around
        ({"o/a": 1, "o/c": 1}, [1], "o/b", [("o/c", 1)]),  # "after" since gone
    ],
)
def test_allocate_table(need, free, after, grants):
    assert allocate(need, free, after) == [Grant(r, s) for r, s in grants]


# --- names ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "box", "parsed"),
    [
        ("runnerbox-box1-2-7", "box1", (2, 7)),
        ("runnerbox-my-box-0-1", "my-box", (0, 1)),
        ("runnerbox-box1-2-7", "box2", None),  # another box
        ("runnerbox-box10-2-7", "box1", None),  # prefix of a longer box name
        ("runnerbox-box1-2", "box1", None),
        ("runnerbox-box1-a-1", "box1", None),
        ("runnerbox-box1-2-7-x", "box1", None),
        ("my-runner", "box1", None),
        ("xrunnerbox-box1-2-7", "box1", None),
    ],
)
def test_parse_name(name, box, parsed):
    assert parse_name(name, box) == parsed


def test_next_name_runs_above_every_taken_sequence():
    assert next_name(BOX, 1, []) == runner_name(BOX, 1, 1)
    taken = ["runnerbox-box1-1-4", "runnerbox-box1-2-9", "runnerbox-box2-1-50", "other"]
    assert next_name(BOX, 1, taken) == "runnerbox-box1-1-10"


@pytest.mark.parametrize(("last_seq", "seq"), [(3, 10), (9, 10), (12, 13)])
def test_next_name_runs_above_the_last_one_used(last_seq, seq):
    assert next_name(BOX, 1, [], last_seq) == runner_name(BOX, 1, last_seq + 1)
    taken = ["runnerbox-box1-1-4", "runnerbox-box1-2-9"]
    assert next_name(BOX, 1, taken, last_seq) == runner_name(BOX, 1, seq)


# --- cleanup --------------------------------------------------------------

IDLE = 300.0


@pytest.mark.parametrize(
    ("minted_ago", "took_job", "stopped"),
    [
        (0, False, False),
        (IDLE - 1, False, False),
        (IDLE, False, True),
        (IDLE * 10, False, True),
        (IDLE * 10, True, False),  # a runner with a job is never idle
    ],
)
def test_idle_cleanup(minted_ago, took_job, stopped):
    now = 10_000.0
    entry = Entry("runnerbox-box1-1-1", 11, "o/a", 1, now - minted_ago, took_job)
    assert idle_runners([entry], now, IDLE) == ([entry] if stopped else [])


def _reg(rid, name, status="offline", busy=False):
    return Runner(rid, name, status, busy)


def test_offline_cleanup_waits_the_idle_timeout_then_deletes():
    regs = {"o/a": [_reg(1, "runnerbox-box1-1-3")]}
    due, seen = orphan_registrations(regs, set(), BOX, {}, 1000.0, IDLE)
    assert due == [] and seen == {("o/a", 1): 1000.0}
    due, seen = orphan_registrations(regs, set(), BOX, seen, 1000.0 + IDLE - 1, IDLE)
    assert due == [] and seen == {("o/a", 1): 1000.0}
    due, seen = orphan_registrations(regs, set(), BOX, seen, 1000.0 + IDLE, IDLE)
    assert due == [Orphan("o/a", 1, "runnerbox-box1-1-3")] and seen == {}


@pytest.mark.parametrize(
    ("name", "status", "held", "deleted"),
    [
        ("runnerbox-box1-1-3", "offline", False, True),
        ("runnerbox-box1-1-3", "offline", True, False),  # a slot holds it
        ("runnerbox-box1-1-3", "online", False, False),  # online: not an orphan
        ("runnerbox-box2-1-3", "offline", False, False),  # another box's
        ("build-server", "offline", False, False),  # someone else's runner
        ("runnerbox-box1", "offline", False, False),  # prefix but not our name
        ("runnerbox-box1-1-3-old", "offline", False, False),
    ],
)
def test_own_prefix_rule(name, status, held, deleted):
    regs = {"o/a": [_reg(7, name, status)]}
    held_names = {name} if held else set()
    first = {("o/a", 7): 0.0}
    due, seen = orphan_registrations(regs, held_names, BOX, first, 10 * IDLE, IDLE)
    assert due == ([Orphan("o/a", 7, name)] if deleted else [])
    assert seen == {}


def test_first_seen_drops_registrations_that_went_away():
    first = {("o/a", 1): 0.0, ("o/a", 2): 0.0}
    regs = {"o/a": [_reg(2, "runnerbox-box1-2-2")]}
    due, seen = orphan_registrations(regs, set(), BOX, first, 10.0, IDLE)
    assert due == [] and seen == {("o/a", 2): 0.0}
