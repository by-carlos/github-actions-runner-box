#!/usr/bin/env python3
"""Build the release tarball, the same bytes every time (design D17).

    python3 tools/dist.py --version 1.2.3 --out <directory> [--ref <commit>]

Writes runnerbox-<version>.tar.gz and runnerbox-<version>.tar.gz.sha256.
Everything sits under one top directory, runnerbox-<version>/. A VERSION file
there names the version: the installer records it on the box.

The content comes from the commit (HEAD unless --ref names another), never
from the working tree: uncommitted edits and untracked files can't get in.
The plan folder is left out, and so is anything named like a key, an
environment file or private notes, should one ever be committed.

The same commit and version always give the same file: entries are sorted,
owners are 0:0, modes are 644 or 755, every timestamp is the commit's, and the
compression header holds no name or time. Exit codes: 0 built, 1 failed,
2 usage error.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import re
import subprocess
import sys
import tarfile
from fnmatch import fnmatchcase
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
VERSION = re.compile(r"(0|[1-9]\d*)(\.(0|[1-9]\d*)){2}(-[0-9A-Za-z.-]+)?", re.ASCII)
VERSION_FILE = "VERSION"
EXCLUDED_DIRS = (".plan/",)
EXCLUDED_NAMES = ("*.pem", "*.key", "*.env", "HANDOFF.md")
MODES = {"100644": 0o644, "100755": 0o755}


class DistError(Exception):
    """The tarball cannot be built."""


def git(repo: Path, *args: str) -> bytes:
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=False)
    if proc.returncode != 0:
        raise DistError(f"git {args[0]}: {proc.stderr.decode(errors='replace').strip()}")
    return proc.stdout


def excluded(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return path.startswith(EXCLUDED_DIRS) or any(fnmatchcase(name, p) for p in EXCLUDED_NAMES)


def committed_files(repo: Path, commit: str) -> list[tuple[str, int, bytes]]:
    """Path, mode and content of each shipped file in the commit."""
    files = []
    for record in git(repo, "ls-tree", "-r", "-z", commit).split(b"\0"):
        if not record:
            continue
        meta, raw_path = record.split(b"\t", 1)
        mode, _, blob = meta.decode().split()
        path = raw_path.decode()
        if excluded(path):
            continue
        if mode not in MODES:
            raise DistError(f"{path}: not a regular file (mode {mode})")
        files.append((path, MODES[mode], git(repo, "cat-file", "blob", blob)))
    return files


def pack(files: list[tuple[str, int, bytes]], top: str, mtime: int) -> bytes:
    """A gzipped tar of the files under `top`, depending on nothing else."""
    tar_bytes = io.BytesIO()
    with tarfile.open(fileobj=tar_bytes, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for path, mode, content in sorted(files):
            info = tarfile.TarInfo(f"{top}/{path}")
            info.size, info.mode, info.mtime = len(content), mode, mtime
            info.uname = info.gname = "root"
            tar.addfile(info, io.BytesIO(content))
    # GzipFile, not gzip.compress(): the latter's header differs between
    # Python versions.
    packed = io.BytesIO()
    with gzip.GzipFile(filename="", fileobj=packed, mode="wb", compresslevel=9, mtime=0) as gz:
        gz.write(tar_bytes.getvalue())
    return packed.getvalue()


def build(repo: Path, version: str, out: Path, ref: str = "HEAD") -> tuple[Path, str]:
    """Write the tarball and its checksum file; return its path and SHA-256."""
    commit = git(repo, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}")
    commit_id = commit.decode().strip()
    mtime = int(git(repo, "show", "-s", "--format=%ct", commit_id))
    top = f"runnerbox-{version}"
    files = committed_files(repo, commit_id)
    if any(path == VERSION_FILE for path, _, _ in files):
        raise DistError(f"{VERSION_FILE}: the build writes this file; it must not be committed")
    data = pack([*files, (VERSION_FILE, 0o644, f"{version}\n".encode())], top, mtime)
    digest = hashlib.sha256(data).hexdigest()
    out.mkdir(parents=True, exist_ok=True)
    tarball = out / f"{top}.tar.gz"
    tarball.write_bytes(data)
    (out / f"{tarball.name}.sha256").write_text(f"{digest}  {tarball.name}\n")
    return tarball, digest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the release tarball.")
    parser.add_argument("--version", required=True, help="without the v, such as 1.2.3")
    parser.add_argument("--out", required=True, type=Path, help="directory to write to")
    parser.add_argument("--ref", default="HEAD", help="commit to build (default: HEAD)")
    args = parser.parse_args(argv)
    if not VERSION.fullmatch(args.version):
        parser.error(f"not a version: {args.version}")
    try:
        tarball, digest = build(REPO, args.version, args.out, args.ref)
    except (DistError, OSError) as error:
        print(f"dist: {error}", file=sys.stderr)
        return 1
    print(f"{digest}  {tarball}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
