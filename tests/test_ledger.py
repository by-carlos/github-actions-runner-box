"""The ledger: atomic writes, load, observe and rebuild (stage S9)."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from runnerbox.github import Runner
from runnerbox.ledger import (
    Entry,
    Ledger,
    LedgerError,
    held_slots,
    load,
    rebuild,
    save,
)

REPO = Path(__file__).resolve().parent.parent
BOX = "box1"


def _ledger(*entries: Entry) -> Ledger:
    ledger = Ledger()
    for e in entries:
        ledger.add(e)
    return ledger


A1 = Entry("runnerbox-box1-1-1", 101, "o/a", 1, 1000.0)
B2 = Entry("runnerbox-box1-2-2", 102, "o/b", 2, 1010.0, took_job=True)
A3 = Entry("runnerbox-box1-3-3", 103, "o/a", 3, 1020.0)


# --- in memory ------------------------------------------------------------


def test_counts_per_repo():
    ledger = _ledger(A1, B2, A3)
    assert ledger.held_by_repo() == {"o/a": 2, "o/b": 1}
    assert ledger.idle_by_repo() == {"o/a": 2}
    assert ledger.by_slot(2) == B2 and ledger.by_slot(4) is None
    assert [e.slot for e in ledger] == [1, 2, 3]


def test_a_slot_holds_one_runner():
    ledger = _ledger(A1)
    with pytest.raises(ValueError, match="slot 1"):
        ledger.add(Entry("runnerbox-box1-1-9", 109, "o/b", 1, 0.0))


def test_observe_marks_busy_runners_as_having_taken_a_job():
    ledger = _ledger(A1, A3)
    regs = {
        "o/a": [Runner(101, A1.name, "online", True), Runner(103, A3.name, "online", False)],
        "o/b": [Runner(500, A3.name, "online", True)],  # same name, other repo: ignored
    }
    changed = ledger.observe(regs)
    assert [e.name for e in changed] == [A1.name]
    assert ledger.entries[A1.name].took_job and not ledger.entries[A3.name].took_job
    assert ledger.observe(regs) == []  # no change the second time


# --- load and save --------------------------------------------------------


def test_save_and_load_round_trip(tmp_path):
    path = tmp_path / "state.json"
    save(_ledger(A1, B2), path)
    assert load(path) == _ledger(A1, B2)
    assert oct(path.stat().st_mode & 0o777) == "0o640"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["state.json"]


def test_absent_file_is_an_empty_ledger(tmp_path):
    assert len(load(tmp_path / "state.json")) == 0


@pytest.mark.parametrize(
    "content",
    [
        "{not json",
        "[]",
        '{"version": 99, "runners": []}',
        '{"version": 1}',
        '{"version": 1, "runners": [{"name": "x"}]}',
        '{"version": 1, "runners": [{"name": "x", "runner_id": "nan?", "repo": "o/a",'
        ' "slot": 1, "minted_at": 0, "took_job": false}]}',
    ],
)
def test_a_bad_file_is_a_ledger_error(tmp_path, content):
    path = tmp_path / "state.json"
    path.write_text(content)
    with pytest.raises(LedgerError):
        load(path)


def test_failed_rename_leaves_old_state_and_no_temp(tmp_path, monkeypatch):
    path = tmp_path / "state.json"
    save(_ledger(A1), path)
    before = path.read_bytes()

    def boom(src, dst):
        raise OSError("disk gone")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError, match="disk gone"):
        save(_ledger(A1, B2), path)
    assert path.read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["state.json"]


KILLED_WRITER = textwrap.dedent(
    """
    import os, signal, sys
    sys.path.insert(0, sys.argv[2])
    from runnerbox import ledger as L

    def die(src, dst):
        os.kill(os.getpid(), signal.SIGKILL)  # killed between temp file and rename

    new = L.Ledger()
    new.add(L.Entry("runnerbox-box1-2-2", 102, "o/b", 2, 1010.0, True))
    new.add(L.Entry("runnerbox-box1-5-5", 105, "o/c", 5, 1030.0))
    os.replace = die
    L.save(new, sys.argv[1])
    """
)


def test_write_killed_between_temp_file_and_rename_keeps_old_state(tmp_path):
    path = tmp_path / "state.json"
    old = _ledger(A1)
    save(old, path)

    proc = subprocess.run(
        [sys.executable, "-c", KILLED_WRITER, str(path), str(REPO / "controller")],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == -signal.SIGKILL, proc.stderr

    leftovers = [p for p in tmp_path.iterdir() if p.name != "state.json"]
    assert len(leftovers) == 1 and leftovers[0].name.endswith(".tmp")
    # The temp file was fully written; only the rename never happened.
    assert len(json.loads(leftovers[0].read_text())["runners"]) == 2
    assert load(path) == old

    # The next save replaces the state and clears the leftover.
    save(_ledger(A1, A3), path)
    assert load(path) == _ledger(A1, A3)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["state.json"]


# --- rebuild --------------------------------------------------------------


class FakeApi:
    """Stands in for ``GitHubClient.runners``: registrations per repository."""

    def __init__(self, runners: dict[str, list[Runner]]):
        self._runners = runners
        self.calls: list[str] = []

    def runners(self, repo: str) -> list[Runner]:
        self.calls.append(repo)
        return list(self._runners.get(repo, []))


def _drop(tmp_path: Path, slots: dict[int, bool]) -> Path:
    drop = tmp_path / "drop"
    for n, has_jit in slots.items():
        (drop / str(n)).mkdir(parents=True)
        if has_jit:
            (drop / str(n) / "jit").write_text("secret-jit-config")
    return drop


def test_held_slots_from_the_drop_files(tmp_path):
    drop = _drop(tmp_path, {1: True, 2: False, 3: True})
    (drop / "4").mkdir()
    (drop / "4" / "jit.tmp").write_text("half")  # half-written: not held
    assert held_slots(drop, range(1, 6)) == {1, 3}


def test_rebuild_from_slot_files_and_a_fake_api(tmp_path):
    drop = _drop(tmp_path, {1: True, 2: True, 3: False, 4: True, 5: True})
    api = FakeApi(
        {
            "o/a": [
                Runner(201, "runnerbox-box1-1-7", "offline", False),  # jit dropped, not started
                Runner(203, "runnerbox-box1-3-8", "offline", False),  # slot 3 has no jit: orphan
                Runner(250, "build-server", "online", True),  # not ours
            ],
            "o/b": [
                Runner(202, "runnerbox-box1-2-9", "online", True),  # running a job
                Runner(204, "runnerbox-box1-4-3", "offline", False),  # older seq for slot 4
                Runner(205, "runnerbox-box1-4-10", "online", False),  # newer seq wins
                Runner(299, "runnerbox-box2-5-1", "online", False),  # another box's
            ],
        }
    )
    regs = {repo: api.runners(repo) for repo in ("o/a", "o/b")}
    now = 5000.0

    ledger = rebuild(BOX, held_slots(drop, range(1, 6)), regs, now)

    assert list(ledger) == [
        Entry("runnerbox-box1-1-7", 201, "o/a", 1, now, False),
        Entry("runnerbox-box1-2-9", 202, "o/b", 2, now, True),
        Entry("runnerbox-box1-4-10", 205, "o/b", 4, now, False),
    ]
    assert api.calls == ["o/a", "o/b"]
    # Saved and loaded, the rebuilt ledger is the same.
    save(ledger, tmp_path / "state.json")
    assert load(tmp_path / "state.json") == ledger


def test_rebuild_with_nothing_held_is_empty():
    regs = {"o/a": [Runner(1, "runnerbox-box1-1-1", "offline", False)]}
    assert len(rebuild(BOX, set(), regs, 0.0)) == 0
