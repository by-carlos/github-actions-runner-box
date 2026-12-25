"""What the installer recorded about the box's version and its updates.

``install/lib/record.sh`` writes the files in ``/var/lib/runnerbox-update`` and
says what each is for. The controller, ``status`` and ``doctor`` only read them:

* ``version``: the installed release;
* ``marker``: an upgrade that has not ended well. While it is there, whatever it
  says, the controller hands out no job;
* ``last``: how the last upgrade ended;
* ``last-change``: how the last ``runnerbox set`` ended. The root service that
  applies it (``admin_service``) writes this one, here.

A marker that says ``failed`` or is older than ``MAX_AGE`` is a failed upgrade,
and so is one that cannot be read or understood. A younger one is an upgrade
under way, whose own ``doctor`` run has to pass.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, replace
from pathlib import Path

MAX_AGE = 30 * 60.0  # seconds from the marker's start time
UPGRADING = "upgrading"  # a marker's state; the other one is "failed"
NOT_STARTED = "not-started"  # a last upgrade that replaced nothing; else "done" or "failed"
DONE, FAILED = "done", "failed"
# Only for a changed setting: not over yet, and failed with the old settings back.
UNDER_WAY, PUT_BACK = "under-way", "put-back"


@dataclass(frozen=True)
class Upgrade:
    """One upgrade, from the marker or the record of the last one."""

    state: str
    origin: str = "unknown"  # the version it replaces
    target: str = "unknown"
    started: float | None = None
    ended: float | None = None
    step: str = ""  # the installer step it failed at

    def failed(self, now: float) -> bool:
        """For a marker: failed, or not over in time. A start time far in the
        future says as little as an old one."""
        if self.state != UPGRADING or self.started is None:
            return True
        return abs(now - self.started) > MAX_AGE


def _seconds(value: str) -> float | None:
    return float(value) if value.isascii() and value.isdigit() else None


def _read(path: Path, state_key: str) -> Upgrade | None:
    """None when there is no such file; raises OSError when it cannot be read."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except (FileNotFoundError, NotADirectoryError):
        return None
    values = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
    return Upgrade(
        values.get(state_key, "unreadable"),
        values.get("FROM", "unknown"),
        values.get("TO", "unknown"),
        _seconds(values.get("STARTED", "")),
        _seconds(values.get("ENDED", "")),
        values.get("STEP", ""),
    )


def read_marker(folder: Path) -> Upgrade | None:
    """The upgrade that has not ended well, if any; never raises for a bad file."""
    try:
        return _read(folder / "marker", "STATE")
    except OSError as exc:
        return Upgrade("unreadable", step=exc.strerror or type(exc).__name__)


def read_last(folder: Path) -> Upgrade | None:
    try:
        return _read(folder / "last", "RESULT")
    except OSError:
        return None


def read_version(folder: Path) -> str | None:
    try:
        return (folder / "version").read_text(encoding="utf-8", errors="replace").strip() or None
    except OSError:
        return None


# --- A changed setting ----------------------------------------------------------------


@dataclass(frozen=True)
class Change:
    """One ``runnerbox set``. No value here is a secret: ``box_settings.SETTABLE``."""

    key: str
    origin: str  # empty when the setting was not set
    target: str
    started: float | None = None
    ended: float | None = None
    result: str = UNDER_WAY

    def ended_now(self, result: str) -> Change:
        return replace(self, result=result, ended=float(int(time.time())))


def write_change(folder: Path, change: Change) -> None:
    """Replace the record in one move. Only root can write in the folder."""
    lines = [f"RESULT={change.result}", f"KEY={change.key}", f"FROM={change.origin}"]
    lines += [f"TO={change.target}"]
    for name, at in (("STARTED", change.started), ("ENDED", change.ended)):
        if at is not None:
            lines.append(f"{name}={int(at)}")
    new = folder / "last-change.new"
    with new.open("w", encoding="ascii") as file:
        file.write("\n".join(lines) + "\n")
        file.flush()
        os.fchmod(file.fileno(), 0o644)  # for the admin group, whatever the umask
        os.fsync(file.fileno())
    new.replace(folder / "last-change")


def read_change(folder: Path) -> Change | None:
    try:
        text = (folder / "last-change").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    values = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
    return Change(
        values.get("KEY", "unknown"),
        values.get("FROM", ""),
        values.get("TO", "unknown"),
        _seconds(values.get("STARTED", "")),
        _seconds(values.get("ENDED", "")),
        values.get("RESULT", "unreadable"),
    )
