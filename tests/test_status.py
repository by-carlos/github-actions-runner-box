"""``runnerbox status`` on a fixture status file (stage S18)."""

from __future__ import annotations

import copy
import json
import time

import pytest

from runnerbox import cmd_status
from test_daemon import JIT, TOKEN
from test_health import beat, make, pem  # noqa: F401
from test_heartbeat import PING_ID

DAY = 86400
NOW = 1_800_000_000.0
STATUS = {
    "version": 1,
    "written_at": NOW - 5,
    "poll_interval_seconds": 30,
    "last_poll": {"at": NOW - 6, "github": "ok", "detail": ""},
    "health": {"state": "ok", "failing": [], "warnings": []},
    "slots": [
        {"slot": 1, "state": "free", "age_seconds": None},
        {"slot": 2, "state": "quarantined", "age_seconds": 7300},
    ],
    "disk_low": False,
    "queued": {"example-owner/example-api": 2},
    "quota": {"limit": 5000, "remaining": 4321, "reset_at": NOW + 600},
    "key": {"fingerprint": "SHA256:abc", "file_age_seconds": 3 * DAY + 5},
    "runner": {
        "version": "2.339.1",
        "registration_deprecates_at": NOW + 20 * DAY,
        "runtime_deprecates_at": None,
        "cutoff_at": NOW + 20 * DAY,
        "days_left": 20.0,
        "checked_at": NOW,
    },
    "heartbeat": {
        "configured": True,
        "result": "ok",
        "kind": "success",
        "at": NOW - 4,
        "error": None,
    },
    "drain": {"set": False, "age_seconds": None, "stale": False, "section": None},
    "outside_layer": {"set": False, "age_seconds": None},
    "settings": {"SLOTS": "2", "METRICS_LISTEN": ""},
}
SILENT = "docs/operations.md#box-silent"


@pytest.fixture
def status() -> dict:
    return copy.deepcopy(STATUS)


def test_it_shows_every_item(status):
    shown = cmd_status.lines(status, NOW, "box1")
    print("\n".join(shown))
    assert shown == [
        "box box1: ok",
        "slot 1: free",
        "slot 2: quarantined for 2h01min",
        "queued jobs: 2",
        "last poll: 6s ago, GitHub ok",
        "API quota: 4321 of 5000 left, resets in 10min",
        "App key: SHA256:abc, file 3 days old",
        "runner: 2.339.1, registration ends 2027-02-04, runtime ends none known (20 days left)",
        "settings:",
        "  SLOTS=2",
        "  METRICS_LISTEN is not set",
        "ok   controller: wrote its status 5s ago",
        "ok   heartbeat: last ping delivered 4s ago (success)",
        "ok   drain flag: not set",
        "ok   health: the controller reports no problem",
    ]


@pytest.mark.parametrize(
    ("change", "text"),
    [
        ({"result": "failed", "error": "HTTP 503"}, "was not delivered (HTTP 503)"),
        ({"at": NOW - 151}, "too long ago"),
        ({"at": None, "result": None}, "no ping has been sent yet"),
        ({"configured": False}, "no HEARTBEAT_URL"),
    ],
    ids=["failed", "stale", "none", "not-configured"],
)
def test_a_failed_or_stale_ping_warns_with_box_silent(status, change, text):
    status["heartbeat"].update(change)
    finding = cmd_status.ping_finding(status, NOW)
    assert (finding.level, finding.section) == ("warn", SILENT)
    assert text in finding.text


def test_a_ping_is_stale_only_after_a_few_intervals(status):
    status["heartbeat"]["at"] = NOW - 150
    assert cmd_status.ping_finding(status, NOW).level == "ok"
    # A rate-limited controller waits for the quota's reset, up to an hour.
    status["heartbeat"]["at"] = NOW - 3000
    status["last_poll"]["github"] = "rate-limited"
    assert cmd_status.ping_finding(status, NOW).level == "ok"
    status["quota"]["reset_at"] = NOW - 200
    assert cmd_status.ping_finding(status, NOW).level == "warn"


def test_a_silent_controller_fails(status):
    status["written_at"] = NOW - 600
    finding = cmd_status.controller_finding(status, NOW)
    assert (finding.level, finding.section) == ("FAIL", SILENT)


def test_a_silent_controller_leaves_the_boxs_state_unknown(status):
    """Its last status still says "ok": that is no news about the box now."""
    first = cmd_status.lines(status, status["written_at"] + 420, "box1")[0]
    assert first == "box box1: unknown, the controller is silent (last known: ok)"


def test_the_drain_flag_shows_its_age_and_warns_past_the_cap(status):
    status["drain"].update(set=True, age_seconds=295)
    finding = cmd_status.drain_finding(status, NOW)
    assert finding.level == "info"
    assert "set for 5min" in finding.text
    status["drain"].update(age_seconds=2400, stale=True)
    finding = cmd_status.drain_finding(status, NOW)
    assert finding.level == "warn"
    assert "set for 40min" in finding.text
    assert finding.section == "docs/operations.md#jobs-queue-nothing-starts"


def test_health_reasons_come_with_the_frozen_sections(status):
    status["health"]["failing"] = [{"reason": "disk-low", "section": "a lie"}]
    status["health"]["warnings"] = [{"reason": "runner-cutoff-soon", "section": ""}]
    status["last_poll"]["github"] = "degraded"
    found = [(f.level, f.section) for f in cmd_status.health_findings(status)]
    assert found == [
        ("FAIL", "docs/operations.md#disk-low"),
        ("warn", "docs/operations.md#runner-cutoff-soon"),
        ("warn", "docs/operations.md#github-outage"),
    ]


def test_a_hold_whose_doctor_is_gone_shows(status):
    status["slots"] = [
        {"slot": 1, "state": "held", "age_seconds": None, "orphaned": False},
        {"slot": 2, "state": "held", "age_seconds": None, "orphaned": True},
    ]
    shown = cmd_status.lines(status, NOW, "box1")
    assert shown[1] == "slot 1: held"
    assert shown[2] == (
        "slot 2: held by a doctor that is gone; run runnerbox doctor as root to reset it"
    )


def test_control_characters_do_not_reach_the_terminal(status):
    status["heartbeat"].update(result="failed", error="\x1b[2Jgone\nok   all: fine")
    shown = "\n".join(cmd_status.lines(status, NOW, "box1"))
    assert "\x1b" not in shown
    assert "\nok   all" not in shown


def test_a_real_status_file_shows_no_secret(make, pem, capsys):  # noqa: F811
    b = make()
    b.ready(1)
    b.queue()
    beat(b)
    assert b.jit(1).read_text() == JIT
    assert cmd_status.main(["--status-file", str(b.daemon.paths.status)]) == 0
    shown = capsys.readouterr().out
    assert "slot 1: free" in shown
    body = [line for line in pem.splitlines() if line and not line.startswith("-----")]
    for secret in (TOKEN, JIT[:24], PING_ID, "PRIVATE KEY", *body):
        assert secret not in shown


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (None, "does not exist"),
        ("{", "unusable"),
        ("[]", "another format"),
        ('{"version": 2}', "another format"),
        ('{"version": 1}', "incomplete"),
    ],
)
def test_no_usable_status_file_exits_1(tmp_path, capsys, text, message):
    path = tmp_path / "status.json"
    if text is not None:
        path.write_text(text)
    assert cmd_status.main(["--status-file", str(path)]) == 1
    assert message in capsys.readouterr().err


def test_main_prints_the_file(tmp_path, capsys, status):
    status["written_at"] = time.time()
    path = tmp_path / "status.json"
    path.write_text(json.dumps(status))
    assert cmd_status.main(["--status-file", str(path)]) == 0
    assert "slot 2: quarantined" in capsys.readouterr().out


# --- the version and the last update -----------------------------------------

START = 1_700_000_000  # 2023-11-14 22:13 UTC
UPDATE = f"FROM=1.0.0\nTO=1.1.0\nSTARTED={START}\n"
SHUT = "no job until one succeeds; see docs/operations.md#upgrade-failed"


@pytest.mark.parametrize(
    ("last", "marker", "age", "expected"),
    [
        (None, None, 0, []),
        (
            f"RESULT=done\n{UPDATE}ENDED={START + 600}\n",
            None,
            900,
            ["last update: 1.0.0 to 1.1.0, 2023-11-14 22:23 UTC, done"],
        ),
        (
            f"RESULT=failed\n{UPDATE}ENDED={START + 600}\nSTEP=units\n",
            f"STATE=failed\n{UPDATE}STEP=units\n",
            900,
            [
                "last update: 1.0.0 to 1.1.0, 2023-11-14 22:23 UTC, failed (step units)",
                f"the update to 1.1.0 failed at units: {SHUT}",
            ],
        ),
        (
            f"RESULT=not-started\n{UPDATE}ENDED={START + 600}\nSTEP=upgrade_begin\n",
            None,
            900,
            [
                "last update: 1.0.0 to 1.1.0, 2023-11-14 22:23 UTC,"
                " did not start, nothing was replaced (step upgrade_begin)"
            ],
        ),
        (
            None,
            f"STATE=upgrading\n{UPDATE}",
            900,
            ["last update: 1.0.0 to 1.1.0, started 2023-11-14 22:13 UTC, under way"],
        ),
        (
            None,
            f"STATE=upgrading\n{UPDATE}",
            1801,
            [
                "last update: 1.0.0 to 1.1.0, started 2023-11-14 22:13 UTC, did not finish",
                f"the update to 1.1.0 failed: {SHUT}",
            ],
        ),
    ],
    ids=["none", "done", "failed", "not-started", "under-way", "cut-off"],
)
def test_the_version_and_the_last_update(tmp_path, last, marker, age, expected):
    (tmp_path / "version").write_text("1.1.0\n")
    for name, text in (("last", last), ("marker", marker)):
        if text:
            (tmp_path / name).write_text(text)
    assert cmd_status.update_lines(tmp_path, START + age) == ["version: 1.1.0", *expected]


def test_a_box_without_a_record_says_so(tmp_path):
    assert cmd_status.update_lines(tmp_path / "none", NOW) == ["version: not recorded"]
    assert cmd_status.update_lines(tmp_path, NOW) == ["version: not recorded"]


@pytest.mark.parametrize("controller_ran", [True, False])
def test_main_shows_the_version_with_or_without_a_controller(
    tmp_path, capsys, status, controller_ran
):
    (tmp_path / "version").write_text("1.1.0\n")
    path = tmp_path / "status.json"
    if controller_ran:
        path.write_text(json.dumps(status))
    code = cmd_status.main(["--status-file", str(path), "--update-dir", str(tmp_path)])
    shown = capsys.readouterr().out.splitlines()
    assert code == (0 if controller_ran else 1)
    assert "version: 1.1.0" in shown
    assert shown[0].startswith("box ") is controller_ran


def test_a_status_file_of_an_older_controller_has_no_settings(status):
    del status["settings"]
    assert not any("settings" in line for line in cmd_status.lines(status, NOW, "box1"))
