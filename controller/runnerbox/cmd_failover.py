"""``runnerbox failover``: move served repositories off or back onto the box (design D15, D16).

``--off`` deletes the runner-selection repository variable (``CI_RUNNER``) on
every repository, so new runs use GitHub-hosted runners; ``--on`` sets it to the
box's runner label. Jobs already queued do not move when the variable changes,
so afterwards the command lists each repository's waiting runs and prints the
``gh`` commands that cancel them, wait for the cancel to finish and re-run them.
It prints those commands and never runs them.

The command needs only a signed-in ``gh``; it never reads the box's key.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from runnerbox.cmd_status import clean

DEFAULT_VARIABLE = "CI_RUNNER"
DEFAULT_LABEL = "runnerbox"


def read_repos(positional: list[str], repos_file: str | None) -> list[str]:
    """Repositories from the arguments and the file (one per line, ``#`` comments)."""
    repos = list(positional)
    if repos_file is not None:
        text = sys.stdin.read() if repos_file == "-" else Path(repos_file).read_text()
        for line in text.splitlines():
            line = line.split("#", 1)[0].strip()
            if line:
                repos.append(line)
    seen: dict[str, None] = {}
    for repo in repos:
        seen.setdefault(repo, None)
    return list(seen)


def gh(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=False)


def change_variable(repo: str, off: bool, variable: str, label: str, dry_run: bool) -> str | None:
    """Apply the change; return None on success or the failure text."""
    if off:
        cmd = ["variable", "delete", variable, "--repo", repo]
    else:
        cmd = ["variable", "set", variable, "--body", label, "--repo", repo]
    if dry_run:
        print(f"{repo}: dry run: gh {' '.join(cmd)}")
        return None
    proc = gh(*cmd)
    if proc.returncode == 0:
        print(f"{repo}: ok: {variable} {'deleted' if off else 'set to ' + label}")
        return None
    err = (proc.stderr or proc.stdout).strip()
    if off and ("404" in err or "not found" in err.lower()):
        print(f"{repo}: ok: {variable} was already unset")
        return None
    return err or f"gh exited {proc.returncode}"


def gh_api(path: str, jq: str) -> tuple[list, str | None]:
    """Every page of an API listing, one ``@json`` value per line, and no error text.

    ``gh api`` and not ``gh run list``: the ``gh`` that Ubuntu and Debian ship
    cannot filter runs by ``pending``.
    """
    proc = gh("api", "--paginate", path, "--jq", f"{jq} | @json")
    if proc.returncode != 0:
        return [], (proc.stderr or proc.stdout).strip() or f"gh exited {proc.returncode}"
    try:
        return [json.loads(line) for line in proc.stdout.splitlines() if line], None
    except json.JSONDecodeError:
        return [], "gh api returned unreadable output"


def waiting_run_commands(repo: str) -> list[list[str]] | str:
    """One block of lines per run of the repo that waits for a runner, or an error text.

    A queued run waits as a whole. A pending or in-progress run waits when one of
    its jobs is queued; cancelling it also stops the jobs it has running.
    """
    runs: dict[int, tuple[str, str, str]] = {}
    for status in ("queued", "pending", "in_progress"):
        found, error = gh_api(
            f"repos/{repo}/actions/runs?status={status}&per_page=100",
            ".workflow_runs[] | [.id, .name, .head_branch]",
        )
        if error is not None:
            return error
        for rid, name, branch in found:
            # A run that started between two listings keeps its later status.
            runs[rid] = (name or "", branch or "", status)
    blocks: list[list[str]] = []
    for rid, (name, branch, status) in runs.items():
        block = [f"# {clean(name)} on {clean(branch)}"]
        if status != "queued":
            jobs, error = gh_api(
                f"repos/{repo}/actions/runs/{rid}/jobs?per_page=100", ".jobs[] | .status"
            )
            if error is not None:
                return error
            if "queued" not in jobs:
                continue
            block.append(
                "# warning: cancelling stops its running jobs, and the re-run repeats finished ones"
            )
        # "&&": GitHub refuses to re-run a run whose cancel has not finished.
        block.append(
            f"gh run cancel {rid} --repo {repo} && gh run watch {rid} --repo {repo}"
            f" && gh run rerun {rid} --repo {repo}"
        )
        blocks.append(block)
    return blocks


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="runnerbox failover",
        description="Move served repositories off (--off) or back onto (--on) the box.",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--off", action="store_true", help="delete the variable: use GitHub-hosted runners"
    )
    mode.add_argument("--on", action="store_true", help="set the variable: use the box")
    parser.add_argument("repos", nargs="*", metavar="OWNER/REPO", help="repositories to change")
    parser.add_argument(
        "--repos-file", metavar="FILE", help="one repository per line; '-' reads stdin"
    )
    parser.add_argument(
        "--variable", default=DEFAULT_VARIABLE, help=f"variable name (default {DEFAULT_VARIABLE})"
    )
    parser.add_argument(
        "--label", default=DEFAULT_LABEL, help=f"runner label for --on (default {DEFAULT_LABEL})"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="print what would run; change nothing"
    )
    try:
        args = parser.parse_args(argv)
    except SystemExit as exit_:
        return int(exit_.code or 0)

    try:
        repos = read_repos(args.repos, args.repos_file)
    except OSError as err:
        print(f"failover: cannot read the repository list: {err}", file=sys.stderr)
        return 2
    if not repos:
        print(
            "failover: no repositories given (pass OWNER/REPO arguments or --repos-file)",
            file=sys.stderr,
        )
        return 2

    failed = 0
    commands: list[str] = []
    for repo in repos:
        error = change_variable(repo, args.off, args.variable, args.label, args.dry_run)
        if error is not None:
            print(f"{repo}: FAILED: {error}")
            failed += 1
            continue
        if args.dry_run:
            continue
        found = waiting_run_commands(repo)
        if isinstance(found, str):
            print(f"{repo}: could not list waiting runs: {found}")
        elif found:
            print(f"{repo}: {len(found)} waiting run(s) did not move")
            commands.extend(line for block in found for line in block)
        else:
            print(f"{repo}: no waiting runs")
    if commands:
        print("\nTo move waiting runs, run these (not run for you):")
        print("\n".join(commands))
    if failed:
        print(f"failover: {failed} of {len(repos)} repositories failed", file=sys.stderr)
        return 1
    return 0
