"""The status file: secret-free, atomic, readable through its group (stage S15)."""

from __future__ import annotations

import base64
import dataclasses
import hashlib
import json
import logging
import os
import stat

import pytest
from cryptography.hazmat.primitives import serialization

from runnerbox import config, statusfile
from runnerbox.daemon import Settings
from test_daemon import JIT, NOW, SAMPLE, TOKEN
from test_health import DAY, DEPRECATIONS, VERSION, beat, dates, make, pem  # noqa: F401
from test_heartbeat import PING_ID


def read(b) -> dict:
    return json.loads(b.daemon.paths.status.read_text())


def test_the_status_file_shows_what_the_box_is_doing(make, pem):  # noqa: F811
    b = make()
    b.ready(1)
    b.queue()
    b.fake.route("GET", DEPRECATIONS, dates(runtime_in_days=30))
    beat(b)
    status = read(b)
    assert status["written_at"] == NOW
    assert status["last_poll"] == {"at": NOW, "github": "ok", "detail": ""}
    assert status["health"] == {
        "state": "ok",
        "failing": [],
        "warnings": [],
        "not_assigning": False,
    }
    assert [(s["slot"], s["state"]) for s in status["slots"]] == [(1, "free"), (2, "starting")]
    assert [s["orphaned"] for s in status["slots"]] == [False, False]
    assert set(status["quota"]) == {"limit", "remaining", "reset_at"}
    assert status["runner"] == {
        "version": VERSION,
        "registration_deprecates_at": None,
        "runtime_deprecates_at": NOW + 30 * DAY,
        "cutoff_at": NOW + 30 * DAY,
        "days_left": 30.0,
        "checked_at": NOW,
    }
    assert status["heartbeat"] == {
        "configured": True,
        "result": "ok",
        "kind": "success",
        "at": NOW,
        "error": None,
    }
    public = serialization.load_pem_private_key(pem.encode(), None).public_key()
    der = public.public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    assert status["key"]["fingerprint"] == (
        "SHA256:" + base64.b64encode(hashlib.sha256(der).digest()).decode()
    )
    assert status["key"]["file_age_seconds"] >= 0


def test_it_holds_no_key_material_token_or_heartbeat_url(make, pem):  # noqa: F811
    b = make()
    b.ready(1)
    b.queue()
    beat(b)
    assert b.jit(1).read_text() == JIT  # a hand-off happened, so there was a secret to leak
    text = b.daemon.paths.status.read_text()
    body = [line for line in pem.splitlines() if not line.startswith("-----")]
    for secret in (TOKEN, JIT[:24], PING_ID, "PRIVATE KEY", *body):
        assert secret not in text
    assert PING_ID not in repr(b.daemon.settings)


def test_it_shows_the_settings_but_never_the_heartbeat_address():
    values = {**config.load(SAMPLE), "HEARTBEAT_URL": f"https://hc.example.invalid/{PING_ID}"}
    settings = Settings.from_config(values, box="box1")
    assert settings.heartbeat_url.endswith(PING_ID)
    assert settings.shown["SLOTS"] == values["SLOTS"]
    assert "HEARTBEAT_URL" not in settings.shown
    assert PING_ID not in json.dumps(settings.shown)


def test_the_drain_flag_shows_with_its_age(make):  # noqa: F811
    b = make()
    b.ready(1)
    beat(b)
    assert read(b)["drain"] == {"set": False, "age_seconds": None, "stale": False, "section": None}
    b.paths.drain.write_text("")
    os.utime(b.paths.drain, (NOW - 300, NOW - 300))
    beat(b)
    assert read(b)["drain"] == {"set": True, "age_seconds": 300, "stale": False, "section": None}
    b.clock.now += 1600  # past the 30 minute drain wait cap
    beat(b)
    assert read(b)["drain"] == {
        "set": True,
        "age_seconds": 1900,
        "stale": True,
        "section": "docs/operations.md#jobs-queue-nothing-starts",
    }


def test_a_failed_ping_is_logged_and_shows_as_the_last_ping(make, caplog):  # noqa: F811
    b = make()
    b.ready(1, 2)
    b.receiver.status = 503
    b.clock.now += 42
    beat(b)
    assert read(b)["heartbeat"] == {
        "configured": True,
        "result": "failed",
        "kind": "success",
        "at": NOW + 42,
        "error": "HTTP 503",
    }
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert "heartbeat: the success ping was not delivered: HTTP 503" in warnings


def test_each_failing_reason_is_listed_with_its_section(make):  # noqa: F811
    b = make()
    b.ready(1, 2)
    b.free["bavail"] = 50
    beat(b)
    status = read(b)
    assert status["disk_low"] is True
    assert status["health"]["state"] == "fail"
    assert status["health"]["failing"] == [
        {"reason": "disk-low", "section": "docs/operations.md#disk-low"}
    ]


def test_mode_is_0640_and_no_chown_is_attempted(tmp_path, monkeypatch):
    def forbidden(*_args, **_kwargs):  # the unit's system call filter would kill the daemon
        raise AssertionError("chown")

    for name in ("chown", "fchown", "lchown"):
        monkeypatch.setattr(os, name, forbidden)
    path = tmp_path / "status.json"
    old = os.umask(0o077)
    try:
        statusfile.write({"a": 1}, path)
    finally:
        os.umask(old)
    assert stat.S_IMODE(path.stat().st_mode) == 0o640


def test_the_group_comes_from_the_setgid_directory(tmp_path):
    others = [g for g in os.getgroups() if g != os.getgid()]
    if not others:
        pytest.skip("this user has one group only")
    run = tmp_path / "run"
    run.mkdir()
    os.chown(run, -1, others[0])
    run.chmod(0o2750)
    statusfile.write({}, run / "status.json")
    assert (run / "status.json").stat().st_gid == others[0]


def test_it_is_replaced_atomically(tmp_path, monkeypatch):
    path = tmp_path / "status.json"
    statusfile.write({"n": 1}, path)
    first = path.stat().st_ino
    statusfile.write({"n": 2}, path)
    assert path.stat().st_ino != first  # a new file renamed over, never rewritten in place

    def die(*_args):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", die)
    with pytest.raises(OSError):
        statusfile.write({"n": 3}, path)
    assert json.loads(path.read_text()) == {"n": 2}
    assert os.listdir(tmp_path) == ["status.json"]


def test_an_unwritable_status_file_is_logged_not_fatal(make, tmp_path, caplog):  # noqa: F811
    b = make()
    b.ready(1)
    missing = tmp_path / "missing" / "status.json"
    b.daemon.paths = dataclasses.replace(b.daemon.paths, status=missing)
    beat(b)
    assert "not written" in caplog.text


def test_an_unreadable_key_gives_no_fingerprint(tmp_path):
    bad = tmp_path / "key.pem"
    bad.write_text("not a key")
    info = statusfile.key_info(bad, NOW)
    assert info["fingerprint"] is None
    assert statusfile.key_info(tmp_path / "absent", NOW) == {
        "fingerprint": None,
        "file_age_seconds": None,
    }


def test_the_service_loop_pings_and_writes_the_status(make):  # noqa: F811
    b = make()
    b.ready(1, 2)
    b.daemon.sleep = lambda _s: b.daemon.request_stop()
    assert b.daemon.run(install_signals=False) == 0
    assert len(b.receiver.pings) == 1
    assert read(b)["health"]["state"] == "ok"


def test_a_reporting_bug_does_not_stop_the_loop(make, caplog, monkeypatch):  # noqa: F811
    b = make()
    b.ready(1, 2)

    def bug(_report):
        raise RuntimeError("boom")

    monkeypatch.setattr(b.daemon, "report_health", bug)
    b.daemon.sleep = lambda _s: b.daemon.request_stop()
    assert b.daemon.run(install_signals=False) == 0
    assert "health report failed" in caplog.text


def test_a_missing_heartbeat_url_is_an_error_in_the_log(make, caplog):  # noqa: F811
    b = make(heartbeat_url="")
    b.ready(1, 2)
    b.daemon.sleep = lambda _s: b.daemon.request_stop()
    assert b.daemon.run(install_signals=False) == 0
    assert "HEARTBEAT_URL is not set" in caplog.text
    assert read(b)["heartbeat"]["configured"] is False


def test_the_alert_settings_come_from_the_config():
    s = Settings.from_config(config.load(SAMPLE), box="box1")
    assert s.heartbeat_url == "https://hc.example.invalid/ping/sample"
    assert (s.queue_alert, s.quarantine_alert, s.drain_wait) == (900, 3600, 1800)
    assert str(s.key_file) == "/etc/runnerbox/app-key.pem"
