"""GitHub client for the controller (design D3 and D4).

Covers App authentication, repository discovery with the refusal guard,
queued-job discovery, JIT configuration mint and runner delete, and polite
use of the API: conditional requests, rate-limit headers, ``Retry-After``,
per-request timeouts and retry with backoff.

The client may be asked from several threads. Each thread keeps one
connection open for its reads; anything that changes something goes over a
connection of its own, so a connection GitHub closed while idle never makes
the client send a mint or a delete twice.

Failure behaviour (design D4, "Language and failure behaviour"):

* ``CredentialRejected`` -- GitHub answered 401, or refused the installation
  lookup or the token mint with 403 or 404: revoked key, suspended or
  uninstalled App, or clock skew. A distinct state for the heartbeat, never a
  crash loop.
* ``Degraded`` -- a 5xx or a network failure (a stalled or cut-off answer
  included) that outlasted the retries, or a success answer that is not the
  expected JSON. The caller skips the cycle and tries again; it is not a
  crash.
* ``RateLimited`` -- the quota is spent or GitHub asked for a wait longer
  than the client will sleep; ``reset_at`` says when to try again.
* ``RunnerNameTaken`` -- 409 on mint: the name is already registered.
* ``RepoRefused`` -- the guard refused the repository; nothing was minted.
* ``ApiError`` -- any other 4xx. It concerns the one request, so the caller
  goes on with the other repositories.

A key file that holds no usable key is a ``ConfigError`` from ``from_config``.

Secrets are never logged: the installation token and the encoded JIT
configuration appear in no log line, exception text or ``repr``. The token is
treated as an opaque string of any length (design D3, "Token format").

Only the standard library is used, plus the distro packages ``python3-jwt``
and ``python3-cryptography`` for the App's RS256 JWT, imported when a key is
read or a token is signed.
"""

from __future__ import annotations

import email.utils
import http.client
import json
import logging
import random
import ssl
import threading
import time
import urllib.parse
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

log = logging.getLogger("runnerbox.github")

API_URL = "https://api.github.com"
API_VERSION = "2022-11-28"
USER_AGENT = "runnerbox-controller"

# A repository on a personal account registers runners in the default group;
# 0 is refused with 404 (design D4, "Registration call"; spike §7-S2).
RUNNER_GROUP_ID = 1
# GitHub adds no label at registration, not even self-hosted (design D4).
SELF_HOSTED = "self-hosted"

TIMEOUT_SECONDS = 15.0
RETRIES = 3  # retries after the first attempt, for 5xx and network failures
BACKOFF_BASE = 1.0
BACKOFF_CAP = 30.0
MAX_RETRY_AFTER = 60.0  # longer waits are returned to the caller as RateLimited
TOKEN_REFRESH_MARGIN = 300.0  # refresh the installation token this early
JWT_LIFETIME = 540  # GitHub allows at most 10 minutes
JWT_BACKDATE = 60  # tolerate a little clock drift
REPO_CACHE_SECONDS = 300.0
MAX_REDIRECTS = 3
# How a connection that the server closed while it sat idle shows up.
_STALE = (ConnectionError, http.client.BadStatusLine, ssl.SSLEOFError)


class GitHubError(Exception):
    """Base class for every error this client raises."""


class CredentialRejected(GitHubError):
    """Revoked key, suspended or uninstalled App, or clock skew."""


class Degraded(GitHubError):
    """GitHub is unreachable, failing, or answering with something broken."""


class RateLimited(GitHubError):
    """The rate limit is spent, or GitHub asked for a long wait."""

    def __init__(self, message: str, reset_at: float | None) -> None:
        super().__init__(message)
        self.reset_at = reset_at


class RepoRefused(GitHubError):
    """The guard refused the repository: public, a fork, or another owner."""


class ApiError(GitHubError):
    """Any other unexpected answer."""

    def __init__(self, message: str, status: int) -> None:
        super().__init__(message)
        self.status = status


class RunnerNameTaken(ApiError):
    """409 on mint: a runner with this name is already registered."""


@dataclass(frozen=True)
class Repo:
    full_name: str
    owner: str
    name: str
    private: bool
    fork: bool

    @classmethod
    def from_api(cls, data: dict) -> Repo:
        return cls(
            full_name=data["full_name"],
            owner=data["owner"]["login"],
            name=data["name"],
            private=bool(data["private"]),
            fork=bool(data["fork"]),
        )


@dataclass(frozen=True)
class Job:
    repo: str
    run_id: int
    job_id: int
    name: str
    labels: tuple[str, ...]


@dataclass(frozen=True)
class JobRun:
    """When a job ran and on which runner; never its branch or commit."""

    runner_name: str  # empty until a runner took it
    created_at: float
    started_at: float | None
    completed_at: float | None


@dataclass(frozen=True)
class Runner:
    id: int
    name: str
    status: str
    busy: bool


@dataclass(frozen=True)
class JitConfig:
    runner_id: int
    name: str
    encoded: str = field(repr=False)  # a credential: never printed

    def __repr__(self) -> str:
        return f"JitConfig(runner_id={self.runner_id}, name={self.name!r}, encoded=<hidden>)"


@dataclass
class RateLimit:
    limit: int | None = None
    remaining: int | None = None
    reset_at: float | None = None


@dataclass
class _Response:
    status: int
    headers: dict[str, str]
    body: bytes


def guard_repo(repo: Repo, owner: str) -> None:
    """Refuse a repository no runner may ever be minted for.

    The repository must be private, not a fork, and owned by the configured
    account (``repo.owner.login`` equals ``GITHUB_OWNER``; logins compare
    without case, as GitHub's do). Raises ``RepoRefused`` otherwise.
    ``GitHubClient.mint_jit`` calls this on a fresh read of the repository
    before every mint, so a refused repository never reaches the mint call.
    """
    if not repo.private:
        raise RepoRefused(f"{repo.full_name}: refused, the repository is public")
    if repo.fork:
        raise RepoRefused(f"{repo.full_name}: refused, the repository is a fork")
    if repo.owner.casefold() != owner.casefold():
        raise RepoRefused(f"{repo.full_name}: refused, owned by {repo.owner}, not {owner}")


def _allowed(repo: Repo, allowlist: Iterable[str]) -> bool:
    for entry in allowlist:
        wanted = repo.full_name if "/" in entry else repo.name
        if wanted.casefold() == entry.casefold():
            return True
    return False


def _labels_satisfied(job_labels: Iterable[str], box_labels: Iterable[str]) -> bool:
    have = {label.casefold() for label in box_labels}
    return all(label.casefold() in have for label in job_labels)


def _parse_retry_after(value: str | None, now: float) -> float | None:
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        return float(value)
    try:
        when = email.utils.parsedate_to_datetime(value).timestamp()
    except (TypeError, ValueError):
        return None
    return max(0.0, when - now)


def _parse_iso(value: str) -> float:
    # GitHub writes "2026-12-20T21:44:24Z"
    from datetime import datetime

    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


def _read_key(path: str) -> str:
    """The App key's text; ``ConfigError`` unless it is a key that can sign."""
    from cryptography.exceptions import UnsupportedAlgorithm
    from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    from runnerbox.config import ConfigError

    with open(path, "rb") as fh:
        raw = fh.read()
    try:
        text = raw.decode("ascii")
        usable = isinstance(load_pem_private_key(raw, password=None), RSAPrivateKey)
    except (ValueError, TypeError, UnsupportedAlgorithm):  # TypeError: it has a passphrase
        usable = False
    if not usable:
        # No cause: the parser's message could quote the file.
        raise ConfigError(
            path, 0, "value", "not an RSA private key in PEM form without a passphrase"
        ) from None
    return text


def _load_jwt():
    try:
        import jwt  # python3-jwt (apt)
    except ImportError as exc:  # pragma: no cover - depends on the host
        raise GitHubError(
            "python3-jwt is missing: install python3-jwt and python3-cryptography"
        ) from exc
    return jwt


class GitHubClient:
    """The controller's client for GitHub, for one account."""

    def __init__(
        self,
        app_id: str,
        private_key: str,
        owner: str,
        allowlist: Iterable[str] = (),
        *,
        api_url: str = API_URL,
        timeout: float = TIMEOUT_SECONDS,
        retries: int = RETRIES,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
        repo_cache_seconds: float = REPO_CACHE_SECONDS,
        keep_alive: Callable[[], object] = lambda: None,
    ) -> None:
        self.app_id = str(app_id)
        self._private_key = private_key
        self.owner = owner
        self.allowlist = [a for a in allowlist if a]
        self.api_url = api_url.rstrip("/")
        self.timeout = timeout
        self.retries = retries
        self._clock = clock
        self._sleep = sleep
        self.repo_cache_seconds = repo_cache_seconds
        self._keep_alive = keep_alive  # called before every attempt, retries included
        self.rate_limit = RateLimit()
        self._installation_id: int | None = None
        self._token: str | None = None
        self._token_expires = 0.0
        self._etags: dict[str, tuple[str, object]] = {}
        self._repos: list[Repo] | None = None
        self._repos_at = 0.0
        self._local = threading.local()  # this thread's connection
        self._auth_lock = threading.RLock()  # installation id and token
        self._etag_lock = threading.Lock()

    @classmethod
    def from_config(cls, values: dict[str, str], **kwargs) -> GitHubClient:
        """Build a client from the box config (``runnerbox.config.load``).

        A damaged key raises ``ConfigError`` here, before the client replaces
        a working one.
        """
        from runnerbox.config import get_list

        return cls(
            values["GITHUB_APP_ID"],
            _read_key(values["GITHUB_APP_KEY_FILE"]),
            values["GITHUB_OWNER"],
            get_list(values, "REPO_ALLOWLIST"),
            **kwargs,
        )

    def __repr__(self) -> str:
        return f"GitHubClient(app_id={self.app_id!r}, owner={self.owner!r})"

    # --- authentication -------------------------------------------------

    def app_jwt(self) -> str:
        """Sign the App's RS256 JWT (design D3)."""
        jwt = _load_jwt()
        now = int(self._clock())
        claims = {"iat": now - JWT_BACKDATE, "exp": now + JWT_LIFETIME, "iss": self.app_id}
        token = jwt.encode(claims, self._private_key, algorithm="RS256")
        return token if isinstance(token, str) else token.decode("ascii")

    def installation_id(self) -> int:
        """The App's installation on the configured account, and no other."""
        if self._installation_id is None:
            path = f"/users/{urllib.parse.quote(self.owner)}/installation"
            self._installation_id = int(self._send_as_app("GET", path)["id"])
        return self._installation_id

    def installation_token(self) -> str:
        """An installation token, cached until shortly before it expires."""
        with self._auth_lock:
            if self._token is None or self._clock() >= self._token_expires - TOKEN_REFRESH_MARGIN:
                path = f"/app/installations/{self.installation_id()}/access_tokens"
                try:
                    data = self._send_as_app("POST", path)
                except CredentialRejected:
                    # An App that was uninstalled comes back with another id.
                    self._installation_id = None
                    raise
                self._token = data["token"]  # opaque, any length
                self._token_expires = _parse_iso(data["expires_at"])
                log.info("installation token refreshed, expires %s", data["expires_at"])
            return self._token

    def _send_as_app(self, method: str, path: str) -> dict:
        """A call signed with the App key; a refusal is the credential's."""
        try:
            resp = self._send(method, path, auth=f"Bearer {self.app_jwt()}")
        except ApiError as exc:
            if exc.status in (403, 404):  # suspended or uninstalled
                raise CredentialRejected(f"{exc}, credential rejected") from exc
            raise
        return _decode(method, path, resp)

    # --- transport --------------------------------------------------------

    def _request(self, method: str, path: str, body: dict | None = None, *, etag: bool = False):
        """An installation-authenticated call; returns the decoded JSON body.

        With ``etag`` the request is conditional: a 304 returns the body
        cached from the last 200, and costs no quota.
        """
        url_key = path
        headers = {}
        cached = self._etags.get(url_key) if etag else None
        if cached:
            headers["If-None-Match"] = cached[0]
        for attempt in (1, 2):
            token = self.installation_token()
            try:
                resp = self._send(method, path, body, auth=f"token {token}", headers=headers)
            except CredentialRejected:
                if attempt == 2:
                    raise
                # The cached token may have been revoked early: mint a fresh
                # one once; a second refusal is the credential itself.
                with self._auth_lock:
                    if self._token == token:  # not already replaced by another thread
                        self._token = None
                continue
            break
        if resp.status == 304 and cached:
            return cached[1]
        data = _decode(method, path, resp)
        if etag and resp.headers.get("etag"):
            with self._etag_lock:
                self._etags[url_key] = (resp.headers["etag"], data)
        return data

    def _send(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        *,
        auth: str,
        headers: dict[str, str] | None = None,
    ) -> _Response:
        url = self.api_url + path
        data = json.dumps(body).encode() if body is not None else None
        hdrs = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": USER_AGENT,
            "Authorization": auth,
        }
        if data is not None:
            hdrs["Content-Type"] = "application/json"
        hdrs.update(headers or {})
        attempt = 0
        while True:
            # One attempt and the wait after it stay far below WatchdogSec.
            self._keep_alive()
            resp, failure = self._once(method, url, data, hdrs)
            if resp is not None:
                self._note_rate_limit(resp.headers)
                status = resp.status
                if status < 300 or status == 304:
                    return resp
                if status == 401:
                    raise CredentialRejected(f"{method} {path}: 401, credential rejected")
                wait = self._rate_limit_wait(resp)
                if wait is not None:
                    if wait > MAX_RETRY_AFTER or attempt >= self.retries:
                        raise RateLimited(
                            f"{method} {path}: rate limited for {wait:.0f}s",
                            self._clock() + wait,
                        )
                    log.warning("%s %s: rate limited, waiting %.0fs", method, path, wait)
                    self._sleep(wait)
                    attempt += 1
                    continue
                if status >= 500:
                    failure = f"{status}"
                else:
                    raise self._client_error(method, path, resp)
            if attempt >= self.retries:
                raise Degraded(f"{method} {path}: {failure} after {attempt + 1} attempts")
            delay = min(BACKOFF_CAP, BACKOFF_BASE * 2**attempt) * (0.5 + random.random() / 2)
            log.warning("%s %s: %s, retrying in %.1fs", method, path, failure, delay)
            self._sleep(delay)
            attempt += 1

    def _once(self, method, url, data, hdrs) -> tuple[_Response | None, str]:
        """One attempt, following a read's redirects within the API's own host."""
        try:
            for _ in range(MAX_REDIRECTS):
                resp = self._exchange(method, url, data, hdrs)
                if method != "GET" or resp.status not in (301, 302, 307, 308):
                    break
                target = urllib.parse.urljoin(url, resp.headers.get("location", ""))
                if urllib.parse.urlsplit(target)[:2] != urllib.parse.urlsplit(url)[:2]:
                    break  # the token goes to no other host
                url = target
            return resp, ""
        except (OSError, http.client.HTTPException) as e:
            # OSError covers timeouts, resets, name lookup and TLS failures.
            return None, f"network failure ({type(e).__name__})"

    def _exchange(self, method, url, data, hdrs) -> _Response:
        parts = urllib.parse.urlsplit(url)
        target = f"{parts.path}?{parts.query}" if parts.query else parts.path
        keep = method == "GET"
        conn = getattr(self._local, "conn", None) if keep else None
        reused = conn is not None
        if conn is None:
            https = parts.scheme == "https"
            factory = http.client.HTTPSConnection if https else http.client.HTTPConnection
            conn = factory(parts.netloc, timeout=self.timeout)
        conn.timeout = self.timeout
        if conn.sock is not None:
            conn.sock.settimeout(self.timeout)
        try:
            conn.request(method, target, body=data, headers=hdrs)
            answer = conn.getresponse()
            resp = _Response(answer.status, _lower(answer.headers), answer.read())
        except BaseException as exc:
            conn.close()
            if keep:
                self._local.conn = None
            if reused and isinstance(exc, _STALE):
                return self._exchange(method, url, data, hdrs)  # on a new one
            raise
        if keep:
            self._local.conn = conn
        else:
            conn.close()
        return resp

    def _note_rate_limit(self, headers: dict[str, str]) -> None:
        try:
            if "x-ratelimit-limit" in headers:
                self.rate_limit.limit = int(headers["x-ratelimit-limit"])
            if "x-ratelimit-remaining" in headers:
                self.rate_limit.remaining = int(headers["x-ratelimit-remaining"])
            if "x-ratelimit-reset" in headers:
                self.rate_limit.reset_at = float(headers["x-ratelimit-reset"])
        except ValueError:
            pass

    def _rate_limit_wait(self, resp: _Response) -> float | None:
        """Seconds to wait when the answer is a rate limit, else None."""
        if resp.status not in (403, 429):
            return None
        retry_after = _parse_retry_after(resp.headers.get("retry-after"), self._clock())
        if retry_after is not None:
            return retry_after
        if resp.headers.get("x-ratelimit-remaining") == "0":
            reset = self.rate_limit.reset_at or self._clock() + 60
            return max(1.0, reset - self._clock())
        # A secondary limit can be a 403 without either header.
        if resp.status == 429 or b"rate limit" in resp.body.lower():
            return 60.0
        return None

    @staticmethod
    def _client_error(method: str, path: str, resp: _Response) -> GitHubError:
        try:
            message = json.loads(resp.body).get("message", "")
        except (ValueError, AttributeError):
            message = ""
        text = f"{method} {path}: {resp.status} {message}".rstrip()
        if resp.status == 409:
            return RunnerNameTaken(text, resp.status)
        return ApiError(text, resp.status)

    def _paged(self, path: str, key: str, *, etag: bool = False) -> list:
        items: list = []
        page = 1
        sep = "&" if "?" in path else "?"
        while True:
            data = self._request("GET", f"{path}{sep}per_page=100&page={page}", etag=etag)
            chunk = data.get(key, []) if isinstance(data, dict) else []
            items.extend(chunk)
            if len(chunk) < 100:
                return items
            page += 1

    # --- discovery --------------------------------------------------------

    def repositories(self, *, refresh: bool = False) -> list[Repo]:
        """The installation's repositories, filtered by the allowlist.

        Cached for ``repo_cache_seconds``. The list is not a permission: the
        guard still runs before every mint.
        """
        now = self._clock()
        if refresh or self._repos is None or now - self._repos_at >= self.repo_cache_seconds:
            raw = self._paged("/installation/repositories", "repositories", etag=True)
            repos = [Repo.from_api(r) for r in raw]
            if self.allowlist:
                repos = [r for r in repos if _allowed(r, self.allowlist)]
            self._repos, self._repos_at = repos, now
        return list(self._repos)

    def servable_repositories(self) -> list[Repo]:
        """The listed repositories the guard accepts; refusals are logged loudly."""
        out = []
        for repo in self.repositories():
            try:
                guard_repo(repo, self.owner)
            except RepoRefused as exc:
                log.error("%s", exc)
                continue
            out.append(repo)
        return out

    def repository(self, full_name: str) -> Repo:
        """A fresh read of one repository (conditional, so usually free)."""
        return Repo.from_api(self._request("GET", f"/repos/{full_name}", etag=True))

    def queued_jobs(self, repo: str, box_labels: Iterable[str] | None = None) -> list[Job]:
        """Queued jobs of a repository (design D4, Discovery).

        Runs queued, pending and in progress (a run held by its concurrency group
        can stay ``pending`` while its job is queued; a multi-job run's later jobs
        queue while the run is in progress), then each run's jobs; keeps jobs whose status
        is ``queued`` and, when ``box_labels`` is given, whose ``runs-on``
        labels the box satisfies.
        """
        run_ids: list[int] = []
        for status in ("queued", "pending", "in_progress"):
            path = f"/repos/{repo}/actions/runs?status={status}"
            runs = self._paged(path, "workflow_runs", etag=True)
            for run in runs:
                if run["id"] not in run_ids:
                    run_ids.append(run["id"])
        self._forget_runs(repo, run_ids)
        labels = None if box_labels is None else [SELF_HOSTED, *box_labels]
        jobs = []
        for run_id in run_ids:
            for job in self._paged(f"/repos/{repo}/actions/runs/{run_id}/jobs", "jobs", etag=True):
                if job.get("status") != "queued":
                    continue
                job_labels = tuple(job.get("labels") or ())
                if labels is not None and not _labels_satisfied(job_labels, labels):
                    continue
                jobs.append(Job(repo, run_id, job["id"], job.get("name", ""), job_labels))
        return jobs

    def _forget_runs(self, repo: str, listed: list[int]) -> None:
        """Drop the cached job lists of ``repo``'s runs that are no longer listed.

        Without this the cache would keep the jobs of every run ever seen.
        """
        prefix = f"/repos/{repo}/actions/runs/"
        keep = {str(run_id) for run_id in listed}
        with self._etag_lock:
            stale = [
                key
                for key in self._etags
                if key.startswith(prefix) and key.removeprefix(prefix).split("/")[0] not in keep
            ]
            for key in stale:
                del self._etags[key]

    def job_run(self, repo: str, job_id: int) -> JobRun:
        """One job's runner and times, for the metrics page (design D15)."""
        data = self._request("GET", f"/repos/{repo}/actions/jobs/{int(job_id)}")
        times = [data.get(key) for key in ("started_at", "completed_at")]
        return JobRun(
            data.get("runner_name") or "",
            _parse_iso(data["created_at"]),
            *(None if value is None else _parse_iso(value) for value in times),
        )

    # --- runners ----------------------------------------------------------

    def mint_jit(self, repo: str, name: str, labels: Iterable[str]) -> JitConfig:
        """Mint a single-use JIT runner configuration for ``repo``.

        Reads the repository afresh and runs ``guard_repo`` first: a public
        repository, a fork, or one owned by another account raises
        ``RepoRefused`` and nothing is minted. ``self-hosted`` is always
        passed (GitHub adds no label itself). A reused name raises
        ``RunnerNameTaken``.
        """
        guard_repo(self.repository(repo), self.owner)
        body = {
            "name": name,
            "runner_group_id": RUNNER_GROUP_ID,
            "labels": [SELF_HOSTED, *[lb for lb in labels if lb != SELF_HOSTED]],
            "work_folder": "_work",
        }
        data = self._request("POST", f"/repos/{repo}/actions/runners/generate-jitconfig", body)
        runner = data["runner"]
        log.info("minted runner %s (id %s) for %s", runner["name"], runner["id"], repo)
        return JitConfig(int(runner["id"]), runner["name"], data["encoded_jit_config"])

    def delete_runner(self, repo: str, runner_id: int) -> bool:
        """Delete a runner registration; False when it was already gone."""
        try:
            self._request("DELETE", f"/repos/{repo}/actions/runners/{int(runner_id)}")
        except ApiError as exc:
            if exc.status == 404:
                return False
            raise
        log.info("deleted runner id %s from %s", runner_id, repo)
        return True

    def runners(self, repo: str) -> list[Runner]:
        """Registered runners of a repository, for ledger rebuild and cleanup.

        Read every poll, so conditional: an unchanged list costs no quota.
        """
        path = f"/repos/{repo}/actions/runners"
        return [
            Runner(int(r["id"]), r["name"], r.get("status", ""), bool(r.get("busy")))
            for r in self._paged(path, "runners", etag=True)
        ]

    def runner_deprecation(self, repo: str, version: str) -> dict:
        """A runner version's deprecation dates (design D5), each ISO 8601 or null."""
        quoted = urllib.parse.quote(version, safe="")
        return self._request("GET", f"/repos/{repo}/actions/runners/deprecations/{quoted}")


class _Answer(dict):
    """A JSON object from GitHub; a field that is not there is GitHub's failure."""

    def __missing__(self, key: str):
        raise Degraded(f"GitHub's answer has no {key!r}")


def _decode(method: str, path: str, resp: _Response) -> _Answer | None:
    """The JSON object in a success answer, None for a 204."""
    if resp.status == 204:
        return None
    try:
        data = json.loads(resp.body, object_hook=_Answer)
    except ValueError:  # an empty, cut-off or HTML body
        data = None
    if not isinstance(data, _Answer):
        raise Degraded(f"{method} {path}: {resp.status} with a body that is not a JSON object")
    return data


def _lower(headers) -> dict[str, str]:
    return {k.lower(): v for k, v in headers.items()} if headers else {}
