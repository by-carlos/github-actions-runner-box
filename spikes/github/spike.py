#!/usr/bin/env python3
"""GitHub-side spike for design §7-S2 and §7-S4 (throwaway; removed with spikes/).

Standard library only; RS256 signing goes through the `openssl` command.

Secrets never leave the state directory (given by --state-dir or the
RUNNERBOX_SPIKE_DIR environment variable, always outside the repository):
the App key, the installation token and every encoded JIT configuration are
never printed. Values are shown as a length and a short SHA-256 prefix, and
ids and repository names as a short hash, so the output can be pasted.

Subcommands:
  form     write the manifest-flow HTML page (one form, one click on GitHub)
  convert  exchange the manifest code (typed at a hidden prompt) for the key
  check    the §7-S2 and §7-S4 checks against one installed repository
  runner   show or delete one registration kept by `check --keep`
"""

import argparse
import base64
import getpass
import hashlib
import html
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.github.com"
FORM_TARGET = "https://github.com/settings/apps/new"
SPIKE_PREFIX = "runnerbox-spike-"
SPIKE_LABEL = "runnerbox-spike"


# ---------------------------------------------------------------- helpers


def redact(value):
    """Short stable hash: lets two lines be compared without showing the value."""
    return "#" + hashlib.sha256(str(value).encode()).hexdigest()[:8]


def secret_summary(value):
    return f"len={len(value)} sha256={hashlib.sha256(value.encode()).hexdigest()[:12]}"


def b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def state_dir(args):
    path = args.state_dir or os.environ.get("RUNNERBOX_SPIKE_DIR")
    if not path:
        sys.exit("error: give --state-dir or set RUNNERBOX_SPIKE_DIR (outside the repository)")
    path = os.path.abspath(path)
    top = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], check=False, capture_output=True, text=True
    )
    if top.returncode == 0 and (path + os.sep).startswith(top.stdout.strip() + os.sep):
        sys.exit("error: the state directory must be outside the repository")
    os.makedirs(path, mode=0o700, exist_ok=True)
    return path


def write_private(path, text):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(text)


def load_json(path):
    with open(path) as fh:
        return json.load(fh)


def request(method, path, token=None, body=None, auth="Bearer"):
    url = path if path.startswith("http") else API + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    req.add_header("User-Agent", "runnerbox-spike")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"{auth} {token}")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            return resp.status, dict(resp.headers), (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as err:
        raw = err.read()
        try:
            payload = json.loads(raw) if raw else None
        except ValueError:
            payload = {"raw": raw[:200].decode(errors="replace")}
        return err.code, dict(err.headers), payload


def app_jwt(app_id, key_path):
    now = int(time.time())
    header = b64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    claims = b64url(json.dumps({"iat": now - 60, "exp": now + 540, "iss": str(app_id)}).encode())
    signing_input = f"{header}.{claims}".encode()
    sig = subprocess.run(
        ["openssl", "dgst", "-sha256", "-sign", key_path],
        input=signing_input,
        capture_output=True,
        check=True,
    ).stdout
    return f"{header}.{claims}.{b64url(sig)}"


def installation_token(sdir, owner):
    app = load_json(os.path.join(sdir, "app.json"))
    jwt = app_jwt(app["id"], os.path.join(sdir, "app-key.pem"))
    status, _, installs = request("GET", "/app/installations", jwt)
    if status != 200:
        sys.exit(f"error: list installations -> {status} {installs}")
    match = [i for i in installs if i["account"]["login"].lower() == owner.lower()]
    if not match:
        sys.exit("error: the App is not installed on that account")
    status, _, tok = request("POST", f"/app/installations/{match[0]['id']}/access_tokens", jwt)
    if status != 201:
        sys.exit(f"error: installation token -> {status} {tok}")
    return app, jwt, match[0], tok


def show(label, value):
    print(f"{label:<34} {value}")


# ---------------------------------------------------------------- form


def cmd_form(args):
    sdir = state_dir(args)
    manifest = load_json(args.manifest)
    manifest["name"] = args.name
    manifest["redirect_url"] = args.redirect_url
    state = secrets.token_urlsafe(24)
    write_private(os.path.join(sdir, "manifest-state"), state)
    page = f"""<!doctype html>
<meta charset="utf-8"><title>Create the runner-box GitHub App</title>
<p>Check the settings, then press the button. On GitHub, press
<b>Create GitHub App</b>. GitHub then sends you to the redirect page with
<code>?code=...</code> in the address bar: copy only that code.</p>
<pre>{html.escape(json.dumps(manifest, indent=2))}</pre>
<form action="{FORM_TARGET}?state={state}" method="post">
<input type="hidden" name="manifest" value="{html.escape(json.dumps(manifest), quote=True)}">
<button type="submit">Continue to GitHub</button>
</form>
"""
    out = os.path.join(sdir, "create-app.html")
    write_private(out, page)
    print(f"wrote {out}")


# ---------------------------------------------------------------- convert


def cmd_convert(args):
    sdir = state_dir(args)
    raw = getpass.getpass("redirect URL or code from the address bar (hidden): ").strip()
    query = urllib.parse.urlparse(raw).query if "://" in raw else raw.lstrip("?")
    params = urllib.parse.parse_qs(query) if "=" in query else {"code": [query]}
    code = (params.get("code") or [""])[0].strip()
    if not code:
        sys.exit("error: no code found in what was pasted")
    sent_state = (params.get("state") or [None])[0]
    state_file = os.path.join(sdir, "manifest-state")
    if sent_state is not None and os.path.exists(state_file):
        with open(state_file) as fh:
            if fh.read().strip() != sent_state:
                sys.exit("error: state does not match the page this session wrote")
    show("code read", f"len={len(code)} state={'matched' if sent_state else 'not given'}")
    status, _, body = request("POST", f"/app-manifests/{code}/conversions")
    if status != 201:
        sys.exit(f"error: conversion -> {status} {body}")
    write_private(os.path.join(sdir, "app-key.pem"), body["pem"])
    app = {
        "id": body["id"],
        "slug": body.get("slug"),
        "html_url": body["html_url"],
        "permissions": body.get("permissions"),
        "events": body.get("events"),
    }
    write_private(os.path.join(sdir, "app.json"), json.dumps(app, indent=2))
    # client_secret and webhook_secret are not needed and are not stored.
    show("App created", f"id {redact(body['id'])}")
    show("permissions", json.dumps(body.get("permissions"), sort_keys=True))
    show("events", json.dumps(body.get("events")))
    show("key stored", f"{os.path.join(sdir, 'app-key.pem')} (0600)")
    print(f"Install it on the test repository: {body['html_url']}/installations/new")


# ---------------------------------------------------------------- check


def mint(token, repo, name, labels, group_id=1):
    body = {"name": name, "runner_group_id": group_id, "labels": labels}
    return request("POST", f"/repos/{repo}/actions/runners/generate-jitconfig", token, body)


def describe_runner(runner):
    labels = [f"{lb['name']}({lb.get('type', '?')})" for lb in runner.get("labels", [])]
    return (
        f"runner {redact(runner['id'])} group={runner.get('runner_group_id')} "
        f"status={runner.get('status')} ephemeral={runner.get('ephemeral')} "
        f"labels={labels}"
    )


def cmd_check(args):
    sdir = state_dir(args)
    owner = args.repo.split("/")[0]
    repo = args.repo
    _app, jwt, inst, tok = installation_token(sdir, owner)
    token = tok["token"]

    print("== App and installation ==")
    status, _, me = request("GET", "/app", jwt)
    show("GET /app", status)
    show("app owner type", me["owner"]["type"])
    show("app permissions", json.dumps(me["permissions"], sort_keys=True))
    show("app events", json.dumps(me["events"]))
    show("installation target type", inst["target_type"])
    show("installation permissions", json.dumps(inst["permissions"], sort_keys=True))
    show("repository_selection", inst["repository_selection"])
    show("installation token", f"{secret_summary(token)} expires_at={tok['expires_at']}")
    show("token permissions", json.dumps(tok.get("permissions"), sort_keys=True))

    status, _, repos = request("GET", "/installation/repositories", token)
    show("GET /installation/repositories", status)
    for r in repos["repositories"]:
        show("  repository", f"{redact(r['full_name'])} private={r['private']}")

    status, _, rl = request("GET", "/rate_limit", token)
    show("rate limit (core)", f"limit={rl['resources']['core']['limit']}")

    print("== Polling calls (design D4) ==")
    for q in ("queued", "in_progress"):
        status, _, runs = request("GET", f"/repos/{repo}/actions/runs?status={q}", token)
        show(f"GET runs?status={q}", f"{status} total={runs.get('total_count') if runs else '?'}")
    status, _, _ = request("GET", f"/repos/{repo}/actions/runners", token)
    show("GET actions/runners", status)

    print("== JIT registration (design §7-S2) ==")
    made = []
    suffix = secrets.token_hex(3)
    cases = [
        ("custom label only", [SPIKE_LABEL]),
        ("self-hosted + custom", ["self-hosted", SPIKE_LABEL]),
    ]
    for i, (label, labels) in enumerate(cases):
        name = f"{SPIKE_PREFIX}{suffix}-{i}"
        status, _, body = mint(token, repo, name, labels)
        show(f"mint ({label})", status)
        if status != 201:
            show("  error", json.dumps(body))
            continue
        show("  encoded_jit_config", secret_summary(body["encoded_jit_config"]))
        show("  response", describe_runner(body["runner"]))
        made.append(body["runner"]["id"])
        status, _, live = request(
            "GET", f"/repos/{repo}/actions/runners/{body['runner']['id']}", token
        )
        show("  GET runner", f"{status} {describe_runner(live) if status == 200 else live}")

    status, _, body = mint(token, repo, f"{SPIKE_PREFIX}{suffix}-0", [SPIKE_LABEL])
    show("mint duplicate name", f"{status} {(body or {}).get('message')}")
    if status == 201:
        made.append(body["runner"]["id"])
    status, _, body = mint(token, repo, f"{SPIKE_PREFIX}{suffix}-g0", [SPIKE_LABEL], group_id=0)
    show("mint runner_group_id=0", f"{status} {(body or {}).get('message')}")
    if status == 201:
        made.append(body["runner"]["id"])

    kept = None
    if args.keep and made:
        kept = made.pop()
        write_private(
            os.path.join(sdir, "kept-runner.json"),
            json.dumps({"repo": repo, "id": kept, "minted_at": int(time.time())}),
        )
        show(
            "kept for the expiry check",
            f"runner {redact(kept)} minted {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}",
        )
    for rid in made:
        status, _, _ = request("DELETE", f"/repos/{repo}/actions/runners/{rid}", token)
        show("delete", f"runner {redact(rid)} -> {status}")

    print("== Runner deprecation (design §7-S4) ==")
    status, _, rel = request("GET", "/repos/actions/runner/releases/latest", token)
    latest = rel["tag_name"].lstrip("v") if status == 200 else None
    show("latest actions/runner", latest)
    for version in [v for v in (latest, args.old_version) if v]:
        status, _, dep = request(
            "GET", f"/repos/{repo}/actions/runners/deprecations/{version}", token
        )
        show(f"deprecations/{version}", f"{status} {json.dumps(dep, sort_keys=True)}")


# ---------------------------------------------------------------- deprecations


def cmd_deprecations(args):
    """Deprecation dates of the last N runner releases, next to their release dates."""
    sdir = state_dir(args)
    repo = args.repo
    _, _, _, tok = installation_token(sdir, repo.split("/")[0])
    token = tok["token"]
    status, _, rels = request("GET", f"/repos/actions/runner/releases?per_page={args.count}", token)
    if status != 200:
        sys.exit(f"error: releases -> {status}")
    for rel in rels:
        version = rel["tag_name"].lstrip("v")
        status, _, dep = request(
            "GET", f"/repos/{repo}/actions/runners/deprecations/{version}", token
        )
        dep = dep or {}
        show(
            version,
            f"published={rel['published_at']} prerelease={rel['prerelease']} "
            f"registration_deprecates_at={dep.get('registration_deprecates_at')} "
            f"runtime_deprecates_at={dep.get('runtime_deprecates_at')} ({status})",
        )


# ---------------------------------------------------------------- runner


def cmd_runner(args):
    sdir = state_dir(args)
    kept = load_json(os.path.join(sdir, "kept-runner.json"))
    repo = kept["repo"]
    _, _, _, tok = installation_token(sdir, repo.split("/")[0])
    token = tok["token"]
    age_h = (time.time() - kept["minted_at"]) / 3600
    status, _, live = request("GET", f"/repos/{repo}/actions/runners/{kept['id']}", token)
    show("kept runner age", f"{age_h:.1f}h")
    show(
        "GET runner",
        f"{status} {describe_runner(live) if status == 200 else (live or {}).get('message')}",
    )
    if args.delete and status == 200:
        status, _, _ = request("DELETE", f"/repos/{repo}/actions/runners/{kept['id']}", token)
        show("delete", status)


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--state-dir", help="outside the repository; default $RUNNERBOX_SPIKE_DIR")
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("form")
    f.add_argument("--manifest", default="docs/guide/app-manifest.json")
    f.add_argument("--name", required=True, help="App name; must be unique on GitHub")
    f.add_argument("--redirect-url", required=True)
    f.set_defaults(func=cmd_form)
    sub.add_parser("convert").set_defaults(func=cmd_convert)
    c = sub.add_parser("check")
    c.add_argument("--repo", required=True, help="owner/name of the test repository")
    c.add_argument("--keep", action="store_true", help="keep one registration for the expiry check")
    c.add_argument("--old-version", default="2.300.0")
    c.set_defaults(func=cmd_check)
    d = sub.add_parser("deprecations")
    d.add_argument("--repo", required=True)
    d.add_argument("--count", type=int, default=12)
    d.set_defaults(func=cmd_deprecations)
    r = sub.add_parser("runner")
    r.add_argument("--delete", action="store_true")
    r.set_defaults(func=cmd_runner)
    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
