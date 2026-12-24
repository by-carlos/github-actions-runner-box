#!/usr/bin/env python3
"""The one check entry point, used by every stage and by CI.

    python3 tools/check.py
        Run shellcheck, ruff (lint and format), pytest and the installer dry
        run. Exit 0 when all pass, 1 when any fails or a tool or a needed
        Python module is missing.

    python3 tools/check.py --estate-patterns <file> [--commits -- <revs>...]
        Search for estate details (private host names, addresses, owners)
        listed in a local pattern file, normally .git/info/estate-patterns,
        which is never committed. Without --commits it searches the tracked
        files; with --commits it searches the patches (for a merge, what it
        changed against all its parents), messages and authors
        of the commits `git log <revs>` lists (the pre-push hook passes the
        commits being pushed; `--commits -- --all` covers the whole
        history). Exit 0 when nothing matches, 1 on a match, 2 on a usage
        error or a missing pattern file.

Pattern file: one fixed string per line, matched case-insensitively; empty
lines and lines starting with # are skipped. A match is reported by file
and line (or commit) and the pattern's line number in the file, never by
the pattern or the matching text, so the report itself leaks nothing.

What is public about the owner anyway is blanked before matching, so an account
name can be a pattern: this repository's own "<account>/<name>" (read from the
origin URL), a GitHub noreply address in a commit's authors or message, the
account in "Merge pull request #N from <account>/<branch>", and a profile link
in NOTICE or README.md. The name anywhere else still matches, also in a link to
another of the account's repositories.
"""

from __future__ import annotations

import argparse
import importlib.util
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SAMPLE_CONFIG = REPO / "tests" / "box.env.sample"
COMMIT_MARK = "\x1e"
NOREPLY = re.compile(
    r"(?<![\w.+-])(?:\d+\+)?[\w-]+(?:\[bot\])?@users\.noreply\.github\.com(?![\w.-])"
)
MERGE_SUBJECT = re.compile(r"^(Merge pull request #\d+ from )[\w-]+/")
PROFILE_LINK = re.compile(r"https://github\.com/[\w-]+(?![\w./-])")
PROFILE_FILES = ("NOTICE", "README.md")
DIFF_HEADER = re.compile(r"^diff --(?:git a/.* b/|cc |combined )(.*)$")


def git(*args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, check=False)


# --- estate-pattern mode -------------------------------------------------------


def resolve_pattern_file(raw: str) -> Path:
    """Find the pattern file; `.git/...` also works from a linked worktree."""
    path = Path(raw)
    if not path.is_absolute():
        path = Path.cwd() / path
    if path.exists():
        return path
    parts = Path(raw).parts
    if parts and parts[0] == ".git":
        common = git("rev-parse", "--path-format=absolute", "--git-common-dir")
        if common.returncode == 0:
            candidate = Path(common.stdout.decode().strip(), *parts[1:])
            if candidate.exists():
                return candidate
    return path


def load_patterns(path: Path) -> list[tuple[int, str]]:
    patterns = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        text = line.strip()
        if text and not text.startswith("#"):
            patterns.append((number, text.lower()))
    return patterns


def find(text: str, patterns: list[tuple[int, str]]) -> list[int]:
    lowered = text.lower()
    return [number for number, pattern in patterns if pattern in lowered]


def without_profile_link(line: str, name: str | None) -> str:
    return PROFILE_LINK.sub("", line) if name in PROFILE_FILES else line


def own_repository() -> re.Pattern[str] | None:
    """Match this repository's own "<account>/<name>", public where it is hosted."""
    url = git("config", "--get", "remote.origin.url").stdout.decode().strip()
    slug = re.search(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url)
    if not slug:
        return None
    end = r"(?![\w-]|\.(?!git\b)\w)"
    return re.compile(rf"(?<![\w-]){re.escape(slug[1])}{end}", re.IGNORECASE)


def scan_tracked(patterns: list[tuple[int, str]]) -> list[str]:
    listed = git("ls-files", "-z")
    if listed.returncode != 0:
        raise SystemExit(f"check: git ls-files failed: {listed.stderr.decode().strip()}")
    own = own_repository()
    hits = []
    for name in filter(None, listed.stdout.decode().split("\0")):
        path = REPO / name
        if not path.is_file():
            continue
        text = path.read_bytes().decode("utf-8", errors="replace")
        for line_number, line in enumerate(text.splitlines(), 1):
            public = own.sub("", line) if own else line
            for pattern_number in find(without_profile_link(public, name), patterns):
                hits.append(f"{name}:{line_number}: matches pattern line {pattern_number}")
    return hits


def scan_commits(patterns: list[tuple[int, str]], revs: list[str]) -> list[str]:
    # --cc: without it a merge commit prints no patch, so text typed while
    # resolving a conflict would pass the scan.
    log = git(
        "log", "-p", "--cc", "--no-color", "--no-ext-diff",
        f"--format={COMMIT_MARK}%H%n%an <%ae>%n%cn <%ce>%n%B", *revs, "--",
    )  # fmt: skip
    if log.returncode != 0:
        raise SystemExit(f"check: git log failed: {log.stderr.decode().strip()}")
    own = own_repository()
    hits = []
    commit = "?"
    name = None  # the file of the patch being read; None in authors and message
    # Not splitlines(): it also splits on COMMIT_MARK and loses the commit id.
    for line in log.stdout.decode("utf-8", errors="replace").split("\n"):
        if line.startswith(COMMIT_MARK):
            commit = line[1:13]
            line = line[1:]
            name = None
        if header := DIFF_HEADER.match(line):
            name = header[1]
        if own:
            line = own.sub("", line)
        if name is None:
            text = MERGE_SUBJECT.sub(r"\1", NOREPLY.sub("", line))
        else:
            text = without_profile_link(line, name)
        for pattern_number in find(text, patterns):
            hit = f"commit {commit}: matches pattern line {pattern_number}"
            if hit not in hits:
                hits.append(hit)
    return hits


def estate_mode(args: argparse.Namespace) -> int:
    path = resolve_pattern_file(args.estate_patterns)
    if not path.is_file():
        print(f"check: pattern file not found: {args.estate_patterns}", file=sys.stderr)
        return 2
    patterns = load_patterns(path)
    if not patterns:
        print(f"check: pattern file has no patterns: {path}", file=sys.stderr)
        return 2
    if args.commits:
        hits = scan_commits(patterns, args.revs or ["HEAD"])
        scope = "commits " + " ".join(args.revs or ["HEAD"])
    else:
        hits = scan_tracked(patterns)
        scope = "tracked files"
    for hit in hits:
        print(hit)
    if hits:
        print(f"check: estate patterns found in {scope}: {len(hits)} match(es)")
        return 1
    print(f"check: no estate patterns in {scope} ({len(patterns)} patterns)")
    return 0


# --- full check ----------------------------------------------------------------

TOOLS = {
    "shellcheck": "install the shellcheck package (apt install shellcheck)",
    "ruff": "install ruff (pipx install ruff, or apt install ruff where packaged)",
    "bash": "install bash",
    "git": "install git",
}


# Imported by the controller and its tests, installed from apt.
MODULES = ("jwt", "cryptography")


def shell_files() -> list[str]:
    listed = git("ls-files", "-z", "--cached", "--others", "--exclude-standard")
    files = []
    for name in sorted(filter(None, listed.stdout.decode().split("\0"))):
        path = REPO / name
        if not path.is_file() or name.startswith(".plan/"):
            continue
        if name.endswith(".sh"):
            files.append(name)
            continue
        with path.open("rb") as handle:
            first = handle.readline(80)
        if first.startswith(b"#!") and first.rstrip().endswith((b"bash", b"/sh")):
            files.append(name)
    return files


def run(name: str, command: list[str]) -> tuple[bool, str]:
    proc = subprocess.run(command, cwd=REPO, capture_output=True, text=True, check=False)
    output = (proc.stdout + proc.stderr).strip()
    return proc.returncode == 0, output


def full_check() -> int:
    missing = [tool for tool in TOOLS if shutil.which(tool) is None]
    if importlib.util.find_spec("pytest") is None:
        missing.append("pytest")
    for tool in missing:
        hint = TOOLS.get(tool, "install python3-pytest (apt) or pytest (pip)")
        print(f"check: missing tool: {tool} - {hint}")
    modules = [name for name in MODULES if importlib.util.find_spec(name) is None]
    for module in modules:
        hint = "install the apt packages (apt install python3-jwt python3-cryptography)"
        print(f"check: missing module: {module} - {hint}")
    if missing or modules:
        count = len(missing) + len(modules)
        print(f"check: FAILED - {count} tool(s) or module(s) missing, nothing was run")
        return 1

    scripts = shell_files()
    checks = [
        (f"shellcheck ({len(scripts)} files)", ["shellcheck", "-x", *scripts]),
        ("ruff check", ["ruff", "check", "."]),
        ("ruff format --check", ["ruff", "format", "--check", "."]),
        ("pytest", [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]),
        (
            "installer dry run",
            ["bash", "install/install.sh", "--config", str(SAMPLE_CONFIG), "--dry-run"],
        ),
    ]
    failed = []
    for name, command in checks:
        ok, output = run(name, command)
        summary = output.splitlines()[-1] if output else ""
        print(f"== {name}: {'ok' if ok else 'FAILED'}" + (f" - {summary}" if summary else ""))
        if not ok:
            failed.append(name)
            print(output)
    if failed:
        print(f"check: FAILED - {', '.join(failed)}")
        return 1
    print(f"check: all {len(checks)} checks passed")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tools/check.py", description=__doc__.split("\n")[0])
    parser.add_argument("--estate-patterns", metavar="FILE", help="search for estate patterns")
    parser.add_argument(
        "--commits", action="store_true", help="search commits (revs after --) not files"
    )
    parser.add_argument("revs", nargs="*", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.estate_patterns:
        return estate_mode(args)
    if args.commits or args.revs:
        parser.error("--commits and revisions need --estate-patterns")
    return full_check()


if __name__ == "__main__":
    sys.exit(main())
