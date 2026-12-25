"""Controller GitHub client against a fake API; no live calls (stage S6)."""

from __future__ import annotations

import logging
import ssl
import threading
import time
from datetime import UTC, datetime

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from fakes.github_server import HANG_UP, STALL, FakeGitHub
from runnerbox import github as gh
from runnerbox.config import ConfigError

OWNER = "acme"
INSTALL = 7
NOW = 1_800_000_000.0
TOKEN = "ghs_" + "t" * 379  # 383 characters, like the stateless format
JIT = "ZW5jb2RlZC1qaXQtY29uZmln" * 50


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture(scope="module")
def key():
    """A throwaway key generated at run time, never written to the tree."""
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    return pem, private.public_key()


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def fake():
    f = FakeGitHub()
    yield f
    f.stop()


@pytest.fixture
def env(fake, key):
    """A client wired to the fake, with the auth routes in place."""
    fake.route("GET", f"/users/{OWNER}/installation", (200, {"id": INSTALL}))
    fake.route(
        "POST",
        f"/app/installations/{INSTALL}/access_tokens",
        (201, {"token": TOKEN, "expires_at": iso(NOW + 3600)}),
    )
    url = fake.start()
    clock = Clock()
    sleeps: list[float] = []
    client = gh.GitHubClient(
        "12345", key[0], OWNER, api_url=url, clock=clock, sleep=sleeps.append, timeout=5
    )
    return client, fake, clock, sleeps


def repo_json(name, *, private=True, fork=False, owner=OWNER):
    return {
        "full_name": f"{owner}/{name}",
        "name": name,
        "owner": {"login": owner},
        "private": private,
        "fork": fork,
    }


# --- token exchange -------------------------------------------------------


def test_token_exchange_signs_rs256_jwt_and_resolves_owner_installation(env, key):
    client, fake, _, _ = env
    assert client.installation_token() == TOKEN
    (lookup,) = fake.calls("GET", f"/users/{OWNER}/installation")
    (exchange,) = fake.calls("POST", f"/app/installations/{INSTALL}/access_tokens")
    for req in (lookup, exchange):
        scheme, token = req.headers["authorization"].split(" ", 1)
        assert scheme == "Bearer"
        assert jwt.get_unverified_header(token)["alg"] == "RS256"
        claims = jwt.decode(
            token, key[1], algorithms=["RS256"], options={"verify_exp": False, "verify_iat": False}
        )
        assert claims["iss"] == "12345"
        assert claims["exp"] - claims["iat"] <= 600
        assert claims["iat"] <= NOW
    # The installation comes from the configured account only.
    assert not fake.calls("GET", "/app/installations")


def test_token_is_cached_until_shortly_before_expiry(env):
    client, fake, clock, _ = env
    path = f"/app/installations/{INSTALL}/access_tokens"
    client.installation_token()
    clock.now = NOW + 3600 - gh.TOKEN_REFRESH_MARGIN - 1
    client.installation_token()
    assert len(fake.calls("POST", path)) == 1
    clock.now = NOW + 3600 - gh.TOKEN_REFRESH_MARGIN
    client.installation_token()
    assert len(fake.calls("POST", path)) == 2


def test_installation_token_is_opaque_and_sent_as_given(env):
    client, fake, _, _ = env
    fake.route("GET", f"/repos/{OWNER}/a", (200, repo_json("a")))
    client.repository(f"{OWNER}/a")
    (req,) = fake.calls("GET", f"/repos/{OWNER}/a")
    assert req.headers["authorization"] == f"token {TOKEN}"
    assert req.headers["x-github-api-version"] == gh.API_VERSION


# --- listing and the guard ------------------------------------------------


def test_listing_filters_by_allowlist(env):
    client, fake, _, _ = env
    fake.route(
        "GET",
        "/installation/repositories",
        (200, {"repositories": [repo_json("a"), repo_json("b"), repo_json("c")]}),
    )
    client.allowlist = ["a", f"{OWNER}/C"]
    assert [r.name for r in client.repositories()] == ["a", "c"]
    client.allowlist = []
    assert [r.name for r in client.repositories(refresh=True)] == ["a", "b", "c"]


def test_listing_is_cached(env):
    client, fake, clock, _ = env
    fake.route("GET", "/installation/repositories", (200, {"repositories": [repo_json("a")]}))
    client.repositories()
    client.repositories()
    assert len(fake.calls("GET", "/installation/repositories")) == 1
    clock.now += gh.REPO_CACHE_SECONDS
    client.repositories()
    assert len(fake.calls("GET", "/installation/repositories")) == 2


def test_servable_drops_public_fork_and_foreign_repos(env, caplog):
    client, fake, _, _ = env
    fake.route(
        "GET",
        "/installation/repositories",
        (
            200,
            {
                "repositories": [
                    repo_json("ok"),
                    repo_json("pub", private=False),
                    repo_json("fk", fork=True),
                    repo_json("other", owner="someone"),
                ]
            },
        ),
    )
    with caplog.at_level(logging.ERROR, logger="runnerbox.github"):
        assert [r.name for r in client.servable_repositories()] == ["ok"]
    assert caplog.text.count("refused") == 3


REFUSED = [
    pytest.param(repo_json("pub", private=False), "public", id="public"),
    pytest.param(repo_json("fk", fork=True), "fork", id="fork"),
    pytest.param(repo_json("theirs", owner="someone"), "owned by someone", id="other-owner"),
]


@pytest.mark.parametrize("data, reason", REFUSED)
def test_guard_refuses(data, reason):
    with pytest.raises(gh.RepoRefused, match=reason):
        gh.guard_repo(gh.Repo.from_api(data), OWNER)


def test_guard_accepts_private_own_repo_and_ignores_login_case():
    gh.guard_repo(gh.Repo.from_api(repo_json("ok", owner="ACME")), OWNER)


@pytest.mark.parametrize("data, reason", REFUSED)
def test_mint_is_unreachable_for_refused_repo(env, data, reason):
    client, fake, _, _ = env
    full = data["full_name"]
    fake.route("GET", f"/repos/{full}", (200, data))
    fake.route("POST", f"/repos/{full}/actions/runners/generate-jitconfig", (201, {}))
    with pytest.raises(gh.RepoRefused, match=reason):
        client.mint_jit(full, "runnerbox-box-1-1", ["runnerbox"])
    assert fake.calls("GET", f"/repos/{full}")  # read afresh before the mint
    assert not fake.calls("POST", f"/repos/{full}/actions/runners/generate-jitconfig")


def test_mint_rechecks_a_repo_that_went_public_since_listing(env):
    client, fake, _, _ = env
    fake.route("GET", "/installation/repositories", (200, {"repositories": [repo_json("a")]}))
    fake.route("GET", f"/repos/{OWNER}/a", (200, repo_json("a", private=False)))
    assert client.servable_repositories()
    with pytest.raises(gh.RepoRefused):
        client.mint_jit(f"{OWNER}/a", "runnerbox-box-1-1", [])
    assert not fake.calls("POST", f"/repos/{OWNER}/a/actions/runners/generate-jitconfig")


# --- JIT mint and delete --------------------------------------------------


def mint_route(fake, status=201, body=None):
    fake.route("GET", f"/repos/{OWNER}/a", (200, repo_json("a")))
    body = body or {
        "runner": {"id": 42, "name": "runnerbox-box-1-1"},
        "encoded_jit_config": JIT,
    }
    fake.route("POST", f"/repos/{OWNER}/a/actions/runners/generate-jitconfig", (status, body))


def test_mint_sends_group_one_and_explicit_self_hosted(env):
    client, fake, _, _ = env
    mint_route(fake)
    cfg = client.mint_jit(f"{OWNER}/a", "runnerbox-box-1-1", ["runnerbox", "self-hosted"])
    (req,) = fake.calls("POST", f"/repos/{OWNER}/a/actions/runners/generate-jitconfig")
    assert req.body == {
        "name": "runnerbox-box-1-1",
        "runner_group_id": 1,
        "labels": ["self-hosted", "runnerbox"],
        "work_folder": "_work",
    }
    assert (cfg.runner_id, cfg.name, cfg.encoded) == (42, "runnerbox-box-1-1", JIT)
    assert JIT not in repr(cfg)


def test_mint_reused_name_is_a_distinct_error(env):
    client, fake, _, _ = env
    mint_route(fake, 409, {"message": "Already exists"})
    with pytest.raises(gh.RunnerNameTaken):
        client.mint_jit(f"{OWNER}/a", "runnerbox-box-1-1", [])


def test_delete_runner(env):
    client, fake, _, _ = env
    fake.route("DELETE", f"/repos/{OWNER}/a/actions/runners/42", (204, None))
    fake.route("DELETE", f"/repos/{OWNER}/a/actions/runners/43", (404, {"message": "Not Found"}))
    assert client.delete_runner(f"{OWNER}/a", 42) is True
    assert client.delete_runner(f"{OWNER}/a", 43) is False


def test_list_runners(env):
    client, fake, _, _ = env
    fake.route(
        "GET",
        f"/repos/{OWNER}/a/actions/runners",
        (200, {"runners": [{"id": 1, "name": "runnerbox-box-1-1", "status": "offline"}]}),
    )
    assert client.runners(f"{OWNER}/a") == [gh.Runner(1, "runnerbox-box-1-1", "offline", False)]


# --- discovery and 304 ----------------------------------------------------


def runs_routes(fake, queued, in_progress, jobs, pending=()):
    base = f"/repos/{OWNER}/a/actions/runs"

    def runs(req):
        by_status = {"queued": queued, "pending": pending, "in_progress": in_progress}
        ids = by_status[req.query["status"]]
        return {"workflow_runs": [{"id": i} for i in ids]}

    fake.route("GET", base, (200, runs))
    for run_id, run_jobs in jobs.items():
        fake.route("GET", f"{base}/{run_id}/jobs", (200, {"jobs": run_jobs}))


def test_queued_jobs_from_queued_and_in_progress_runs(env):
    client, fake, _, _ = env
    runs_routes(
        fake,
        queued=[1],
        in_progress=[2],
        jobs={
            1: [{"id": 10, "status": "queued", "labels": ["self-hosted", "runnerbox"]}],
            2: [
                {"id": 20, "status": "in_progress", "labels": ["self-hosted"]},
                {"id": 21, "status": "queued", "labels": ["Self-Hosted"]},
                {"id": 22, "status": "queued", "labels": ["ubuntu-latest"]},
                {"id": 23, "status": "queued", "labels": ["self-hosted", "gpu"]},
            ],
        },
    )
    assert [j.job_id for j in client.queued_jobs(f"{OWNER}/a")] == [10, 21, 22, 23]
    matched = client.queued_jobs(f"{OWNER}/a", box_labels=["runnerbox"])
    assert [j.job_id for j in matched] == [10, 21]
    statuses = {r.query["status"] for r in fake.calls("GET", f"/repos/{OWNER}/a/actions/runs")}
    assert statuses == {"queued", "pending", "in_progress"}


def test_queued_jobs_from_pending_runs(env):
    client, fake, _, _ = env
    runs_routes(
        fake,
        queued=[],
        in_progress=[],
        pending=[3],
        jobs={3: [{"id": 30, "status": "queued", "labels": ["self-hosted"]}]},
    )
    assert [j.job_id for j in client.queued_jobs(f"{OWNER}/a")] == [30]


def test_conditional_request_304_returns_cached_body(env):
    client, fake, _, _ = env
    path = f"/repos/{OWNER}/a/actions/runs"
    fake.route(
        "GET",
        path,
        (200, {"workflow_runs": []}, {"ETag": '"v1"', "X-RateLimit-Remaining": "4999"}),
        (200, {"workflow_runs": []}, {"ETag": '"v1"', "X-RateLimit-Remaining": "4999"}),
        (200, {"workflow_runs": []}, {"ETag": '"v1"', "X-RateLimit-Remaining": "4999"}),
        (304, None, {"ETag": '"v1"', "X-RateLimit-Remaining": "4999"}),
    )
    assert client.queued_jobs(f"{OWNER}/a") == []  # queued, pending, in_progress
    assert client.queued_jobs(f"{OWNER}/a") == []  # all 304
    reqs = fake.calls("GET", path)
    assert "if-none-match" not in reqs[0].headers
    assert all(r.headers.get("if-none-match") == '"v1"' for r in reqs[3:])


def test_cache_drops_job_lists_of_runs_no_longer_listed(env):
    client, fake, _, _ = env
    listed = [1, 2]
    base = f"/repos/{OWNER}/a/actions/runs"
    fake.route(
        "GET",
        base,
        (200, lambda req: {"workflow_runs": [{"id": i} for i in listed]}, {"ETag": '"runs"'}),
    )
    for run_id in (1, 2):
        fake.route("GET", f"{base}/{run_id}/jobs", (200, {"jobs": []}, {"ETag": '"jobs"'}))
    other = f"/repos/{OWNER}/b/actions/runs/1/jobs?per_page=100&page=1"
    client._etags[other] = ('"b"', {"jobs": []})

    def cached_job_runs():
        return sorted(
            key.split("/")[-2]
            for key in client._etags
            if key.endswith("page=1") and f"/{OWNER}/a/" in key and "/jobs?" in key
        )

    client.queued_jobs(f"{OWNER}/a")
    assert cached_job_runs() == ["1", "2"]
    listed.remove(1)
    client.queued_jobs(f"{OWNER}/a")
    assert cached_job_runs() == ["2"]
    listed.clear()
    client.queued_jobs(f"{OWNER}/a")
    assert cached_job_runs() == []
    assert other in client._etags  # another repository's entries are its own


def test_unchanged_runner_list_is_a_304_from_the_cache(env):
    client, fake, _, _ = env
    path = f"/repos/{OWNER}/a/actions/runners"
    runner = {"id": 1, "name": "runnerbox-box-1-1", "status": "online", "busy": False}
    fake.route(
        "GET",
        path,
        (200, {"runners": [runner]}, {"ETag": '"l1"'}),
        (304, None, {"ETag": '"l1"'}),
    )
    first = client.runners(f"{OWNER}/a")
    assert client.runners(f"{OWNER}/a") == first == [gh.Runner(1, runner["name"], "online", False)]
    assert [r.headers.get("if-none-match") for r in fake.calls("GET", path)] == [None, '"l1"']


def test_304_reuses_cached_repository(env):
    client, fake, _, _ = env
    fake.route(
        "GET",
        f"/repos/{OWNER}/a",
        (200, repo_json("a"), {"ETag": '"r1"'}),
        (304, None, {"ETag": '"r1"'}),
    )
    first = client.repository(f"{OWNER}/a")
    assert client.repository(f"{OWNER}/a") == first
    assert fake.calls("GET", f"/repos/{OWNER}/a")[1].headers["if-none-match"] == '"r1"'


# --- rate limits and failures ---------------------------------------------


def test_rate_limit_headers_are_recorded(env):
    client, fake, _, _ = env
    headers = {
        "X-RateLimit-Limit": "5000",
        "X-RateLimit-Remaining": "4321",
        "X-RateLimit-Reset": str(int(NOW + 900)),
    }
    fake.route("GET", f"/repos/{OWNER}/a", (200, repo_json("a"), headers))
    client.repository(f"{OWNER}/a")
    assert (client.rate_limit.limit, client.rate_limit.remaining) == (5000, 4321)
    assert client.rate_limit.reset_at == NOW + 900


@pytest.mark.parametrize("status", [403, 429])
def test_retry_after_is_honoured(env, status):
    client, fake, _, sleeps = env
    fake.route(
        "GET",
        f"/repos/{OWNER}/a",
        (status, {"message": "secondary rate limit"}, {"Retry-After": "7"}),
        (200, repo_json("a")),
    )
    assert client.repository(f"{OWNER}/a").name == "a"
    assert sleeps == [7.0]


def test_long_retry_after_is_returned_not_slept(env):
    client, fake, clock, sleeps = env
    fake.route("GET", f"/repos/{OWNER}/a", (429, {}, {"Retry-After": "3600"}))
    with pytest.raises(gh.RateLimited) as err:
        client.repository(f"{OWNER}/a")
    assert err.value.reset_at == clock.now + 3600
    assert sleeps == []


def test_spent_quota_raises_rate_limited_until_reset(env):
    client, fake, _, sleeps = env
    headers = {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(int(NOW + 1200))}
    fake.route("GET", f"/repos/{OWNER}/a", (403, {"message": "API rate limit exceeded"}, headers))
    with pytest.raises(gh.RateLimited) as err:
        client.repository(f"{OWNER}/a")
    assert err.value.reset_at == NOW + 1200
    assert sleeps == []


def test_401_is_credential_rejected_after_one_fresh_token(env):
    client, fake, _, _ = env
    fake.route("GET", f"/repos/{OWNER}/a", (401, {"message": "Bad credentials"}))
    with pytest.raises(gh.CredentialRejected):
        client.repository(f"{OWNER}/a")
    assert len(fake.calls("GET", f"/repos/{OWNER}/a")) == 2
    assert len(fake.calls("POST", f"/app/installations/{INSTALL}/access_tokens")) == 2


def test_401_on_the_app_jwt_is_credential_rejected(env):
    client, fake, _, _ = env
    fake.route("GET", f"/users/{OWNER}/installation", (401, {"message": "bad JWT"}))
    with pytest.raises(gh.CredentialRejected):
        client.installation_token()


@pytest.mark.parametrize("status", [403, 404])
def test_a_refused_installation_lookup_is_credential_rejected(env, status):
    client, fake, _, _ = env
    fake.route("GET", f"/users/{OWNER}/installation", (status, {"message": "no"}))
    with pytest.raises(gh.CredentialRejected, match=f"{status} no"):
        client.installation_token()


@pytest.mark.parametrize("status", [403, 404])
def test_a_refused_token_mint_is_credential_rejected(env, status):
    """A suspended or uninstalled App: the old token gets a 401, the mint a refusal."""
    client, fake, _, _ = env
    client.installation_token()
    fake.route("GET", f"/repos/{OWNER}/a", (401, {"message": "Bad credentials"}))
    mint = f"/app/installations/{INSTALL}/access_tokens"
    fake.route("POST", mint, (status, {"message": "This installation has been suspended"}))
    with pytest.raises(gh.CredentialRejected):
        client.repository(f"{OWNER}/a")


def test_an_app_installed_again_is_found_under_its_new_id(env):
    client, fake, _, _ = env
    client.installation_token()
    client._token = None
    fake.route("POST", f"/app/installations/{INSTALL}/access_tokens", (404, {}))
    with pytest.raises(gh.CredentialRejected):
        client.installation_token()
    fake.route("GET", f"/users/{OWNER}/installation", (200, {"id": 8}))
    answer = {"token": TOKEN, "expires_at": iso(NOW + 3600)}
    fake.route("POST", "/app/installations/8/access_tokens", (201, answer))
    assert client.installation_token() == TOKEN


@pytest.mark.parametrize(
    "message, headers",
    [("API rate limit exceeded", {"X-RateLimit-Remaining": "0"}), ("secondary rate limit", {})],
)
def test_a_rate_limited_token_mint_is_not_a_rejected_credential(env, message, headers):
    client, fake, _, _ = env
    mint = f"/app/installations/{INSTALL}/access_tokens"
    fake.route("POST", mint, (403, {"message": message}, headers))
    with pytest.raises(gh.RateLimited):
        client.installation_token()


@pytest.mark.parametrize("status", [403, 404])
def test_a_refusal_for_one_repository_is_an_api_error(env, status):
    client, fake, _, _ = env
    fake.route("GET", f"/repos/{OWNER}/a", (status, {"message": "no"}))
    with pytest.raises(gh.ApiError) as err:
        client.repository(f"{OWNER}/a")
    assert err.value.status == status


def test_5xx_retries_with_backoff_then_succeeds(env):
    client, fake, _, sleeps = env
    fake.route("GET", f"/repos/{OWNER}/a", (502, {}), (503, {}), (200, repo_json("a")))
    assert client.repository(f"{OWNER}/a").name == "a"
    assert len(sleeps) == 2 and sleeps[1] > sleeps[0] * 0.9 / 2
    assert all(0 < s <= gh.BACKOFF_CAP for s in sleeps)


def test_5xx_that_persists_is_degraded_not_a_crash(env):
    client, fake, _, sleeps = env
    fake.route("GET", f"/repos/{OWNER}/a", (500, {}))
    with pytest.raises(gh.Degraded):
        client.repository(f"{OWNER}/a")
    assert len(fake.calls("GET", f"/repos/{OWNER}/a")) == gh.RETRIES + 1
    assert len(sleeps) == gh.RETRIES


def test_dropped_connection_is_degraded(env):
    client, fake, _, _ = env
    fake.route("GET", f"/repos/{OWNER}/a", ("drop", None))
    with pytest.raises(gh.Degraded, match="network failure"):
        client.repository(f"{OWNER}/a")


@pytest.mark.parametrize("status", [200, 403, 502])
def test_a_cut_off_answer_is_retried_then_degraded(env, status):
    client, fake, _, _ = env
    fake.route("GET", f"/repos/{OWNER}/a", (status, b'{"mess', {"Content-Length": "500"}))
    with pytest.raises(gh.Degraded, match="IncompleteRead"):
        client.repository(f"{OWNER}/a")
    assert len(fake.calls("GET", f"/repos/{OWNER}/a")) == gh.RETRIES + 1


@pytest.mark.parametrize("status", [200, 502])
def test_a_stalled_answer_is_degraded(env, status):
    client, fake, _, _ = env
    client.installation_token()
    client.timeout, client.retries = 0.2, 0
    headers = {"Content-Length": "500", STALL: "1"}
    fake.route("GET", f"/repos/{OWNER}/a", (status, b"{", headers))
    with pytest.raises(gh.Degraded, match="TimeoutError"):
        client.repository(f"{OWNER}/a")


def test_a_tls_failure_while_reading_is_degraded(env, monkeypatch):
    client, _, _, _ = env

    def read(self, *_):
        raise ssl.SSLError(1, "DECRYPTION_FAILED_OR_BAD_RECORD_MAC")

    monkeypatch.setattr(gh.http.client.HTTPResponse, "read", read)
    with pytest.raises(gh.Degraded, match="SSLError"):
        client.installation_token()


@pytest.mark.parametrize(
    "body", [b"<html>Unicorn!</html>", b'{"full_name": ', b"\xff\xfe", b"", b"null"]
)
def test_a_success_that_is_not_json_is_degraded(env, body):
    client, fake, _, _ = env
    fake.route("GET", f"/repos/{OWNER}/a", (200, body, {"ETag": '"bad"'}))
    with pytest.raises(gh.Degraded, match="not a JSON object"):
        client.repository(f"{OWNER}/a")
    fake.route("GET", f"/repos/{OWNER}/a", (200, repo_json("a")))
    assert client.repository(f"{OWNER}/a").name == "a"
    assert "if-none-match" not in fake.calls("GET", f"/repos/{OWNER}/a")[-1].headers


def test_an_answer_without_an_expected_field_is_degraded(env):
    client, fake, _, _ = env
    fake.route("GET", f"/repos/{OWNER}/a", (200, {**repo_json("a"), "owner": {}}))
    with pytest.raises(gh.Degraded, match="no 'login'"):
        client.repository(f"{OWNER}/a")


def test_a_token_answer_that_is_not_json_is_degraded(env):
    client, fake, _, _ = env
    fake.route("POST", f"/app/installations/{INSTALL}/access_tokens", (201, b"<html>"))
    with pytest.raises(gh.Degraded):
        client.installation_token()


def test_unreachable_api_is_degraded(key):
    fake = FakeGitHub()
    url = fake.start()
    fake.stop()  # nothing listens on the port any more
    client = gh.GitHubClient("1", key[0], OWNER, api_url=url, sleep=lambda s: None, timeout=2)
    with pytest.raises(gh.Degraded):
        client.installation_token()


def test_per_request_timeout_is_passed(env, monkeypatch):
    client, _, _, _ = env
    seen = []

    def connect(self):
        seen.append(self.timeout)
        raise TimeoutError

    monkeypatch.setattr(gh.http.client.HTTPConnection, "connect", connect)
    with pytest.raises(gh.Degraded):
        client.installation_token()
    assert seen and all(t == 5 for t in seen)


# --- secrets stay out of logs and errors ----------------------------------


def test_token_and_jit_never_logged(env, caplog):
    client, fake, _, _ = env
    mint_route(fake)
    with caplog.at_level(logging.DEBUG):
        cfg = client.mint_jit(f"{OWNER}/a", "runnerbox-box-1-1", [])
    assert TOKEN not in caplog.text and JIT not in caplog.text
    assert TOKEN not in repr(client) and JIT not in repr(cfg)


def test_from_config_reads_the_key_file(tmp_path, key):
    path = tmp_path / "app-key.pem"
    path.write_text(key[0])
    client = gh.GitHubClient.from_config(
        {
            "GITHUB_APP_ID": "9",
            "GITHUB_APP_KEY_FILE": str(path),
            "GITHUB_OWNER": OWNER,
            "REPO_ALLOWLIST": "a,b",
        }
    )
    assert (client.app_id, client.owner, client.allowlist) == ("9", OWNER, ["a", "b"])


def pem_of(private, encryption=None) -> bytes:
    return private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        encryption or serialization.NoEncryption(),
    )


def bad_keys():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = pem_of(private)
    der = private.private_bytes(
        serialization.Encoding.DER,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    return {
        "empty": b"",
        "cut-off": pem[: len(pem) // 2],
        "der": der,
        "passphrase": pem_of(private, serialization.BestAvailableEncryption(b"x")),
        "not-rsa": pem_of(ec.generate_private_key(ec.SECP256R1())),
    }


@pytest.mark.parametrize("case", ["empty", "cut-off", "der", "passphrase", "not-rsa"])
def test_from_config_refuses_a_damaged_key(tmp_path, case):
    path = tmp_path / "app-key.pem"
    raw = bad_keys()[case]
    path.write_bytes(raw)
    values = {"GITHUB_APP_ID": "9", "GITHUB_APP_KEY_FILE": str(path), "GITHUB_OWNER": OWNER}
    with pytest.raises(ConfigError) as err:
        gh.GitHubClient.from_config(values)
    assert str(path) in str(err.value) and "not an RSA private key" in str(err.value)


# --- connections ----------------------------------------------------------


def test_reads_reuse_one_connection(env):
    client, fake, _, _ = env
    fake.route("GET", f"/repos/{OWNER}/a", (200, repo_json("a")))
    client.repository(f"{OWNER}/a")
    client.repository(f"{OWNER}/a")
    first, second = fake.calls("GET", f"/repos/{OWNER}/a")
    assert first.port == second.port


def test_a_connection_closed_while_idle_is_replaced_at_once(env):
    client, fake, _, sleeps = env
    fake.route("GET", f"/repos/{OWNER}/a", (200, repo_json("a"), {HANG_UP: "1"}))
    client.repository(f"{OWNER}/a")
    assert client.repository(f"{OWNER}/a").name == "a"
    first, second = fake.calls("GET", f"/repos/{OWNER}/a")
    assert first.port != second.port
    assert sleeps == []


def test_a_mint_never_goes_over_a_used_connection(env):
    client, fake, _, _ = env
    mint_route(fake)
    client.mint_jit(f"{OWNER}/a", "runnerbox-box-1-1", [])
    (read,) = fake.calls("GET", f"/repos/{OWNER}/a")
    (mint,) = fake.calls("POST", f"/repos/{OWNER}/a/actions/runners/generate-jitconfig")
    assert read.port != mint.port


def test_a_renamed_repository_is_followed(env):
    client, fake, _, _ = env
    moved = {"Location": f"{client.api_url}/repos/{OWNER}/b"}
    fake.route("GET", f"/repos/{OWNER}/a", (301, {"message": "Moved"}, moved))
    fake.route("GET", f"/repos/{OWNER}/b", (200, repo_json("b")))
    assert client.repository(f"{OWNER}/a").name == "b"


def test_a_redirect_to_another_host_is_not_followed(env):
    client, fake, _, _ = env
    moved = {"Location": "http://192.0.2.1/repos/x"}
    fake.route("GET", f"/repos/{OWNER}/a", (302, {"message": "Moved"}, moved))
    with pytest.raises(gh.ApiError):
        client.repository(f"{OWNER}/a")


def test_threads_share_one_token_exchange(env):
    client, fake, _, _ = env

    def slow(_):
        time.sleep(0.1)
        return {"token": TOKEN, "expires_at": iso(NOW + 3600)}

    path = f"/app/installations/{INSTALL}/access_tokens"
    fake.route("POST", path, (201, slow))
    threads = [threading.Thread(target=client.installation_token) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(fake.calls("POST", path)) == 1
