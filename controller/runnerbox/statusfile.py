"""The secret-free status file (design D14; path in plan decision D-21).

``/run/runnerbox/status.json`` is what ``status`` and passive ``doctor`` read
as the admin user. It holds no token, key, JIT configuration or heartbeat URL:
the box's settings in it are those of ``box_settings.SHOWN``.
All times are Unix seconds.

It is written atomically (temporary file, then rename) with mode 0640. Its
group is the controller's own, ``Group=runnerbox-admin`` in its unit, so the
admin user can read it and no slot user can. The controller cannot set the
group itself: its unit filters out ``chown``.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import tempfile
from contextlib import suppress
from pathlib import Path

from runnerbox.deprecation import DeprecationCheck
from runnerbox.health import DRAIN_STALE, Health, section
from runnerbox.heartbeat import Ping
from runnerbox.slots import Slot

VERSION = 1
FILE_MODE = 0o640


def key_fingerprint(pem: bytes) -> str:
    """The App key's fingerprint as GitHub shows it: SHA256 of the public key."""
    from cryptography.hazmat.primitives import serialization  # python3-cryptography (apt)

    key = serialization.load_pem_private_key(pem, password=None)
    der = key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return "SHA256:" + base64.b64encode(hashlib.sha256(der).digest()).decode()


def key_info(path: Path | None, now: float) -> dict:
    """Fingerprint and file age of the App key; None for what cannot be read."""
    info: dict = {"fingerprint": None, "file_age_seconds": None}
    if path is None:
        return info
    try:
        info["file_age_seconds"] = int(max(0, now - path.stat().st_mtime))
        info["fingerprint"] = key_fingerprint(path.read_bytes())
    except (ImportError, OSError, TypeError, ValueError):
        pass  # the parser's message could quote the file: say nothing
    return info


def runner_info(version: str | None, check: DeprecationCheck, now: float) -> dict:
    dates = check.dates
    days = dates.days_left(now) if dates else None
    return {
        "version": version,
        "registration_deprecates_at": dates.registration_deprecates_at if dates else None,
        "runtime_deprecates_at": dates.runtime_deprecates_at if dates else None,
        "cutoff_at": dates.cutoff if dates else None,
        "days_left": None if days is None else round(days, 1),
        "checked_at": check.checked_at,
    }


def heartbeat_info(configured: bool, last: Ping | None) -> dict:
    return {
        "configured": configured,
        "result": None if last is None else ("ok" if last.ok else "failed"),
        "kind": None if last is None else last.kind,
        "at": None if last is None else last.at,
        "error": None if last is None or last.ok else last.error,
    }


def flag_info(flags: dict[str, float], name: str) -> dict:
    age = flags.get(name)
    return {"set": age is not None, "age_seconds": None if age is None else int(max(0, age))}


def build(
    *,
    now: float,
    poll_interval: float,
    polled_at: float,
    github: str,
    detail: str,
    health: Health,
    slots: list[Slot],
    disk_low: bool,
    queued: dict[str, int],
    quota: dict,
    key: dict,
    runner: dict,
    heartbeat: dict,
    flags: dict[str, float],
    drain_wait: float,
    settings: dict[str, str],
    took_job: dict[int, bool] | None = None,
) -> dict:
    """The status document."""
    drain = flag_info(flags, "drain")
    drain["stale"] = drain["set"] and drain["age_seconds"] > drain_wait
    drain["section"] = section(DRAIN_STALE) if drain["stale"] else None
    return {
        "version": VERSION,
        "written_at": now,
        "poll_interval_seconds": poll_interval,
        "last_poll": {"at": polled_at, "github": github, "detail": detail},
        "health": {
            "state": health.state,
            "failing": [{"reason": r.value, "section": section(r)} for r in health.failing],
            "warnings": [{"reason": r.value, "section": section(r)} for r in health.warnings],
            "not_assigning": health.not_assigning,
        },
        "slots": [
            {
                "slot": s.number,
                "state": s.state.value,
                "age_seconds": None if s.since is None else int(s.age(now)),
                "orphaned": s.orphaned,
                "took_job": (took_job or {}).get(s.number),
            }
            for s in slots
        ],
        "disk_low": disk_low,
        "queued": queued,
        "quota": quota,
        "key": key,
        "runner": runner,
        "heartbeat": heartbeat,
        "drain": drain,
        "outside_layer": flag_info(flags, "outside-layer"),
        "settings": settings,
    }


def write(status: dict, path: Path) -> None:
    """Replace the status file atomically; raises OSError."""
    prefix = f".{path.name}."
    for stale in path.parent.glob(f"{prefix}*.tmp"):
        with suppress(FileNotFoundError):
            stale.unlink()
    fd, tmp = tempfile.mkstemp(prefix=prefix, suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            os.fchmod(f.fileno(), FILE_MODE)
            json.dump(status, f, indent=2, sort_keys=True)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        with suppress(FileNotFoundError):
            os.unlink(tmp)
        raise
