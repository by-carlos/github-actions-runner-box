"""The daily check of the runner's deprecation dates (design D5, spike §7-S4).

GitHub gives a version no dates while it is current; after a newer release
``runtime_deprecates_at`` appears. The cut-off is the earlier of the two
non-null dates, and ``null`` means "no cut-off announced", never "passed".
The box warns ``WARN_DAYS`` before it and fails ``FAIL_DAYS`` before it.

The version checked is the one the slots run: the active runner tree (plan
decision D-21), or the box pin where there is no tree yet.
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from runnerbox.github import GitHubClient, GitHubError

log = logging.getLogger("runnerbox.deprecation")

WARN_DAYS = 14
FAIL_DAYS = 3
CHECK_INTERVAL = 86400.0  # seconds between successful checks
RETRY_INTERVAL = 3600.0  # seconds after a failed one
DAY = 86400.0

_VERSION = re.compile(r"\d+\.\d+\.\d+", re.ASCII)


def installed_version(current: Path, pin: Path) -> str | None:
    """The active tree's version, else the box pin's ``VERSION=``, else None."""
    try:
        name = Path(os.readlink(current)).name
    except OSError:
        name = ""
    if _VERSION.fullmatch(name):
        return name
    try:
        lines = pin.read_text(encoding="ascii").splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    for line in lines:
        key, _, value = line.partition("=")
        if key == "VERSION" and _VERSION.fullmatch(value):
            return value
    return None


def _timestamp(value: str | None) -> float | None:
    if value is None:
        return None
    when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return (when if when.tzinfo else when.replace(tzinfo=UTC)).timestamp()


@dataclass(frozen=True)
class Dates:
    version: str
    registration_deprecates_at: float | None = None
    runtime_deprecates_at: float | None = None

    @property
    def cutoff(self) -> float | None:
        dates = (self.registration_deprecates_at, self.runtime_deprecates_at)
        return min((d for d in dates if d is not None), default=None)

    def days_left(self, now: float) -> float | None:
        return None if self.cutoff is None else (self.cutoff - now) / DAY

    def level(self, now: float) -> str:
        """``ok``, ``warn`` or ``fail``."""
        days = self.days_left(now)
        if days is None or days > WARN_DAYS:
            return "ok"
        return "warn" if days > FAIL_DAYS else "fail"


class DeprecationCheck:
    """Asks GitHub once a day and keeps the last answer.

    A failed check keeps the dates already known for the same version and is
    retried after ``RETRY_INTERVAL``. It never raises for GitHub trouble.
    """

    def __init__(self) -> None:
        self.dates: Dates | None = None
        self.checked_at: float | None = None
        self._attempt: tuple[str, float] | None = None

    def level(self, now: float) -> str:
        return "ok" if self.dates is None else self.dates.level(now)

    def refresh(self, client: GitHubClient, version: str | None, now: float) -> None:
        if self.dates is not None and self.dates.version != version:
            self.dates = self.checked_at = None  # another runner: its dates are not these
        if version is None:
            return
        if self.dates is not None and now - self.checked_at < CHECK_INTERVAL:
            return
        if (
            self._attempt
            and self._attempt[0] == version
            and now - self._attempt[1] < RETRY_INTERVAL
        ):
            return  # a failed check a short while ago
        try:
            repos = client.servable_repositories()
            if not repos:
                return  # the endpoint is per repository; ask when one is served
            self._attempt = (version, now)
            data = client.runner_deprecation(repos[0].full_name, version)
            dates = Dates(
                version,
                _timestamp(data.get("registration_deprecates_at")),
                _timestamp(data.get("runtime_deprecates_at")),
            )
        except (GitHubError, AttributeError, TypeError, ValueError) as exc:
            log.warning("runner %s: the deprecation check failed: %s", version, exc)
            return
        self.dates, self.checked_at = dates, now
        days = dates.days_left(now)
        log.info(
            "runner %s: %s",
            version,
            "no cut-off announced" if days is None else f"cut-off in {days:.1f} days",
        )
