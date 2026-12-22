"""The daily deprecation check (stage S15; design D5)."""

from __future__ import annotations

import pytest

from runnerbox.deprecation import Dates, DeprecationCheck, installed_version
from runnerbox.github import Degraded, Repo
from test_daemon import NOW, iso
from test_health import DAY, DEPRECATIONS, FAIL, SUCCESS, VERSION, beat, dates, make, pem  # noqa: F401

TABLE = [
    # days to the cut-off, level, fail ping
    (15, "ok", False),
    (14, "warn", False),
    (4, "warn", False),
    (3, "fail", True),
    (-1, "fail", True),
]
IDS = ["15-days-ok", "14-days-warn", "4-days-warn", "3-days-fail", "past-fail"]


@pytest.mark.parametrize(("days", "level", "fails"), TABLE, ids=IDS)
def test_the_level_and_the_ping_by_days_left(make, caplog, days, level, fails):  # noqa: F811
    b = make()
    b.ready(1, 2)
    b.fake.route("GET", DEPRECATIONS, dates(runtime_in_days=days))
    health = beat(b)
    assert b.daemon.deprecation.level(NOW) == level
    ((path, body),) = b.receiver.pings
    assert path == (FAIL if fails else SUCCESS)
    assert health.state == level
    assert ("runner-cutoff-soon docs/operations.md#runner-cutoff-soon" in body) is (level != "ok")
    assert body.startswith({"ok": "healthy\n", "warn": "healthy, with", "fail": "unhealthy"}[level])


def test_the_earlier_non_null_date_is_the_cut_off():
    assert Dates("1.0.0", NOW + 9, NOW + 5).cutoff == NOW + 5
    assert Dates("1.0.0", NOW + 5, None).cutoff == NOW + 5
    assert Dates("1.0.0", None, NOW + 9).cutoff == NOW + 9


def test_null_dates_mean_no_cut_off():
    none = Dates("1.0.0")
    assert none.cutoff is None and none.days_left(NOW) is None
    assert none.level(NOW) == "ok"


class Client:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.answer: object = {"runtime_deprecates_at": iso(NOW + 40 * DAY)}
        self.repos = [Repo("acme/api", "acme", "api", True, False)]

    def servable_repositories(self):
        return self.repos

    def runner_deprecation(self, repo, version):
        self.calls.append((repo, version))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def test_it_asks_once_a_day():
    client, check = Client(), DeprecationCheck()
    for after in (0, 30, 86399):
        check.refresh(client, "2.339.1", NOW + after)
    assert client.calls == [("acme/api", "2.339.1")]
    check.refresh(client, "2.339.1", NOW + 86400)
    assert len(client.calls) == 2
    assert check.checked_at == NOW + 86400


@pytest.mark.parametrize("answer", [Degraded("503"), ["not a dict"], {"runtime_deprecates_at": 5}])
def test_a_failed_check_keeps_the_dates_and_retries_in_an_hour(answer, caplog):
    client, check = Client(), DeprecationCheck()
    check.refresh(client, "2.339.1", NOW)
    known = check.dates
    client.answer = answer
    check.refresh(client, "2.339.1", NOW + DAY)
    check.refresh(client, "2.339.1", NOW + DAY + 3599)
    assert len(client.calls) == 2 and check.dates == known
    check.refresh(client, "2.339.1", NOW + DAY + 3600)
    assert len(client.calls) == 3
    assert "the deprecation check failed" in caplog.text


def test_another_runner_version_drops_the_dates_and_asks_at_once():
    client, check = Client(), DeprecationCheck()
    check.refresh(client, "2.339.1", NOW)
    client.answer = Degraded("503")
    check.refresh(client, "2.340.0", NOW + 30)
    assert check.dates is None and check.checked_at is None
    assert client.calls[-1] == ("acme/api", "2.340.0")


def test_with_no_served_repository_or_no_runner_nothing_is_asked():
    client, check = Client(), DeprecationCheck()
    check.refresh(client, None, NOW)
    client.repos = []
    check.refresh(client, "2.339.1", NOW)
    assert client.calls == [] and check.level(NOW) == "ok"


def test_the_version_is_the_active_trees_then_the_box_pins(tmp_path):
    current, pin = tmp_path / "current", tmp_path / "runner.pin"
    assert installed_version(current, pin) is None
    pin.write_text("VERSION=2.339.0\nSHA256=abc\n")
    assert installed_version(current, pin) == "2.339.0"
    (tmp_path / "2.339.1").mkdir()
    current.symlink_to(tmp_path / "2.339.1")
    assert installed_version(current, pin) == "2.339.1"
