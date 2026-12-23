"""Both config readers against one table, so they cannot disagree.

The Bash reader is driven through subprocess (plan decision D-6: shell is
tested through pytest, not bats).
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from runnerbox import config

REPO = Path(__file__).resolve().parents[1]
CONFIG_SH = REPO / "install" / "lib" / "config.sh"
CASES = REPO / "tests" / "config_cases.txt"
EXAMPLE = REPO / "install" / "box.env.example"

ERROR = re.compile(r"config error: .*:(\d+): ([a-z-]+): .*")

BASH_DRIVER = r"""
set -euo pipefail
source "$1"
if [[ -n ${RETIRED-} ]]; then RB_CONFIG_RETIRED_KEYS=("$RETIRED"); fi
rc=0
config_load "$2" || rc=$?
config_dump
exit "$rc"
"""


def unescape(text: str) -> bytes:
    """Turn the table's escapes (\\t, \\r, \\\\, \\xHH) into bytes."""
    out = bytearray()
    i = 0
    while i < len(text):
        if text[i] == "\\":
            nxt = text[i + 1]
            if nxt == "x":
                out.append(int(text[i + 2 : i + 4], 16))
                i += 4
                continue
            out += {"t": b"\t", "r": b"\r", "\\": b"\\"}[nxt]
            i += 2
            continue
        out += text[i].encode("ascii")
        i += 1
    return bytes(out)


def load_cases() -> list:
    cases = []
    for number, raw in enumerate(CASES.read_text(encoding="ascii").splitlines(), 1):
        if raw.startswith("#") or raw == "":
            continue
        fields = raw.split("\t")
        verdict = fields[0]
        cases.append(
            pytest.param(verdict, unescape(fields[1]), fields[2:], id=f"L{number}-{verdict}")
        )
    return cases


def run_python(path: Path, retired: tuple[str, ...] = ()) -> tuple:
    try:
        data = path.read_bytes()
        if b"\0" in data:
            return ("error", 0, "binary")
        values = config.parse_lines(config.split_lines(data), str(path), retired=retired)
    except config.ConfigError as err:
        return ("error", err.line, err.kind)
    return ("ok", values)


def run_bash(path: Path, retired: str = "") -> tuple:
    proc = subprocess.run(
        ["bash", "-c", BASH_DRIVER, "driver", str(CONFIG_SH), str(path)],
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin", "RETIRED": retired},
        check=False,
    )
    if proc.returncode == 0:
        pairs = [line.split("=", 1) for line in proc.stdout.splitlines()]
        return ("ok", {key: value for key, value in pairs})
    assert proc.returncode == 2, proc.stderr
    match = ERROR.search(proc.stderr)
    assert match, proc.stderr
    return ("error", int(match.group(1)), match.group(2))


READERS = {"python": run_python, "bash": run_bash}


@pytest.mark.parametrize("reader", READERS)
@pytest.mark.parametrize(("verdict", "line", "expect"), load_cases())
def test_shared_case(tmp_path, reader, verdict, line, expect):
    path = tmp_path / "box.env"
    path.write_bytes(line + b"\n")
    result = READERS[reader](path)
    if verdict == "accept":
        assert result == ("ok", {expect[0]: expect[1] if len(expect) > 1 else ""})
    elif verdict == "ignore":
        assert result == ("ok", {})
    else:
        assert result == ("error", 1, expect[0])


def test_case_table_covers_every_kind():
    kinds = {case.values[2][0] for case in load_cases() if case.values[0] == "reject"}
    assert kinds == {"syntax", "placeholder", "value", "unknown-key"}


FILE_CASES = {
    "duplicate-key": (b"# header\nSLOTS=2\n\nSLOTS=3\n", ("error", 4, "duplicate")),
    "nul-byte": (b"SLOTS=2\nADMIN_USER=a\0b\n", ("error", 0, "binary")),
    "no-final-newline": (b"SLOTS=2\nADMIN_USER=ops", ("ok", {"SLOTS": "2", "ADMIN_USER": "ops"})),
    "crlf-file": (b"SLOTS=2\r\nADMIN_USER=ops\r\n", ("error", 1, "value")),
    "error-line-counts-comments": (b"# c\n\n#\nSLOTS=2\nslots=3\n", ("error", 5, "syntax")),
    "first-error-wins": (b"SLOTS=[placeholder: n]\nFOO=1\n", ("error", 1, "placeholder")),
    "several-keys": (
        b"# box\nSLOTS=2\nSLOTS_MAX=4\nREPO_ALLOWLIST=a,b\nMETRICS_LISTEN=\n",
        ("ok", {"SLOTS": "2", "SLOTS_MAX": "4", "REPO_ALLOWLIST": "a,b", "METRICS_LISTEN": ""}),
    ),
    "empty-file": (b"", ("ok", {})),
}


@pytest.mark.parametrize("reader", READERS)
@pytest.mark.parametrize("name", FILE_CASES)
def test_file_case(tmp_path, reader, name):
    data, expected = FILE_CASES[name]
    path = tmp_path / "box.env"
    path.write_bytes(data)
    assert READERS[reader](path) == expected


def test_retired_key_is_skipped_with_a_warning(tmp_path, capfd):
    path = tmp_path / "box.env"
    path.write_bytes(b"OLD_KEY=1\nSLOTS=2\n")
    assert run_python(path, retired=("OLD_KEY",)) == ("ok", {"SLOTS": "2"})
    assert "OLD_KEY is retired" in capfd.readouterr().err
    assert run_bash(path, retired="OLD_KEY") == ("ok", {"SLOTS": "2"})


def test_unreadable_file_is_a_config_error(tmp_path):
    missing = tmp_path / "absent.env"
    assert config.main([str(missing)]) == 2
    assert run_bash(missing) == ("error", 0, "unreadable")


LIST_CASES = {
    "a,b,c": ["a", "b", "c"],
    "one": ["one"],
    "": [],
    "a,,b": None,
    ",a": None,
    "a,": None,
}


@pytest.mark.parametrize("raw", LIST_CASES)
def test_lists_agree(tmp_path, raw):
    expected = LIST_CASES[raw]
    if expected is None:
        with pytest.raises(config.ConfigError):
            config.get_list({"REPO_ALLOWLIST": raw}, "REPO_ALLOWLIST")
    else:
        assert config.get_list({"REPO_ALLOWLIST": raw}, "REPO_ALLOWLIST") == expected
    path = tmp_path / "box.env"
    path.write_text(f"REPO_ALLOWLIST={raw}\n", encoding="ascii")
    proc = subprocess.run(
        [
            "bash",
            "-c",
            'set -euo pipefail; source "$1"; config_load "$2"; config_list REPO_ALLOWLIST',
            "driver",
            str(CONFIG_SH),
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if expected is None:
        assert proc.returncode == 2
        assert "empty list item" in proc.stderr
    else:
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.splitlines() == expected


def test_both_readers_know_the_same_keys():
    proc = subprocess.run(
        [
            "bash",
            "-c",
            'source "$1"; printf "%s\\n" "${RB_CONFIG_KNOWN_KEYS[@]}"',
            "d",
            str(CONFIG_SH),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert tuple(proc.stdout.splitlines()) == config.KNOWN_KEYS


D11_KEYS = [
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
]
D22_KEYS = [
    "QUEUE_ALERT_MINUTES",
    "SLOT_FS_MIN_FREE_PERCENT",
    "SLOT_FS_MIN_FREE_INODES_PERCENT",
    "DRAIN_WAIT_MINUTES",
    "QUARANTINE_ALERT_MINUTES",
]


def test_known_keys_are_design_d11_plus_plan_d22():
    assert list(config.KNOWN_KEYS) == D11_KEYS + D22_KEYS


def test_example_holds_every_key_once_as_a_placeholder():
    placeholder = re.compile(r"([A-Z][A-Z0-9_]*)=\[placeholder: [^\]]+\]")
    keys = []
    for line in EXAMPLE.read_text(encoding="ascii").splitlines():
        if line == "" or line.startswith("#"):
            continue
        match = placeholder.fullmatch(line)
        assert match, f"not in placeholder form: {line!r}"
        keys.append(match.group(1))
    assert sorted(keys) == sorted(D11_KEYS + D22_KEYS)
    assert len(keys) == len(set(keys))


@pytest.mark.parametrize("reader", READERS)
def test_example_is_refused_until_filled_in(reader):
    lines = EXAMPLE.read_text(encoding="ascii").splitlines()
    first = next(i for i, line in enumerate(lines, 1) if line and not line.startswith("#"))
    assert READERS[reader](EXAMPLE) == ("error", first, "placeholder")
