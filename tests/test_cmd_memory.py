"""``runnerbox memory`` on a journal of the test's own."""

from __future__ import annotations

import json

import pytest

from runnerbox import cmd_memory

START = 1_800_000_000
MIB = 1 << 20


def entry(at: float, **fields) -> str:
    return json.dumps({"__REALTIME_TIMESTAMP": str(int(at * 1_000_000)), **fields})


def started(run: str, at: float) -> str:
    return entry(at, _SYSTEMD_INVOCATION_ID=run)


def used(run: str, at: float, peak: object, unit: str = "runnerbox-slot@1.service") -> str:
    return entry(at, INVOCATION_ID=run, UNIT=unit, MEMORY_PEAK=peak)


def journal(jobs: list[str], resources: list[str]):
    """Answers the two questions, and keeps them."""
    asked: list[tuple[str, ...]] = []

    def read(*args: str) -> str:
        asked.append(args)
        found = jobs if any(arg.startswith("--grep=") for arg in args) else resources
        return "\n".join(found) + "\n"

    read.asked = asked
    return read


def test_it_lists_the_peak_of_each_job(capsys):
    read = journal(
        [started("b", START + 1000), started("a", START)],  # --grep with --lines: newest first
        [
            used("a", START + 840, str(1877 * MIB)),
            used("idle", START + 900, str(62 * MIB)),  # no job ran in it
            used("b", START + 1090, str(213 * MIB), "runnerbox-slot@2.service"),
        ],
    )
    assert cmd_memory.main([], read) == 0
    assert capsys.readouterr().out.splitlines() == [
        "2027-01-15 08:14 UTC  slot 1  ran 14min  peak 1877 MiB",
        "2027-01-15 08:18 UTC  slot 2  ran 90s  peak 213 MiB",
        "highest of 2: 1877 MiB, file cache included",
    ]


def test_no_text_of_a_job_is_asked_for_or_shown(capsys):
    """Not even when the journal answers more than it was asked for."""
    evil = "run-slot: slot 1: job \x1b[2Jevil of a/b started"
    read = journal(
        [entry(START, _SYSTEMD_INVOCATION_ID="a", MESSAGE=evil)],
        [entry(START + 60, INVOCATION_ID="a", UNIT="runnerbox-slot@1.service", MEMORY_PEAK="1",
               MESSAGE=evil)],
    )  # fmt: skip
    assert cmd_memory.main([], read) == 0
    assert "evil" not in capsys.readouterr().out
    for args in read.asked:
        fields = next(arg for arg in args if arg.startswith("--output-fields="))
        assert "MESSAGE" not in fields
    # Only systemd itself is believed about the memory.
    assert "_PID=1" in read.asked[1]


@pytest.mark.parametrize(
    "bad",
    [
        used("a", START + 60, "a job's text"),
        used("a", START + 60, None),
        used("a", START + 60, "1", "evil.service"),
        used("a", START + 60, "1", "runnerbox-slot@1.service\nx"),
        entry(START + 60, INVOCATION_ID="a", UNIT="runnerbox-slot@1.service"),
        "not json",
        "[]",
    ],
)
def test_an_entry_of_another_form_is_left_out(capsys, bad):
    assert cmd_memory.main([], journal([started("a", START)], [bad])) == 0
    assert capsys.readouterr().out == "no finished job in the journal\n"


def test_no_job_yet(capsys):
    read = journal([], [])
    assert cmd_memory.main(["--last", "5"], read) == 0
    assert capsys.readouterr().out == "no finished job in the journal\n"
    assert len(read.asked) == 1 and "--lines=5" in read.asked[0]


@pytest.mark.parametrize("last", ["0", "201", "x"])
def test_usage_errors(last):
    with pytest.raises(SystemExit) as error:
        cmd_memory.main(["--last", last], journal([], []))
    assert error.value.code == 2


@pytest.mark.parametrize(
    ("script", "code", "said"),
    [
        ("exit 1", 0, ""),  # what a search that finds nothing ends with
        ("echo 'No journal files were opened' >&2; exit 1", 1, "No journal files were opened"),
        ("printf 'bad \\033[2J' >&2; exit 1", 1, "bad ?[2J"),
    ],
)
def test_the_real_reader(tmp_path, monkeypatch, capsys, script, code, said):
    command = tmp_path / "journalctl"
    command.write_text(f"#!/bin/sh\n{script}\n")
    command.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    assert cmd_memory.main([]) == code
    assert said in capsys.readouterr().err


def test_a_box_without_journalctl(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PATH", str(tmp_path))
    assert cmd_memory.main([]) == 1
    assert "journalctl did not answer" in capsys.readouterr().err


def test_the_job_line_is_the_one_run_slot_writes():
    """The search and the script cannot drift apart unnoticed."""
    import re
    from pathlib import Path

    script = (Path(__file__).resolve().parents[1] / "install/libexec/run-slot").read_text()
    assert 'log() { echo "run-slot: slot $slot: $*"; }' in script
    assert 'log "job $job of $repo started"' in script
    assert re.search(cmd_memory.JOB_STARTED, "run-slot: slot 2: job build of o/r started")
    copied = "[untrusted job=x repo=y log=z] run-slot: slot 2: job build of o/r started"
    assert not re.search(cmd_memory.JOB_STARTED, copied)
