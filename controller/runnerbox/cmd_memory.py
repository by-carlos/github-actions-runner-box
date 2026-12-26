"""``runnerbox memory``: the most memory each recent job used, as numbers only.

It is for choosing ``SLOTS`` and ``SLOT_MEMORY_MAX``. A slot runs one job and then
starts over, and systemd writes to the journal what each run of the slot's unit
used, with the highest memory in a field of its own (``MEMORY_PEAK``, systemd 255
or newer). The admin user may read the journal, so no root is needed.

A job writes to that journal too, through the log tails ``run-slot`` copies. No
such text is shown or even read here: ``journalctl`` is asked for named fields
that systemd and the journal fill in, and never for a message. A run counts as a
job when ``run-slot`` said in it that a job started; that line begins with
``run-slot:``, and every copied line with ``[untrusted``.

The figure counts the slot's file cache, which the kernel takes back when memory
is short, so a job can do with less than its peak.

Exit codes: 0 shown, also when there is no job yet, 1 the journal cannot be read,
2 usage.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from runnerbox.cmd_status import clean, moment
from runnerbox.daemon import fmt_age

UNITS = "runnerbox-slot@*.service"
UNIT = re.compile(r"runnerbox-slot@([1-9][0-9]{0,3})\.service", re.ASCII)
JOB_STARTED = r"^run-slot: slot [0-9]+: job .* started$"
RESOURCES = "ae8f7b866b0347b9af31fe1c80b127c0"  # systemd's id for "consumed ..."
DEFAULT_LAST, MAX_LAST = 20, 200
READ_WITHIN = 60  # seconds


class Unreadable(Exception):
    """The journal cannot be read; the text says why."""


@dataclass(frozen=True)
class Job:
    slot: int
    started: float
    ended: float
    peak: int  # bytes


def journalctl(*args: str) -> str:
    command = ["journalctl", "--quiet", "--no-pager", "--output=json", *args]
    try:
        done = subprocess.run(
            command, capture_output=True, text=True, timeout=READ_WITHIN, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Unreadable(f"journalctl did not answer ({type(exc).__name__})") from None
    # A search that finds nothing ends with 1 and says nothing.
    if done.returncode != 0 and done.stderr.strip():
        raise Unreadable(done.stderr.strip().splitlines()[-1])
    return done.stdout


def entries(text: str) -> Iterable[dict]:
    for line in text.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict):
            yield entry


def _at(entry: dict) -> float:
    return int(entry["__REALTIME_TIMESTAMP"]) / 1_000_000


def recent_jobs(last: int, read: Callable[..., str] = journalctl) -> list[Job]:
    """The last jobs that are over, the oldest first."""
    started: dict[str, float] = {}
    text = read(
        f"--unit={UNITS}", f"--grep={JOB_STARTED}", f"--lines={last}",
        "--output-fields=_SYSTEMD_INVOCATION_ID",
    )  # fmt: skip
    for entry in entries(text):
        try:
            started.setdefault(str(entry["_SYSTEMD_INVOCATION_ID"]), _at(entry))
        except (KeyError, TypeError, ValueError):
            continue
    if not started:
        return []
    text = read(
        f"--unit={UNITS}", f"--since=@{int(min(started.values()))}",
        "--output-fields=UNIT,INVOCATION_ID,MEMORY_PEAK",
        "_PID=1", f"MESSAGE_ID={RESOURCES}",
    )  # fmt: skip
    jobs = []
    for entry in entries(text):
        try:
            unit, begun = UNIT.fullmatch(entry["UNIT"]), started[entry["INVOCATION_ID"]]
            if unit:
                jobs.append(Job(int(unit[1]), begun, _at(entry), int(entry["MEMORY_PEAK"])))
        except (KeyError, TypeError, ValueError):
            continue
    return sorted(jobs, key=lambda job: job.ended)


def lines(jobs: list[Job]) -> list[str]:
    if not jobs:
        return ["no finished job in the journal"]
    out = [
        f"{moment(job.ended)}  slot {job.slot}  ran {fmt_age(job.ended - job.started)}"
        f"  peak {job.peak / (1 << 20):.0f} MiB"
        for job in jobs
    ]
    highest = max(job.peak for job in jobs) / (1 << 20)
    out.append(f"highest of {len(jobs)}: {highest:.0f} MiB, file cache included")
    return out


def main(argv: list[str], read: Callable[..., str] = journalctl) -> int:
    parser = argparse.ArgumentParser(
        prog="runnerbox memory", description="the most memory each recent job used"
    )
    parser.add_argument(
        "--last", type=int, default=DEFAULT_LAST, help=f"how many jobs, up to {MAX_LAST}"
    )
    args = parser.parse_args(argv)
    if not 1 <= args.last <= MAX_LAST:
        parser.error(f"--last must be from 1 to {MAX_LAST}")
    try:
        found = lines(recent_jobs(args.last, read))
    except Unreadable as why:
        print(f"runnerbox memory: {clean(str(why))}", file=sys.stderr)
        return 1
    print("\n".join(found))
    return 0
