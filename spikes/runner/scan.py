#!/usr/bin/env python3
"""Look for the JIT configuration in every process's command line (run as root).

usage: scan.py <file holding the configuration>
Prints counts and process names, never the value. The environment count is the
positive control: the runner's own processes must hold it there, so a scan that
could not see anything would show 0 in both.
"""

import pathlib
import sys

value = pathlib.Path(sys.argv[1]).read_bytes().strip()
# Three pieces, so a truncated or split value is still found.
mid = len(value) // 2
pieces = [value[:48], value[mid : mid + 48], value[-48:]]

seen = 0
hits = {"cmdline": [], "environ": []}
for proc in pathlib.Path("/proc").glob("[0-9]*"):
    try:
        name = (proc / "comm").read_text().strip()
        found = {k: any(p in (proc / k).read_bytes() for p in pieces) for k in hits}
    except OSError:
        continue
    seen += 1
    for kind, hit in found.items():
        if hit:
            hits[kind].append(name)
print(f"JIT scan while the job runs: {seen} processes")
print(f"  on a command line: {len(hits['cmdline'])} {sorted(hits['cmdline'])}")
print(f"  in an environment (control): {len(hits['environ'])} {sorted(hits['environ'])}")
