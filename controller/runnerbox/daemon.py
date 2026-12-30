"""The controller daemon: ``runnerbox daemon`` (design D4).

Each cycle it reads the slot files, polls GitHub, asks the demand logic what
to do and hands single-use JIT configurations to free slots:

1. Read every slot's state from its files (``slots.SlotReader``); log each
   quarantined or unusable slot at error level, with its age (plan D-26).
2. Forget ledger entries whose slot no longer holds a JIT file: the slot's
   reset has run, so the runner is gone.
3. List the served repositories and their registered runners. Rebuild the
   ledger from the slot files and GitHub on the first good cycle after a
   start; afterwards mark runners GitHub reports busy as having taken a job.
4. Clean up: delete the registration of a runner that took no job within
   ``IDLE_TIMEOUT``, of an idle runner whose repository is no longer served,
   and of an offline registration of this box's that no slot holds.
5. Find the queued jobs, which the health check ages. Unless the drain flag or
   the outside-layer flag is set (plan D-21), or an upgrade has not ended well
   (``update_state``), compute the shortfall, give free slots round-robin and,
   for each grant, mint a JIT configuration and write it into the slot. A slot
   whose filesystem is below the free-space or free-inode threshold (plan D-22)
   is not handed out.

After each cycle the service loop reports the box's health (design D15): it
sends the heartbeat (``heartbeat``), checks the runner's deprecation dates
once a day (``deprecation``), writes the status file (``statusfile``) and, when
``METRICS_LISTEN`` is set, renews the metrics page (``metrics``).

GitHub trouble never crashes the loop: a rejected key or a suspended or
uninstalled App is the ``credential-rejected`` state, a 5xx, a timeout or a
broken answer ``degraded``, a spent quota ``rate-limited`` (the next poll waits
for the reset). A refusal for one repository is logged and the others are
served; when GitHub refuses every one with a 403, the App lacks a permission,
which is ``credential-rejected`` too. The daemon runs under systemd ``Type=notify``: it
sends ``READY=1`` once started, ``WATCHDOG=1`` before every attempt of a GitHub
request, after every completed cycle and while it waits, so a slow GitHub does
not get it killed but a hang does, and reloads the config and the App key on ``SIGHUP``.

The JIT configuration and the installation token appear in no log line.
"""

from __future__ import annotations

import argparse
import logging
import os
import re
import signal
import socket
import sys
import time
from collections.abc import Callable, Iterable
from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from runnerbox import box_settings, metrics, statusfile, update_state
from runnerbox import config as config_mod
from runnerbox.config import ConfigError, get_list
from runnerbox.demand import (
    allocate,
    idle_runners,
    next_name,
    orphan_registrations,
    parse_name,
    per_repo_cap,
    queued_by_repo,
    shortfall,
    unassigned,
)
from runnerbox.deprecation import DeprecationCheck, installed_version
from runnerbox.github import (
    ApiError,
    CredentialRejected,
    Degraded,
    GitHubClient,
    GitHubError,
    Job,
    RateLimited,
    RepoRefused,
    RunnerNameTaken,
)
from runnerbox.health import Health, QueueAges, evaluate
from runnerbox.heartbeat import Heartbeat
from runnerbox.ledger import Entry, Ledger, LedgerError, held_slots, rebuild
from runnerbox.ledger import load as load_ledger
from runnerbox.ledger import save as save_ledger
from runnerbox.slots import Slot, SlotBusy, SlotPaths, SlotReader, SlotState, disk_free, write_jit

log = logging.getLogger("runnerbox.daemon")

DEFAULT_CONFIG = Path("/etc/runnerbox/box.env")
DEFAULT_POLL_INTERVAL = 30.0  # seconds (design D4)
DEFAULT_IDLE_TIMEOUT = 300.0  # seconds (design D4)
DEFAULT_FS_MIN_FREE = 10.0  # percent (plan D-22)
DEFAULT_QUEUE_ALERT_MINUTES = 15  # plan D-22, as are the two below
DEFAULT_QUARANTINE_ALERT_MINUTES = 60
# How long a runner waits beside queued jobs before GitHub counts as ignoring it:
# a runner that has just come online waits a few seconds for its job.
ASSIGN_GRACE = 5 * 60.0
DEFAULT_DRAIN_WAIT_MINUTES = 30
EXIT_CONFIG = 2  # bad config or key: systemd does not restart (RestartPreventExitStatus)
WAIT_SLICE = 1.0  # seconds; how quickly a signal is noticed while waiting
ASK_WORKERS = 4  # repositories asked at once; GitHub limits bursts


class GitHubState(StrEnum):
    OK = "ok"
    DEGRADED = "degraded"
    CREDENTIAL_REJECTED = "credential-rejected"
    RATE_LIMITED = "rate-limited"


# --- Settings -------------------------------------------------------------

_DURATION = re.compile(r"(\d+)(s|sec|m|min|h|hr)?", re.ASCII)
_UNIT_SECONDS = {None: 1, "s": 1, "sec": 1, "m": 60, "min": 60, "h": 3600, "hr": 3600}


def parse_duration(key: str, value: str, default: float) -> float:
    """Seconds from ``300``, ``300s``, ``5min``, ``5m`` or ``1h``; empty is the default."""
    if value == "":
        return default
    match = _DURATION.fullmatch(value)
    if match is None:
        raise ConfigError("<config>", 0, "value", f"{key} is not a duration such as 300 or 5min")
    return float(int(match.group(1)) * _UNIT_SECONDS[match.group(2)])


def _int(values: dict[str, str], key: str, minimum: int, default: int | None = None) -> int | None:
    """A whole number; empty gives ``default``, and None there means required."""
    raw = values.get(key, "")
    if raw == "":
        if default is None:
            raise ConfigError("<config>", 0, "missing", f"{key} is required")
        return default
    if not raw.isdigit() or int(raw) < minimum:
        raise ConfigError("<config>", 0, "value", f"{key} must be a whole number >= {minimum}")
    return int(raw)


REQUIRED = ("GITHUB_APP_ID", "GITHUB_APP_KEY_FILE", "GITHUB_OWNER")


def box_name(hostname: str | None = None) -> str:
    """This box's name in runner names: the host name's first label.

    Runner names are ``runnerbox-<box>-<slot>-<seq>``; the box part keeps
    lowercase letters, digits and hyphens only.
    """
    host = (hostname if hostname is not None else socket.gethostname()).split(".")[0]
    name = re.sub(r"[^a-z0-9-]+", "-", host.lower()).strip("-")
    return name or "box"


@dataclass(frozen=True)
class Settings:
    """What the loop needs from the box config (design D11, plan D-22)."""

    box: str
    labels: tuple[str, ...]
    slots: int
    max_slots_per_repo: int | None = None
    idle_timeout: float = DEFAULT_IDLE_TIMEOUT
    poll_interval: float = DEFAULT_POLL_INTERVAL
    fs_min_free: float = DEFAULT_FS_MIN_FREE
    fs_min_inodes: float = DEFAULT_FS_MIN_FREE
    heartbeat_url: str = field(default="", repr=False)  # a capability URL
    queue_alert: float = DEFAULT_QUEUE_ALERT_MINUTES * 60.0
    quarantine_alert: float = DEFAULT_QUARANTINE_ALERT_MINUTES * 60.0
    drain_wait: float = DEFAULT_DRAIN_WAIT_MINUTES * 60.0
    key_file: Path | None = None
    metrics_listen: tuple[str, int] | None = None  # None: no metrics page
    shown: dict[str, str] = field(default_factory=dict)  # as in the config, for ``status``

    @property
    def cap(self) -> int:
        return per_repo_cap(self.slots, self.max_slots_per_repo)

    @property
    def slot_numbers(self) -> range:
        return range(1, self.slots + 1)

    @classmethod
    def from_config(cls, values: dict[str, str], box: str | None = None) -> Settings:
        for key in REQUIRED:
            if not values.get(key):
                raise ConfigError("<config>", 0, "missing", f"{key} is required")
        max_per_repo = values.get("MAX_SLOTS_PER_REPO", "")
        idle = values.get("IDLE_TIMEOUT", "")
        min_free = int(DEFAULT_FS_MIN_FREE)
        try:
            metrics_listen = metrics.parse_listen(values.get("METRICS_LISTEN", ""))
        except ValueError as exc:
            raise ConfigError("<config>", 0, "value", f"METRICS_LISTEN {exc}") from None
        return cls(
            box=box if box is not None else box_name(),
            labels=tuple(get_list(values, "RUNNER_LABELS")),
            slots=_int(values, "SLOTS", 1),
            max_slots_per_repo=_int(values, "MAX_SLOTS_PER_REPO", 1) if max_per_repo else None,
            idle_timeout=parse_duration("IDLE_TIMEOUT", idle, DEFAULT_IDLE_TIMEOUT),
            poll_interval=float(_int(values, "POLL_INTERVAL", 1, int(DEFAULT_POLL_INTERVAL))),
            fs_min_free=float(_int(values, "SLOT_FS_MIN_FREE_PERCENT", 0, min_free)),
            fs_min_inodes=float(_int(values, "SLOT_FS_MIN_FREE_INODES_PERCENT", 0, min_free)),
            heartbeat_url=values.get("HEARTBEAT_URL", ""),
            queue_alert=60.0 * _int(values, "QUEUE_ALERT_MINUTES", 1, DEFAULT_QUEUE_ALERT_MINUTES),
            quarantine_alert=60.0
            * _int(values, "QUARANTINE_ALERT_MINUTES", 0, DEFAULT_QUARANTINE_ALERT_MINUTES),
            drain_wait=60.0 * _int(values, "DRAIN_WAIT_MINUTES", 0, DEFAULT_DRAIN_WAIT_MINUTES),
            key_file=Path(values["GITHUB_APP_KEY_FILE"]),
            metrics_listen=metrics_listen,
            shown=box_settings.shown(values),
        )


@dataclass(frozen=True)
class BoxPaths:
    """The box paths the daemon reads and writes (plan decision D-21)."""

    config: Path = DEFAULT_CONFIG
    ledger: Path = Path("/var/lib/runnerbox/state.json")
    drain: Path = Path("/run/runnerbox/drain")
    outside_layer: Path = Path("/run/runnerbox/outside-layer-open")
    slots: SlotPaths = field(default_factory=SlotPaths)
    status: Path = Path("/run/runnerbox/status.json")
    runner_current: Path = Path("/opt/runnerbox/runner/current")
    runner_pin: Path = Path("/etc/runnerbox/runner.pin")
    slot_cgroups: Path = Path("/sys/fs/cgroup/system.slice")
    update: Path = Path("/var/lib/runnerbox-update")


# --- systemd notify -------------------------------------------------------


class Notifier:
    """``sd_notify`` over ``$NOTIFY_SOCKET``; does nothing outside systemd.

    ``watchdog_interval`` is ``$WATCHDOG_USEC`` in seconds (when the watchdog
    is meant for this process), or None when systemd set no watchdog.
    """

    def __init__(self, address: str | None = None, watchdog_interval: float | None = None):
        env = os.environ
        self.address = address if address is not None else env.get("NOTIFY_SOCKET") or None
        if watchdog_interval is None and env.get("WATCHDOG_USEC"):
            pid = env.get("WATCHDOG_PID")
            if not pid or pid == str(os.getpid()):
                watchdog_interval = int(env["WATCHDOG_USEC"]) / 1_000_000
        self.watchdog_interval = watchdog_interval

    def send(self, *fields: str) -> bool:
        if not self.address:
            return False
        target = self.address
        if target.startswith("@"):  # abstract namespace
            target = "\0" + target[1:]
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_CLOEXEC) as sock:
                sock.connect(target)
                sock.sendall("\n".join(fields).encode())
        except OSError as exc:
            log.warning("systemd notify failed: %s", exc)
            return False
        return True

    def ready(self, status: str = "") -> bool:
        return self.send("READY=1", *([f"STATUS={status}"] if status else []))

    def watchdog(self, status: str = "") -> bool:
        return self.send("WATCHDOG=1", *([f"STATUS={status}"] if status else []))

    def reloading(self) -> bool:
        usec = time.clock_gettime_ns(time.CLOCK_MONOTONIC) // 1000
        return self.send("RELOADING=1", f"MONOTONIC_USEC={usec}")

    def stopping(self) -> bool:
        return self.send("STOPPING=1")


# --- The loop -------------------------------------------------------------


def fmt_age(seconds: float) -> str:
    seconds = int(max(0, seconds))
    if seconds < 120:
        return f"{seconds}s"
    if seconds < 7200:
        return f"{seconds // 60}min"
    return f"{seconds // 3600}h{seconds % 3600 // 60:02d}min"


@dataclass
class CycleReport:
    """What one cycle saw and did; the heartbeat and status build on it."""

    at: float
    github: GitHubState = GitHubState.OK
    detail: str = ""
    slots: list[Slot] = field(default_factory=list)
    flags: dict[str, float] = field(default_factory=dict)  # flag name -> age in seconds
    upgrade_failed: bool = False
    disk_low: list[int] = field(default_factory=list)
    runners_ignored: bool = False
    queued: dict[str, int] = field(default_factory=dict)
    repos: list[str] = field(default_factory=list)  # served now; empty when GitHub failed
    jobs: list[Job] | None = None  # the queued matching jobs; None when not asked for
    handed: list[Entry] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)

    def count(self, state: SlotState) -> int:
        return sum(1 for s in self.slots if s.state is state)

    @property
    def minting(self) -> bool:
        return not self.flags

    def summary(self) -> str:
        counts = " ".join(f"{st.value}={self.count(st)}" for st in SlotState)
        flags = ",".join(self.flags) or "none"
        return (
            f"cycle: github={self.github.value} slots {counts} queued={sum(self.queued.values())}"
            f" handed={len(self.handed)} deleted={len(self.deleted)} disk-low={len(self.disk_low)}"
            f" stop-flags={flags}"
        )


class Daemon:
    """The controller's main loop; ``cycle`` is one poll, ``run`` loops."""

    def __init__(
        self,
        settings: Settings,
        client: GitHubClient,
        paths: BoxPaths | None = None,
        *,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
        notifier: Notifier | None = None,
        statvfs: Callable[[str], os.statvfs_result] = os.statvfs,
        reload: Callable[[], tuple[Settings, GitHubClient]] | None = None,
    ) -> None:
        self.settings = settings
        self.client = client
        self.paths = paths or BoxPaths()
        self.clock = clock
        self.sleep = sleep
        self.notifier = notifier or Notifier(address="")
        self.statvfs = statvfs
        self.reload_fn = reload
        self.reader = SlotReader(self.paths.slots)
        # Kept for the life of the daemon: each thread keeps its connection.
        self._askers = ThreadPoolExecutor(ASK_WORKERS, thread_name_prefix="github")
        self.ledger = Ledger()
        self.github_state = GitHubState.OK
        self.retry_at: float | None = None
        self.last_report: CycleReport | None = None
        self.heartbeat = Heartbeat()
        self.deprecation = DeprecationCheck()
        self.queue_ages = QueueAges()
        self.job_times = metrics.JobTimes()
        self.metrics = metrics.MetricsServer(self.paths.slot_cgroups)
        self._needs_rebuild = True
        self._first_seen: dict[tuple[str, int], float] = {}
        self._last_repo: str | None = None
        self._waiting_since: float | None = None
        self._last_seq = 0  # the highest number in a runner name since the start
        self._dirty = False
        self._stop = False
        self._reload = False

    # -- start, stop, reload ----------------------------------------------

    def close(self) -> None:
        """End the threads that ask GitHub."""
        self._askers.shutdown()

    def start(self) -> None:
        """Load the saved ledger as a first guess; the first good cycle rebuilds it."""
        try:
            self.ledger = load_ledger(self.paths.ledger)
        except (LedgerError, OSError) as exc:
            log.warning("ledger %s unreadable (%s): rebuilding from GitHub", self.paths.ledger, exc)
            self.ledger = Ledger()
        self._needs_rebuild = True

    def request_stop(self, *_args) -> None:
        self._stop = True

    def request_reload(self, *_args) -> None:
        self._reload = True

    def reload(self) -> bool:
        """Re-read the config and the App key (``SIGHUP``, key rotation)."""
        self._reload = False
        if self.reload_fn is None:
            return False
        self.notifier.reloading()
        try:
            settings, client = self.reload_fn()
        except (ConfigError, OSError, GitHubError) as exc:
            log.error("reload failed, keeping the running config: %s", exc)
            self.notifier.ready()
            return False
        if settings.box != self.settings.box:
            self._needs_rebuild = True
        self.settings, self.client = settings, client
        log.info("reloaded the config and the App key")
        self.notifier.ready()
        return True

    # -- one cycle --------------------------------------------------------

    def cycle(self) -> CycleReport:
        now = self.clock()
        report = CycleReport(at=now)
        report.slots = self.reader.read_all(self.settings.slot_numbers, now)
        self._log_slots(report.slots, now)
        self._forget_reset_slots()
        report.flags = self._stop_flags(now)
        self._look_for_upgrade(report, now)
        report.disk_low = self._disk_low(report.slots)
        try:
            self._github(report, now)
        except CredentialRejected as exc:
            self._set_state(GitHubState.CREDENTIAL_REJECTED, str(exc), report)
        except RateLimited as exc:
            self.retry_at = exc.reset_at
            self._set_state(GitHubState.RATE_LIMITED, str(exc), report)
        except (Degraded, ApiError) as exc:
            self._set_state(GitHubState.DEGRADED, str(exc), report)
        else:
            self.retry_at = None
            self._set_state(GitHubState.OK, "", report)
        self._save()
        log.info("%s", report.summary())
        self.last_report = report
        return report

    def _set_state(self, state: GitHubState, detail: str, report: CycleReport) -> None:
        report.github, report.detail = state, detail
        if state is not self.github_state:
            if state is GitHubState.OK:
                log.info("GitHub reachable again (was %s)", self.github_state.value)
            elif state is GitHubState.CREDENTIAL_REJECTED:
                log.error(
                    "GitHub rejected the credential: %s; check the App key, the App's"
                    " installation and the clock. Retrying every poll.",
                    detail,
                )
            else:
                log.error("GitHub %s: %s", state.value, detail)
        self.github_state = state

    def _log_slots(self, slots: Iterable[Slot], now: float) -> None:
        for slot in slots:
            if slot.state is SlotState.QUARANTINED:
                log.error(
                    "slot %d: quarantined for %s; it takes no runner until root clears it",
                    slot.number,
                    fmt_age(slot.age(now)),
                )
            elif slot.state is SlotState.UNUSABLE:
                log.error(
                    "slot %d: unusable, neither ready nor busy for %s",
                    slot.number,
                    fmt_age(slot.age(now)),
                )

    def _forget_reset_slots(self) -> None:
        held = held_slots(self.paths.slots.drop, {e.slot for e in self.ledger})
        for entry in list(self.ledger):
            if entry.slot not in held:
                self.ledger.remove(entry.name)
                self._dirty = True
                log.info("runner %s: slot %d was reset, runner gone", entry.name, entry.slot)

    def _stop_flags(self, now: float) -> dict[str, float]:
        flags = {}
        for name, path in (
            ("drain", self.paths.drain),
            ("outside-layer", self.paths.outside_layer),
        ):
            try:
                age = now - path.stat().st_mtime
            except FileNotFoundError:
                continue
            flags[name] = age
            level = logging.ERROR if name == "outside-layer" else logging.WARNING
            log.log(level, "%s flag %s set for %s: not minting", name, path, fmt_age(age))
        return flags

    def _look_for_upgrade(self, report: CycleReport, now: float) -> None:
        """An upgrade that has not ended well stops the hand-out, after a reboot too."""
        marker = update_state.read_marker(self.paths.update)
        if marker is None:
            return
        age = max(0.0, now - marker.started) if marker.started is not None else 0.0
        report.flags["upgrade"] = age
        report.upgrade_failed = marker.failed(now)
        what = f"upgrade from {marker.origin} to {marker.target}"
        if report.upgrade_failed:
            where = f" at {marker.step}" if marker.step else ""
            log.error("%s failed%s: not minting until one succeeds", what, where)
        else:
            log.warning("%s under way for %s: not minting", what, fmt_age(age))

    def _disk_low(self, slots: Iterable[Slot]) -> list[int]:
        low = []
        s = self.settings
        # A home under an XFS project quota reports the quota's numbers, so a freshly
        # wiped slot always looks empty; the filesystem as a whole is the real check.
        filesystem_low = self._slot_filesystem_low()
        for slot in slots:
            if slot.state is not SlotState.FREE:
                continue
            home = self.paths.slots.home(slot.number)
            try:
                free = disk_free(home, self.statvfs)
            except OSError as exc:
                log.error("slot %d: cannot read free space of %s: %s", slot.number, home, exc)
                low.append(slot.number)
                continue
            if free.low(s.fs_min_free, s.fs_min_inodes):
                log.warning(
                    "slot %d: disk low (%.1f%% space, %.1f%% inodes free; minimum %g%% and"
                    " %g%%): not handed out",
                    slot.number,
                    free.free_percent,
                    free.free_inodes_percent,
                    s.fs_min_free,
                    s.fs_min_inodes,
                )
                low.append(slot.number)
            elif filesystem_low:
                log.warning("slot %d: slot filesystem low: not handed out", slot.number)
                low.append(slot.number)
        return low

    # -- the GitHub part --------------------------------------------------

    def _github(self, report: CycleReport, now: float) -> None:
        s = self.settings
        repos = [r.full_name for r in self.client.servable_repositories()]
        report.repos = repos
        registrations = self._ask_each(repos, self.client.runners)
        if self._needs_rebuild:
            held = held_slots(self.paths.slots.drop, s.slot_numbers)
            refused = set(repos) - set(registrations)
            known = [e for e in self.ledger if e.repo in refused and e.slot in held]
            self.ledger = rebuild(s.box, held, registrations, now)
            rebuilt = {e.slot for e in self.ledger}
            for entry in known:  # GitHub could not confirm these: keep what the file said
                if entry.slot not in rebuilt:
                    self.ledger.add(entry)
            self._needs_rebuild, self._dirty = False, True
            log.info(
                "ledger rebuilt from the slot files and GitHub: %d runner(s)", len(self.ledger)
            )
        elif self.ledger.observe(registrations):
            self._dirty = True
        ours = self.ledger.names()  # before the cleanup takes the idle ones out
        listed = [r for runners in registrations.values() for r in runners if r.name in ours]
        self._cleanup(registrations, repos, now, report)
        # Listed even when nothing is handed out: the health check needs the ages.
        queues = self._ask_each(registrations, lambda repo: self.client.queued_jobs(repo, s.labels))
        jobs = [job for queue in queues.values() for job in queue]
        report.jobs, report.queued = jobs, queued_by_repo(jobs)
        self._watch_waiting(report, listed, now)
        if not report.minting:
            return
        need = shortfall(
            report.queued, self.ledger.idle_by_repo(), self.ledger.held_by_repo(), s.cap
        )
        free = [
            slot.number
            for slot in report.slots
            if slot.state is SlotState.FREE and slot.number not in report.disk_low
        ]
        taken = self.ledger.names() | {r.name for regs in registrations.values() for r in regs}
        for grant in allocate(need, free, after=self._last_repo):
            self._hand_off(grant.repo, grant.slot, taken, report)

    def _watch_waiting(self, report: CycleReport, listed: list, now: float) -> None:
        """Note whether jobs stay queued while runners of this box wait for one.

        The time runs on while no runner is listed, as between an idle runner
        and its successor; a running job or an empty queue ends it.
        """
        if not report.jobs or any(r.busy for r in listed):
            self._waiting_since = None
            return
        if self._waiting_since is None and any(r.status == "online" for r in listed):
            self._waiting_since = now
        since = self._waiting_since
        # A stop flag is the box's own reason for a queue.
        report.runners_ignored = (
            report.minting and since is not None and now - since >= ASSIGN_GRACE
        )

    def _ask_each(self, repos: Iterable[str], ask: Callable[[str], list]) -> dict[str, list]:
        """``ask`` for every repository; one that GitHub refuses is left out.

        ``ASK_WORKERS`` repositories are asked at once. Any other failure
        starts no further one, and is raised once those under way have ended.

        Raises when it refuses all of them, since nothing can be served then:
        ``CredentialRejected`` when each answer was a 403 (the App lacks a
        permission), else the first refusal.
        """

        def one(repo: str) -> tuple[list | None, ApiError | None]:
            try:
                return ask(repo), None
            except ApiError as exc:
                return None, exc

        futures = {repo: self._askers.submit(one, repo) for repo in repos}
        _, waiting = wait(futures.values(), return_when=FIRST_EXCEPTION)
        for future in waiting:
            future.cancel()
        wait(waiting)
        for future in futures.values():
            if not future.cancelled() and future.exception() is not None:
                raise future.exception()
        answers: dict[str, list] = {}
        refusals: list[ApiError] = []
        for repo, future in futures.items():
            answer, refusal = future.result()
            if refusal is None:
                answers[repo] = answer
            else:
                log.error("%s: skipped this cycle, GitHub refused: %s", repo, refusal)
                refusals.append(refusal)
        if refusals and not answers:
            if all(exc.status == 403 for exc in refusals):
                raise CredentialRejected(f"every repository refused: {refusals[0]}")
            raise refusals[0]
        return answers

    def _next_name(self, slot: int, taken: Iterable[str]) -> str:
        """A runner name not used since the start: the metrics tell a job that is
        still running from a finished one by its runner's name."""
        box = self.settings.box
        name = next_name(box, slot, taken, self._last_seq)
        self._last_seq = parse_name(name, box)[1]
        return name

    def _hand_off(self, repo: str, slot: int, taken: set[str], report: CycleReport) -> None:
        s = self.settings
        self._last_repo = repo  # it had its turn, so a refusal cannot hold up the others
        name = self._next_name(slot, taken)
        try:
            try:
                jit = self.client.mint_jit(repo, name, s.labels)
            except RunnerNameTaken:
                taken |= {r.name for r in self.client.runners(repo)}
                name = self._next_name(slot, taken)
                log.warning("runner name taken on %s; retrying as %s", repo, name)
                jit = self.client.mint_jit(repo, name, s.labels)
        except RunnerNameTaken as exc:
            log.error("slot %d: not handed out, runner name taken twice: %s", slot, exc)
            return
        except RepoRefused as exc:
            log.error("%s; dropping its idle runners", exc)
            for entry in [e for e in self.ledger if e.repo == repo and not e.took_job]:
                self._delete(entry.repo, entry.runner_id, entry.name, "repository refused", report)
            return
        except ApiError as exc:
            log.error("slot %d: not handed out, GitHub refused %s: %s", slot, repo, exc)
            return
        taken.add(jit.name)
        try:
            write_jit(self.paths.slots, slot, jit.encoded)
        except (SlotBusy, OSError) as exc:
            log.error("slot %d: hand-off of %s failed (%s)", slot, jit.name, exc)
            self._delete(repo, jit.runner_id, jit.name, "hand-off failed", report)
            return
        # The time now, not the cycle's start: a slow cycle can outlast IDLE_TIMEOUT.
        entry = Entry(jit.name, jit.runner_id, repo, slot, self.clock())
        self.ledger.add(entry)
        self._dirty = True
        self._save()  # a crash now still finds the runner in the ledger or by rebuild
        report.handed.append(entry)
        log.info(
            "hand-off: runner %s (id %d) for %s to slot %d", jit.name, jit.runner_id, repo, slot
        )

    def _cleanup(self, registrations, repos: list[str], now: float, report: CycleReport) -> None:
        s = self.settings
        for entry in idle_runners(list(self.ledger), now, s.idle_timeout):
            why = f"took no job in {fmt_age(now - entry.minted_at)}"
            self._delete(entry.repo, entry.runner_id, entry.name, why, report)
        served = set(repos)
        for entry in list(self.ledger):
            if entry.repo not in served and not entry.took_job:
                self._delete(entry.repo, entry.runner_id, entry.name, "repo not served", report)
        due, self._first_seen = orphan_registrations(
            registrations, self.ledger.names(), s.box, self._first_seen, now, s.idle_timeout
        )
        for orphan in due:
            self._delete(orphan.repo, orphan.runner_id, orphan.name, "offline orphan", report)

    def _delete(self, repo: str, runner_id: int, name: str, why: str, report: CycleReport) -> None:
        try:
            self.client.delete_runner(repo, runner_id)
        except ApiError as exc:  # e.g. GitHub refuses to delete a runner that just got busy
            log.warning("runner %s: delete refused (%s); kept", name, exc)
            return
        if self.ledger.remove(name) is not None:
            self._dirty = True
        report.deleted.append(name)
        log.info("runner %s on %s: %s, registration deleted", name, repo, why)

    def _save(self) -> None:
        if not self._dirty:
            return
        try:
            save_ledger(self.ledger, self.paths.ledger)
        except OSError as exc:
            log.error("ledger %s not saved: %s", self.paths.ledger, exc)
            return
        self._dirty = False

    # -- health, heartbeat, status file -----------------------------------

    def report_health(self, report: CycleReport) -> Health:
        """Judge the cycle, ping the heartbeat and write the status file."""
        s = self.settings
        now = self.clock()
        version = installed_version(self.paths.runner_current, self.paths.runner_pin)
        if report.github is GitHubState.OK:
            self.deprecation.refresh(self.client, version, now)
        oldest = None
        if report.jobs is not None:
            oldest = self.queue_ages.observe(report.jobs, now)
        rate = self.client.rate_limit
        disk_low = bool(report.disk_low) or self._slot_filesystem_low()
        health = evaluate(
            github=report.github,
            slots=report.slots,
            now=now,
            outside_layer="outside-layer" in report.flags,
            disk_low=disk_low,
            quota_exhausted=rate.remaining == 0 and (rate.reset_at or 0) > now,
            oldest_queued=oldest,
            queue_alert=s.queue_alert,
            quarantine_alert=s.quarantine_alert,
            cutoff=self.deprecation.level(now),
            upgrade_failed=report.upgrade_failed,
            runners_ignored=report.runners_ignored,
        )
        self.heartbeat.send(s.heartbeat_url, health, now)
        status = statusfile.build(
            now=self.clock(),
            poll_interval=s.poll_interval,
            polled_at=report.at,
            github=report.github.value,
            detail=report.detail,
            health=health,
            slots=report.slots,
            took_job={e.slot: e.took_job for e in self.ledger},
            disk_low=disk_low,
            queued=report.queued,
            quota={"limit": rate.limit, "remaining": rate.remaining, "reset_at": rate.reset_at},
            key=statusfile.key_info(s.key_file, now),
            runner=statusfile.runner_info(version, self.deprecation, now),
            heartbeat=statusfile.heartbeat_info(bool(s.heartbeat_url), self.heartbeat.last),
            flags=report.flags,
            drain_wait=s.drain_wait,
            settings=s.shown,
        )
        try:
            statusfile.write(status, self.paths.status)
        except OSError as exc:
            log.error("status file %s not written: %s", self.paths.status, exc)
        return health

    def report_metrics(self, report: CycleReport, health: Health) -> None:
        """Renew the metrics page; without a listen address there is none."""
        s = self.settings
        self.metrics.apply(s.metrics_listen)
        if s.metrics_listen is None:
            return
        if report.github is GitHubState.OK:
            names = self.ledger.names()
            self.job_times.observe(self.client, report.jobs, report.repos, names, s.box)
        text = metrics.render(
            polled_at=report.at,
            github=report.github.value,
            github_states=[state.value for state in GitHubState],
            slots=report.slots,
            queued=None if report.jobs is None else self._waiting(report),
            served=report.repos,
            times=self.job_times,
            rate=self.client.rate_limit,
            health=health,
            ping=self.heartbeat.last,
            version=installed_version(self.paths.runner_current, self.paths.runner_pin),
            dates=self.deprecation.dates,
        )
        self.metrics.publish(text, s.slot_numbers)

    def _waiting(self, report: CycleReport) -> dict[str, int]:
        """Queued jobs that no slot has a runner for, per repository.

        Read after the hand-out, so this cycle's runners count. A runner in a
        quarantined or unusable slot will take no job.
        """
        lost = {s.number for s in report.slots if not s.state.usable}
        return unassigned(report.queued, self.ledger.idle_by_repo(without=lost))

    def _slot_filesystem_low(self) -> bool:
        """The slot filesystem as a whole, which counts when every slot is busy too."""
        homes = self.paths.slots.homes
        try:
            free = disk_free(homes, self.statvfs)
        except OSError as exc:
            log.error("cannot read free space of %s: %s", homes, exc)
            return True
        return free.low(self.settings.fs_min_free, self.settings.fs_min_inodes)

    # -- the service loop -------------------------------------------------

    def next_delay(self, now: float) -> float:
        delay = self.settings.poll_interval
        if self.github_state is GitHubState.RATE_LIMITED and self.retry_at:
            delay = max(delay, self.retry_at - now)
        return delay

    def wait(self, delay: float) -> None:
        """Sleep ``delay`` seconds in slices; ping the watchdog on the way."""
        interval = self.notifier.watchdog_interval
        slice_ = WAIT_SLICE if interval is None else min(WAIT_SLICE, interval / 2)
        waited = since_ping = 0.0
        while not self._stop and not self._reload and waited < delay:
            step = min(slice_, delay - waited)
            self.sleep(step)
            waited += step
            since_ping += step
            if interval is not None and since_ping >= interval / 2:
                self.notifier.watchdog()
                since_ping = 0.0

    def run(self, install_signals: bool = True) -> int:
        if install_signals:
            signal.signal(signal.SIGTERM, self.request_stop)
            signal.signal(signal.SIGINT, self.request_stop)
            signal.signal(signal.SIGHUP, self.request_reload)
        self.start()
        log.info(
            "controller started: box %s, %d slot(s), poll every %gs",
            self.settings.box,
            self.settings.slots,
            self.settings.poll_interval,
        )
        if not self.settings.heartbeat_url:
            log.error("HEARTBEAT_URL is not set: nothing will notice if this box goes silent")
        self.notifier.ready("starting")
        while not self._stop:
            if self._reload:
                self.reload()
            report = self.cycle()
            try:
                self.report_metrics(report, self.report_health(report))
            except Exception:  # a reporting bug must not stop the box serving jobs
                log.exception("health report failed")
            self.notifier.watchdog(report.summary())
            self.wait(self.next_delay(self.clock()))
        self.notifier.stopping()
        self.metrics.stop()
        self.close()
        log.info("controller stopped")
        return 0


# --- Entry point ----------------------------------------------------------

_PRIORITY = {
    logging.DEBUG: 7,
    logging.INFO: 6,
    logging.WARNING: 4,
    logging.ERROR: 3,
    logging.CRITICAL: 2,
}


class JournalFormatter(logging.Formatter):
    """Prefix each line with ``<N>`` so journald records its level."""

    def format(self, record: logging.LogRecord) -> str:
        return f"<{_PRIORITY.get(record.levelno, 6)}>{super().format(record)}"


def setup_logging() -> None:
    handler = logging.StreamHandler(sys.stderr)
    fmt = "%(name)s: %(message)s"
    if os.environ.get("JOURNAL_STREAM"):
        handler.setFormatter(JournalFormatter(fmt))
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s " + fmt))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)


def load(
    path: Path, keep_alive: Callable[[], object] = lambda: None
) -> tuple[Settings, GitHubClient]:
    """The settings and a client that calls ``keep_alive`` before every attempt."""
    values = config_mod.load(path)
    settings = Settings.from_config(values)
    return settings, GitHubClient.from_config(values, keep_alive=keep_alive)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="runnerbox daemon", description="the controller loop")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG, help="box config file")
    parser.add_argument("--once", action="store_true", help="run one cycle and exit")
    args = parser.parse_args(argv)
    notifier = Notifier()
    try:
        settings, client = load(args.config, notifier.watchdog)
    except ConfigError as exc:
        print(exc, file=sys.stderr)
        return EXIT_CONFIG
    except OSError as exc:
        print(f"runnerbox daemon: {exc.filename}: {exc.strerror}", file=sys.stderr)
        return EXIT_CONFIG
    setup_logging()
    daemon = Daemon(
        settings,
        client,
        BoxPaths(config=args.config),
        notifier=notifier,
        reload=lambda: load(args.config, notifier.watchdog),
    )
    if args.once:
        daemon.start()
        report = daemon.cycle()
        return 0 if report.github is GitHubState.OK else 1
    return daemon.run()


if __name__ == "__main__":
    sys.exit(main())
