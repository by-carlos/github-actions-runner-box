#!/usr/bin/env python3
"""Runner spike (design §7-S3), workstation side.

Dispatches one job of the test workflow, mints one JIT configuration with the
GitHub spike's code, and sends only that configuration over SSH stdin to
run-job.sh on the test VM. The App key and the tokens stay here; the
configuration is shown as a length and a short hash. The registration is
deleted afterwards if GitHub has not removed it.

usage: mint.py --state-dir <dir> --repo <owner/name> --host <user@vm> \
         [--key <ssh key>] --mode <ro|overlay|copy> [--job <name>] [--env K=V]
"""

import argparse
import base64
import importlib.util
import json
import pathlib
import secrets
import subprocess
import sys
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("spike", HERE.parent / "github" / "spike.py")
spike = importlib.util.module_from_spec(spec)
spec.loader.exec_module(spike)

PREFIX = "runnerbox-run-"
LABELS = ["self-hosted", "runnerbox"]


def gh(*args):
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def runs(repo):
    out = gh("run", "list", "--repo", repo, "--limit", "20", "--json", "databaseId,conclusion")
    return {r["databaseId"]: r["conclusion"] for r in json.loads(out)}


def dispatch(repo, job):
    before = runs(repo)
    gh("workflow", "run", "test.yml", "--repo", repo, "-f", f"job={job}")
    for _ in range(30):
        time.sleep(2)
        new = set(runs(repo)) - set(before)
        if new:
            return new.pop()
    sys.exit("error: the dispatched run did not appear")


def watch(repo, token, rid, stop, seen):
    """Record each distinct status and label set GitHub shows for the runner."""
    while not stop.wait(3):
        status, _, live = spike.request("GET", f"/repos/{repo}/actions/runners/{rid}", token)
        if status == 200:
            labels = sorted(f"{lb['name']}({lb['type']})" for lb in live["labels"])
            row = f"status={live['status']} busy={live['busy']} os={live['os']} labels={labels}"
        else:
            row = f"GET -> {status}"
        if row not in seen:
            seen.append(row)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--state-dir", required=True)
    p.add_argument("--repo", required=True)
    p.add_argument("--host", required=True)
    p.add_argument("--key")
    p.add_argument("--mode", required=True, choices=["ro", "overlay", "copy"])
    p.add_argument("--job")
    p.add_argument("--slot", default="1")
    p.add_argument("--env", action="append", default=[], help="KEY=VALUE for run-job.sh")
    p.add_argument("--log-dir", help="where to save the job log (outside the repository)")
    args = p.parse_args()

    sdir = spike.state_dir(args)
    _, _, _, tok = spike.installation_token(sdir, args.repo.split("/")[0])
    token = tok["token"]
    run = dispatch(args.repo, args.job) if args.job else None

    status, _, body = spike.mint(token, args.repo, PREFIX + secrets.token_hex(3), LABELS)
    if status != 201:
        sys.exit(f"error: mint -> {status} {(body or {}).get('message')}")
    jit, rid = body["encoded_jit_config"], body["runner"]["id"]
    print(f"== job={args.job} mode={args.mode}")
    print(f"JIT configuration: {spike.secret_summary(jit)}")
    files = json.loads(base64.b64decode(jit))
    settings = json.loads(base64.b64decode(files[".runner"]).decode("utf-8-sig"))
    flags = {k: v for k, v in settings.items() if k.lower() in ("ephemeral", "disableupdate")}
    print(f"  files {sorted(files)}; .runner keys {sorted(settings)}; {flags}")

    stop, seen = threading.Event(), []
    watcher = threading.Thread(target=watch, args=(args.repo, token, rid, stop, seen))
    watcher.start()
    ssh = ["ssh", "-o", "BatchMode=yes", "-o", "ServerAliveInterval=15"]
    if args.key:
        ssh += ["-i", args.key, "-o", "IdentitiesOnly=yes"]
    remote = ["sudo", *args.env, "sh", "spikes/runner/run-job.sh", args.slot, args.mode]
    try:
        rc = subprocess.run([*ssh, args.host, *remote], input=jit.encode(), check=False).returncode
    finally:
        stop.set()
        watcher.join()
        # DELETE answers 204 even for a runner that is already gone, so look first.
        gone, _, _ = spike.request("GET", f"/repos/{args.repo}/actions/runners/{rid}", token)
        spike.request("DELETE", f"/repos/{args.repo}/actions/runners/{rid}", token)
    print("== GitHub's view of the runner")
    for row in seen:
        print(f"  {row}")
    print(f"  after the runner exits, before our delete: GET -> {gone}")
    took_job = any("busy=True" in row for row in seen)
    if run and not took_job:
        gh("run", "cancel", str(run), "--repo", args.repo)
        print("== no runner took the job: run cancelled")
    elif run:
        for _ in range(20):
            conclusion = runs(args.repo).get(run)
            if conclusion:
                break
            time.sleep(3)
        print(f"== run conclusion: {conclusion or 'not finished'}")
        if args.log_dir and conclusion:
            log = gh("run", "view", str(run), "--repo", args.repo, "--log")
            (pathlib.Path(args.log_dir) / f"{args.job}-{args.mode}.log").write_text(log)
    sys.exit(rc)


if __name__ == "__main__":
    main()
