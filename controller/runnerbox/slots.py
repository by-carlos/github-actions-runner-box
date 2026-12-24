"""Slot state from the files, the JIT hand-off and the disk threshold.

Design D4, "Slot units and files": root's reset writes the ``ready`` and
``quarantined`` markers in ``/run/runnerbox/state/N/``; the controller writes
the ``jit`` file in ``/run/runnerbox/drop/N/``. The controller never asks a
slot anything: it reads these files (paths in plan decision D-21).

* ``ready`` without ``jit`` -- **free**: the slot can take a runner.
* ``jit`` present -- **busy**: the slot holds a runner, idle or running a job.
* the ``hold`` marker -- **held**: root ``doctor`` is probing the slot; it is
  never free, whatever else is there. It names ``doctor``'s process; once that
  is gone the hold is **orphaned**, until the next ``doctor`` resets the slot.
* ``quarantined`` -- **unusable**: the reset could not verify a clean slot.
* neither ready nor busy -- **starting** (the reset is running), and
  **unusable** once that has lasted more than ``STUCK_AFTER`` seconds.

The JIT file is a credential. It is written as ``jit.tmp`` and published
under its final name only once complete, so a reader never sees a partial
file; it is never read back here.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable
from contextlib import suppress
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

STUCK_AFTER = 600.0  # seconds neither ready nor busy before a slot is unusable
JIT_MODE = 0o640  # runnerbox:rbslotN, read by the slot user (design D4)

READY = "ready"
QUARANTINED = "quarantined"
HOLD = "hold"
JIT = "jit"
JIT_TMP = "jit.tmp"


class SlotState(Enum):
    FREE = "free"
    BUSY = "busy"
    HELD = "held"
    STARTING = "starting"
    UNUSABLE = "unusable"
    QUARANTINED = "quarantined"

    @property
    def usable(self) -> bool:
        return self not in (SlotState.UNUSABLE, SlotState.QUARANTINED)


class SlotBusy(Exception):
    """The slot already holds a JIT file; a second one is never written."""


@dataclass(frozen=True)
class SlotPaths:
    """Where the slot files live (plan decision D-21)."""

    state: Path = Path("/run/runnerbox/state")
    drop: Path = Path("/run/runnerbox/drop")
    homes: Path = Path("/srv/runnerbox/slots")

    def state_dir(self, slot: int) -> Path:
        return self.state / str(slot)

    def drop_dir(self, slot: int) -> Path:
        return self.drop / str(slot)

    def home(self, slot: int) -> Path:
        return self.homes / str(slot)


@dataclass(frozen=True)
class Slot:
    number: int
    state: SlotState
    since: float | None = None  # when the current unusable or quarantined spell began
    orphaned: bool = False  # held by a doctor that is gone

    def age(self, now: float) -> float:
        return 0.0 if self.since is None else max(0.0, now - self.since)


def _mtime(path: Path) -> float | None:
    try:
        return path.stat().st_mtime
    except FileNotFoundError:
        return None


def holder_gone(hold: Path) -> bool:
    """True when the process the hold marker names is no more.

    Signal 0 only asks. The controller may not signal root's ``doctor``, and
    is told so: the process is there. ``/proc`` would not show it at all
    (``ProtectProc=``). A marker that names no process proves nothing.
    """
    try:
        os.kill(int(hold.read_text()), 0)
    except ProcessLookupError:
        return True
    except (OSError, ValueError):
        pass
    return False


@dataclass
class SlotReader:
    """Reads each slot's state; remembers when a slot was first seen stuck.

    "Neither ready nor busy" has no marker of its own, so the reader keeps
    the time it first saw each slot in that state and forgets it as soon as
    the slot is anything else. A quarantine's age comes from the marker's
    own modification time, so it survives a controller restart.
    """

    paths: SlotPaths
    stuck_after: float = STUCK_AFTER
    _neither_since: dict[int, float] = field(default_factory=dict)

    def read(self, slot: int, now: float) -> Slot:
        state_dir = self.paths.state_dir(slot)
        quarantined = _mtime(state_dir / QUARANTINED)
        if quarantined is not None:
            self._neither_since.pop(slot, None)
            return Slot(slot, SlotState.QUARANTINED, quarantined)
        if (self.paths.drop_dir(slot) / JIT).is_file():
            self._neither_since.pop(slot, None)
            return Slot(slot, SlotState.BUSY)
        if (state_dir / HOLD).exists():
            self._neither_since.pop(slot, None)
            return Slot(slot, SlotState.HELD, orphaned=holder_gone(state_dir / HOLD))
        if (state_dir / READY).is_file():
            self._neither_since.pop(slot, None)
            return Slot(slot, SlotState.FREE)
        since = self._neither_since.setdefault(slot, now)
        if now - since > self.stuck_after:
            return Slot(slot, SlotState.UNUSABLE, since)
        return Slot(slot, SlotState.STARTING, since)

    def read_all(self, slots: Iterable[int], now: float) -> list[Slot]:
        return [self.read(n, now) for n in slots]


# --- The hand-off ---------------------------------------------------------


def write_jit(paths: SlotPaths, slot: int, encoded: str) -> Path:
    """Hand a JIT configuration to ``slot``, atomically and never twice.

    Writes ``jit.tmp`` (0640, synced), then links it to ``jit`` and removes
    the temporary name. A link, unlike a rename, refuses to replace an
    existing ``jit``, so a busy slot is never given a second file even if
    two writers raced; ``SlotBusy`` is raised and nothing changes. A
    ``jit.tmp`` left by a write that died halfway is replaced.
    """
    drop = paths.drop_dir(slot)
    final, tmp = drop / JIT, drop / JIT_TMP
    if final.exists():
        raise SlotBusy(f"slot {slot} already holds a JIT file")
    with suppress(FileNotFoundError):
        tmp.unlink()
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.open(tmp, flags, JIT_MODE)
    try:
        with os.fdopen(fd, "w", encoding="ascii") as f:
            f.write(encoded)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, JIT_MODE)  # the umask must not narrow it
        try:
            os.link(tmp, final)
        except FileExistsError as exc:
            raise SlotBusy(f"slot {slot} already holds a JIT file") from exc
    finally:
        with suppress(FileNotFoundError):
            tmp.unlink()
    _fsync_dir(drop)
    return final


def _fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


# --- Disk threshold -------------------------------------------------------


@dataclass(frozen=True)
class DiskFree:
    path: Path
    free_percent: float
    free_inodes_percent: float

    def low(self, min_free: float, min_inodes: float) -> bool:
        return self.free_percent < min_free or self.free_inodes_percent < min_inodes


def disk_free(path: Path, statvfs: Callable[[str], os.statvfs_result] = os.statvfs) -> DiskFree:
    """Free space and free inodes, in percent, of the filesystem holding ``path``.

    Space counts what an unprivileged user may still use (``f_bavail``). A
    filesystem with no inode limit (``f_files`` of 0) has 100% free inodes.
    """
    st = statvfs(str(path))
    space = 100.0 * st.f_bavail / st.f_blocks if st.f_blocks else 0.0
    inodes = 100.0 * st.f_favail / st.f_files if st.f_files else 100.0
    return DiskFree(path, space, inodes)
