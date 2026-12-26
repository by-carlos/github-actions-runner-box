"""Which settings ``status`` shows and which ones ``runnerbox set`` may change.

The admin asks for one change at a time as ``KEY=VALUE``. ``parse`` accepts only
the keys in ``SETTABLE``, each with a value of a fixed form and within fixed
limits; the command and the root service that applies the change
(``admin_service``) both call it. ``check_box`` then judges the value against this
box: its other settings, its memory and its slot disk. Both raise ``Refused``.

Everything that protects the network or a secret is left out of ``SETTABLE`` on
purpose, and so is the list of repositories: whoever holds a key limited to
``runnerbox set`` must not decide whose jobs run.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from runnerbox.slots import DiskFree

# In the order of box.env. A new config key goes here or in NOT_SHOWN: a key in
# neither is not shown, and a test asks for the decision.
SHOWN: tuple[str, ...] = (
    "GITHUB_APP_ID",
    "GITHUB_APP_KEY_FILE",
    "GITHUB_OWNER",
    "REPO_ALLOWLIST",
    "RUNNER_LABELS",
    "SLOTS",
    "SLOTS_MAX",
    "MAX_SLOTS_PER_REPO",
    "SLOT_MEMORY_MAX",
    "SLOT_DISK_GB",
    "SLOT_DISK_SHARED",
    "SLOT_FS_MIN_FREE_PERCENT",
    "SLOT_FS_MIN_FREE_INODES_PERCENT",
    "JOB_TIMEOUT_HOURS",
    "IDLE_TIMEOUT",
    "POLL_INTERVAL",
    "DRAIN_WAIT_MINUTES",
    "QUEUE_ALERT_MINUTES",
    "QUARANTINE_ALERT_MINUTES",
    "DNS_RESOLVER",
    "ROUTER_WAN_IP",
    "TRUSTED_SSH_CIDR",
    "PROBE_TRUSTED_TARGET",
    "ADMIN_USER",
    "ADMIN_SSH_KEYS_FILE",
    "METRICS_LISTEN",
    "METRICS_CIDR",
    "NODE_EXPORTER",
)
NOT_SHOWN: tuple[str, ...] = ("HEARTBEAT_URL",)  # whoever has it can silence the alert

NUMBER = re.compile(r"[1-9][0-9]{0,3}", re.ASCII)
SIZE = re.compile(r"([1-9][0-9]{0,5})([MG])", re.ASCII)
SLOTS_LIMIT = 9999  # what the installer's own check allows
MIN_MEMORY_MB = 512
# Below 10 seconds the box spends its API quota on asking; above 5 minutes a job
# waits too long to start.
POLL_LIMITS = (10, 300)
MIN_FREE_LIMITS = (1, 50)
# A filesystem is a little smaller than the disk made for it.
DISK_TOLERANCE = 0.99
GIB = 1 << 30


class Refused(Exception):
    """The change cannot be made; the text says why."""


@dataclass(frozen=True)
class Capacity:
    """What the box has, in bytes; None for what could not be read."""

    memory: int | None
    slot_disk: int | None
    slot_disk_free: DiskFree | None = None  # in percent, not bytes


def shown(values: Mapping[str, str]) -> dict[str, str]:
    """The settings ``status`` shows; an unset one is an empty text."""
    return {key: values.get(key, "") for key in SHOWN}


# --- The form and the fixed limits --------------------------------------------------


def _number(key: str, value: str, low: int, high: int) -> None:
    if not NUMBER.fullmatch(value) or not low <= int(value) <= high:
        raise Refused(f"{key} must be a whole number from {low} to {high}")


def megabytes(value: str) -> int:
    """The MiB in a size such as 1536M or 2G; raises ValueError."""
    match = SIZE.fullmatch(value)
    if match is None:
        raise ValueError(value)
    return int(match[1]) * (1024 if match[2] == "G" else 1)


def _memory(key: str, value: str) -> None:
    try:
        enough = megabytes(value) >= MIN_MEMORY_MB
    except ValueError:
        enough = False
    if not enough:
        raise Refused(f"{key} must be a size such as 1536M or 2G, at least {MIN_MEMORY_MB}M")


SETTABLE = {
    "SLOTS": lambda key, value: _number(key, value, 1, SLOTS_LIMIT),
    "MAX_SLOTS_PER_REPO": lambda key, value: _number(key, value, 1, SLOTS_LIMIT),
    "SLOT_MEMORY_MAX": _memory,
    "POLL_INTERVAL": lambda key, value: _number(key, value, *POLL_LIMITS),
    "SLOT_FS_MIN_FREE_PERCENT": lambda key, value: _number(key, value, *MIN_FREE_LIMITS),
}


def parse(text: str) -> tuple[str, str]:
    """The key and the value of ``KEY=VALUE``, or Refused."""
    key, separator, value = text.partition("=")
    if key not in SETTABLE or not separator:
        raise Refused("only these can be set, as KEY=VALUE: " + ", ".join(SETTABLE))
    SETTABLE[key](key, value)
    return key, value


# --- This box -------------------------------------------------------------------------


def _whole(values: Mapping[str, str], key: str) -> int:
    try:
        return int(values.get(key, ""))
    except ValueError:
        raise Refused(f"the box's own {key} is not a number; correct it on the console") from None


def check_box(key: str, value: str, values: Mapping[str, str], box: Capacity) -> None:
    """Refuse a parsed value that this box, with the settings it has, cannot take."""
    if key in ("SLOTS", "MAX_SLOTS_PER_REPO"):
        most = _whole(values, "SLOTS_MAX")
        if int(value) > most:
            raise Refused(f"{key} is above SLOTS_MAX, which is {most}")
    if key == "SLOTS" and int(value) > _whole(values, "SLOTS"):
        each = _whole(values, "SLOT_DISK_GB")
        need = int(value) * each
        if box.slot_disk is None:
            raise Refused("the size of the slot disk could not be read")
        if box.slot_disk < need * GIB * DISK_TOLERANCE:
            raise Refused(
                f"the slot disk holds {box.slot_disk / GIB:.0f} GB, and {value} slots of"
                f" {each} GB need {need} GB; grow it on the hypervisor first"
            )
    if key == "SLOT_FS_MIN_FREE_PERCENT":
        if box.slot_disk_free is None:
            raise Refused("the free space of the slot disk could not be read")
        if box.slot_disk_free.free_percent < int(value):
            raise Refused(
                f"the slot disk has {box.slot_disk_free.free_percent:.0f}% free,"
                " so no slot would get a job"
            )
    if key == "SLOT_MEMORY_MAX":
        if box.memory is None:
            raise Refused("the size of the box's memory could not be read")
        if megabytes(value) << 20 > box.memory:
            raise Refused(f"{key} is more than the box's memory, {box.memory >> 20}M")
