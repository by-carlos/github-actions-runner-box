"""Slot state from the files, the atomic JIT hand-off and free disk (stage S12)."""

from __future__ import annotations

import os
import subprocess
import threading
from types import SimpleNamespace

import pytest

from runnerbox import slots as sl
from runnerbox.slots import SlotBusy, SlotPaths, SlotReader, SlotState

NOW = 1_800_000_000.0


@pytest.fixture
def paths(tmp_path):
    p = SlotPaths(tmp_path / "state", tmp_path / "drop", tmp_path / "slots")
    for n in (1, 2, 3):
        p.state_dir(n).mkdir(parents=True)
        p.drop_dir(n).mkdir(parents=True)
        p.home(n).mkdir(parents=True)
    return p


def touch(path, mtime=None):
    path.write_text("")
    if mtime is not None:
        os.utime(path, (mtime, mtime))


# --- state ----------------------------------------------------------------


def test_ready_without_jit_is_free(paths):
    touch(paths.state_dir(1) / "ready")
    assert SlotReader(paths).read(1, NOW).state is SlotState.FREE


def test_jit_present_is_busy(paths):
    touch(paths.state_dir(1) / "ready")
    touch(paths.drop_dir(1) / "jit")
    assert SlotReader(paths).read(1, NOW).state is SlotState.BUSY


def test_hold_marker_is_never_free(paths):
    touch(paths.state_dir(1) / "ready")
    touch(paths.state_dir(1) / "hold")
    slot = SlotReader(paths).read(1, NOW)
    assert slot.state is SlotState.HELD
    assert slot.state.usable


@pytest.mark.parametrize(
    ("marker", "orphaned"),
    [("dead", True), ("alive", False), ("", False), ("not a number", False)],
)
def test_a_hold_is_orphaned_only_when_its_process_is_gone(paths, marker, orphaned):
    if marker == "dead":
        proc = subprocess.Popen(["true"])
        proc.wait()
        marker = str(proc.pid)
    elif marker == "alive":
        marker = str(os.getpid())
    (paths.state_dir(1) / "hold").write_text(marker)
    slot = SlotReader(paths).read(1, NOW)
    assert (slot.state, slot.orphaned) == (SlotState.HELD, orphaned)


def test_another_users_process_still_holds_its_slot(paths, monkeypatch):
    """The controller may not signal root's doctor: that means it is there."""

    def refused(pid, number):
        raise PermissionError

    monkeypatch.setattr(sl.os, "kill", refused)
    (paths.state_dir(1) / "hold").write_text("1\n")
    assert not SlotReader(paths).read(1, NOW).orphaned


def test_quarantined_is_unusable_with_the_marker_age(paths):
    touch(paths.state_dir(1) / "quarantined", NOW - 3600)
    touch(paths.drop_dir(1) / "jit")  # quarantine wins over everything else
    slot = SlotReader(paths).read(1, NOW)
    assert slot.state is SlotState.QUARANTINED
    assert not slot.state.usable
    assert slot.age(NOW) == pytest.approx(3600)


def test_neither_ready_nor_busy_turns_unusable_after_ten_minutes(paths):
    reader = SlotReader(paths)
    assert reader.read(1, NOW).state is SlotState.STARTING
    assert reader.read(1, NOW + 600).state is SlotState.STARTING
    slot = reader.read(1, NOW + 601)
    assert slot.state is SlotState.UNUSABLE
    assert slot.age(NOW + 601) == pytest.approx(601)
    touch(paths.state_dir(1) / "ready")  # the reset finished: the clock starts over
    assert reader.read(1, NOW + 700).state is SlotState.FREE
    (paths.state_dir(1) / "ready").unlink()
    assert reader.read(1, NOW + 800).state is SlotState.STARTING


def test_read_all(paths):
    touch(paths.state_dir(1) / "ready")
    touch(paths.drop_dir(2) / "jit")
    states = [s.state for s in SlotReader(paths).read_all([1, 2, 3], NOW)]
    assert states == [SlotState.FREE, SlotState.BUSY, SlotState.STARTING]


# --- hand-off -------------------------------------------------------------


def test_write_jit_publishes_the_whole_file_with_mode_0640(paths):
    path = sl.write_jit(paths, 1, "A" * 5000)
    assert path == paths.drop_dir(1) / "jit"
    assert path.read_text() == "A" * 5000
    assert path.stat().st_mode & 0o777 == 0o640
    assert not (paths.drop_dir(1) / "jit.tmp").exists()


def test_the_final_name_never_appears_before_the_content_is_complete(paths, monkeypatch):
    """At the moment the data is synced, only the temporary name exists."""
    seen = []
    real_fsync = os.fsync

    def spy(fd):
        seen.append(
            (
                (paths.drop_dir(1) / "jit").exists(),
                (paths.drop_dir(1) / "jit.tmp").read_text() if seen == [] else None,
            )
        )
        real_fsync(fd)

    monkeypatch.setattr(sl.os, "fsync", spy)
    sl.write_jit(paths, 1, "B" * 4096)
    assert seen[0] == (False, "B" * 4096)


def test_a_reader_never_sees_a_partial_file(paths):
    """A reader polling the slot sees either no file or the whole file."""
    content = "C" * 200_000
    stop = threading.Event()
    bad: list[int] = []
    reads = [0]

    def reader():
        jit = paths.drop_dir(1) / "jit"
        while not stop.is_set():
            try:
                data = jit.read_text()
            except FileNotFoundError:
                continue
            reads[0] += 1
            if len(data) != len(content):
                bad.append(len(data))

    thread = threading.Thread(target=reader)
    thread.start()
    try:
        for _ in range(100):
            sl.write_jit(paths, 1, content)
            (paths.drop_dir(1) / "jit").unlink()  # the slot's reset
    finally:
        stop.set()
        thread.join()
    assert bad == []


def test_a_write_killed_before_publishing_leaves_no_jit(paths, monkeypatch):
    def crash(src, dst):
        raise KeyboardInterrupt  # stands in for a kill between write and link

    monkeypatch.setattr(sl.os, "link", crash)
    with pytest.raises(KeyboardInterrupt):
        sl.write_jit(paths, 1, "D" * 100)
    assert not (paths.drop_dir(1) / "jit").exists()


def test_a_leftover_temp_file_is_replaced(paths):
    (paths.drop_dir(1) / "jit.tmp").write_text("half")
    sl.write_jit(paths, 1, "E" * 10)
    assert (paths.drop_dir(1) / "jit").read_text() == "E" * 10
    assert not (paths.drop_dir(1) / "jit.tmp").exists()


def test_a_busy_slot_is_never_given_a_second_file(paths):
    sl.write_jit(paths, 1, "first")
    with pytest.raises(SlotBusy):
        sl.write_jit(paths, 1, "second")
    assert (paths.drop_dir(1) / "jit").read_text() == "first"


def test_a_jit_that_appears_during_the_write_is_not_replaced(paths, monkeypatch):
    real_link = os.link

    def racing_link(src, dst):
        (paths.drop_dir(1) / "jit").write_text("other")
        real_link(src, dst)

    monkeypatch.setattr(sl.os, "link", racing_link)
    with pytest.raises(SlotBusy):
        sl.write_jit(paths, 1, "mine")
    assert (paths.drop_dir(1) / "jit").read_text() == "other"
    assert not (paths.drop_dir(1) / "jit.tmp").exists()


# --- disk -----------------------------------------------------------------


def fake_statvfs(blocks=1000, bavail=500, files=1000, favail=500):
    return lambda _path: SimpleNamespace(
        f_blocks=blocks, f_bavail=bavail, f_files=files, f_favail=favail
    )


@pytest.mark.parametrize(
    ("stat", "low"),
    [
        (fake_statvfs(), False),
        (fake_statvfs(bavail=99), True),
        (fake_statvfs(bavail=100), False),
        (fake_statvfs(favail=50), True),
        (fake_statvfs(files=0, favail=0), False),  # no inode limit
    ],
)
def test_disk_threshold(paths, stat, low):
    free = sl.disk_free(paths.home(1), stat)
    assert free.low(10, 10) is low


def test_disk_free_on_a_real_filesystem(paths):
    free = sl.disk_free(paths.home(1))
    assert 0 <= free.free_percent <= 100
    assert 0 <= free.free_inodes_percent <= 100
