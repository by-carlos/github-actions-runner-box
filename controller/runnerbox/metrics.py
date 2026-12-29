"""The controller's metrics page: Prometheus text format, pull only (design D15).

Three parts, wired together by the daemon:

* ``JobTimes`` learns each job's queue time and duration. A job that leaves
  the queue is looked up once to see whether one of this box's runners took
  it, and once more after that runner's slot was reset. Lookups are few per
  cycle and stop while the API quota is low, so a flood of jobs cannot spend
  the quota the hand-off needs. Times are kept since the controller started; a
  job that was never seen queued is not counted.
* ``render`` turns what a cycle saw into the page.
* ``MetricsServer`` serves the last page on the one configured address. Only
  the slots' CPU and memory are read when the page is asked for. The server
  thread holds finished text: no client, no settings, no key.

Injection guard: whoever pushes to a repository writes its job names. A label
is either a repository the box serves right now, a job name cut to a fixed set
of characters and ``JOB_LABEL_MAX`` length, or a value from this code's own
fixed sets. Beyond ``MAX_JOBS_PER_REPO`` names a repository's jobs share the
label ``other``, so pushes cannot grow the page without limit. Branch names
and commit text are never read from GitHub's answer (``github.JobRun``).
"""

from __future__ import annotations

import ipaddress
import logging
import re
import threading
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from socketserver import TCPServer

from runnerbox.demand import parse_name
from runnerbox.deprecation import Dates
from runnerbox.github import ApiError, GitHubClient, GitHubError, Job, RateLimit
from runnerbox.health import Health, Reason
from runnerbox.heartbeat import Ping
from runnerbox.slots import Slot, SlotState

log = logging.getLogger("runnerbox.metrics")

CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"
PATH = "/metrics"
REQUEST_TIMEOUT = 5.0  # seconds a scraper may leave the connection idle

JOB_LABEL_MAX = 64
MAX_JOBS_PER_REPO = 50
OTHER = "other"
UNNAMED = "unnamed"

LOOKUPS_PER_CYCLE = 5
MAX_FOLLOWED = 500  # jobs waiting for a lookup
MAX_ATTEMPTS = 10  # lookups without news before a job is given up
MIN_QUOTA_SHARE = 0.2  # below this share of the quota left, no lookups

# Names meant to follow OpenTelemetry's CI/CD conventions, in Prometheus form.
# Kept here so a change in the conventions touches one place.
WORKER_COUNT = "cicd_worker_count"
WORKER_STATE = "cicd_worker_state"
OWNER_LABEL = "vcs_owner_name"
REPO_LABEL = "vcs_repository_name"
JOB_LABEL = "cicd_pipeline_task_name"
_WORKER_STATES = {
    SlotState.FREE: "available",
    SlotState.BUSY: "busy",
    SlotState.HELD: "offline",
    SlotState.STARTING: "offline",
    SlotState.UNUSABLE: "offline",
    SlotState.QUARANTINED: "offline",
}


# --- Config ---------------------------------------------------------------


def parse_listen(value: str) -> tuple[str, int] | None:
    """``address:port`` of the page; None when empty, ValueError when unusable.

    The address is one IPv4 address of the box: a wildcard would listen on
    every address, and a host name could change under the firewall's rules.
    """
    if value == "":
        return None
    host, _, port = value.rpartition(":")
    try:
        address = ipaddress.IPv4Address(host)
    except ValueError:
        raise ValueError("must be an IPv4 address and a port, such as 192.0.2.10:9101") from None
    if address.is_unspecified:
        raise ValueError("must name one address of the box, not every address")
    if not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535:
        raise ValueError("needs a port from 1 to 65535")
    return str(address), int(port)


# --- The injection guard --------------------------------------------------

_REPO = re.compile(r"[A-Za-z0-9._-]{1,100}/[A-Za-z0-9._-]{1,100}")
_NOT_IN_JOB_LABEL = re.compile(r"[^A-Za-z0-9 ._,/()-]+")


def repo_labels(repo: str) -> dict[str, str]:
    """OpenTelemetry keeps the owner out of the repository name."""
    owner, _, name = repo.partition("/")
    return {OWNER_LABEL: owner, REPO_LABEL: name}


def repo_label(repo: str, served: Collection[str]) -> str | None:
    """The repository's label, or None when it may not become one."""
    return repo if repo in served and _REPO.fullmatch(repo) else None


def job_label(name: str) -> str:
    """A job name cut down to a fixed set of characters and length."""
    cleaned = _NOT_IN_JOB_LABEL.sub("_", str(name)[: 4 * JOB_LABEL_MAX])
    cleaned = re.sub(r" +", " ", cleaned).strip(" ")
    return cleaned[:JOB_LABEL_MAX].strip(" ") or UNNAMED


def escape(value: str) -> str:
    """A label value as the text format wants it."""
    return value.replace("\\", r"\\").replace("\n", r"\n").replace('"', r"\"")


# --- The text format ------------------------------------------------------


def _number(value: float) -> str:
    return str(int(value)) if value == int(value) else repr(float(value))


class _Page:
    """Collects metric families; a family without samples is left out."""

    def __init__(self) -> None:
        self._lines: list[str] = []

    def family(
        self,
        name: str,
        kind: str,
        help_text: str,
        samples: Iterable[tuple[str, Mapping[str, str], float | None]],
    ) -> None:
        """``samples`` are (name suffix, labels, value); a None value is left out."""
        lines = []
        for suffix, labels, value in samples:
            if value is None:
                continue
            inner = ",".join(f'{key}="{escape(text)}"' for key, text in labels.items())
            lines.append(f"{name}{suffix}{f'{{{inner}}}' if inner else ''} {_number(value)}")
        if lines:
            self._lines += [f"# HELP {name} {help_text}", f"# TYPE {name} {kind}", *lines]

    def gauge(self, name: str, help_text: str, value: float | None) -> None:
        self.family(name, "gauge", help_text, [("", {}, value)])

    def text(self) -> str:
        return "".join(f"{line}\n" for line in self._lines)


# --- Job times ------------------------------------------------------------


@dataclass
class _Total:
    count: int = 0
    seconds: float = 0.0

    def add(self, seconds: float) -> None:
        self.count += 1
        self.seconds += max(0.0, seconds)


@dataclass
class _Series:
    queue: _Total = field(default_factory=_Total)
    duration: _Total = field(default_factory=_Total)


@dataclass
class _Followed:
    label: str
    runner: str = ""  # this box's runner that took the job, once known
    attempts: int = 0


class JobTimes:
    """Queue time and duration per repository and job name."""

    def __init__(self) -> None:
        self.series: dict[tuple[str, str], _Series] = {}
        self._queued: dict[tuple[str, int], str] = {}
        self._followed: dict[tuple[str, int], _Followed] = {}

    def observe(
        self,
        client: GitHubClient,
        jobs: Iterable[Job] | None,
        served: Collection[str],
        runners: Collection[str],
        box: str,
    ) -> None:
        """Take one good cycle. ``jobs`` are the queued ones, None when not
        asked for; ``runners`` are the names of the runners slots hold."""
        for known in (self.series, self._queued, self._followed):
            for key in [k for k in known if repo_label(k[0], served) is None]:
                del known[key]
        if jobs is not None:
            self._note_queue({(j.repo, j.job_id): job_label(j.name) for j in jobs
                              if repo_label(j.repo, served)})  # fmt: skip
        rate = client.rate_limit
        limit, remaining = rate.limit, rate.remaining
        if limit and remaining is not None and remaining < MIN_QUOTA_SHARE * limit:
            return
        due = [k for k, f in self._followed.items() if not f.runner or f.runner not in runners]
        for key in due[:LOOKUPS_PER_CYCLE]:
            try:
                self._look_up(client, key, box)
            except GitHubError as exc:
                log.warning("job times: lookup failed, trying again next cycle: %s", exc)
                return

    def _note_queue(self, queued: dict[tuple[str, int], str]) -> None:
        for key, label in self._queued.items():
            if key not in queued and len(self._followed) < MAX_FOLLOWED:
                self._followed.setdefault(key, _Followed(label))
        for key in queued:
            self._followed.pop(key, None)
        self._queued = queued

    def _look_up(self, client: GitHubClient, key: tuple[str, int], box: str) -> None:
        job = self._followed.pop(key)  # put back at the end, so no job blocks the others
        try:
            run = client.job_run(*key)
        except ApiError as exc:
            if exc.status != 404:  # 404: deleted with its workflow run
                self._retry(key, job)
                raise
            return
        except GitHubError:
            self._followed[key] = job
            raise
        if run.runner_name and parse_name(run.runner_name, box) is None:
            return  # another runner took it
        if run.completed_at is not None and not run.runner_name:
            return  # cancelled before it started
        if not run.runner_name or run.started_at is None:
            self._retry(key, job)
            return
        if not job.runner:
            job.runner, job.attempts = run.runner_name, 0
            self._series(key[0], job.label).queue.add(run.started_at - run.created_at)
        if run.completed_at is None:
            self._retry(key, job)
            return
        self._series(key[0], job.label).duration.add(run.completed_at - run.started_at)

    def _retry(self, key: tuple[str, int], job: _Followed) -> None:
        job.attempts += 1
        if job.attempts < MAX_ATTEMPTS:
            self._followed[key] = job

    def _series(self, repo: str, label: str) -> _Series:
        names = [known for of, known in self.series if of == repo]
        if label not in names and len(names) >= MAX_JOBS_PER_REPO:
            label = OTHER
        return self.series.setdefault((repo, label), _Series())


# --- The page -------------------------------------------------------------


def render(
    *,
    polled_at: float,
    github: str,
    github_states: Iterable[str],
    slots: Iterable[Slot],
    queued: Mapping[str, int] | None,
    served: Collection[str],
    times: JobTimes,
    rate: RateLimit,
    health: Health,
    ping: Ping | None,
    version: str | None,
    dates: Dates | None,
) -> str:
    """The controller's part of the page. ``queued`` is None when not asked for."""
    slots = list(slots)
    page = _Page()
    page.gauge("runnerbox_last_poll_timestamp_seconds", "When GitHub was last polled.", polled_at)
    page.family("runnerbox_github_state", "gauge", "1 for the state of the GitHub connection.",
                [("", {"state": s}, s == github) for s in github_states])  # fmt: skip

    counts = dict.fromkeys(_WORKER_STATES.values(), 0)
    for slot in slots:
        counts[_WORKER_STATES[slot.state]] += 1
    page.family(WORKER_COUNT, "gauge", "Slots by worker state.",
                [("", {WORKER_STATE: state}, n) for state, n in counts.items()])  # fmt: skip
    page.family(
        "runnerbox_slot_state", "gauge", "1 for the state each slot is in.",
        [("", {"slot": str(slot.number), "state": state.value}, slot.state is state)
         for slot in slots for state in SlotState],
    )  # fmt: skip

    labels = sorted(filter(None, (repo_label(repo, served) for repo in served)))
    if queued is not None:
        page.family("runnerbox_jobs_queued", "gauge",
                    "Queued jobs this box could run that no slot has a runner for.",
                    [("", repo_labels(repo), queued.get(repo, 0)) for repo in labels])  # fmt: skip
    series = sorted((k, s) for k, s in times.series.items() if k[0] in labels)
    for name, help_text, totals in (
        ("runnerbox_job_queue_seconds", "Time from a job's creation to its start on this box.",
         [(key, s.queue) for key, s in series]),
        ("runnerbox_job_duration_seconds", "Run time of the jobs this box finished.",
         [(key, s.duration) for key, s in series]),
    ):  # fmt: skip
        page.family(name, "summary", help_text, [
            sample
            for (repo, job), total in totals
            for sample in (("_sum", {**repo_labels(repo), JOB_LABEL: job}, total.seconds),
                           ("_count", {**repo_labels(repo), JOB_LABEL: job}, total.count))
        ])  # fmt: skip

    page.gauge("runnerbox_github_rate_limit", "Requests allowed per window.", rate.limit)
    page.gauge("runnerbox_github_rate_limit_remaining", "Requests left.", rate.remaining)
    page.gauge("runnerbox_github_rate_limit_reset_timestamp_seconds", "When the window ends.",
               rate.reset_at)  # fmt: skip

    page.family("runnerbox_health_failing", "gauge", "1 for each reason the box is unhealthy.",
                [("", {"reason": r.value}, r in health.failing) for r in Reason])  # fmt: skip
    if ping is not None:
        page.gauge("runnerbox_heartbeat_last_ping_timestamp_seconds", "When the last heartbeat"
                   " ping was sent.", ping.at)  # fmt: skip
        page.gauge("runnerbox_heartbeat_last_ping_delivered", "1 when the receiver took it.",
                   ping.ok)  # fmt: skip

    if version is not None:
        page.family("runnerbox_runner_info", "gauge", "The runner version the slots use.",
                    [("", {"version": version}, 1)])  # fmt: skip
    if dates is not None:
        page.family(
            "runnerbox_runner_deprecation_timestamp_seconds", "gauge",
            "When GitHub stops this runner version; absent while no date is announced.",
            [("", {"kind": "registration"}, dates.registration_deprecates_at),
             ("", {"kind": "runtime"}, dates.runtime_deprecates_at)],
        )  # fmt: skip
    return page.text()


def slot_usage(root: Path, slots: Iterable[int]) -> str:
    """CPU and memory of each slot unit's cgroup; a slot without one is left out."""
    cpu, memory = [], []
    for slot in slots:
        unit = f"runnerbox-slot@{slot}.service"
        # systemd puts a template's instances in a slice of their own.
        for group in (root / r"system-runnerbox\x2dslot.slice" / unit, root / unit):
            try:
                stat = dict(line.split() for line in (group / "cpu.stat").read_text().splitlines())
                usage = int(stat["usage_usec"]) / 1e6
                current = int((group / "memory.current").read_text())
            except (OSError, KeyError, ValueError):
                continue
            cpu.append(("", {"slot": str(slot)}, usage))
            memory.append(("", {"slot": str(slot)}, current))
            break
    page = _Page()
    page.family("runnerbox_slot_cpu_seconds_total", "counter", "CPU time of the slot's current"
                " run; it restarts with the slot.", cpu)  # fmt: skip
    page.family("runnerbox_slot_memory_bytes", "gauge", "Memory of the slot, page cache"
                " included.", memory)  # fmt: skip
    return page.text()


# --- The listener ---------------------------------------------------------


class _Handler(BaseHTTPRequestHandler):
    timeout = REQUEST_TIMEOUT
    server_version = "runnerbox"
    sys_version = ""

    def do_GET(self) -> None:
        if self.path != PATH:
            self._answer(404, b"not found\n")
            return
        body = self.server.page()
        if body:
            self._answer(200, body.encode(), CONTENT_TYPE)
        else:
            self._answer(503, b"no poll finished yet\n")

    def _answer(self, status: int, body: bytes, content_type: str = "text/plain") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args) -> None:
        """One scrape is not worth a journal line."""


class _Server(TCPServer):
    """One request at a time: a scraper is the only client."""

    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], page) -> None:
        self.page = page
        super().__init__(address, _Handler)

    def handle_error(self, _request, _client_address) -> None:
        log.debug("a metrics request failed", exc_info=True)


class MetricsServer:
    """Listens while an address is configured; ``apply`` follows the config."""

    def __init__(self, cgroups: Path) -> None:
        self._cgroups = cgroups
        self._published: tuple[str, tuple[int, ...]] = ("", ())
        self._address: tuple[str, int] | None = None
        self._server: _Server | None = None
        self._thread: threading.Thread | None = None

    @property
    def bound(self) -> tuple[str, int] | None:
        """The address in use, None when nothing listens."""
        return self._server.server_address[:2] if self._server else None

    def apply(self, address: tuple[str, int] | None) -> None:
        """Listen on ``address`` and nowhere else. A bind that fails is logged
        and tried again on the next call; it never raises."""
        if self._server is not None and address == self._address:
            return
        self.stop()
        if address is None:
            return
        try:
            self._server = _Server(address, self._page)
        except OSError as exc:
            log.error("metrics page: cannot listen on %s:%d: %s", *address, exc)
            return
        self._address = address
        self._thread = threading.Thread(
            target=self._server.serve_forever, name="metrics", daemon=True
        )
        self._thread.start()
        log.info("metrics page on http://%s:%d%s", *self.bound, PATH)

    def publish(self, text: str, slots: Iterable[int]) -> None:
        self._published = (text, tuple(slots))

    def _page(self) -> str:
        text, slots = self._published
        return text and text + slot_usage(self._cgroups, slots)

    def stop(self) -> None:
        if self._server is None:
            return
        self._server.shutdown()
        self._server.server_close()
        self._thread.join()
        self._server = self._thread = self._address = None
