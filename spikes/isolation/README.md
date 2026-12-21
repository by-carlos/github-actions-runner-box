# Isolation spike (design §7-S1)

Throwaway scripts that test design D2's isolation model on the test VM: one
rootless Docker daemon per slot user, in its own network namespace, under a
hardened systemd unit. The slot units stage (S14), the installer (S11) and
the hardening step (S13) build the real thing from what this found. The README
and threat-model stage removes `spikes/` (plan D-3).

| File | Runs as | Does |
|---|---|---|
| `setup.sh <disk>` | root, once | rootless Docker from Docker's apt repository, an AppArmor profile for rootlesskit, slot users `rbslot1`/`rbslot2` with disjoint subordinate id ranges, the slot filesystem (XFS, project quotas), the layer-3 nftables table |
| `spike.sh <targets> <box address>` | root | resets both slots, starts their daemons, runs every probe, prints a PASS/FAIL table |
| `reset-slot.sh <N>` | root | prototype of the slot reset: kill by uid range, wipe, delete strays, verify, `ready` or `quarantined` |

The targets file is the test-VM probe set (`spikes/test-vm/probes.sh`
format). It names estate addresses, so it is never committed. Results:
[`RESULTS.md`](RESULTS.md).

## What it found

- **The model holds in a VM.** Every probe passed: no path to the reject set,
  the gateway, the router, the box's own address or host loopback, from a
  slot's namespace or a job container; no view of another slot's processes,
  home, Docker socket, `/tmp`, SysV IPC or abstract sockets; a slot can't
  open a listener in the host network namespace.
- **AppArmor.** Ubuntu 24.04 sets
  `kernel.apparmor_restrict_unprivileged_userns=1`, so `/usr/bin/rootlesskit`
  needs a profile granting `userns` (`setup.sh` writes it).
- **`ProcSubset=pid` breaks rootless Docker.** `dockerd-rootless.sh` sets
  `net.ipv4.ip_forward` inside its namespace, and `/proc/sys` is hidden. Use
  `ProtectProc=invisible` alone; that is what hides other slots' processes.
- **Cgroup driver.** Docker's default `systemd` driver needs a per-user
  systemd instance, which a system unit with `User=` doesn't have, so every
  `docker run` fails. With `--exec-opt native.cgroupdriver=cgroupfs` the
  daemon runs without cgroups (no per-container `--memory`), and the slot
  unit's `MemoryMax=` binds the whole slot: a container over the cap is
  OOM-killed (exit 137) and the daemon survives.
- **Detached network namespace.** Docker 29's `dockerd-rootless.sh` defaults
  to `--detach-netns`, which keeps dockerd in the host's network namespace.
  `DOCKERD_ROOTLESS_ROOTLESSKIT_DETACH_NETNS=false` keeps dockerd, and any
  `--network host` container, in the slot's namespace.
- **Port driver `none`.** Published ports (`services:` with `ports:`) are
  reachable inside the slot's namespace at `127.0.0.1`, and nothing listens
  in the host's namespace.
- **Disk cap: XFS project quotas.** ext4 project quotas need `quota_v2` from
  `linux-modules-extra`, which the Ubuntu cloud image leaves out; XFS has
  quota built in. The project ID set on the slot home with inheritance
  carries into Docker's overlay data. A write past the cap stops there with
  ENOSPC: XFS reports a full project as "No space left on device".
- **Reset.** Kill by uid and subordinate id range, then `find -xdev` on
  writable mounts, works; verification catches an undeletable stray file and
  quarantines. A killed process can sit as a zombie until its parent reaps
  it, and the prototype spent its 20 kill rounds on one: the real reset must
  skip processes in state `Z`.

## Flags `run-slot` uses (S14)

    DOCKERD_ROOTLESS_ROOTLESSKIT_NET=slirp4netns
    DOCKERD_ROOTLESS_ROOTLESSKIT_PORT_DRIVER=none
    DOCKERD_ROOTLESS_ROOTLESSKIT_DISABLE_HOST_LOOPBACK=true
    DOCKERD_ROOTLESS_ROOTLESSKIT_DETACH_NETNS=false
    dockerd-rootless.sh --exec-opt native.cgroupdriver=cgroupfs
    # the runner, inside the slot's namespaces:
    nsenter -U --preserve-credentials -m -n -t "$(cat "$XDG_RUNTIME_DIR/dockerd-rootless/child_pid")" -- <runner>

## Not tested here

`NoNewPrivileges=` and `PrivateDevices=` (left unset, as design D4 says);
whether `Delegate=yes` is needed (set, not tested without it); restart
pacing; keyrings, crontab and at jobs in the reset (the code is there, but
nothing was planted); pasta instead of slirp4netns; a real runner and job
(the runner spike, S8).
