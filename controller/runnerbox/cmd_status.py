"""``runnerbox status``: slots, polls, quota, key and runner at a glance (design D14, D15).

Everything comes from the controller's secret-free status file, so the admin
user needs no privilege. The checks on that file that ``doctor`` makes too
(the heartbeat's age, the drain flag, the controller's own silence) live here.
The box's version, its last update and the last changed setting come from root's
own records (``update_state``), so they show when the controller is down too.

Exit codes: 0 shown (whatever the box's health), 1 no usable status file,
2 usage.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from runnerbox import update_state
from runnerbox.daemon import BoxPaths, box_name, fmt_age
from runnerbox.health import (
    ANCHORS,
    DEGRADED,
    DRAIN_STALE,
    HEARTBEAT_SILENT,
    Reason,
    section,
)

OK, INFO, SKIP, WARN, FAIL = "ok", "info", "skip", "warn", "FAIL"

# A ping or a status file older than this many poll intervals is too old; the
# floor covers a cycle that takes longer than a short interval.
STALE_POLLS = 5
STALE_FLOOR = 120.0


@dataclass(frozen=True)
class Finding:
    level: str
    name: str
    text: str
    section: str | None = None

    def __str__(self) -> str:
        see = f"; see {self.section}" if self.section else ""
        return clean(f"{self.level:<4} {self.name}: {self.text}{see}")


class StatusUnreadable(Exception):
    """There is no status file this user can use."""


def clean(text: str) -> str:
    """One harmless line: a control character could rewrite the terminal."""
    return "".join(c if c.isprintable() else "?" for c in text)


def load(path: Path) -> dict:
    try:
        status = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise StatusUnreadable(f"{path} does not exist: the controller has not run") from None
    except PermissionError:
        raise StatusUnreadable(
            f"{path} is not readable: run this as root or in the group runnerbox-admin"
        ) from None
    except (OSError, ValueError) as exc:
        raise StatusUnreadable(f"{path} is unusable: {type(exc).__name__}") from None
    if not isinstance(status, dict) or status.get("version") != 1:
        raise StatusUnreadable(f"{path} has another format than this command reads")
    return status


def too_old(status: dict, at: float, now: float) -> bool:
    """Older than a few poll intervals; a rate-limited controller waits longer."""
    limit = max(STALE_FLOOR, STALE_POLLS * status["poll_interval_seconds"])
    due = at + limit
    if status["last_poll"]["github"] == "rate-limited":
        due = max(due, (status["quota"].get("reset_at") or 0) + limit)
    return now > due


def controller_finding(status: dict, now: float) -> Finding:
    age = fmt_age(now - status["written_at"])
    if too_old(status, status["written_at"], now):
        text = f"the controller last wrote its status {age} ago: it is stopped or hung"
        return Finding(FAIL, "controller", text, section(HEARTBEAT_SILENT))
    return Finding(OK, "controller", f"wrote its status {age} ago")


def ping_finding(status: dict, now: float) -> Finding:
    ping = status["heartbeat"]
    silent = section(HEARTBEAT_SILENT)
    if not ping["configured"]:
        return Finding(WARN, "heartbeat", "no HEARTBEAT_URL: nothing notices a dead box", silent)
    if ping["at"] is None:
        return Finding(WARN, "heartbeat", "no ping has been sent yet", silent)
    when = f"{fmt_age(now - ping['at'])} ago"
    if ping["result"] != "ok":
        text = f"the last ping, {when}, was not delivered ({ping['error']})"
        return Finding(WARN, "heartbeat", text, silent)
    if too_old(status, ping["at"], now):
        return Finding(WARN, "heartbeat", f"the last ping was {when}, too long ago", silent)
    return Finding(OK, "heartbeat", f"last ping delivered {when} ({ping['kind']})")


def drain_finding(status: dict, now: float) -> Finding:
    drain = status["drain"]
    if not drain["set"]:
        return Finding(OK, "drain flag", "not set")
    age = fmt_age(drain["age_seconds"] + max(0, now - status["written_at"]))
    if drain["stale"]:
        text = f"set for {age}, longer than the drain wait cap: no job starts until it is removed"
        return Finding(WARN, "drain flag", text, section(DRAIN_STALE))
    return Finding(INFO, "drain flag", f"set for {age}: the box takes no new job")


def health_findings(status: dict) -> list[Finding]:
    """The controller's own verdict, with the sections of plan decision D-10."""
    health = status["health"]
    found = []
    for level, listed in ((FAIL, health["failing"]), (WARN, health["warnings"])):
        for item in listed:
            reason = str(item["reason"])
            where = section(reason) if reason in ANCHORS else None
            found.append(Finding(level, "health", reason, where))
    if health.get("not_assigning"):  # an older controller's file has no such key
        text = "GitHub is not giving queued jobs to the waiting runners"
        found.append(Finding(WARN, "health", text, section(DEGRADED)))
    if status["last_poll"]["github"] == DEGRADED:
        text = "GitHub was not reachable at the last poll"
        found.append(Finding(WARN, "health", text, section(DEGRADED)))
    return found or [Finding(OK, "health", "the controller reports no problem")]


def day(at: float | None) -> str:
    return "none known" if at is None else time.strftime("%Y-%m-%d", time.gmtime(at))


def moment(at: float | None) -> str:
    if at is None:
        return "at an unknown time"
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(at))


def update_lines(folder: Path, now: float) -> list[str]:
    """The installed version and the last update: from, to, when and how it went."""
    try:
        os.listdir(folder)
    except FileNotFoundError:
        return ["version: not recorded"]
    except OSError:
        return ["version: not readable: run this as root or in the group runnerbox-admin"]
    out = [f"version: {update_state.read_version(folder) or 'not recorded'}"]
    marker, last = update_state.read_marker(folder), update_state.read_last(folder)
    if marker is not None and marker.state == update_state.UPGRADING:
        text = f"{marker.origin} to {marker.target}, started {moment(marker.started)}"
        text += ", did not finish" if marker.failed(now) else ", under way"
        out.append(f"last update: {text}")
    elif last is not None:
        result = last.state
        if result == update_state.NOT_STARTED:
            result = "did not start, nothing was replaced"
        text = f"{last.origin} to {last.target}, {moment(last.ended)}, {result}"
        out.append(f"last update: {text}" + (f" (step {last.step})" if last.step else ""))
    if marker is not None and marker.failed(now):
        where, step = section(Reason.UPGRADE_FAILED), f" at {marker.step}" if marker.step else ""
        out.append(
            f"the update to {marker.target} failed{step}: no job until one succeeds; see {where}"
        )
    if (change := update_state.read_change(folder)) is not None:
        out.append(f"last change: {change_text(change)}")
    return [clean(line) for line in out]


CHANGE_RESULTS = {
    update_state.NOT_STARTED: "did not start, nothing was changed",
    update_state.PUT_BACK: "failed, the settings are back as they were",
}


def change_text(change: update_state.Change) -> str:
    text = f"{change.key} from {change.origin or 'not set'} to {change.target}"
    if change.result == update_state.UNDER_WAY:
        return f"{text}, started {moment(change.started)}, not over yet or interrupted"
    return f"{text}, {moment(change.ended)}, {CHANGE_RESULTS.get(change.result, change.result)}"


def setting_lines(status: dict) -> list[str]:
    """The box's settings as the running controller read them; an older one's
    status file has none."""
    settings = status.get("settings") or {}
    return ["settings:"] * bool(settings) + [
        f"  {key}={value}" if value else f"  {key} is not set" for key, value in settings.items()
    ]


def lines(status: dict, now: float, box: str) -> list[str]:
    poll, quota, key, runner = (status[k] for k in ("last_poll", "quota", "key", "runner"))
    controller, state = controller_finding(status, now), status["health"]["state"]
    if controller.level == FAIL:  # the file is old news
        state = f"unknown, the controller is silent (last known: {state})"
    out = [f"box {box}: {state}"]
    for slot in status["slots"]:
        lasting = f" for {fmt_age(slot['age_seconds'])}" if slot["age_seconds"] else ""
        what = slot["state"]
        if slot.get("orphaned"):  # an older controller's file has no such key
            what += " by a doctor that is gone; run runnerbox doctor as root to reset it"
        if what == "busy" and (took := slot.get("took_job")) is not None:
            what += ", running a job" if took else ", waiting for a job"
        out.append(f"slot {slot['slot']}: {what}{lasting}")
    out.append(f"queued jobs: {sum(status['queued'].values())}")
    out.append(f"last poll: {fmt_age(now - poll['at'])} ago, GitHub {poll['github']}")
    if quota.get("limit") is None:
        out.append("API quota: not known yet")
    else:
        text = f"API quota: {quota['remaining']} of {quota['limit']} left"
        if quota.get("reset_at"):
            text += f", resets in {fmt_age(quota['reset_at'] - now)}"
        out.append(text)
    age = key["file_age_seconds"]
    out.append(
        f"App key: {key['fingerprint'] or 'fingerprint not available'}, "
        + ("file age unknown" if age is None else f"file {age // 86400} days old")
    )
    text = f"runner: {runner['version'] or 'version unknown'}"
    text += f", registration ends {day(runner['registration_deprecates_at'])}"
    text += f", runtime ends {day(runner['runtime_deprecates_at'])}"
    if runner["days_left"] is not None:
        text += f" ({runner['days_left']:g} days left)"
    out.append(text)
    out += setting_lines(status)
    findings = [controller, ping_finding(status, now)]
    findings += [drain_finding(status, now), *health_findings(status)]
    return [clean(line) for line in out] + [str(finding) for finding in findings]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="runnerbox status", description="the box at a glance")
    parser.add_argument("--status-file", type=Path, default=BoxPaths().status)
    parser.add_argument("--update-dir", type=Path, default=BoxPaths().update)
    args = parser.parse_args(argv)
    now = time.time()
    updates = update_lines(args.update_dir, now)
    try:
        shown = lines(load(args.status_file), now, box_name())
    except StatusUnreadable as exc:
        print("\n".join(updates), flush=True)
        print(f"runnerbox status: {exc}", file=sys.stderr)
        return 1
    except (KeyError, TypeError) as exc:
        name = type(exc).__name__
        print("\n".join(updates), flush=True)
        print(f"runnerbox status: {args.status_file} is incomplete ({name})", file=sys.stderr)
        return 1
    print("\n".join([shown[0], *updates, *shown[1:]]))
    return 0
