"""The metrics page: format, injection guard, job times and listener (stage S17)."""

from __future__ import annotations

import dataclasses
import http.client
import logging
import re
import socket
from types import SimpleNamespace

import pytest

from runnerbox import config, metrics
from runnerbox.config import ConfigError
from runnerbox.daemon import Settings
from runnerbox.github import ApiError, Degraded, Job, JobRun, RateLimit
from test_daemon import JIT, NOW, REPO, SAMPLE, TOKEN, iso, runner_json
from test_health import DEPRECATIONS, VERSION, beat, dates, make, pem  # noqa: F401
from test_heartbeat import PING_ID

RUNNER = "runnerbox-box1-1-1"
BRANCH = "feature/steal-the-dashboard"
HOSTILE = [
    'x"} 1\nrunnerbox_slot_state{slot="1',
    "line one\nline two\r\n# TYPE evil counter",
    'quote " backslash \\ brace } comma , equals =',
    "\\",
    'a"',
    "l" * 10_000,
    "\u202eevil\u0000\x1b[31m \u2028 \U0001f600",
    "",
    "   ",
    "{__name__=~'.+'}",
]

# --- a strict parser of the Prometheus text format 0.0.4 ------------------

_NAME = r"[a-zA-Z_:][a-zA-Z0-9_:]*"
_LABEL = r'[a-zA-Z_][a-zA-Z0-9_]*="(?:[^"\\\n]|\\\\|\\"|\\n)*"'
_SAMPLE = re.compile(rf"({_NAME})(?:\{{({_LABEL}(?:,{_LABEL})*)\}})? (-?[0-9.]+(?:e[+-]?[0-9]+)?)")
_KINDS = {"counter", "gauge", "summary"}


def parse(text: str) -> dict[tuple[str, tuple], float]:
    """Every sample by name and labels; AssertionError on anything malformed."""
    assert text.endswith("\n")
    samples, seen, name, kind = {}, set(), None, None
    lines = text.split("\n")[:-1]
    for i, line in enumerate(lines):
        if match := re.fullmatch(rf"# HELP ({_NAME}) [^\n]+", line):
            name = match[1]
            assert name not in seen, f"family {name} appears twice"
            seen.add(name)
            assert lines[i + 1].startswith(f"# TYPE {name} ")
        elif match := re.fullmatch(rf"# TYPE ({_NAME}) (\w+)", line):
            assert match[1] == name and match[2] in _KINDS
            kind = match[2]
        else:
            match = _SAMPLE.fullmatch(line)
            assert match, f"malformed line {line!r}"
            allowed = {f"{name}_sum", f"{name}_count"} if kind == "summary" else {name}
            assert match[1] in allowed
            assert kind != "counter" or name.endswith("_total")
            labels = tuple(re.findall(r'(\w+)="((?:[^"\\]|\\.)*)"', match[2] or ""))
            assert len({key for key, _ in labels}) == len(labels)
            assert (match[1], labels) not in samples, f"duplicate sample {line!r}"
            samples[match[1], labels] = float(match[3])
    return samples


def value(samples, name: str, **labels) -> float:
    return samples[name, tuple(labels.items())]


@pytest.mark.parametrize(
    "bad",
    ['a{b="c"d"} 1\n', "# HELP a x\n# TYPE a gauge\na{b='c'} 1\n", "# HELP a x\n# TYPE a gauge\na"],
)
def test_the_parser_refuses_bad_text(bad):
    with pytest.raises(AssertionError):
        parse(bad)


# --- a box with a page ----------------------------------------------------


@pytest.fixture
def page(make, tmp_path):  # noqa: F811
    """Builds a box that serves its page on a free loopback port."""
    built = []

    def build(**settings):
        b = make(metrics_listen=("127.0.0.1", 0), **settings)
        b.daemon.metrics = metrics.MetricsServer(tmp_path / "cgroup")
        built.append(b)
        return b

    yield build
    for b in built:
        b.daemon.metrics.stop()


def turn(b) -> None:
    """One cycle and its reports, as the service loop does them."""
    report = b.daemon.cycle()
    b.daemon.report_metrics(report, b.daemon.report_health(report))


def fetch(b, path: str = "/metrics", method: str = "GET"):
    conn = http.client.HTTPConnection(*b.daemon.metrics.bound, timeout=5)
    try:
        conn.request(method, path)
        response = conn.getresponse()
        return response.status, response.read().decode(), dict(response.getheaders())
    finally:
        conn.close()


def scrape(b) -> dict:
    status, text, headers = fetch(b)
    assert status == 200
    assert headers["Content-Type"] == "text/plain; version=0.0.4; charset=utf-8"
    return parse(text)


def queue_jobs(b, *names: str) -> None:
    jobs = [
        {"id": n, "status": "queued", "name": name, "labels": ["linux"], "head_branch": BRANCH}
        for n, name in enumerate(names, 1)
    ]
    b.queue()
    b.fake.route("GET", f"/repos/{REPO}/actions/runs/9/jobs", (200, {"jobs": jobs}))


def job_answer(b, number: int, *, runner=RUNNER, started=None, completed=None) -> None:
    b.fake.route(
        "GET",
        f"/repos/{REPO}/actions/jobs/{number}",
        (200, {
            "id": number, "name": "ignored", "head_branch": BRANCH, "runner_name": runner,
            "created_at": iso(NOW), "started_at": started and iso(NOW + started),
            "completed_at": completed and iso(NOW + completed),
        }),
    )  # fmt: skip


def job_labels(job: str) -> dict:
    return {**metrics.repo_labels(REPO), metrics.JOB_LABEL: job}


# --- what the page shows --------------------------------------------------


def test_the_page_shows_the_box(page, tmp_path):
    b = page()
    b.ready(1)
    b.fake.route("GET", DEPRECATIONS, dates(runtime_in_days=30))
    b.daemon.client.rate_limit = RateLimit(5000, 4321, NOW + 600)
    group = tmp_path / "cgroup" / r"system-runnerbox\x2dslot.slice" / "runnerbox-slot@1.service"
    group.mkdir(parents=True)
    (group / "cpu.stat").write_text("usage_usec 2500000\nuser_usec 1\n")
    (group / "memory.current").write_text("1048576\n")
    turn(b)
    s = scrape(b)
    assert value(s, "runnerbox_last_poll_timestamp_seconds") == NOW
    assert value(s, "runnerbox_github_state", state="ok") == 1
    assert value(s, "runnerbox_github_state", state="degraded") == 0
    assert value(s, "runnerbox_slot_state", slot="1", state="free") == 1
    assert value(s, "runnerbox_slot_state", slot="2", state="free") == 0
    assert value(s, metrics.WORKER_COUNT, **{metrics.WORKER_STATE: "available"}) == 1
    assert value(s, metrics.WORKER_COUNT, **{metrics.WORKER_STATE: "offline"}) == 1
    assert value(s, "runnerbox_jobs_queued", **metrics.repo_labels(REPO)) == 0
    assert value(s, "runnerbox_slot_cpu_seconds_total", slot="1") == 2.5
    assert value(s, "runnerbox_slot_memory_bytes", slot="1") == 1048576
    assert ("runnerbox_slot_memory_bytes", (("slot", "2"),)) not in s
    assert value(s, "runnerbox_github_rate_limit") == 5000
    assert value(s, "runnerbox_github_rate_limit_remaining") == 4321
    assert value(s, "runnerbox_heartbeat_last_ping_delivered") == 1
    assert value(s, "runnerbox_heartbeat_last_ping_timestamp_seconds") == NOW
    assert value(s, "runnerbox_health_failing", reason="disk-low") == 0
    assert value(s, "runnerbox_runner_info", version=VERSION) == 1
    cutoff = "runnerbox_runner_deprecation_timestamp_seconds"
    assert value(s, cutoff, kind="runtime") == NOW + 30 * 86400
    assert (cutoff, (("kind", "registration"),)) not in s


def waiting(b) -> float:
    return value(scrape(b), "runnerbox_jobs_queued", **metrics.repo_labels(REPO))


def test_a_job_handed_a_slot_this_cycle_is_not_waiting(page):
    b = page(max_slots_per_repo=2)
    b.ready(1, 2)
    b.queue(jobs=3)
    report = b.daemon.cycle()
    b.daemon.report_metrics(report, b.daemon.report_health(report))
    assert len(report.handed) == 2
    assert waiting(b) == 1  # no slot can take the third
    assert report.queued == {REPO: 3}  # the health check ages all three


def test_a_job_handed_a_slot_in_an_earlier_cycle_is_not_waiting(page):
    b = page()
    b.ready(1)
    b.queue()
    turn(b)
    turn(b)  # GitHub keeps the job queued until the runner takes it
    assert len(b.mints()) == 1
    assert waiting(b) == 0


def test_a_runner_that_took_a_job_covers_no_queued_one(page):
    b = page(slots=1)
    b.ready(1)
    b.queue()
    turn(b)
    (entry,) = b.daemon.ledger
    busy = runner_json(entry.runner_id, entry.name, busy=True)
    b.fake.route("GET", f"/repos/{REPO}/actions/runners", (200, {"runners": [busy]}))
    turn(b)
    assert waiting(b) == 1


def test_a_runner_in_a_quarantined_slot_covers_no_queued_job(page):
    b = page(slots=1)
    b.ready(1)
    b.queue()
    turn(b)
    (b.paths.slots.state_dir(1) / "quarantined").write_text("")
    turn(b)
    assert waiting(b) == 1


def test_slot_usage_is_read_at_the_request(page, tmp_path):
    b = page()
    turn(b)
    group = tmp_path / "cgroup" / "runnerbox-slot@2.service"
    group.mkdir(parents=True)
    (group / "cpu.stat").write_text("usage_usec 1000000\n")
    (group / "memory.current").write_text("7\n")
    assert value(scrape(b), "runnerbox_slot_cpu_seconds_total", slot="2") == 1


def test_the_page_survives_a_github_outage(page):
    b = page()
    b.ready(1, 2)
    b.fake.route("GET", "/installation/repositories", (502, {}))
    turn(b)
    s = scrape(b)
    assert value(s, "runnerbox_github_state", state="degraded") == 1
    assert not [name for name, _ in s if name.startswith("runnerbox_jobs_queued")]


def test_it_holds_no_secret(page, pem):  # noqa: F811
    b = page()
    b.ready(1)
    b.queue()
    turn(b)
    assert b.jit(1).read_text() == JIT  # a hand-off happened, so there was a secret to leak
    _, text, headers = fetch(b)
    body = [line for line in pem.splitlines() if not line.startswith("-----")]
    for secret in (TOKEN, JIT[:24], PING_ID, *body):
        assert secret not in text + str(headers)


# --- job times ------------------------------------------------------------


def test_queue_time_and_duration_of_a_job_this_box_ran(page):
    b = page()
    b.ready(1)
    queue_jobs(b, "build (3.12, linux)")
    turn(b)
    assert b.jit(1).exists()

    b.queue(jobs=0)
    job_answer(b, 1, started=40)
    turn(b)
    labels = job_labels("build (3.12, linux)")
    s = scrape(b)
    assert value(s, "runnerbox_job_queue_seconds_sum", **labels) == 40
    assert value(s, "runnerbox_job_queue_seconds_count", **labels) == 1
    assert value(s, "runnerbox_job_duration_seconds_count", **labels) == 0

    job_answer(b, 1, started=40, completed=100)
    turn(b)  # the slot still holds the runner: no lookup is spent
    assert len(b.fake.calls("GET", f"/repos/{REPO}/actions/jobs/1")) == 1
    b.jit(1).unlink()  # the slot's reset
    turn(b)
    turn(b)
    s = scrape(b)
    assert value(s, "runnerbox_job_duration_seconds_sum", **labels) == 60
    assert value(s, "runnerbox_job_duration_seconds_count", **labels) == 1
    assert value(s, "runnerbox_job_queue_seconds_count", **labels) == 1
    assert len(b.fake.calls("GET", f"/repos/{REPO}/actions/jobs/1")) == 2


def test_a_busy_one_slot_box_records_every_duration(page):
    b = page(slots=1)
    b.ready(1)
    jobs = {n: f"job{n}" for n in (1, 2, 3)}

    def queued(numbers) -> None:
        b.queue()
        listed = [
            {"id": n, "status": "queued", "name": jobs[n], "labels": ["linux"]} for n in numbers
        ]
        b.fake.route("GET", f"/repos/{REPO}/actions/runs/9/jobs", (200, {"jobs": listed}))

    queued([1, 2, 3])
    turn(b)
    for n in jobs:
        runner = b.mints()[-1].body["name"]
        queued([m for m in jobs if m > n])
        job_answer(b, n, runner=runner, started=10)
        turn(b)  # job n runs, and the page learns which runner took it
        job_answer(b, n, runner=runner, started=10, completed=10 + n * 60)
        b.jit(1).unlink()  # the slot's reset; the next job gets it in the same cycle
        turn(b)
        turn(b)  # the slot is busy again, and job n still gets its duration
        s = scrape(b)
        assert value(s, "runnerbox_job_duration_seconds_count", **job_labels(jobs[n])) == 1
        assert value(s, "runnerbox_job_duration_seconds_sum", **job_labels(jobs[n])) == n * 60
    names = [mint.body["name"] for mint in b.mints()]
    assert names == [f"runnerbox-box1-1-{n}" for n in jobs]


class Client:
    """Answers ``job_run`` from a table and counts the lookups."""

    def __init__(self, answer, rate=None) -> None:
        self.answer, self.rate_limit, self.asked = answer, rate or RateLimit(), []

    def job_run(self, repo, job_id):
        self.asked.append(job_id)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


DONE = JobRun(RUNNER, NOW, NOW + 5, NOW + 15)


def jobs_of(names, repo: str = REPO):
    return [Job(repo, 9, n, name, ()) for n, name in enumerate(names, 1)]


def run_all(names, client=None, cycles: int = 1, repo: str = REPO, served=(REPO,)):
    """Queue the jobs, then let them leave the queue; the tracker and client."""
    times, client = metrics.JobTimes(), client or Client(DONE)
    times.observe(client, jobs_of(names, repo), served, (), "box1")
    for _ in range(cycles):
        times.observe(client, [], served, (), "box1")
    return times, client


@pytest.mark.parametrize(
    "answer",
    [
        JobRun("GitHub Actions 7", NOW, NOW + 5, NOW + 15),
        JobRun("runnerbox-other-1-1", NOW, NOW + 5, NOW + 15),
        JobRun("", NOW, NOW, NOW + 15),
        ApiError("gone", 404),
    ],
    ids=["hosted", "other-box", "cancelled-in-queue", "deleted"],
)
def test_a_job_this_box_did_not_run_is_not_counted(answer):
    times, client = run_all(["build"], Client(answer), cycles=3)
    assert times.series == {}
    assert client.asked == [1]


def test_lookups_are_few_per_cycle_and_stop_on_trouble():
    names = [f"job{n}" for n in range(20)]
    assert len(run_all(names)[1].asked) == metrics.LOOKUPS_PER_CYCLE
    assert len(run_all(names, Client(Degraded("down")))[1].asked) == 1
    low = Client(DONE, RateLimit(5000, 900, NOW))
    assert run_all(names, low, cycles=3)[1].asked == []


def test_a_job_without_news_is_given_up():
    times, client = run_all(["build"], Client(JobRun("", NOW, None, None)), cycles=40)
    assert len(client.asked) == metrics.MAX_ATTEMPTS
    assert times.series == {}


def test_a_drained_box_does_not_take_its_queue_for_started_jobs():
    times, client = metrics.JobTimes(), Client(DONE)
    times.observe(client, jobs_of(["build"]), [REPO], (), "box1")
    times.observe(client, None, [REPO], (), "box1")
    assert client.asked == []


# --- the injection guard --------------------------------------------------


def render(times, served, queued=None) -> str:
    return metrics.render(
        polled_at=NOW, github="ok", github_states=["ok"], slots=[], queued=queued, served=served,
        times=times, rate=RateLimit(), health=SimpleNamespace(failing=()), ping=None,
        version=None, dates=None,
    )  # fmt: skip


@pytest.mark.parametrize("name", HOSTILE, ids=range(len(HOSTILE)))
def test_a_hostile_job_name_becomes_a_plain_label(name):
    label = metrics.job_label(name)
    assert re.fullmatch(r"[A-Za-z0-9 ._,/()-]{1,64}", label)
    times, _ = run_all([name])
    samples = parse(render(times, [REPO]))
    assert value(samples, "runnerbox_job_duration_seconds_count", **job_labels(label)) == 1
    assert label == name or name == "" or name not in render(times, [REPO])


def test_hostile_job_names_through_the_whole_box(page):
    b = page()
    queue_jobs(b, *HOSTILE)
    turn(b)
    b.queue(jobs=0)
    for number in range(1, len(HOSTILE) + 1):
        job_answer(b, number, started=1, completed=2)
    for _ in range(3):
        turn(b)
    _, text, _ = fetch(b)
    samples = parse(text)
    ran = sum(v for (n, _), v in samples.items() if n == "runnerbox_job_duration_seconds_count")
    assert ran == len(HOSTILE)
    assert BRANCH not in text and "steal" not in text
    assert "evil counter" not in [line.removeprefix("# TYPE ") for line in text.splitlines()]


@pytest.mark.parametrize("repo", [*HOSTILE, "acme/other", 'acme/x"} 1', "acme/a/b", "acme"])
def test_only_a_served_well_formed_repository_becomes_a_label(repo):
    assert metrics.repo_label(repo, [REPO]) is None
    if repo != "acme/other":  # even when it is on the served list
        assert metrics.repo_label(repo, [repo]) is None
    times, client = run_all(["build"], repo=repo)
    assert (times.series, client.asked) == ({}, [])
    text = render(times, [REPO], {repo: 3})
    assert parse(text)
    assert [k for k in parse(text) if k[0] == "runnerbox_jobs_queued"] == [
        ("runnerbox_jobs_queued", tuple(metrics.repo_labels(REPO).items()))
    ]


def test_a_repository_no_longer_served_leaves_the_page():
    times, client = run_all(["build"])
    assert len(times.series) == 1
    times.observe(client, [], ["acme/other"], (), "box1")
    assert times.series == {}


def test_a_flood_of_job_names_shares_one_label():
    times, _ = run_all([f"job{n}" for n in range(200)], cycles=50)
    assert len(times.series) == metrics.MAX_JOBS_PER_REPO + 1
    assert times.series[REPO, metrics.OTHER].duration.count == 200 - metrics.MAX_JOBS_PER_REPO


def test_label_values_are_escaped():
    assert metrics.escape('a\\b"c\nd') == r"a\\b\"c\nd"


# --- the listener ---------------------------------------------------------


def test_it_serves_the_page_and_nothing_else(page):
    b = page()
    b.daemon.metrics.apply(("127.0.0.1", 0))
    assert fetch(b)[0] == 503  # nothing polled yet
    turn(b)
    assert b.daemon.metrics.bound[0] == "127.0.0.1"
    assert fetch(b)[0] == 200
    for path in ("/", "/metrics/", "/metrics/../status.json", "/metrics?x=1", "/etc/passwd"):
        assert fetch(b, path)[:2] == (404, "not found\n")
    assert fetch(b, method="POST")[0] == 501
    assert "Python" not in fetch(b)[2]["Server"]


def test_the_daemon_serves_the_page_while_it_runs_and_stops_it(page):
    b = page()
    seen = []

    def scrape_then_stop(_seconds):
        seen.append(b.daemon.metrics.bound)
        assert value(scrape(b), "runnerbox_last_poll_timestamp_seconds") == NOW
        b.daemon.request_stop()

    b.daemon.sleep = scrape_then_stop
    assert b.daemon.run(install_signals=False) == 0
    assert b.daemon.metrics.bound is None
    with pytest.raises(ConnectionRefusedError):
        socket.create_connection(seen[0], timeout=2)


def test_without_an_address_nothing_listens_and_no_job_is_looked_up(make):  # noqa: F811
    b = make()
    b.queue()
    seen = []
    b.daemon.sleep = lambda _s: (seen.append(b.daemon.metrics.bound), b.daemon.request_stop())
    assert b.daemon.run(install_signals=False) == 0
    assert seen == [None]
    assert not [r for r in b.fake.requests if "/actions/jobs/" in r.path]


def test_a_reload_can_turn_the_page_off(page):
    b = page()
    turn(b)
    assert b.daemon.metrics.bound
    b.daemon.settings = dataclasses.replace(b.daemon.settings, metrics_listen=None)
    turn(b)
    assert b.daemon.metrics.bound is None


def test_an_address_in_use_is_logged_and_tried_again(page, caplog):
    b = page()
    with socket.create_server(("127.0.0.1", 0)) as taken:
        address = taken.getsockname()
        b.daemon.settings = dataclasses.replace(b.daemon.settings, metrics_listen=address)
        turn(b)
        assert "metrics page: cannot listen" in caplog.text
        assert b.daemon.metrics.bound is None
    turn(b)
    assert b.daemon.metrics.bound == address


def test_the_listen_address_comes_from_the_config():
    values = config.load(SAMPLE)
    assert Settings.from_config(values, box="b").metrics_listen == ("192.0.2.10", 9101)
    values["METRICS_LISTEN"] = ""
    assert Settings.from_config(values, box="b").metrics_listen is None


@pytest.mark.parametrize(
    "bad", ["9101", ":9101", "0.0.0.0:9101", "box:9101", "192.0.2.10", "192.0.2.10:0",
            "192.0.2.10:65536", "192.0.2.10:x", "[::]:9101"],
)  # fmt: skip
def test_an_unusable_listen_address_is_a_config_error(bad):
    values = {**config.load(SAMPLE), "METRICS_LISTEN": bad}
    with pytest.raises(ConfigError, match="METRICS_LISTEN"):
        Settings.from_config(values, box="b")


def test_a_failed_lookup_is_logged_without_harm(caplog):
    caplog.set_level(logging.WARNING)
    times, client = run_all(["build"], Client(Degraded("GitHub is down")))
    client.answer = DONE
    times.observe(client, [], [REPO], (), "box1")
    assert "lookup failed" in caplog.text
    assert times.series[REPO, "build"].duration.count == 1
