"""Strict reader for env-style config files (design D4 and D11).

A config file is a list of ``KEY=VALUE`` lines. It is never sourced as
shell: each line is matched against a strict pattern, and anything that
does not match is a config error naming the file and the line. The Bash
reader in ``install/lib/config.sh`` applies the same rules, and
``tests/config_cases.txt`` holds the shared table both are tested against,
so the two cannot disagree.

A file holding a NUL byte is rejected whole (error kind ``binary``, line 0),
because Bash cannot read such a line faithfully.

Rules, in the order they are checked on each line:

1. An empty line, or a line whose first character is ``#``, is ignored. A
   line of only spaces, or an indented comment, is a ``syntax`` error.
2. The line must be ``KEY=VALUE`` with ``KEY`` matching ``[A-Z][A-Z0-9_]*``
   and nothing before ``KEY`` or around ``=`` (error kind ``syntax``).
3. A value of the form ``[placeholder: ...]`` is an unfilled template value
   (error kind ``placeholder``).
4. Every character of the value must be in ``VALUE_CHARS``: no spaces,
   quotes, ``$``, backslashes, control characters or non-ASCII bytes
   (error kind ``value``). An empty value is allowed.
5. ``KEY`` must be a known key (error kind ``unknown-key``); a retired key
   is skipped with a warning for one release.
6. A key may appear only once (error kind ``duplicate``).

The error message is ``config error: <path>:<line>: <kind>: <detail>``.
The installer exits 2 on any of them.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

# Design D11's box config keys, then the extra keys of plan decision D-22.
KNOWN_KEYS: tuple[str, ...] = (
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
    "JOB_TIMEOUT_HOURS",
    "IDLE_TIMEOUT",
    "POLL_INTERVAL",
    "DNS_RESOLVER",
    "ROUTER_WAN_IP",
    "TRUSTED_SSH_CIDR",
    "PROBE_TRUSTED_TARGET",
    "ADMIN_USER",
    "ADMIN_SSH_KEYS_FILE",
    "HEARTBEAT_URL",
    "METRICS_LISTEN",
    "METRICS_CIDR",
    "NODE_EXPORTER",
    "QUEUE_ALERT_MINUTES",
    "SLOT_FS_MIN_FREE_PERCENT",
    "SLOT_FS_MIN_FREE_INODES_PERCENT",
    "DRAIN_WAIT_MINUTES",
    "QUARANTINE_ALERT_MINUTES",
)

# Keys removed in this release: ignored with a warning, never an error, so a
# rollback or an old config keeps working for one release (design D10).
RETIRED_KEYS: tuple[str, ...] = ()

VALUE_CHARS = "A-Za-z0-9_./:@,+=%?&~#-"

_LINE = re.compile(r"([A-Z][A-Z0-9_]*)=(.*)", re.ASCII | re.DOTALL)
_PLACEHOLDER = re.compile(r"\[placeholder:.*\]", re.ASCII | re.DOTALL)
_VALUE = re.compile(rf"[{VALUE_CHARS}]*", re.ASCII)
_IGNORED = re.compile(r"(#.*)?", re.ASCII | re.DOTALL)


@dataclass
class ConfigError(Exception):
    """A config file broke a rule; ``kind`` is one of the module's kinds."""

    path: str
    line: int
    kind: str
    detail: str

    def __str__(self) -> str:
        return f"config error: {self.path}:{self.line}: {self.kind}: {self.detail}"


def parse_lines(
    lines: list[str],
    path: str = "<config>",
    known: tuple[str, ...] = KNOWN_KEYS,
    retired: tuple[str, ...] = RETIRED_KEYS,
) -> dict[str, str]:
    """Parse already-split lines; raise ConfigError on the first bad one."""
    values: dict[str, str] = {}
    for number, line in enumerate(lines, start=1):
        if _IGNORED.fullmatch(line):
            continue
        match = _LINE.fullmatch(line)
        if not match:
            raise ConfigError(path, number, "syntax", "expected KEY=VALUE")
        key, value = match.group(1), match.group(2)
        if _PLACEHOLDER.fullmatch(value):
            raise ConfigError(path, number, "placeholder", f"{key} is not filled in")
        if not _VALUE.fullmatch(value):
            raise ConfigError(
                path, number, "value", f"{key} has a character outside [{VALUE_CHARS}]"
            )
        if key in retired:
            print(
                f"config warning: {path}:{number}: {key} is retired and ignored",
                file=sys.stderr,
            )
            continue
        if key not in known:
            raise ConfigError(path, number, "unknown-key", f"{key} is not a known key")
        if key in values:
            raise ConfigError(path, number, "duplicate", f"{key} is set twice")
        values[key] = value
    return values


def split_lines(data: bytes) -> list[str]:
    """Split raw bytes on newlines; one trailing newline ends the last line.

    Bytes are decoded as Latin-1 so that every byte maps to one character
    and any non-ASCII byte then fails the ASCII value check, as in Bash.
    """
    text = data.decode("latin-1")
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def load(path: str | Path) -> dict[str, str]:
    """Read and parse a config file."""
    data = Path(path).read_bytes()
    if b"\0" in data:
        raise ConfigError(str(path), 0, "binary", "the file holds a NUL byte")
    return parse_lines(split_lines(data), path=str(path))


def get_list(values: dict[str, str], key: str) -> list[str]:
    """Split a comma-separated value; empty value gives an empty list.

    An empty item (``a,,b``, a leading or trailing comma) is a config error
    of kind ``value``; the line number is not known here, so it is 0.
    """
    raw = values.get(key, "")
    if raw == "":
        return []
    items = raw.split(",")
    if any(item == "" for item in items):
        raise ConfigError("<config>", 0, "value", f"{key} has an empty list item")
    return items


def main(argv: list[str] | None = None) -> int:
    """``python3 -m runnerbox.config <file>``: print KEY=VALUE or exit 2."""
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python3 -m runnerbox.config <file>", file=sys.stderr)
        return 2
    try:
        values = load(args[0])
    except ConfigError as err:
        print(err, file=sys.stderr)
        return 2
    except OSError as err:
        print(f"config error: {args[0]}:0: unreadable: {err.strerror}", file=sys.stderr)
        return 2
    for key, value in values.items():
        print(f"{key}={value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
