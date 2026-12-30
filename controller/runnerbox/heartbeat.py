"""The dead-man's-switch heartbeat (design D15).

Each cycle one ping goes to ``HEARTBEAT_URL``: a POST to the URL itself when
the box is healthy, a POST to ``<url>/fail`` when it is not, with a short text
body naming every reason and its ``docs/operations.md`` section. A GitHub
outage and a runner cut-off warning are success pings that say so in the body.
Silence is what the receiving service alerts on.

The URL is a capability: whoever has it can ping for the box. It appears in no
log line, error text or status file.
"""

from __future__ import annotations

import http.client
import logging
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from runnerbox.health import DEGRADED, NOT_ASSIGNING, Health, section

log = logging.getLogger("runnerbox.heartbeat")

TIMEOUT_SECONDS = 10.0  # one attempt; the next cycle is the retry
USER_AGENT = "runnerbox-controller"


@dataclass(frozen=True)
class Ping:
    at: float
    kind: str  # "success" or "fail"
    ok: bool  # the receiver accepted it
    error: str = ""


def fail_url(url: str) -> str:
    """``<url>/fail``, keeping the query string."""
    parts = urllib.parse.urlsplit(url)
    path = parts.path.rstrip("/") + "/fail"
    return urllib.parse.urlunsplit(parts._replace(path=path, fragment=""))


def message(health: Health) -> str:
    """The ping's body: the state, then one line per reason with its section."""
    lines = [
        {"ok": "healthy", "warn": "healthy, with a warning", "fail": "unhealthy"}.get(
            health.state, health.state
        )
    ]
    lines += [f"{reason.value} {section(reason)}" for reason in health.failing]
    lines += [f"warning: {reason.value} {section(reason)}" for reason in health.warnings]
    if health.degraded:
        lines.append(f"{DEGRADED} {section(DEGRADED)}")
    if health.not_assigning:
        lines.append(f"{NOT_ASSIGNING} {section(DEGRADED)}")
    return "\n".join(lines) + "\n"


class Heartbeat:
    """Sends the pings and remembers how the last one went."""

    def __init__(self, timeout: float = TIMEOUT_SECONDS) -> None:
        self.timeout = timeout
        self.last: Ping | None = None

    def send(self, url: str, health: Health, now: float) -> Ping | None:
        """Ping once; None when no URL is configured. Never raises."""
        if not url:
            return None
        kind = "fail" if health.failing else "success"
        if health.failing:
            log.warning("unhealthy: %s", ", ".join(r.value for r in health.failing))
        for reason in health.warnings:
            log.warning("warning: %s, see %s", reason.value, section(reason))
        error = self._post(url, kind, message(health))
        if error:
            log.warning("heartbeat: the %s ping was not delivered: %s", kind, error)
        self.last = Ping(now, kind, not error, error)
        return self.last

    def _post(self, url: str, kind: str, body: str) -> str:
        """Empty on success, else a short error that never holds the URL."""
        try:
            if urllib.parse.urlsplit(url).scheme not in ("http", "https"):
                return "HEARTBEAT_URL is not an http or https URL"
            request = urllib.request.Request(
                fail_url(url) if kind == "fail" else url,
                data=body.encode(),
                headers={"Content-Type": "text/plain; charset=utf-8", "User-Agent": USER_AGENT},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                response.read(1024)
        except urllib.error.HTTPError as exc:
            exc.close()
            return f"HTTP {exc.code}"
        except (OSError, http.client.HTTPException, ValueError) as exc:  # URLError is an OSError
            # Only the type: some of these messages quote parts of the URL.
            reason = getattr(exc, "reason", None)
            return type(reason if isinstance(reason, BaseException) else exc).__name__
        return ""
