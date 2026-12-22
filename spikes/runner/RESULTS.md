# Runner spike results (design §7-S3)

Run 2026-12-22 on the test VM (Ubuntu 24.04, kernel 6.8.0-155, 2 vCPU, 3 GiB),
Docker 29.10.2 rootless, runner 2.339.1, `MemoryMax=2G`, 15 GiB slot quota.
Names, URLs and ids removed.

## Jobs (final setup: overlay, own PID namespace, socket link)

| Job | Result | Job time | Process memory | Peak with cache | CPU | Disk | Hub count |
|---|---|---|---|---|---|---|---|
| plain | Succeeded | 15 s | 160 MiB | 213 MiB | 8.3 s | 2 MiB | 93->93 |
| container | Succeeded | 38 s | 288 MiB | 1877 MiB | 36.1 s | 1620 MiB | 100->98 |
| container, no socket link | Succeeded, but the mounted Docker socket is dead | 38 s | 324 MiB | 1810 MiB | 36.2 s | 1620 MiB | 93->91 |
| services | Succeeded | 25 s | 211 MiB | 1142 MiB | 21.5 s | 837 MiB | 98->95 |
| setup-python (slot 2) with docker-build (slot 1) | Succeeded | 43 s | 249 MiB | 743 MiB | 33.9 s | 987 MiB | 95->93 for both |
| docker-build (slot 1) with setup-python (slot 2) | Succeeded | 64 s | 384 MiB | 1224 MiB | 61.1 s | 1363 MiB | 95->93 for both |
| plain, `copy` mode | Succeeded | 15 s | 157 MiB | 947 MiB | 8.5 s | 417 MiB | 93->93 |

setup-python and docker-build also ran alone, before the PID namespace was
added: 43 s / 251 / 1034 MiB / 32.8 s / 987 MiB / 100->100, and 51 s / 376 /
1817 MiB / 59.5 s / 1363 MiB / 100->97. Lowest `MemAvailable` with two slots
busy: 1763 MiB. Preparing the runner's directory: overlay 0.01 s, copy 2.33 s.

"Hub count" is Docker Hub's `ratelimit-remaining` for the VM's public address
before and after. Other machines behind that address could add to it.

## What failed first

- `ro`: `run.sh` can't create `run-helper.sh`; `Runner.Listener` stops with
  `Read-only file system : '…/_diag'`.
- Overlay mounted in the slot home: `Permission to read the directory contents
  is required for '…/runner' and each directory up the hierarchy`.
- `container` and `services` without a PID namespace: `Could not find a part
  of the path '/proc/1/cgroup'`.

## GitHub's side

The runner showed `status=online busy=True` during a job, and was gone (404)
once it exited. It kept exactly the labels minted; none for OS or
architecture were added. `.runner` in the JIT configuration holds
`DisableUpdate: True` and `Ephemeral: True`.
