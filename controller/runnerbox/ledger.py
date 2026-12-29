"""The ledger of handed-out runners (design D4, "The ledger and the hand-off").

One record per runner the controller handed to a slot: its name, GitHub
runner id, repository, slot, when it was minted and whether it has taken a
job. The daemon (stage S12) keeps it at the ledger path of plan decision
D-21, ``/var/lib/runnerbox/state.json``.

``save`` writes atomically: a temporary file in the same directory, flushed
and synced, then renamed over the old one. A crash at any point leaves either
the old ledger or the new one, never a mix.

On restart the daemon rebuilds the ledger instead of trusting a file that may
be stale: ``held_slots`` reads which slots hold a JIT file, and ``rebuild``
joins them with the registrations GitHub lists. The JIT file is only tested
for presence; its content, a credential, is never read here.

Everything except ``load``, ``save`` and ``held_slots`` is free of I/O.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections import Counter
from collections.abc import Collection, Iterable, Mapping
from contextlib import suppress
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Protocol

from runnerbox.demand import parse_name

VERSION = 1
FILE_MODE = 0o640  # owner runnerbox, group runnerbox (D-21)


class LedgerError(Exception):
    """The ledger file cannot be read; the daemon rebuilds it."""


class _Registration(Protocol):
    id: int
    name: str
    status: str
    busy: bool


@dataclass(frozen=True)
class Entry:
    name: str
    runner_id: int
    repo: str
    slot: int
    minted_at: float
    took_job: bool = False


@dataclass
class Ledger:
    entries: dict[str, Entry] = field(default_factory=dict)  # by runner name

    # -- queries -----------------------------------------------------------

    def __iter__(self):
        return iter(sorted(self.entries.values(), key=lambda e: (e.slot, e.name)))

    def __len__(self) -> int:
        return len(self.entries)

    def names(self) -> set[str]:
        return set(self.entries)

    def by_slot(self, slot: int) -> Entry | None:
        return next((e for e in self.entries.values() if e.slot == slot), None)

    def held_by_repo(self) -> dict[str, int]:
        """Slots each repository holds, idle or busy."""
        return dict(Counter(e.repo for e in self.entries.values()))

    def idle_by_repo(self, without: Collection[int] = ()) -> dict[str, int]:
        """Handed-out runners per repository that have not taken a job.

        ``without`` leaves out the runners of those slots.
        """
        idle = (e for e in self.entries.values() if not e.took_job and e.slot not in without)
        return dict(Counter(e.repo for e in idle))

    # -- changes -----------------------------------------------------------

    def add(self, entry: Entry) -> None:
        held = self.by_slot(entry.slot)
        if held is not None and held.name != entry.name:
            raise ValueError(f"slot {entry.slot} already holds {held.name}")
        self.entries[entry.name] = entry

    def remove(self, name: str) -> Entry | None:
        return self.entries.pop(name, None)

    def observe(self, registrations: Mapping[str, Iterable[_Registration]]) -> list[Entry]:
        """Mark runners GitHub reports busy as having taken a job.

        Returns the entries that changed. A runner never goes back to idle:
        an ephemeral runner takes one job only.
        """
        changed = []
        for repo, runners in registrations.items():
            for runner in runners:
                entry = self.entries.get(runner.name)
                if entry and entry.repo == repo and runner.busy and not entry.took_job:
                    entry = replace(entry, took_job=True)
                    self.entries[entry.name] = entry
                    changed.append(entry)
        return changed

    # -- serialisation -----------------------------------------------------

    def to_json(self) -> dict:
        return {"version": VERSION, "runners": [asdict(e) for e in self]}

    @classmethod
    def from_json(cls, data: object) -> Ledger:
        if not isinstance(data, dict) or data.get("version") != VERSION:
            raise LedgerError("unknown ledger format")
        ledger = cls()
        try:
            for raw in data["runners"]:
                ledger.add(
                    Entry(
                        name=str(raw["name"]),
                        runner_id=int(raw["runner_id"]),
                        repo=str(raw["repo"]),
                        slot=int(raw["slot"]),
                        minted_at=float(raw["minted_at"]),
                        took_job=bool(raw["took_job"]),
                    )
                )
        except (KeyError, TypeError, ValueError) as exc:
            raise LedgerError(f"bad ledger record: {exc}") from exc
        return ledger


# --- Rebuild --------------------------------------------------------------


def rebuild(
    box: str,
    held: Iterable[int],
    registrations: Mapping[str, Iterable[_Registration]],
    now: float,
) -> Ledger:
    """The ledger as the slot files and GitHub show it after a restart.

    ``held`` are the slots holding a JIT file (``held_slots``),
    ``registrations`` maps each served repository to its registered runners.
    A registration enters the ledger when its name is this box's own and its
    slot holds a JIT file; when two claim one slot the higher sequence wins
    and the other is left to orphan cleanup. A busy runner has taken its job.
    The mint time is unknown, so it is ``now``: an idle runner gets a full
    idle timeout from the restart, never less.
    """
    slots = set(held)
    best: dict[int, tuple[int, Entry]] = {}
    for repo, runners in registrations.items():
        for runner in runners:
            parsed = parse_name(runner.name, box)
            if parsed is None or parsed[0] not in slots:
                continue
            slot, seq = parsed
            if slot in best and best[slot][0] >= seq:
                continue
            best[slot] = (seq, Entry(runner.name, runner.id, repo, slot, now, runner.busy))
    ledger = Ledger()
    for _, entry in best.values():
        ledger.add(entry)
    return ledger


def held_slots(drop_dir: str | Path, slots: Iterable[int]) -> set[int]:
    """Slots whose drop directory holds a ``jit`` file (D-21 ``drop/N/jit``).

    A JIT file stays until the slot's reset, so its presence means the slot
    holds a runner. Only presence is tested: the file is never opened.
    """
    root = Path(drop_dir)
    return {n for n in slots if (root / str(n) / "jit").is_file()}


# --- Load and save --------------------------------------------------------


def load(path: str | Path) -> Ledger:
    """Read the ledger; an absent file is an empty ledger.

    Raises ``LedgerError`` for a file that is not a ledger; the daemon then
    rebuilds instead.
    """
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return Ledger()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise LedgerError(f"{path}: not JSON: {exc}") from exc
    return Ledger.from_json(data)


def _tmp_prefix(path: Path) -> str:
    return f".{path.name}."


def save(ledger: Ledger, path: str | Path) -> None:
    """Write the ledger atomically: temp file, fsync, rename, fsync the dir.

    A temporary file left by a write that was killed before its rename is
    removed by the next save; ``load`` never reads one.
    """
    path = Path(path)
    prefix = _tmp_prefix(path)
    for stale in path.parent.glob(f"{prefix}*.tmp"):
        with suppress(FileNotFoundError):
            stale.unlink()
    fd, tmp = tempfile.mkstemp(prefix=prefix, suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(ledger.to_json(), f, indent=2, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, FILE_MODE)
        os.replace(tmp, path)
    except BaseException:
        with suppress(FileNotFoundError):
            os.unlink(tmp)
        raise
    dir_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)
