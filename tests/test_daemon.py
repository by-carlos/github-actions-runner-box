"""The controller daemon against the fake GitHub server and temp dirs (stage S12).

No root and no live calls: the slot files live under ``tmp_path``, GitHub is
``fakes.github_server``, and the clock, sleep and ``statvfs`` are injected.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import socket
import subprocess
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from fakes.github_server import FakeGitHub
from runnerbox import daemon as dm
from runnerbox import github as gh
from runnerbox.config import ConfigError
from runnerbox.daemon import BoxPaths, Daemon, GitHubState, Notifier, Settings
from runnerbox.health import Reason
from runnerbox.ledger import load as load_ledger
from runnerbox.slots import SlotPaths, SlotState

REPO_ROOT = Path(__file__).resolve().parents[1]
UNIT = REPO_ROOT / "install" / "systemd" / "runnerbox-controller.service"
SAMPLE = REPO_ROOT / "tests" / "box.env.sample"

OWNER = "acme"
REPO = f"{OWNER}/api"
REPO2 = f"{OWNER}/web"
INSTALL = 7
NOW = 1_800_000_000.0
TOKEN = "ghs_" + "t" * 60
JIT = "c2VjcmV0LWppdC1jb25maWc=" * 40
RUNNERS = f"/repos/{REPO}/actions/runners"
MINT = f"/repos/{REPO}/actions/runners/generate-jitconfig"


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def repo_json(full_name, *, private=True):
    owner, name = full_name.split("/")
    return {
        "full_name": full_name,
        "name": name,
        "owner": {"login": owner},
        "private": private,
        "fork": False,
    }


def runner_json(rid, name, status="online", busy=False):
    return {"id": rid, "name": name, "status": status, "busy": busy}


@pytest.fixture(scope="module")
def key():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> float:
        return self.now


def minted(rec):
    return {
        "runner": {"id": 500 + len(rec.body["name"]), "name": rec.body["name"]},
        "encoded_jit_config": JIT,
    }


class Box:
    """A daemon wired to a fake GitHub and slot files under a temp dir."""

    def __init__(self, tmp_path: Path, key: str, slots: int = 2, **settings) -> None:
        self.fake = FakeGitHub()
        self.clock = Clock()
        self.free = {"bavail": 500}
        self.paths = BoxPaths(
            config=tmp_path / "box.env",
            ledger=tmp_path / "state.json",
            drain=tmp_path / "drain",
            outside_layer=tmp_path / "outside-layer-open",
            slots=SlotPaths(tmp_path / "state", tmp_path / "drop", tmp_path / "slots"),
            status=tmp_path / "status.json",
            update=tmp_path / "update",
        )
        for n in range(1, slots + 1):
            for d in (self.paths.slots.state_dir(n), self.paths.slots.drop_dir(n)):
                d.mkdir(parents=True)
            self.paths.slots.home(n).mkdir(parents=True)
        f = self.fake
        f.route("GET", f"/users/{OWNER}/installation", (200, {"id": INSTALL}))
        f.route(
            "POST",
            f"/app/installations/{INSTALL}/access_tokens",
            (201, {"token": TOKEN, "expires_at": iso(NOW + 3600)}),
        )
        f.route("GET", "/installation/repositories", (200, {"repositories": [repo_json(REPO)]}))
        f.route("GET", f"/repos/{REPO}", (200, repo_json(REPO)))
        f.route("GET", RUNNERS, (200, {"runners": []}))
        f.route("GET", f"/repos/{REPO}/actions/runs", (200, {"workflow_runs": []}))
        f.route("POST", MINT, (201, minted))
        url = f.start()
        self.client = gh.GitHubClient(
            "12345", key, OWNER, api_url=url, clock=self.clock, sleep=lambda s: None,
            timeout=5, retries=1,
        )  # fmt: skip
        values = {"box": "box1", "labels": ("linux",), "slots": slots, **settings}
        self.daemon = Daemon(
            Settings(**values), self.client, self.paths, clock=self.clock, statvfs=self.statvfs
        )
        self.daemon.start()

    def statvfs(self, _path):
        return SimpleNamespace(f_blocks=1000, f_bavail=self.free["bavail"], f_files=1000,
                               f_favail=500)  # fmt: skip

    def ready(self, *slots: int) -> None:
        for n in slots:
            (self.paths.slots.state_dir(n) / "ready").write_text("")

    def jit(self, n: int) -> Path:
        return self.paths.slots.drop_dir(n) / "jit"

    def queue(self, repo: str = REPO, jobs: int = 1, labels=("self-hosted", "linux")) -> None:
        self.fake.route("GET", f"/repos/{repo}/actions/runs", (200, {"workflow_runs": [{"id": 9}]}))
        self.fake.route(
            "GET",
            f"/repos/{repo}/actions/runs/9/jobs",
            (200, {"jobs": [
                {"id": j, "status": "queued", "name": f"job{j}", "labels": list(labels)}
                for j in range(1, jobs + 1)
            ]}),
        )  # fmt: skip

    def mints(self, repo: str = REPO):
        return self.fake.calls("POST", f"/repos/{repo}/actions/runners/generate-jitconfig")

    def deletes(self):
        return [r.path for r in self.fake.requests if r.method == "DELETE"]


@pytest.fixture
def box(tmp_path, key):
    made = []

    def make(**kwargs) -> Box:
        b = Box(tmp_path, key, **kwargs)
        made.append(b)
        return b

    yield make
    for b in made:
        b.daemon.close()
        b.fake.stop()


def logged(caplog, level=None):
    return [r.getMessage() for r in caplog.records if level is None or r.levelno == level]


# --- the hand-off ---------------------------------------------------------


def test_a_queued_job_is_handed_to_a_ready_slot(box, caplog):
    b = box()
    b.ready(1)
    b.queue()
    caplog.set_level(logging.INFO)
    report = b.daemon.cycle()
    assert report.github is GitHubState.OK
    assert b.jit(1).read_text() == JIT
    assert b.jit(1).stat().st_mode & 0o777 == 0o640
    (mint,) = b.mints()
    assert mint.body["name"] == "runnerbox-box1-1-1"
    assert mint.body["labels"] == ["self-hosted", "linux"]
    entries = list(load_ledger(b.paths.ledger))
    assert [(e.name, e.repo, e.slot, e.minted_at) for e in entries] == [
        ("runnerbox-box1-1-1", REPO, 1, NOW)
    ]
    assert any(m.startswith("hand-off: runner runnerbox-box1-1-1") for m in logged(caplog))
    assert any(m.startswith("cycle: github=ok") for m in logged(caplog))
    text = "\n".join(logged(caplog))
    assert JIT[:24] not in text and TOKEN not in text


def test_an_idle_handed_runner_covers_the_queued_job(box):
    b = box()
    b.ready(1, 2)
    b.queue()
    b.daemon.cycle()
    b.daemon.cycle()  # same job still queued, its runner not yet busy
    assert len(b.mints()) == 1
    assert not b.jit(2).exists()


def test_a_busy_slot_is_not_given_a_second_file(box):
    b = box(max_slots_per_repo=2)
    b.ready(1, 2)
    b.jit(1).write_text("existing")
    b.queue(jobs=2)
    report = b.daemon.cycle()
    assert b.jit(1).read_text() == "existing"
    assert b.jit(2).read_text() == JIT
    assert [e.slot for e in report.handed] == [2]
    assert report.count(SlotState.BUSY) == 1


def test_no_mint_when_every_slot_is_busy(box):
    b = box()
    b.ready(1, 2)
    b.jit(1).write_text("a")
    b.jit(2).write_text("b")
    b.queue()
    b.daemon.cycle()
    assert b.mints() == []


def test_a_slot_with_the_hold_marker_is_not_given_a_file(box):
    b = box(slots=1)
    b.ready(1)
    (b.paths.slots.state_dir(1) / "hold").write_text("")
    b.queue()
    report = b.daemon.cycle()
    assert not b.jit(1).exists()
    assert b.mints() == []
    assert report.count(SlotState.HELD) == 1


def test_free_slots_go_round_robin_across_repositories(box):
    b = box(slots=2, max_slots_per_repo=2)
    b.fake.route(
        "GET",
        "/installation/repositories",
        (200, {"repositories": [repo_json(REPO), repo_json(REPO2)]}),
    )
    for repo in (REPO, REPO2):
        b.fake.route("GET", f"/repos/{repo}", (200, repo_json(repo)))
        b.fake.route("GET", f"/repos/{repo}/actions/runners", (200, {"runners": []}))
        b.fake.route("POST", f"/repos/{repo}/actions/runners/generate-jitconfig", (201, minted))
        b.queue(repo, jobs=5)
    b.ready(1, 2)
    report = b.daemon.cycle()
    assert sorted((e.repo, e.slot) for e in report.handed) == [(REPO, 1), (REPO2, 2)]


# --- drain, outside layer, disk ------------------------------------------


@pytest.mark.parametrize(
    ("flag", "level"), [("drain", logging.WARNING), ("outside_layer", logging.ERROR)]
)
def test_a_stop_flag_stops_minting_and_logs_its_age(box, caplog, flag, level):
    b = box()
    b.ready(1)
    b.queue()
    path = getattr(b.paths, flag)
    path.write_text("")
    os.utime(path, (NOW - 300, NOW - 300))
    caplog.set_level(logging.INFO)
    report = b.daemon.cycle()
    assert b.mints() == []
    assert not b.jit(1).exists()
    assert report.queued == {REPO: 1}  # listed, only the hand-out is skipped
    assert not report.minting
    (line,) = logged(caplog, level)
    assert f"{path}" in line and "set for 5min: not minting" in line
    b.clock.now += 60
    caplog.clear()
    b.daemon.cycle()
    (line,) = logged(caplog, level)  # once per cycle, with the new age
    assert "set for 6min" in line
    path.unlink()
    b.daemon.cycle()
    assert len(b.mints()) == 1


def test_a_drained_box_with_a_stuck_job_sends_a_fail_ping(box):
    b = box(heartbeat_url="https://hc.example.invalid/ping/a")
    b.ready(1)
    b.queue()
    b.paths.drain.write_text("")
    sent = []
    b.daemon.heartbeat.send = lambda url, health, now: sent.append(health)
    b.daemon.report_health(b.daemon.cycle())
    assert Reason.QUEUE_STUCK not in sent[-1].failing  # first seen just now
    b.clock.now += b.daemon.settings.queue_alert
    b.daemon.report_health(b.daemon.cycle())
    assert Reason.QUEUE_STUCK in sent[-1].failing
    assert b.mints() == []


def mark_upgrade(b: Box, started: float, state: str = "upgrading") -> None:
    b.paths.update.mkdir(exist_ok=True)
    text = f"STATE={state}\nFROM=1.0.0\nTO=1.1.0\nSTARTED={int(started)}\n"
    (b.paths.update / "marker").write_text(text + ("STEP=units\n" if state == "failed" else ""))


@pytest.mark.parametrize(
    ("age", "state", "fails", "said"),
    [
        (60, "upgrading", False, "under way for 60s"),
        (1800, "upgrading", False, "under way for 30min"),
        (1801, "upgrading", True, "failed: not minting"),
        (-1801, "upgrading", True, "failed: not minting"),  # the clock was set back
        (60, "failed", True, "failed at units: not minting"),
        (60, "nonsense", True, "failed: not minting"),
    ],
)
def test_an_upgrade_marker_stops_minting(box, caplog, age, state, fails, said):
    b = box()
    b.ready(1)
    b.queue()
    mark_upgrade(b, NOW - age, state)
    report = b.daemon.cycle()
    assert (b.mints(), report.minting, report.upgrade_failed) == ([], False, fails)
    (line,) = logged(caplog, logging.ERROR if fails else logging.WARNING)
    assert line.startswith("upgrade from 1.0.0 to 1.1.0 ") and said in line
    (b.paths.update / "marker").unlink()
    b.daemon.cycle()
    assert len(b.mints()) == 1


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read every file")
def test_a_marker_that_cannot_be_read_counts_as_failed(box):
    b = box()
    b.ready(1)
    b.queue()
    mark_upgrade(b, NOW)
    (b.paths.update / "marker").chmod(0)
    assert b.daemon.cycle().upgrade_failed
    assert b.mints() == []


def test_the_marker_outlives_a_restart_of_the_controller(box):
    b = box()
    b.ready(1)
    b.queue()
    mark_upgrade(b, NOW - 60, "failed")
    assert b.daemon.cycle().upgrade_failed
    b.daemon.close()
    b.daemon = Daemon(b.daemon.settings, b.client, b.paths, clock=b.clock, statvfs=b.statvfs)
    b.daemon.start()
    assert b.daemon.cycle().upgrade_failed
    assert b.mints() == []


def test_a_low_slot_filesystem_stops_minting_though_the_home_reads_free(box, caplog):
    # Under an XFS project quota a wiped home reports the quota's free space, not the disk's.
    b = box(slots=1)
    b.ready(1)
    b.queue()
    homes = str(b.paths.slots.homes)

    def statvfs(path):
        bavail = 50 if path == homes else 900  # filesystem 5% free, the home's quota 90%
        return SimpleNamespace(f_blocks=1000, f_bavail=bavail, f_files=1000, f_favail=500)

    b.daemon.statvfs = statvfs
    report = b.daemon.cycle()
    assert report.disk_low == [1]
    assert b.mints() == []
    assert not b.jit(1).exists()
    # The home's own 90% free would mislead: the line names the filesystem instead.
    assert "slot 1: slot filesystem low: not handed out" in caplog.text
    assert "90.0% space" not in caplog.text


def test_low_disk_stops_minting_and_is_reported(box, caplog):
    b = box(slots=1)
    b.ready(1)
    b.queue()
    b.free["bavail"] = 50  # 5% free, threshold 10%
    caplog.set_level(logging.INFO)
    report = b.daemon.cycle()
    assert report.disk_low == [1]
    assert b.mints() == []
    assert not b.jit(1).exists()
    (line,) = logged(caplog, logging.WARNING)
    assert line.startswith("slot 1: disk low (5.0% space")
    b.free["bavail"] = 500
    b.daemon.cycle()
    assert len(b.mints()) == 1


# --- unusable and quarantined slots ---------------------------------------


def test_an_unusable_slot_is_reported(box, caplog):
    b = box()
    b.ready(1)
    caplog.set_level(logging.INFO)
    assert b.daemon.cycle().count(SlotState.STARTING) == 1
    assert logged(caplog, logging.ERROR) == []
    b.clock.now += 601
    report = b.daemon.cycle()
    assert report.count(SlotState.UNUSABLE) == 1
    (line,) = logged(caplog, logging.ERROR)
    assert line == "slot 2: unusable, neither ready nor busy for 10min"


def test_a_quarantined_slot_is_logged_at_error_level_with_its_age(box, caplog):
    b = box()
    b.ready(1)
    marker = b.paths.slots.state_dir(2) / "quarantined"
    marker.write_text("")
    os.utime(marker, (NOW - 7200, NOW - 7200))
    b.queue(jobs=2)
    caplog.set_level(logging.INFO)
    report = b.daemon.cycle()
    assert report.count(SlotState.QUARANTINED) == 1
    assert (line := logged(caplog, logging.ERROR)) == [
        "slot 2: quarantined for 2h00min; it takes no runner until root clears it"
    ], line
    assert not b.jit(2).exists()
    b.clock.now += 60
    caplog.clear()
    b.daemon.cycle()
    assert logged(caplog, logging.ERROR) == [
        "slot 2: quarantined for 2h01min; it takes no runner until root clears it"
    ]


# --- GitHub trouble -------------------------------------------------------


def test_a_401_is_the_credential_rejected_state_not_a_crash(box, caplog):
    b = box()
    b.ready(1)
    b.queue()
    b.fake.route("POST", f"/app/installations/{INSTALL}/access_tokens", (401, {"message": "Bad"}))
    caplog.set_level(logging.INFO)
    first = b.daemon.cycle()
    second = b.daemon.cycle()
    assert first.github is second.github is GitHubState.CREDENTIAL_REJECTED
    assert b.daemon.github_state is GitHubState.CREDENTIAL_REJECTED
    assert b.mints() == []
    errors = [m for m in logged(caplog, logging.ERROR) if "rejected the credential" in m]
    assert len(errors) == 1  # reported when entered, not every cycle
    b.fake.route(
        "POST",
        f"/app/installations/{INSTALL}/access_tokens",
        (201, {"token": TOKEN, "expires_at": iso(NOW + 3600)}),
    )
    assert b.daemon.cycle().github is GitHubState.OK
    assert b.jit(1).exists()


@pytest.mark.parametrize("status", [500, 502, "drop"])
def test_a_5xx_or_network_failure_is_degraded(box, status):
    b = box()
    b.ready(1)
    b.queue()
    b.fake.route("GET", "/installation/repositories", (status, {"message": "oops"}))
    report = b.daemon.cycle()
    assert report.github is GitHubState.DEGRADED
    assert b.mints() == []
    assert b.daemon.next_delay(NOW) == b.daemon.settings.poll_interval


@pytest.mark.parametrize("status", [403, 404])
def test_a_suspended_or_uninstalled_app_is_credential_rejected(box, status):
    b = box()
    b.ready(1)
    assert b.daemon.cycle().github is GitHubState.OK
    b.queue()
    b.fake.route("GET", RUNNERS, (401, {"message": "Bad credentials"}))
    b.fake.route("POST", f"/app/installations/{INSTALL}/access_tokens", (status, {}))
    report = b.daemon.cycle()
    assert report.github is GitHubState.CREDENTIAL_REJECTED
    health = b.daemon.report_health(report)
    assert [r.value for r in health.failing] == ["credential-rejected"]


def test_a_broken_answer_is_degraded_and_the_loop_goes_on(box):
    b = box()
    b.ready(1)
    b.queue()
    b.fake.route("GET", RUNNERS, (200, b"<html>Unicorn!</html>"), (200, {"runners": []}))
    assert b.daemon.cycle().github is GitHubState.DEGRADED
    assert b.daemon.cycle().github is GitHubState.OK
    assert b.jit(1).exists()


# --- a refusal for one repository -----------------------------------------


def two_repos(b) -> None:
    """Serve REPO and REPO2, each with a queued job."""
    b.fake.route(
        "GET",
        "/installation/repositories",
        (200, {"repositories": [repo_json(REPO), repo_json(REPO2)]}),
    )
    b.fake.route("GET", f"/repos/{REPO2}", (200, repo_json(REPO2)))
    b.fake.route("GET", f"/repos/{REPO2}/actions/runners", (200, {"runners": []}))
    b.fake.route("POST", f"/repos/{REPO2}/actions/runners/generate-jitconfig", (201, minted))
    b.queue(REPO)
    b.queue(REPO2)


@pytest.mark.parametrize("status", [403, 404, 422])
@pytest.mark.parametrize("path", [RUNNERS, f"/repos/{REPO}/actions/runs"])
def test_a_refused_listing_does_not_stop_the_others(box, caplog, path, status):
    b = box(slots=1)
    b.ready(1)
    two_repos(b)
    b.fake.route("GET", path, (status, {"message": "no"}))
    report = b.daemon.cycle()
    assert report.github is GitHubState.OK
    assert [e.repo for e in report.handed] == [REPO2]
    assert b.mints() == []
    assert any(m.startswith(f"{REPO}: skipped") for m in logged(caplog, logging.ERROR))


@pytest.mark.parametrize("status", [403, 404, 422])
def test_a_refused_mint_does_not_stop_the_others(box, caplog, status):
    b = box()
    b.ready(1, 2)
    two_repos(b)
    b.fake.route("POST", MINT, (status, {"message": "no"}))
    report = b.daemon.cycle()
    assert report.github is GitHubState.OK
    assert [e.repo for e in report.handed] == [REPO2]
    assert any(f"GitHub refused {REPO}" in m for m in logged(caplog, logging.ERROR))


def test_a_refused_mint_gives_the_only_slot_to_the_next_repository(box):
    b = box(slots=1)
    b.ready(1)
    two_repos(b)
    b.fake.route("POST", MINT, (422, {"message": "no"}))
    assert b.daemon.cycle().handed == []
    assert [e.repo for e in b.daemon.cycle().handed] == [REPO2]


@pytest.mark.parametrize(
    "statuses, state",
    [
        ((403, 403), GitHubState.CREDENTIAL_REJECTED),  # the App lacks a permission
        ((403, 404), GitHubState.DEGRADED),
        ((404, 404), GitHubState.DEGRADED),
    ],
)
def test_a_refusal_for_every_repository_is_not_ok(box, statuses, state):
    b = box()
    b.ready(1)
    two_repos(b)
    for repo, status in zip((REPO, REPO2), statuses, strict=True):
        b.fake.route("GET", f"/repos/{repo}/actions/runners", (status, {"message": "no"}))
    assert b.daemon.cycle().github is state


def test_a_rebuild_keeps_the_saved_runner_of_a_refused_repository(box):
    b = box()
    b.ready(1)
    two_repos(b)
    b.queue(REPO2, jobs=0)
    b.daemon.cycle()
    (entry,) = b.daemon.ledger
    assert entry.repo == REPO
    b.fake.route("GET", RUNNERS, (403, {"message": "no"}))
    b.daemon.start()  # the controller restarts
    assert b.daemon.cycle().github is GitHubState.OK
    assert list(b.daemon.ledger) == [entry]


def test_rate_limited_waits_for_the_reset(box):
    b = box()
    b.fake.route(
        "GET",
        "/installation/repositories",
        (403, {"message": "rate"}, {"x-ratelimit-remaining": "0",
                                     "x-ratelimit-reset": str(int(NOW + 900))}),
    )  # fmt: skip
    report = b.daemon.cycle()
    assert report.github is GitHubState.RATE_LIMITED
    assert b.daemon.next_delay(NOW) == pytest.approx(900)


def test_a_refused_repository_gets_no_runner(box, caplog):
    b = box()
    b.ready(1)
    b.queue()
    b.fake.route("GET", f"/repos/{REPO}", (200, repo_json(REPO, private=False)))
    caplog.set_level(logging.INFO)
    report = b.daemon.cycle()
    assert report.github is GitHubState.OK
    assert b.mints() == [] and not b.jit(1).exists()
    assert any("refused, the repository is public" in m for m in logged(caplog, logging.ERROR))


# --- ledger upkeep and cleanup --------------------------------------------


def test_start_rebuilds_the_ledger_from_slot_files_and_github(box):
    b = box(max_slots_per_repo=2)
    b.jit(1).write_text("held")
    b.fake.route(
        "GET", RUNNERS, (200, {"runners": [runner_json(41, "runnerbox-box1-1-4", busy=True)]})
    )
    b.ready(2)
    b.queue()
    b.daemon.cycle()
    (entry, new) = list(b.daemon.ledger)
    assert (entry.name, entry.slot, entry.took_job) == ("runnerbox-box1-1-4", 1, True)
    assert new.name == "runnerbox-box1-2-5"  # the sequence runs above the rebuilt names


def test_a_reset_slot_drops_its_runner_from_the_ledger(box):
    b = box()
    b.ready(1)
    b.queue()
    b.daemon.cycle()
    assert len(b.daemon.ledger) == 1
    b.jit(1).unlink()  # the slot's reset ran
    b.fake.route("GET", f"/repos/{REPO}/actions/runs", (200, {"workflow_runs": []}))
    b.daemon.cycle()
    assert len(b.daemon.ledger) == 0
    assert list(load_ledger(b.paths.ledger)) == []


def test_a_runner_handed_out_late_in_a_slow_cycle_is_not_idle_yet(box):
    b = box(idle_timeout=300)
    b.ready(1)
    b.queue()

    def slow_mint(rec):
        b.clock.now += 400  # the cycle outlasts the idle timeout
        return minted(rec)

    b.fake.route("POST", MINT, (201, slow_mint))
    (entry,) = b.daemon.cycle().handed
    b.fake.route("GET", RUNNERS, (200, {"runners": [runner_json(entry.runner_id, entry.name)]}))
    b.clock.now += 30
    assert b.daemon.cycle().deleted == []
    b.clock.now += 300
    assert b.daemon.cycle().deleted == [entry.name]


def test_an_idle_runner_is_deleted_after_the_idle_timeout(box):
    b = box(idle_timeout=300)
    b.ready(1)
    b.queue()
    b.daemon.cycle()
    (entry,) = b.daemon.ledger
    b.fake.route("DELETE", f"{RUNNERS}/{entry.runner_id}", (204, None))
    b.fake.route("GET", RUNNERS, (200, {"runners": [runner_json(entry.runner_id, entry.name)]}))
    b.clock.now += 299
    b.daemon.cycle()
    assert b.deletes() == []
    b.clock.now += 1
    report = b.daemon.cycle()
    assert b.deletes() == [f"{RUNNERS}/{entry.runner_id}"]
    assert report.deleted == [entry.name]
    assert len(b.daemon.ledger) == 0


def test_a_runner_that_took_a_job_is_not_deleted_as_idle(box):
    b = box(idle_timeout=300)
    b.ready(1)
    b.queue()
    b.daemon.cycle()
    (entry,) = b.daemon.ledger
    b.fake.route(
        "GET", RUNNERS, (200, {"runners": [runner_json(entry.runner_id, entry.name, busy=True)]})
    )
    b.clock.now += 3600
    b.daemon.cycle()
    assert b.deletes() == []
    assert next(iter(b.daemon.ledger)).took_job


def test_offline_orphans_of_this_box_are_deleted_and_others_left_alone(box):
    b = box(idle_timeout=300)
    b.fake.route(
        "GET",
        RUNNERS,
        (200, {"runners": [
            runner_json(70, "runnerbox-box1-2-9", status="offline"),
            runner_json(71, "runnerbox-other-1-1", status="offline"),
            runner_json(72, "build-server", status="offline"),
        ]}),
    )  # fmt: skip
    b.fake.route("DELETE", f"{RUNNERS}/70", (204, None))
    b.daemon.cycle()
    b.clock.now += 300
    b.daemon.cycle()
    assert b.deletes() == [f"{RUNNERS}/70"]


def test_a_taken_runner_name_is_retried_above_the_registered_ones(box):
    b = box(slots=1)
    b.ready(1)
    b.queue()
    b.fake.route(
        "GET",
        RUNNERS,
        (200, {"runners": []}),
        (200, {"runners": [runner_json(80, "runnerbox-box1-1-1", status="offline")]}),
    )
    b.fake.route("POST", MINT, (409, {"message": "Already exists"}), (201, minted))
    report = b.daemon.cycle()
    assert [m.body["name"] for m in b.mints()] == ["runnerbox-box1-1-1", "runnerbox-box1-1-2"]
    assert [e.name for e in report.handed] == ["runnerbox-box1-1-2"]


# --- systemd: notify, watchdog, reload ------------------------------------


@pytest.fixture
def notify_socket():
    name = f"@runnerbox-test-{uuid.uuid4().hex}"
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    sock.bind("\0" + name[1:])
    sock.settimeout(2)
    yield name, sock
    sock.close()


def received(sock) -> list[str]:
    out = []
    sock.setblocking(False)
    while True:
        try:
            out.append(sock.recv(4096).decode())
        except BlockingIOError:
            return out


def test_ready_and_watchdog_messages_are_sent(box, notify_socket):
    name, sock = notify_socket
    b = box()
    b.daemon.notifier = Notifier(address=name, watchdog_interval=2.0)
    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 3:
            b.daemon.request_stop()

    b.daemon.sleep = sleep
    assert b.daemon.run(install_signals=False) == 0
    messages = received(sock)
    assert messages[0].startswith("READY=1")
    after_cycle = messages[1]
    assert after_cycle.startswith("WATCHDOG=1\nSTATUS=cycle: github=ok")
    assert messages[2:] == ["WATCHDOG=1"] * 3 + ["STOPPING=1"]  # pinged while waiting
    assert sleeps == [1.0, 1.0, 1.0]


class WatchdogTimes(Notifier):
    """Notes when each watchdog ping was sent, on the simulated clock."""

    def __init__(self, clock) -> None:
        super().__init__(address="")
        self.clock = clock
        self.pings = [clock()]

    def watchdog(self, status: str = "") -> bool:
        self.pings.append(self.clock())
        return True


@pytest.mark.parametrize("slow", ["fourth-try", "retry-after"])
def test_a_slow_github_does_not_starve_the_watchdog(box, key, slow):
    """Every request is slow; the cycle outlasts WatchdogSec, the pings do not."""
    b = box()
    b.ready(1)
    notifier = b.daemon.notifier = WatchdogTimes(b.clock)
    tries = {}

    def passes(seconds):
        b.clock.now += seconds

    client = gh.GitHubClient(
        "12345", key, OWNER, api_url=b.client.api_url, clock=b.clock, sleep=passes,
        keep_alive=notifier.watchdog,
    )  # fmt: skip
    real = client._once

    def slow_once(method, url, data, hdrs):
        tries[method, url] = attempt = tries.get((method, url), 0) + 1
        if slow == "retry-after" and attempt == 1:
            return gh._Response(429, {"retry-after": "60"}, b""), ""
        if slow == "fourth-try" and attempt <= gh.RETRIES:
            passes(client.timeout)
            return None, "network failure (TimeoutError)"
        return real(method, url, data, hdrs)

    client._once = slow_once
    b.daemon.client = client
    b.daemon.sleep = lambda seconds: b.daemon.request_stop()
    assert b.daemon.run(install_signals=False) == 0

    unit = {k: v for s, k, v in unit_lines() if s == "Service"}
    limit = dm.parse_duration("WatchdogSec", unit["WatchdogSec"], 0)
    pings = notifier.pings
    assert pings[-1] - pings[0] > limit  # without the pings systemd would kill it
    assert max(b - a for a, b in zip(pings, pings[1:], strict=False)) <= limit / 2
    assert b.daemon.last_report.github is GitHubState.OK
    assert b.paths.status.exists()


def test_main_gives_the_first_and_the_reloaded_client_the_watchdog(tmp_path, key, monkeypatch):
    conf = box_env(tmp_path, key)
    monkeypatch.setattr(dm, "setup_logging", lambda: None)
    seen = []

    def run(daemon):
        first = daemon.client
        assert daemon.reload() is True
        assert daemon.client is not first
        seen.extend(c._keep_alive == daemon.notifier.watchdog for c in (first, daemon.client))
        return 0

    monkeypatch.setattr(Daemon, "run", run)
    assert dm.main(["--config", str(conf)]) == 0
    assert seen == [True, True]


def test_notifier_reads_the_systemd_environment(monkeypatch):
    monkeypatch.setenv("NOTIFY_SOCKET", "@x")
    monkeypatch.setenv("WATCHDOG_USEC", "300000000")
    monkeypatch.setenv("WATCHDOG_PID", str(os.getpid()))
    n = Notifier()
    assert (n.address, n.watchdog_interval) == ("@x", 300.0)
    monkeypatch.setenv("WATCHDOG_PID", "1")
    assert Notifier().watchdog_interval is None
    monkeypatch.delenv("NOTIFY_SOCKET")
    assert Notifier().send("READY=1") is False  # outside systemd: nothing to do


def test_sighup_reloads_the_config_and_key(box, notify_socket):
    name, sock = notify_socket
    b = box()
    b.daemon.notifier = Notifier(address=name)
    new_settings = Settings(box="box1", labels=("linux", "gpu"), slots=2)
    new_client = object()
    b.daemon.reload_fn = lambda: (new_settings, new_client)
    b.daemon.request_reload()
    assert b.daemon.reload() is True
    assert b.daemon.settings is new_settings and b.daemon.client is new_client
    messages = received(sock)
    assert messages[0].startswith("RELOADING=1\nMONOTONIC_USEC=")
    assert messages[1] == "READY=1"


def test_a_failed_reload_keeps_the_running_config(box, caplog):
    b = box()
    old = b.daemon.settings

    def bad():
        raise ConfigError("box.env", 3, "syntax", "expected KEY=VALUE")

    b.daemon.reload_fn = bad
    assert b.daemon.reload() is False
    assert b.daemon.settings is old
    assert any("reload failed" in m for m in logged(caplog, logging.ERROR))


def box_env(tmp_path, key: str) -> Path:
    key_file = tmp_path / "app-key.pem"
    key_file.write_text(key)
    path = tmp_path / "box.env"
    path.write_text(
        f"GITHUB_APP_ID=1\nGITHUB_APP_KEY_FILE={key_file}\nGITHUB_OWNER={OWNER}\nSLOTS=2\n"
    )
    return path


def test_a_reload_with_a_damaged_key_keeps_the_working_client(box, tmp_path, key, caplog):
    b = box()
    conf = box_env(tmp_path, key)
    b.daemon.reload_fn = lambda: dm.load(conf)
    (tmp_path / "app-key.pem").write_text(key[: len(key) // 2])
    assert b.daemon.reload() is False
    assert b.daemon.client is b.client
    assert any("not an RSA private key" in m for m in logged(caplog, logging.ERROR))
    assert b.daemon.cycle().github is GitHubState.OK
    (tmp_path / "app-key.pem").write_text(key)
    assert b.daemon.reload() is True


def test_a_signal_during_the_wait_ends_it(box):
    b = box()
    calls = []

    def sleep(seconds):
        calls.append(seconds)
        b.daemon.request_reload()

    b.daemon.sleep = sleep
    b.daemon.wait(30)
    assert calls == [1.0]


# --- settings, entry point, unit file -------------------------------------


def test_settings_from_the_sample_config():
    from runnerbox import config

    s = Settings.from_config(config.load(SAMPLE), box="box1")
    assert s.slots == 2 and s.max_slots_per_repo == 1 and s.cap == 1
    assert s.idle_timeout == 1800 and s.poll_interval == 15
    assert s.fs_min_free == 10 and s.fs_min_inodes == 10
    assert s.labels == ("self-hosted", "linux", "x64", "runnerbox")


def test_settings_defaults_and_errors():
    base = {"GITHUB_APP_ID": "1", "GITHUB_APP_KEY_FILE": "/k", "GITHUB_OWNER": "o", "SLOTS": "3"}
    s = Settings.from_config(base, box="b")
    assert (s.idle_timeout, s.poll_interval, s.max_slots_per_repo, s.cap) == (300, 30, None, 2)
    for bad in ({"SLOTS": ""}, {"SLOTS": "0"}, {"IDLE_TIMEOUT": "5 weeks"}, {"GITHUB_OWNER": ""}):
        with pytest.raises(ConfigError):
            Settings.from_config({**base, **bad}, box="b")


@pytest.mark.parametrize(
    ("raw", "seconds"), [("300", 300), ("300s", 300), ("5min", 300), ("5m", 300), ("1h", 3600)]
)
def test_parse_duration(raw, seconds):
    assert dm.parse_duration("IDLE_TIMEOUT", raw, 1) == seconds


@pytest.mark.parametrize(
    ("host", "name"),
    [("runner-01.lan.example", "runner-01"), ("Box_A", "box-a"), ("---", "box")],
)
def test_box_name_from_the_host_name(host, name):
    assert dm.box_name(host) == name


def test_main_exits_2_on_a_bad_config(tmp_path, capsys):
    bad = tmp_path / "box.env"
    bad.write_text("SLOTS=two words\n")
    assert dm.main(["--config", str(bad)]) == 2
    assert "config error" in capsys.readouterr().err
    assert dm.main(["--config", str(tmp_path / "missing.env")]) == 2


def test_main_exits_2_on_a_damaged_key(tmp_path, capsys):
    conf = box_env(tmp_path, "not a key\n")
    assert dm.main(["--config", str(conf), "--once"]) == 2
    assert "not an RSA private key" in capsys.readouterr().err


def test_journal_formatter_marks_the_level():
    fmt = dm.JournalFormatter("%(message)s")
    rec = logging.LogRecord("x", logging.ERROR, __file__, 1, "slot 2: quarantined", None, None)
    assert fmt.format(rec) == "<3>slot 2: quarantined"


def unit_lines() -> list[tuple[str, str, str]]:
    section, out = "", []
    for line in UNIT.read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            assert line.endswith("]"), line
            section = line[1:-1]
            continue
        key, sep, value = line.partition("=")
        assert sep and key and key == key.strip(), f"bad line: {line!r}"
        out.append((section, key, value))
    return out


def test_unit_file_syntax():
    lines = unit_lines()
    assert {s for s, _, _ in lines} == {"Unit", "Service", "Install"}
    svc = {k: v for s, k, v in lines if s == "Service"}
    assert svc["Type"] == "notify"
    assert svc["Restart"] == "on-failure"
    assert svc["User"] == "runnerbox"
    assert svc["ExecStart"].startswith("/usr/local/bin/runnerbox daemon")
    assert svc["ExecReload"] == "/bin/kill -HUP $MAINPID"
    assert svc["WatchdogSec"] and svc["RestartPreventExitStatus"] == "2"
    assert set(svc["ReadWritePaths"].split()) == {"/var/lib/runnerbox", "/run/runnerbox"}
    unit = {k: v for s, k, v in lines if s == "Unit"}
    assert unit["StartLimitIntervalSec"] and unit["StartLimitBurst"]


@pytest.mark.skipif(shutil.which("systemd-analyze") is None, reason="systemd-analyze missing")
def test_unit_file_passes_systemd_analyze_verify(tmp_path):
    # The installed command does not exist on a build host; verify checks it.
    text = UNIT.read_text().replace("/usr/local/bin/runnerbox", shutil.which("true"))
    copy = tmp_path / UNIT.name
    copy.write_text(text)
    proc = subprocess.run(
        ["systemd-analyze", "verify", "--man=no", str(copy)],
        capture_output=True,
        text=True,
        check=False,
    )
    ours = [line for line in (proc.stdout + proc.stderr).splitlines() if UNIT.name in line]
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert ours == []


def test_cycle_report_is_json_friendly(box):
    b = box()
    report = b.daemon.cycle()
    assert json.dumps({"github": report.github.value, "summary": report.summary()})


# --- asking several repositories at once ------------------------------------


def test_repositories_are_asked_four_at_a_time_and_answered_in_order(box):
    together = threading.Barrier(4)

    def ask(repo):
        together.wait(timeout=5)  # breaks unless four are in flight at once
        return [repo]

    repos = [f"acme/{n}" for n in range(8)]
    answers = box().daemon._ask_each(repos, ask)
    assert list(answers) == repos
    assert [answers[r] for r in repos] == [[r] for r in repos]


def test_a_rate_limit_stops_the_repositories_not_yet_asked(box):
    asked = []

    def ask(repo):
        asked.append(repo)
        if repo == "acme/0":
            raise gh.RateLimited("limited", None)
        time.sleep(0.2)
        return []

    with pytest.raises(gh.RateLimited):
        box().daemon._ask_each([f"acme/{n}" for n in range(20)], ask)
    seen = len(asked)
    assert seen <= 8
    time.sleep(0.5)
    assert len(asked) == seen  # nothing still running after it returns
