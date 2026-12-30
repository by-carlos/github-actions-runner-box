# Solution design — GARField

Status: **approved by the owner 2026-12-19** (licence settled 2026-12-23, Q2) · Written and reviewed 2026-12-19
(simplicity, architecture, security, operations lenses and a builder check;
28 findings folded in, see [§11](#11-review-record))

This document settles how the project is built before any code exists. Each
decision lists the options weighed, ranked best-first, with a reason marked
**verified** (and how) or **assumed**. A builder should be able to plan from
it without asking the owner anything; what is deliberately left open is in
[§9](#9-left-to-the-builder), what only the owner can answer in
[§10](#10-questions-for-the-owner).

The project is called **GARField**, the repository `github-actions-runner-box`.
Short name used below: **runnerbox** (users, paths, CLI). *Builder's call to
rename; it is not a decision.*

---

## 1. Intent

Turn **a fresh Ubuntu (later Debian) machine** — a VM (the supported
isolation), a cloud server, bare metal — into a **self-contained, hardened box that runs
ephemeral GitHub Actions self-hosted runners for many private repositories**
of one account.

Why it exists:

- **Cost.** Private-repo Actions minutes run out because every job rounds up
  to whole minutes. Self-hosted jobs cost no minutes.
- **The gap.** No ready-made, hardened, multi-repo runner box exists for a
  homelab hypervisor. Runner managers that scale (GARM, actions-runner-controller)
  need Kubernetes, LXD/Incus or a cloud provider; homelab scripts install one
  persistent runner with no Docker and no isolation.
- **Portfolio.** The repo is public and stands alone: README, threat model,
  licence, CI, releases.

The **selling point is the threat model**: whoever can push a branch to a
served repo — including AI agents using the owner's login — gets arbitrary
code execution on the box. The design makes that reach **nothing else**: not
the LAN, not the GitHub credential, not the next job, not a concurrent job.

## 2. Goals, non-goals, anti-goals

**Goals**

1. One installer, run as root on a fresh box, idempotent (re-run = upgrade or
   repair), non-interactive, with dry-run and a `doctor` check.
2. One ephemeral runner per job (just-in-time registration), for any number of
   repos on a personal account, with no idle runner per repo.
3. Container jobs (`container:`, `services:`) and `docker build` work.
4. A job can never read the GitHub credential, reach the LAN, see or touch a
   concurrent job, or leave anything behind for the next job.
5. Platform add-ons: a Proxmox provisioner and an OpenWrt CI-segment script
   first; others (Hyper-V VM, cloud-init image) can follow without touching
   the installer.
6. An agent can guide the whole deployment from `AGENTS.md`, asking for an
   explicit yes before each risky step; a human can follow the same runbook.
7. When the box is down, someone is told, and consumers can fail back to
   GitHub-hosted runners in one command per repo.

**Non-goals**

- Public repositories. A fork's pull request could run code on the box; the
  controller refuses any repo that is not private, or is a fork.
- Organisation or enterprise scale, autoscaling across machines, Windows or
  macOS runners.
- Parity with GitHub-hosted images. Jobs get Docker, git, python3, jq and
  curl; anything else comes from a `container:` image or a setup action.
- `sudo` inside jobs. Jobs run as an unprivileged user; system packages come
  from container images.
- IPv6 on the box (v1 disables it; see D8).
- An egress allowlist (jobs need GitHub, registries and package mirrors).

**Anti-goals** (would make it a failure even if it runs)

- Any long-lived credential readable by a job (this rules out the common
  "PAT in the runner container" images).
- A rootful Docker socket reachable by jobs.
- A runner that persists between jobs, or state that leaks from one job to
  the next (files, containers, images, processes, credentials).
- Anything outside the box needed to operate it (an external controller,
  a Kubernetes cluster, a hypervisor credential on the box).
- Estate details (hostnames, IPs, repo names) in this repository.

## 3. Constraints

| Constraint | Kind | Notes |
|---|---|---|
| Repo-level runners only on a personal account | **Fact** | No account-level runner pool; registration is per repository. |
| No account-level Actions variables on a personal account | **Fact** (*assumed — builder to confirm*) | Consumers set `CI_RUNNER` per repo (D16). |
| JIT config and registration tokens need the GitHub App permission **Administration: write** on the repo | **Fact** — verified on docs.github.com "Permissions required for GitHub Apps", read 2026-12-19 | The same permission can change repo settings: the key must be the best-protected thing on the box. |
| Listing runs and their jobs needs **Actions: read** | **Fact** — verified, same page; job objects carry `labels` | |
| The box has no inbound path from the internet | **Setting**, fixed for v1 | Rules out webhooks; the controller polls. |
| Jobs have root inside their containers | **Fact** of Docker | With rootless Docker this root maps to an unprivileged box user. |
| Rootless Docker needs unprivileged user namespaces | **Fact** | Inside an LXC this exposes the **hypervisor's** kernel to user-namespace bugs (the nf_tables privilege escalation CVE-2024-1086 class). See D2. |
| An LXC container shares the host kernel | **Fact** | A kernel exploit in a job reaches the hypervisor and everything it runs. A VM stops it at the guest. |
| Proxmox VMs take a cloud-init drive | **Fact** (Proxmox feature) | The VM provisioner sets user, key and address through it. |
| Docker Hub anonymous pulls: 100 per IPv4 per 6 h | **Fact** — verified by the architecture reviewer, 2026-12-19; Docker has changed this before | Shared with everything else behind the same NAT. D6. |
| Box OS for v1: Ubuntu 24.04 LTS | **Setting** | Debian 13 follows in a later release (D9). |
| Python for the controller | **Decided** by the owner 2026-12-19 | |
| Controller lives inside the box | **Decided** by the owner 2026-12-19 | Self-contained and portable. |
| Minimum: the box's own rules plus one outside layer — a CI network segment (recommended) or, on a flat LAN, a firewall the operator provides to the documented rules — proven by root probes | **Decided** by the owner 2026-12-18, amended 2026-12-21 | D8 says what each layer must block. |

## 4. Architecture

```mermaid
flowchart LR
  subgraph GH[GitHub]
    API[REST API]
  end
  subgraph SEG[CI network segment: internet only]
    subgraph BOX[runnerbox: VM or server]
      CTL["controller<br/>user: runnerbox<br/>holds App key (0400)"]
      subgraph S1["slot 1 — user rbslot1, own netns"]
        R1[runner process<br/>JIT, one job] --> D1[rootless dockerd]
        D1 --> J1[job containers]
      end
      subgraph S2["slot 2 — user rbslot2, own netns"]
        R2[runner] --> D2[rootless dockerd]
      end
      RST["slot reset<br/>(root, systemd ExecStartPre)"]
    end
  end
  CTL -- "poll jobs, mint JIT config" --> API
  CTL -- "drop JIT file into a ready slot" --> S1
  R1 -- "job traffic" --> API
  RST -. "wipe and verify slot before next job" .-> S1
  RST -.-> S2
  ROUTER[router firewall zone<br/>WAN only, private ranges rejected<br/>trusted → SSH and metrics] --- SEG
  HV["flat LAN only: operator's own firewall<br/>to the documented rules"] -.- BOX
```

How one job flows:

1. A push queues a job whose `runs-on` label matches the box's label.
2. The **controller** (unprivileged user `runnerbox`) polls each served repo
   for runs that are queued, pending or in progress, reads their jobs, and keeps
   queued jobs whose labels the box can satisfy.
3. It compares that demand with its **ledger** of runners it already handed
   out and not yet used. For the shortfall, and a slot being ready, it mints a
   single-use JIT runner config for that repo and drops it into the slot.
4. The slot's service (running as the slot's user, e.g. `rbslot1`) sees the
   file, starts its own rootless Docker daemon and the pinned runner inside
   the slot's own network namespace. GitHub hands it a job; the runner exits
   after one job (or after an idle timeout if no job comes).
5. systemd restarts the slot unit; its first step, run as **root**, kills
   every process of the slot user and its subordinate ids, wipes the slot's
   home and runtime files, **verifies** nothing is left, and only then marks
   the slot ready. A slot whose reset fails is **quarantined**, not reused.

Three privilege levels, and what each can reach:

| Level | Runs | Can read the App key | Can reach the LAN | Can affect other jobs |
|---|---|---|---|---|
| root | installer, slot reset | yes | box rules allow | yes (by design: it wipes) |
| `runnerbox` | controller | yes (owner) | no (nftables) | only by what it hands out |
| `rbslotN` | runner, rootless dockerd, jobs | **no** | **no** | **no**: own user, own netns, wiped each job |

## 5. Decisions

### D1. Repository layout and the platform seam

1. **`install/` + `controller/` core, `provisioners/<platform>-<guest>/`,
   `network/<router>/` add-ons** — *recommended*; the owner agreed this shape
   on 2026-12-19.
2. **Core as a Docker Compose stack on any Docker host** — rejected: a shared
   or rootful Docker host gives jobs the host. *Verified by the finding behind
   this project: on the shared Docker host, container jobs needed privileged
   Docker-in-Docker.*
3. **One Proxmox-only script** — rejected: the owner reframed the product as
   portable on 2026-12-19.

**The seam.** A provisioner produces a reachable fresh box, then runs
`install/install.sh` with the **box config file** and reports the installer's
exit code and `doctor` result. It applies no outside filtering: that layer is in
place before it runs, and the root probes only check it (D8, D12). It reads the same
box config for anything it must size (`SLOTS`, `SLOTS_MAX`, disk per slot), so
the two can't disagree. Its own config adds platform inputs: CPU, RAM, disk,
bridge, VLAN tag, address, firewall CIDRs. The installer's preflight checks
what the provisioner promised (uid range, slot volume, IPv6 off) and exits 3
naming the fix when it isn't there.

Proposed tree:

```
install/            install.sh, lib/*.sh, systemd/, nftables/, box.env.example, DECISIONS.md
controller/         Python package: runnerbox (controller, doctor, status)
provisioners/
  proxmox-vm/       provision.sh, provisioner.env.example, README.md
network/
  openwrt/          ci-segment.sh, network.env.example, README.md
docs/               design.md, threat-model.md, operations.md, guide/
tests/              pytest, for Python and, through subprocess, for shell
AGENTS.md README.md CHANGELOG.md CONTRIBUTING.md SECURITY.md LICENSE DECISIONS.md
```

### D2. Where jobs run inside the box (the isolation model)

The core security decision. Jobs are effectively root wherever Docker runs,
so whatever shares a Docker daemon — or a network namespace, or a uid — with
them is theirs.

1. **Controller as unprivileged user `runnerbox`; N job slots, each its own
   system user with its own rootless Docker daemon and its own network
   namespace; a root-run reset that wipes and verifies the slot between jobs,
   driven by systemd** — *recommended*. Root-in-job = `rbslotN`, which cannot
   read the key, cannot reach the LAN (D8), cannot see another slot's
   processes, files, sockets or ports, and is wiped after one job. The
   controller needs no privilege: it only writes a file into a drop directory
   it owns (D4). *Verified in a Proxmox VM (Ubuntu 24.04, Docker 29) by
   spike §7-S1, 2026-12-22: rootless Docker per slot, the per-slot network
   namespace, `/proc` hiding, the memory and disk caps and the reset all
   held. Ubuntu 24.04 restricts unprivileged user
   namespaces through AppArmor, so the installer adds a profile granting
   `userns` to `/usr/bin/rootlesskit`. Option 9 is not needed.*
2. **Controller as root (hardened systemd unit), slots as above** — fallback
   if the file-drop handshake proves fragile: one process fewer, same job
   boundary, but a bug in the controller (it parses GitHub API JSON) runs as
   root.
3. **One shared job user with one rootless daemon** — rejected: concurrent
   jobs share a daemon and namespace, so a job in repo X can tamper with repo
   Y's build next to it, and a lingering process can wait for the next job's
   config. Equivalent to option 1 with `SLOTS=1`.
4. **Per-job Sysbox system containers** — rejected: likely VM-only, and its
   maintenance pace after the Docker acquisition is unchecked (*assumed*).
5. **Two guests: controller guest on the trusted segment, job guest on the
   CI segment** — rejected: strongest separation of the key, but an extra
   component the owner ruled out.
6. **Key in the guest with rootful Docker** — rejected: any pusher gets
   Administration: write over every served repo.
7. **Controller on the hypervisor host** — rejected: root on the hypervisor,
   not portable to Hyper-V or a cloud server.
8. **A fresh guest per job through the hypervisor API** — rejected for v1:
   hypervisor credential in the controller, code tied to one hypervisor.
   Possible later provisioner.
9. **Rootless Podman with its Docker-compatible socket** — rejected for v1:
   the runner's container-job support targets Docker; Podman compatibility for
   `container:`/`services:` jobs is reported as partial (*assumed —
   unverified*). Revisit if rootless Docker fails S1 but Podman passes.
10. **gVisor (`runsc`) as the runtime of a rootful daemon** — rejected: the
    runner needs the Docker socket for container jobs, and the socket is
    rootful.

**Guest type is a security decision, not only a sizing one.** Residual risk
in option 1 is a kernel or setuid exploit (`newuidmap` is setuid; rootless
Docker needs unprivileged user namespaces). In a **VM** that stops at the
guest, where the worst case is the App key (revocable). In an **LXC** it
reaches the hypervisor host and every guest on it — likely, not theoretical,
given the history of user-namespace privilege escalations (CVE-2024-1086,
a netfilter bug that turns a local user into root, has been on CISA's
known-exploited list since May 2024 and was flagged for ransomware use in
October 2025). **Decided by the owner 2026-12-19: a VM is the supported way
to run the box.** Therefore:

- v1 ships the **`proxmox-vm`** provisioner only; no LXC provisioner is
  built;
- the README and the threat model say plainly why: a VM is the isolation
  boundary this design relies on, and the extra RAM buys containment of a
  kernel exploit — the one thing the box itself can't stop;
- the installer still runs on a bring-your-own box, but when
  `systemd-detect-virt --container` reports a container it refuses to
  continue without `ACCEPT_SHARED_HOST_KERNEL=yes`, and the docs mark that
  setup as unsupported;
- `doctor` prints the kernel version and its age.

### D3. GitHub credential

1. **A GitHub App owned by the account, installed on selected private repos**,
   permissions **Administration: write** and **Actions: read**, nothing else
   — *recommended*. Short-lived installation tokens (1 h), no human token to
   expire or leak, revocable in one place. *Permissions verified
   (docs.github.com, 2026-12-19). Verified by spike S2 (2026-12-20): an App
   owned by a personal account, installed on one selected private repo of that
   account, mints repo JIT configs with exactly these two permissions (GitHub
   adds Metadata: read itself); the polling calls of D4 succeed with them.
   The REST page names no App permission for `generate-jitconfig`, only
   "admin access to the repository": the spike is the proof.*
2. **Fine-grained PAT with Administration: write on selected repos** —
   fallback if S2 fails: simpler, but a long-lived human credential (max one
   year) tied to the owner's identity.
3. **Classic PAT (`repo` scope)** — rejected: account-wide.

Creating the App is a browser step for the owner; the docs ship a pre-filled
App manifest so it is one form and one click. An agent can drive it only
with the owner present.

**Key handling.** `/etc/runnerbox/` is `root:runnerbox` 0750; the key
`app-key.pem` is `runnerbox` 0400. The installer takes it from a path, never
echoes it, and shreds any staged copy a provisioner pushed.

**Key lifecycle** (runbook in `docs/operations.md`): add a new key in the App
settings → replace the file → `systemctl reload runnerbox-controller` →
`doctor` → delete the old key on GitHub. A `401` from GitHub is a distinct
state ("credential rejected": revoked key, suspended App, or clock skew —
`doctor` compares the box clock with GitHub's `Date` header), reported by the
heartbeat, not a crash loop. App private keys do not expire (*assumed*);
`status` shows the key fingerprint and file age.

**Token format.** Installation tokens are no longer 40 characters: the one
spike S2 received was 383 characters (GitHub's stateless `ghs_` format, in
staged rollout from 2026-04-27). The controller treats the token as an opaque
string of any length, never validates its shape, and never logs it.

**Backups.** Hypervisor backups of the box would carry the key. The Proxmox
provisioner excludes the VM from backups, and the docs say
"restore = re-provision and re-install the key", since the box holds no other
state worth keeping.

### D4. Controller

#### Discovery

1. **Poll** — *recommended*. Per served repo and cycle:
   `GET /actions/runs?status=queued`, `?status=pending` and
   `?status=in_progress` (a run held by its concurrency group can stay
   `pending` while its job is queued; jobs of a
   multi-job run queue while the run is already in progress — *verified by
   the architecture reviewer against actions-runner-controller's source*),
   then `GET /actions/runs/{id}/jobs` for those runs; keep jobs with
   `status == queued` whose labels the box satisfies. Conditional requests
   with `If-None-Match` (a `304` does not count against the rate limit), the
   repo list cached for minutes, `Retry-After` and `X-RateLimit-*` honoured.
   A fixed `POLL_INTERVAL` (default 30 s). `status` shows the remaining quota.
   *Added 2026-12-25:* four repositories are asked at once, each thread on a
   connection it keeps for reads; mints and deletes stay one at a time.
   *The installation's core limit is 5,000 requests/hour — verified by spike
   S2 from `GET /rate_limit` with an installation token (2026-12-20).*
2. **Webhook `workflow_job` events** — rejected: needs an inbound path from
   the internet. *Verified the event exists; its documented payload does not
   list labels.*
3. **One idle ephemeral runner per repo** (no polling) — fallback if polling
   proves unreliable: RAM grows with the repo list and each repo gets one
   concurrent job.

**Labels.** JIT registration takes custom labels and stores exactly the ones
given, all of type `read-only`: GitHub adds **no** label itself, not even
`self-hosted`, and no OS or architecture label at registration (*verified by
spike S2, 2026-12-20*). So the controller always passes `self-hosted` plus
`RUNNER_LABELS` explicitly, and matches a job's `runs-on` against exactly that
set. The runner adds no OS or architecture label when it connects either
(*verified* by spike §7-S3, 2026-12-22), so `RUNNER_LABELS` carries them if
jobs need them.

**Registration call.** `POST /repos/{o}/{r}/actions/runners/generate-jitconfig`
with `runner_group_id: 1` — a repo on a personal account uses the default
group, id 1; `0` is refused with `404`. A runner name already registered on
the repo is refused with `409`, so a sequence number reused after a restart
is a distinct, recoverable error: the controller rebuilds its ledger from the
API (below) and picks the next free number. The response carries the runner
id, so the ledger records it without a second call. *Verified by spike S2.*

**Repo list.** The App's installation list (`GET /installation/repositories`),
filtered by the optional `REPO_ALLOWLIST`. Before **every** mint, the
controller re-checks that the repo is private and not a fork; a repo that went
public gets its idle runners deleted and is dropped, loudly.

#### The ledger and the hand-off

The controller keeps `/var/lib/runnerbox/state.json` (written atomically:
temp file + rename): per handed-out runner its name, GitHub runner id, repo,
slot, minted-at, and whether it has taken a job. Runner names are
`runnerbox-<box>-<slot>-<seq>`; the controller only ever deletes runners with
its own prefix. On restart it rebuilds the ledger from the slot files and the
API.

- **How many to mint**: per repo, queued matching jobs minus runners handed
  out and still idle. Never more than `MAX_SLOTS_PER_REPO` (default
  `SLOTS − 1`, minimum 1) slots for one repo, and free slots are given
  round-robin across repos with demand, so one matrix can't starve the rest.
- **Idle timeout**: a runner that takes no job within `IDLE_TIMEOUT`
  (default 5 min; the job was cancelled or another slot took it) is stopped,
  its registration deleted, and the slot reset.
- **Offline registrations** with the controller's prefix that no slot holds
  are deleted after the idle timeout. An unused JIT registration is listed
  as an `offline` runner as soon as it is minted. GitHub removes an unused one
  by itself after about a day, so the controller's deletion keeps the list
  clean and GitHub's is the safety net. *One observation, not a documented limit:
  a registration minted 2026-12-20T20:44Z was still listed on 2026-12-22 at 01:46Z
  and gone at 02:06Z, about 29 hours after it was minted.*

#### Slot units and files

Two directories per slot, so root never works inside a directory a lower
privilege owns:

| Path | Owner, mode | Written by | Holds |
|---|---|---|---|
| `/run/runnerbox/state/N/` | `root:runnerbox` 0750 | root (reset) | `ready` marker, `quarantined` marker |
| `/run/runnerbox/drop/N/` | `runnerbox:rbslotN` 0750 | controller | `jit` (0640) |
| `/srv/runnerbox/slots/N/` (slot home) | `rbslotN` 0700, parent 0711 | slot user | workspace, runner copy, Docker data |
| `/run/runnerbox/xdg/N/` | `rbslotN` 0700 | slot user | rootless Docker socket; in the slot a directory of its home is mounted here (issue #45) |

Each slot is `runnerbox-slot@N.service` with `User=rbslotN`, `Restart=always`:

0. `ExecStartPre=+reset-slot --check-table N` (root): remove `ready` and fail
   unless the box's nftables table is loaded, so a slot never runs without
   layer 3 (D8). The unit also `Requires=` the unit that loads the table.
1. `ExecStartPre=+nsenter --target 1 --mount -- reset-slot N` (root, in the
   host's mount namespace: `+` alone still gets the unit's `ReadWritePaths=`,
   `BindPaths=` and `TemporaryFileSystem=` mounts, and a mount point can't be
   deleted — *found by live verification*): remove `ready` first; kill every
   process whose real, effective or saved uid is the slot user **or in its
   subordinate id range** (scan `/proc/*/status`, repeat until none); remove
   the user's crontab and at jobs; delete and recreate the slot home, the XDG
   dir and the drop dir's contents (unlink only, never follow links); delete
   files owned by the slot or its subordinate ids anywhere outside them
   (`find -xdev` on writable mounts); clear the user's keyrings. **Verify**:
   no process, no stray file. A stray search that hit an error proves
   nothing and counts as a failure, except for folders that vanished under
   it. Only then write `ready`. If anything remains,
   write `quarantined` and fail. Zombies (state `Z`) are skipped when
   killing and verifying: they can't be killed, and their parent reaps them
   once the parent is killed itself (§7-S1 lost its kill rounds to one).
   A quarantine is not retried: the slot stays out until root removes the
   marker, whose modification time is the quarantine's age (D15).
2. `ExecStart=run-slot N` (as `rbslotN`): wait for `jit` (the controller
   writes `jit.tmp` then renames, so a half-written file is never seen); start
   rootless dockerd under rootlesskit with its own network namespace and
   `--disable-host-loopback`: `dockerd-rootless.sh --exec-opt
   native.cgroupdriver=cgroupfs` with `DOCKERD_ROOTLESS_ROOTLESSKIT_NET=slirp4netns`,
   `…_PORT_DRIVER=none` (published ports stay inside the slot's namespace;
   nothing listens on the box), `…_DISABLE_HOST_LOOPBACK=true` and
   `…_DETACH_NETNS=false` (Docker 29 otherwise leaves dockerd, and
   `--network host` containers, in the box's namespace). The `systemd`
   cgroup driver needs a per-user systemd instance, which a slot unit
   doesn't have; with `cgroupfs` there are no per-container limits, and the
   unit's `MemoryMax=` binds the whole slot. Start the runner **inside that
   namespace** (`nsenter -U --preserve-credentials -m -n -t <rootlesskit
   child_pid>`) with
   the JIT config passed in the environment variable
   `ACTIONS_RUNNER_INPUT_JITCONFIG` (the runner reads and scrubs it; on the
   command line it would sit in `/proc/<pid>/cmdline` — *verified by the
   architecture reviewer in the runner's source*); enforce the job cap
   `JOB_TIMEOUT_HOURS` from the moment the job starts (the runner prints
   `Running job:`; `TERM`, then `KILL` after 30 s), and `IDLE_TIMEOUT` until a
   job arrives. Without a `jit` file for 24 h it exits, so the slot starts
   over and `RuntimeMaxSec=` can cover the wait.
3. When the runner exits, the unit stops and restarts, and step 1 runs again.
   There is no separate stop-time wipe: the reset happens before every use.

Unit settings that close the leaks between slots: `ProtectProc=invisible`,
`PrivateIPC=yes`, `RemoveIPC=yes`,
`TemporaryFileSystem=/dev/shm /run/lock`, `ProtectSystem=strict` with
`ReadWritePaths=` for the slot's own paths, `BindPaths=` that put `/tmp`,
`/var/tmp` and the XDG dir in the slot home, `InaccessiblePaths=` for the system bus and the
journal's sockets (*both amended 2026-12-25, issue #45: `PrivateTmp=yes` left the
temporary directories on the root filesystem without a cap, and the XDG dir was on
the box's `/run`*),
`UMask=0077`, `Delegate=yes`, `MemoryMax=` mandatory, `RuntimeMaxSec=` only as
an outer backstop (it counts from unit start, including the idle wait). **Not** set, because they
break rootless Docker: `ProcSubset=pid` (it hides `/proc/sys`, and
`dockerd-rootless.sh` sets `net.ipv4.ip_forward` in its namespace —
*verified by §7-S1*), `NoNewPrivileges=`, `DynamicUser=`, `PrivateDevices=`
(`newuidmap`, `/dev/net/tun`, `/dev/fuse`). Restart pacing: `RestartSec=`
with `RestartSteps=`/`RestartMaxDelaySec=`, and `StartLimitIntervalSec=0`,
so a failing slot backs off instead of landing in systemd's start-limit
`failed` state unseen. The longest delay is short (20 s), because systemd
counts the restart after a successful job too (*assumed; checked in live
verification*). The slot user can't read the box config, so the installer
writes the memory cap, the two timeouts and `RuntimeMaxSec=` into a drop-in
for the unit. *Verified in a Proxmox VM by §7-S1 (2026-12-22):
every setting above except restart pacing, `RuntimeMaxSec=` and the job
timers, which a real runner tests (§7-S3). Whether `Delegate=yes` is needed
was not tested.*

The controller derives slot state from the files: `ready` without `jit` =
free; `jit` present = busy; `quarantined`, or neither ready nor busy for more
than 10 min = **unusable**, shown in `status` and counted by the heartbeat.

#### Drain

`/run/runnerbox/drain` (root-owned) tells the controller to stop minting. The
installer uses it for upgrades (D10); an operator can use it to take the box
out of service cleanly.

#### Language and failure behaviour

Python 3 (Ubuntu 24.04 ships 3.12), standard library plus the distro packages
`python3-jwt` and `python3-cryptography` for the App's RS256 JWT — apt, not
PyPI. *Assumed: both support RS256 at the versions Ubuntu 24.04 ships.*

Config is parsed as `KEY=VALUE` lines by a strict regex — by root and by
Python alike — never sourced as shell.

API calls have per-request timeouts and retry with backoff; GitHub 5xx is
"degraded", not a crash. The controller runs under `Type=notify` with
`WatchdogSec=` and pings the systemd watchdog after each loop, while it waits
and before each attempt of a GitHub request, so a hung controller is restarted
and one that waits for a slow GitHub is not. `Restart=on-failure` with a start
limit is for real crashes only.

### D5. The runner: form and version pinning

1. **Official `actions/runner` tarball, pinned version + SHA-256, unpacked
   read-only under `/opt/runnerbox/runner/<version>`, run natively as
   `rbslotN`** — *recommended*. No image pull per job (Docker data is wiped
   every time), no third-party image, the runner can't be tampered with across
   jobs. Container jobs reach the slot's rootless daemon through
   `DOCKER_HOST`. *Verified on the test VM by spike §7-S3, 2026-12-22, with
   runner 2.339.1: a plain job, a `container:` job, a `services:` job,
   `setup-python` and `docker build` all pass. Option 2 is not needed.*
2. **Official image `ghcr.io/actions/actions-runner` pinned by digest, run on
   the slot's rootless daemon** — fallback if S3 fails: Dependabot can bump the
   digest, but the image must be loaded into a freshly wiped daemon every job,
   or cached where jobs could poison it.
3. **`myoung34/docker-github-actions-runner`** — rejected: its usual mode puts
   an access token in the job's own container (anti-goal), and it adds a
   third-party image to the supply chain.

**How the runner starts** (§7-S3; `run-slot` does this, on top of D4 step 2):

- **An overlay over the read-only tree.** The runner writes into its own
  directory (`run-helper.sh`, `_diag`, the credentials, `_work`) and won't
  start from a read-only one. `run-slot` mounts an overlay inside the slot's
  namespaces: the installed tree is the lower layer, the upper and work
  directories are in the slot home (`userxattr`; no privilege needed). It
  takes 0.01 s and no disk. Copying the tree per job also works but costs
  2.3 s and 417 MiB of slot disk each time, so it is only the fallback.
- **Mounted at `/run/runner`**, which exists only in the slot's namespace.
  The runner refuses a directory whose parents it can't list, and the parent
  of the slot homes stays 0711.
- **Its own PID namespace** (`unshare --pid --fork --kill-child
  --mount-proc`, inside the slot's namespaces). Before a `container:` or
  `services:` job the runner reads `/proc/1/cgroup`, which
  `ProtectProc=invisible` (D4) hides; without this both kinds of job fail.
  `ProtectProc=invisible` stays. When the runner exits, everything the job
  left in that namespace is killed.
- **`/run/docker.sock` linked to the slot's socket**, in the slot's namespace
  only. The runner always mounts `/var/run/docker.sock` into job containers;
  without the link they get a dead socket.
- **`RUNNER_ALLOW_RUNASROOT=1` and umask 022** for the runner. The slot user
  is uid 0 in its own user namespace, so a job sees `id` 0 without having
  root on the box. The unit's 0077 umask would hide the workspace from job
  containers with a non-root user; the slot home itself stays 0700.
- **The JIT configuration** was on no process's command line during any job.
  It stays readable in the environment of the runner's wrapper processes, for
  the same slot user, so a job can read its own: it is single-use and already
  spent by then.

**Updates.** A JIT configuration carries `DisableUpdate: True` and
`Ephemeral: True` itself (*verified by §7-S3*), so the runner can't replace
itself and no `--disableupdate` flag is needed. The REST endpoint
`GET /repos/{o}/{r}/actions/runners/deprecations/{version}` returns
`runner_version`, `registration_deprecates_at` and `runtime_deprecates_at`,
each date ISO 8601 or `null`; it answers with Administration: write
(*verified by spike S4, 2026-12-20, over the last twelve releases*). What it
showed:

- a version has **no dates while it is current**; once a newer release
  ships, `runtime_deprecates_at` appears, set **63 to 80 days after the
  newer release** (not the 30 days assumed earlier). The date is not there on
  release day: 2.338.2 still had none 11 days after 2.339.0 shipped;
- `registration_deprecates_at` is `null` for every recent version (only a
  very old version had one), so **the runtime cut-off is the one that binds**;
  a `null` date means "no cut-off announced", never "already passed".

So:

- a scheduled workflow in this repo opens a pull request bumping version +
  checksum when `actions/runner` releases (Dependabot does not track
  tarballs);
- the controller checks the deprecation dates daily, using the earlier of
  the two non-null dates: the heartbeat warns 14 days before the cut-off and
  fails 3 days before. With a cut-off 9 to 11 weeks after the next release,
  the bump workflow's pull request leaves weeks of margin before the warning;
- `runnerbox runner-upgrade <version> <sha256>` installs a new runner without
  a full release (drain, unpack, switch, keep the previous tree for rollback);
- the regular path is a new release of this repo plus re-running the
  installer.

### D6. Clean slate and caching

Per job, everything the slot user and its subordinate ids can write is
deleted and checked (D4 reset): workspace, tool cache, runner state and
credentials, Docker images, containers, volumes, networks, BuildKit cache,
temporary files, IPC objects, keyrings, crontab, at jobs.

Before the wipe, `run-slot` copies the tail of the runner's `_diag` log and
dockerd's log (capped, e.g. 256 KB) to the journal, tagged with job id and
repo and marked as untrusted text, so a failed job can still be diagnosed.

**Slot disk.** All slot homes live on their own filesystem
(`/srv/runnerbox/slots`), separate from the root filesystem that holds the
controller, the journal and the ledger, so a job that fills its disk can't
break the controller, the heartbeat or the reset. The provisioner supplies
that volume (Proxmox: a second disk sized `SLOTS ×
SLOT_DISK_GB`); on a bring-your-own box the installer requires it (preflight
exit 3) unless `SLOT_DISK_SHARED=yes` is set deliberately. The hard per-slot
cap is an **XFS project quota**: the slot filesystem is XFS mounted with
`prjquota`, each slot home gets project ID `1000 + N` with inheritance
(`xfs_quota -x -c 'project -s …'`) and a hard block limit of
`SLOT_DISK_GB`. ext4's project quota needs `quota_v2` from
`linux-modules-extra`, which the Ubuntu cloud image leaves out; XFS has it
built in. Docker's overlay data inherits the project, and a write past the
cap fails with ENOSPC ("No space left on device"), which is how XFS reports
a full project. *Verified in a Proxmox VM by §7-S1, 2026-12-22.* With
`SLOT_DISK_SHARED=yes` there is no per-slot cap unless the shared filesystem
is XFS with `prjquota`.
The controller refuses to hand out a slot when free space or inodes on the
slot filesystem fall below a threshold, and reports it.

Image caching:

1. **No cache in v1; a pull-through registry mirror later** — *recommended*.
   A wiped daemon can't be poisoned. The mirror gets built when S3 or real use
   shows more than ~50 Docker Hub pulls per 6 h (half the anonymous limit of
   100 per IPv4, which the whole LAN behind one NAT shares). Meanwhile D16
   tells consumers to prefer `ghcr.io` images pinned by digest. *Measured by
   §7-S3, 2026-12-22, from Docker Hub's own remaining count: 0 pulls for a
   job without images, 2 to 3 for a job using one or two Hub images. About 17
   to 25 such jobs in 6 h reach the threshold. Sample jobs say nothing about
   how many a real estate runs, so v1 stays without a mirror and the count is
   repeated with real jobs. Docker's own pull events undercount: images that
   `docker build` pulls don't appear there.*
2. **Keep each slot's image store across jobs** — rejected: a job can retag a
   local image (`node:22` → its own) and the next job in that slot, maybe
   another repo, runs it.
3. **One shared image store** — rejected: same poisoning across all slots.

### D7. Concurrency and sizing

- `SLOTS` in the box config (default **2**); one job per slot at a time;
  `MAX_SLOTS_PER_REPO` caps one repo's share (D4).
- `MemoryMax=` per slot is mandatory; `CPUQuota=` optional.
- **Default size: 2 GB RAM, 1 vCPU and 15 GB disk per slot**, plus 1 GB RAM
  and 10 GB for the box. The spikes' sample jobs fit in it; it is revisited
  with real consumer jobs, and the guide publishes the numbers.

Measured by §7-S3 on 2026-12-22 (2 vCPU and 3 GiB VM, `MemoryMax=2G`, 15 GiB
quota, one job at a time, the highest of the runs). "Process memory" is the highest anonymous memory
seen, sampled every second or so; "peak" also counts file cache, which the
kernel gives back under pressure. Disk is the slot's highest use, images and
workspace included.

| Sample job | Job time | Process memory | Peak | CPU time | Disk |
|---|---|---|---|---|---|
| idle slot (§7-S1) | – | – | 62 MiB (current) | 0.7 s | – |
| plain (checkout, shell) | 15 s | 160 MiB | 213 MiB | 8 s | 2 MiB |
| `container:` (`node:22-bookworm`) | 38 s | 324 MiB | 1877 MiB | 36 s | 1620 MiB |
| `services:` (PostgreSQL, Redis) | 25 s | 211 MiB | 1142 MiB | 22 s | 837 MiB |
| `setup-python` and `pip install` pandas | 43 s | 251 MiB | 1034 MiB | 33 s | 987 MiB |
| `docker build` (Go, multi-stage) | 51 s | 376 MiB | 1817 MiB | 60 s | 1363 MiB |

No job was OOM-killed. With `docker build` and `setup-python` in two slots at
once, both passed, the build took 64 s instead of 51 s, and the VM never had
less than 1.7 GiB of memory available.

### D8. Network hardening

The box needs **layer 3 (inside the box) plus exactly one layer outside the
guest**: layer 1 where the network can segment, layer 2 where it can't.
The project builds layer 1 (the router script, D13) and layer 3; layer 2 is
documented, not built. The
outside layer is what still holds when a job gets root in the VM through a
kernel exploit; layer 3 is what holds when the outside layer is
misconfigured. A root probe set (below) proves the outside layer, whichever
it is. *Amended 2026-12-21 by the owner: the hypervisor firewall is no longer
the minimum. On a segment it only repeated the router's rules, and switching
on Proxmox's datacenter firewall puts every guest and the host's own services
at risk for no extra stop.*

1. **Router segment** (recommended): a dedicated CI VLAN and firewall zone.
   - Forward to WAN only, **with a CI → WAN reject for the reject set**:
     "WAN only" alone still reaches private addresses beyond the router (the
     ONT or modem admin page, an upstream router, CGNAT neighbours).
   - Input: nothing, and no DHCP on the segment. The box has a fixed address
     and a public resolver of its own, so a job gets no map of the LAN's names.
     *Amended 2026-12-26 by the owner.* The earlier rule let DHCP in and held
     that a job could not register a hostname in the router's DNS. A job that
     is root on the box can: on a real fw3 router (DSA, no `bridge-vlan`), the
     router resolved a name sent this way. Ignoring names from the segment's
     pool is no fix, since a request that claims to be relayed from the LAN is
     answered from the LAN's pool and its name registered. With DHCP ignored on
     the segment neither request was answered (*verified* on that router). An
     ordinary job can send neither: layer 3 refuses it the router. A root probe
     asks for an address and fails on any offer, both as a new client and as a
     relayed request (`giaddr` the box, subnet selection for the trusted
     side), whose answer comes back to the box. The second sees a server that
     has no addresses for the segment but still gives out the LAN's (*verified*
     against dnsmasq in a network sandbox, 2026-12-27; not on a router). The
     installer asks the same before an upgrade and refuses on an offer.
   - IPv6 off on the CI device, and the zone's family is `any`, so the
     router's link-local address is covered too.
   - Trusted → CI on TCP 22 and, when enabled, the metrics ports (D15), which
     `METRICS_CIDR` narrows to the scraper.

   Tag the VLAN only on the hypervisor's switch port. Never turn on VLAN
   filtering for the whole LAN bridge to get it: that touches every wired and
   Wi-Fi client. On Proxmox, a `tag` on the VM's NIC, on a bridge that is not
   VLAN-aware, makes Proxmox create a per-VLAN bridge and leaves the main
   bridge alone (*verified*: admin guide, network chapter; `PVE/Network.pm`).
   That per-VLAN bridge gives the hypervisor an interface on the CI VLAN that
   still accepts IPv4, so the hypervisor needs **strict reverse-path
   filtering**. Otherwise a rooted guest can put packets straight into the
   host, one hop away, with no router in the path. The kernel uses the higher
   of `all` and the interface's own value, and on Debian and Proxmox every
   interface defaults to loose (`2`: `50-default.conf` sets `*`,
   `pve-firewall.conf` sets `all`; systemd re-applies `*` to each new
   interface, the per-VLAN bridge included). So one drop-in that sorts after
   `pve-firewall.conf` sets `all`, `default` and `*` to `1`
   (`/etc/sysctl.d/zz-runnerbox-rp-filter.conf`); `all=1` alone stays loose
   (*verified* on the test hypervisor, 2026-12-21). *Decided 2026-12-18;
   amended 2026-12-21.*
2. **Operator's own firewall** (flat LAN only), anywhere between the box and
   the LAN: at the hypervisor (its NIC firewall) or on a separate device.
   What it must do: drop all IPv6; drop outbound IPv4 to the reject set below;
   block address and MAC spoofing; inbound only SSH from the trusted CIDR,
   and the metrics ports (D15) when enabled, from the scraper. **Documented,
   not built or maintained** (amended 2026-12-21): the install guide states these rules
   and gives a Proxmox example marked untested, and the agent runbook can
   walk an operator through it, but no code writes it and no test covers it.
   The root probes are the gate: a box behind a missing or wrong layer 2
   fails `doctor` and stops handing out jobs. The guide's Proxmox example
   carries two warnings: the guest rules are inert until the datacenter
   firewall is on, and switching that on drops every host service except
   management unless the host's own rules are turned off first
   (`host.fw` `enable: 0`); it also turns on bridge filtering for every guest
   that already has `firewall=1`.
3. **nftables inside the box, matched on the slot users' uids** (`meta
   skuid`) — slot traffic to the reject set is refused, and so is slot traffic
   to the box's own addresses and `127.0.0.0/8` except the DNS stub. The
   rootless network helper (pasta or slirp4netns) runs as the slot user, so
   container traffic is covered. The box's input policy allows only SSH
   from the trusted CIDR and the metrics ports from `METRICS_CIDR` (the trusted
   CIDR while that is empty); because slot traffic to the box's
   own addresses is refused, jobs can't read the metrics either. *Verified
   by §7-S1, 2026-12-22, with slirp4netns: the set holds each slot's uid and
   its subordinate id range; probes to the reject set and the box's own
   address failed from a slot's namespace and from a job container, and the
   rules' counters matched them; DNS and HTTPS to GitHub worked with the DNS
   stub exception in place (not tested without it). Host loopback through slirp4netns
   is already stopped by `--disable-host-loopback`, so the `127.0.0.0/8` rule
   is a second stop.*

**Reject set**: `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`,
`100.64.0.0/10` (CGNAT), `169.254.0.0/16` (link-local and cloud metadata),
`192.0.0.0/24`, `198.18.0.0/15`, `224.0.0.0/4` (multicast),
`255.255.255.255/32`, **plus the router's own public address** where
known (`ROUTER_WAN_IP`, so a job can't reach the router's admin interface via
its WAN side on a flat LAN).

**IPv6 is off** in v1 in the box (sysctl) and in the outside layer (on the
CI device for layer 1, in the operator's firewall for layer 2). `doctor`
fails on any global IPv6 address or route: the private-range rules don't
cover a LAN's IPv6 prefix.

The handoff once rejected a firewall inside the guest because jobs had root
via Docker; with rootless slots that reason no longer holds, so layer 3 is
back — but **never the only layer**: the minimum deployment is layer 3 plus
layer 1 or layer 2, proven by the root probes.

**Negative probes.** `doctor` runs them twice:

- **as a slot user**, which proves layer 3;
- **as root on the box**, which layer 3's uid rules don't match, so only the
  outside layer can stop them.

Each probe must fail:

- the gateway's LAN address;
- any DHCP server: a broadcast `DHCPDISCOVER`, as a new client's and as a
  relayed one, gets no offer (root only);
- the router's public address on 22/80/443;
- **a trusted-side `host:port` known to be listening**
  (`PROBE_TRUSTED_TARGET`, required): a probe to an address where nothing
  listens fails whatever the firewall does, so only a listening target
  proves the forward path is closed;
- the hypervisor's address, reached on-link through the box's own
  interface: `doctor` tries `PROBE_TRUSTED_TARGET` that way too, so on a VM
  the target should be a port of the hypervisor itself (`doctor` cannot tell
  whether it is);
- a private address beyond the WAN;
- another slot's published port;
- the controller's files;
- any global IPv6 route.

Each set also has a control that must reach GitHub, because with a dead
network every probe looks blocked.

A failed root probe fails `doctor`, and the provisioner exits non-zero on it
(D12). A root-run timer repeats the root probes, and a failure stops
hand-outs and sends the heartbeat's `outside-layer-open` fail ping (D15).
Every boot starts with hand-outs stopped until a clean run. A
router reset, a firmware upgrade or a debugging rule is then caught within
hours, not at the next install.

### D9. Box operating system

1. **Ubuntu 24.04 LTS for v1; Debian 13 in a later release** — *recommended*.
   One OS halves the test matrix. `actions/setup-python` and similar actions
   download builds made for Ubuntu; on Debian they may not find a match
   (*assumed — tested when Debian support is added*). Four of the served
   repos use `setup-python`.
2. **Both from v1** — rejected for v1 on test cost; the installer avoids
   Ubuntu-only constructs so Debian is a matter of testing.
3. **Any systemd distro** — rejected: the installer uses apt and Docker's apt
   repository.

### D10. The installer

1. **Bash** (`set -euo pipefail`, ShellCheck-clean), one entry
   `install/install.sh --config <file> [--dry-run]`, idempotent step
   functions, documented exit codes — *recommended*. Runs on a bare box with
   no extra runtime; the work is system plumbing (apt, users, id ranges,
   systemd units, nftables), which shell does plainly.
2. **Ansible** — fallback: idempotence for free, but needs Ansible on the box
   or a control node — one more step for "bring your own box" and for an
   agent.
3. **Python** — rejected for the installer: plumbing in Python is longer than
   in shell. (The controller is Python.)

Steps (each idempotent, logged `[step] … ok/changed/fail`):

1. **Preflight**: OS, root, systemd, kernel features (user namespaces, nft),
   free disk, the slot filesystem (D6), available id range (`/proc/self/uid_map`
   ≥ `SLOTS_MAX × 65,536` plus base; else exit 3 "widen the idmap"), IPv6
   off.
2. **Packages**: Docker CE from Docker's apt repository with the rootless
   extras, `uidmap`, `python3-jwt`, `python3-cryptography`, `jq`, `git`,
   `curl`.
3. **Users and ids**: `runnerbox`, `rbslot1..N` as system users with
   `/usr/sbin/nologin`, created with `--no-subuid-assign` (or as system users,
   which get none); the installer writes their subordinate ranges itself and
   verifies they are disjoint from each other, from existing ranges and from
   real uids. Slot users are denied cron and at; sshd gets `AllowUsers
   <admin>`; no lingering, no `user@` manager (never run
   `dockerd-rootless-setuptool.sh install`).
4. **Runner**: download, verify SHA-256, unpack read-only.
5. **Controller**: install the package, the config (`root:runnerbox` 0640) and
   the key (D3).
6. **Box hardening**: nftables table, IPv6 sysctls, `/proc` hiding if box-wide,
   journald `Storage=persistent` with `SystemMaxUse=`.
7. **systemd units**, then **start**, then **`runnerbox doctor`**.

**Upgrade** = run the newer release's installer. It creates the drain flag,
waits (capped, default 30 min) until no slot holds a `jit` or is still being
reset, replaces files, keeps the previous runner tree, restarts the slots,
removes the drain flag. From the first replaced file until `doctor` has passed, a
marker on disk keeps the controller from handing out jobs. The admin asks for a
published version with `runnerbox upgrade`; a small root service checks it and
runs its installer (issue #97). The console is the emergency route.
**Rollback** = run the older release's installer the same way. Config keys
are only ever added; a removed key is ignored for one release first. Changing
`SLOTS` beyond `SLOTS_MAX` needs the provisioner (idmap) first; shrinking
`SLOTS` stops and removes the surplus slot units and users.

Exit codes: 0 ok, 1 failed step, 2 bad config, 3 preflight failed (the box
can't host it; message names the fix), 4 `doctor` failed after install.

### D11. Configuration

1. **One env-style file per component** (`box.env`, `provisioner.env`,
   `network.env`), every value `KEY=[placeholder: what goes here]` in the
   `.example` — *recommended*. Parsed by a strict `KEY=VALUE` regex in both
   Bash and Python, never sourced; lists comma-separated; matches the owner's
   template standard.
2. **TOML** — rejected: Bash can't read it without Python, and Python isn't
   there before the installer runs.
3. **YAML** — rejected: needs a parser in both languages.

Box config keys: `GITHUB_APP_ID`, `GITHUB_APP_KEY_FILE`, `GITHUB_OWNER`,
`REPO_ALLOWLIST`, `RUNNER_LABELS`, `SLOTS`, `SLOTS_MAX`,
`MAX_SLOTS_PER_REPO`, `SLOT_MEMORY_MAX`, `SLOT_DISK_GB`, `SLOT_DISK_SHARED`,
`JOB_TIMEOUT_HOURS`, `IDLE_TIMEOUT`, `POLL_INTERVAL`, `DNS_RESOLVER`,
`ROUTER_WAN_IP`, `TRUSTED_SSH_CIDR`, `PROBE_TRUSTED_TARGET` (required, D8),
`ADMIN_USER`, `ADMIN_SSH_KEYS_FILE`,
`HEARTBEAT_URL` (required), `METRICS_LISTEN`, `METRICS_CIDR`,
`NODE_EXPORTER`.

Estate values live in the consumer's own repository, never here.

### D12. Proxmox provisioner (`proxmox-vm`)

1. **Bash using `qm` and `pvesh`, run as root on the Proxmox host** —
   *recommended*. Root on the host is needed anyway (VM creation, backup
   exclusion); mirrors the installer's tooling; easy for an agent to dry-run
   and explain.
2. **OpenTofu with the `bpg/proxmox` provider** — rejected for v1:
   declarative state, but needs an API token with broad rights and a state
   file to keep. Possible later provisioner.
3. **Ansible `community.general.proxmox`** — rejected: needs a control node
   for one step.

**`proxmox-vm`**: Ubuntu 24.04 cloud image → `qm create` with a cloud-init
drive (user, SSH key, static address), NIC on `bridge`/`tag`, a second disk
for the slot filesystem → boot → copy the release, box config and key over SSH → run the installer
→ run `doctor`, and exit non-zero if any root probe gets through (D8).

**Outside layer: not the provisioner's job** (amended 2026-12-21). The
provisioner writes no firewall file and never touches the hypervisor's
firewall; the outside layer is the router segment (D13) or the operator's
own firewall (D8 layer 2, documented only). The root probes decide whether
the install passes. The preflight
refuses when the NIC has a `tag` and reverse-path filtering is not strict:
`all` and `default` must read `1`, and after boot so must the per-VLAN
bridge and its VLAN device (D8 layer 1).

**No LXC provisioner** (D2): an LXC would need host-side idmap changes and
would put the hypervisor's kernel one bug away from every job.

The provisioner excludes the VM from backups (it holds no state worth
restoring: restore = re-provision and re-install the key) and shreds its
staged copy of the key.

The provisioner never changes the host's bridges. A VLAN tag on the VM's NIC
needs no bridge change (D8 layer 1). If a host does need a **VLAN-aware
bridge** for its own reasons, that can cut every guest off the network, so
it is a documented, separately confirmed step with a rollback. So is the
`rp_filter` setting.

### D13. OpenWrt CI segment (`network/openwrt/`)

1. **A UCI script that prints a `uci batch` (dry-run by default) and applies
   it with `--apply`**: interface (IPv6 off on the device), DHCP switched off
   on it (D8), firewall zone of family `any`
   (input REJECT, forward to WAN only, plus a CI → WAN reject
   for the D8 reject set), trusted → CI rules for SSH and,
   optionally, the metrics ports (`METRICS_PORTS`, from `METRICS_CIDR` when
   set); BusyBox ash
   compatible — *recommended*. **One code path for fw3 and fw4**: the same
   batch gives the same zone on fw3 (iptables) and fw4 (nftables) (*verified*
   by §7-S5, 2026-12-22: applied unchanged to OpenWrt 21.02.7 and 25.12.7,
   every command exited 0, and the loaded rulesets match rule for rule in
   what they accept and reject; only the rule text differs, as fw4 uses sets
   and one `inet` table. The rulesets were compared, no packets were
   sent, and that batch still served DHCP). Both matter: the first deployment's
   router runs fw3; current OpenWrt ships fw4.
2. **Documentation only** — rejected: an agent must be able to carry it out.
3. **fw4 only** — rejected: would not serve the first deployment's fw3 router.

Switch-port and VLAN mapping differ by hardware (DSA `bridge-vlan` vs
`swconfig`), so the VLAN device is an **input**, with a documented step per
family, never guessed. On DSA the documented first choice is a VLAN device
on the one port the hypervisor uses (for example `lanN.<id>`), which leaves
the LAN bridge's VLAN filtering off. Whether a given switch driver passes
tagged frames that way is checked live, with a rollback over another path to
the router (*verified* on the first deployment's router, DSA on kernel 5.4
with fw3, 2026-12-21; other drivers stay *assumed* until tried). The VLAN
device input per hardware family:

- **DSA** (most current targets): an 8021q device on the hypervisor's port,
  `type 8021q`, `ifname <port>` (for example `lan4`), `vid <id>`, name
  `<port>.<id>`. The `ifname` option is accepted on both 21.02 and 25.12
  (§7-S5).
- **`swconfig`** (older targets): a `switch_vlan` with the CPU port and the
  hypervisor's port tagged, and the interface on `<cpu-device>.<id>`
  (*assumed*, not tried).
- **x86 or a plain NIC**: an 8021q device on the NIC, as for DSA (used by
  §7-S5 on virtio NICs; says nothing about switch drivers).

### D14. Access to the box

1. **SSH, key-only, to an admin user, from the trusted segment only**; the
   admin user has no sudo, reads the journal and runs `runnerbox status` and
   `runnerbox doctor --passive`. Root work goes through the hypervisor
   (`qm terminal` or the console) — *recommended*.
2. **Admin user with sudo** — rejected: whoever gets the admin key gets root;
   cloud servers have a provider console for root work.
3. **Tailscale or any tunnel on the box** — rejected: a path from an
   untrusted box into the trusted network that jobs could use.

SSH to the box is made **without agent forwarding** (`ForwardAgent no`; some
editors' remote-SSH modes forward the agent by default, *assumed*). A job
that gets root in the VM could otherwise sign with the admin's keys while a
session is open, and push to the admin's repositories. No network layer can
stop that. The docs say so, and the threat model lists it.

So the admin needs nothing privileged (an update is asked for through a socket,
D10), the controller writes a secret-free
`/run/runnerbox/status.json` (slot states, last poll, quota, key fingerprint,
runner version and deprecation dates) readable by an `runnerbox-admin` group.
`doctor --passive` reads it and checks what an unprivileged user can;
`doctor` as root (via the hypervisor, or the installer's last step) also runs
the negative probes, borrowing a free slot by setting a `hold` marker so the
probe doesn't race a hand-off.

Day-to-day status needs no box access: registrations and job history are in
the GitHub API.

### D15. Operations

**Healthy** means, each cycle: the controller authenticated to GitHub, at
least one slot is ready or busy, and the oldest queued matching job is
younger than `QUEUE_ALERT_MINUTES` (default 15).

- **Heartbeat (required)**: `HEARTBEAT_URL`, a dead-man's-switch service
  pinged over the internet egress the box already has. Healthy → success ping.
  Unhealthy → fail ping with a reason: `credential-rejected`, `rate-limited`,
  `no-usable-slots`, `queue-stuck`, `runner-cutoff-soon`, `disk-low`,
  `outside-layer-open` (a scheduled root probe got through, D8),
  `slot-quarantined-long` (a slot stayed quarantined longer than
  `QUARANTINE_ALERT_MINUTES`, default 60), `upgrade-failed` (an upgrade began
  to replace files and did not end well, D10). GitHub
  outage → `degraded` (no fail). So is a stuck queue while the box's runners
  wait and none runs a job (`github-not-assigning`), until the oldest job has
  waited 60 minutes. The fail ping carries the link to the
  matching section of `docs/operations.md`. Silence (box dead) is what the
  service alerts on.
- **Metrics: pull only** (*decided by the owner 2026-12-19*). Nothing on the
  box opens a connection toward the trusted side; the trusted side scrapes.
  Three sources, none needing a new path out of the CI zone:
  1. **The hypervisor's view of the VM** — CPU, RAM, disk I/O, network —
     from Proxmox's own metrics (its metric server or a PVE exporter). Needs
     nothing on the box and still works when the box is hung.
  2. **node_exporter on the box** (`NODE_EXPORTER=yes`, pinned version, own
     user) — the inside view: load, memory pressure, filesystems including
     the slot filesystem. Optional, for estates that already scrape
     node_exporter everywhere.
  3. **The controller's metrics page** (`METRICS_LISTEN`, Prometheus text
     format, names following OpenTelemetry's CI/CD metric conventions —
     *names to be checked against the spec by the builder*): queue time and
     job duration per repo and job, slot states, per-slot CPU and memory
     from the slot units' cgroups, API quota, heartbeat state, runner
     deprecation dates.
  Both box endpoints listen on the box's address, admitted only from
  `METRICS_CIDR`, or from the trusted CIDR while that is empty (D8), and
  unreadable by slots (D8 layer 3). The list of its own (*added 2026-12-24*)
  keeps a scraper, often a host that runs many other services, off the box's
  SSH port; before, both ports shared the trusted CIDR. **Injection guard**:
  workflow, job and branch names are written by whoever pushes, so only
  allowlisted repo names and trimmed job names (length cap, a fixed set of
  characters) become labels; branch names and commit text never do; the
  docs give the scraper `sample_limit` and `label_limit` values. Traces
  (OTLP push) are not in v1: they would need the first path from the CI
  zone toward the trusted side.
- **Logs**: journald (persistent, capped), one line per cycle summary and per
  hand-off, slot log tails before each wipe (D6).
- **Restart-loop noise**: slot units restart after every job by design;
  alert on the heartbeat, not on unit restarts.
- **`docs/operations.md`** is a v1 deliverable with a symptom → action table:
  box silent; jobs queue but nothing starts; slot quarantined; disk low;
  credential rejected; runner cut-off coming; rate-limited; GitHub outage;
  reboot mid-job; required checks blocked. `doctor` and `status` print the
  anchor of the section that applies.

**Failover for consumers** (in `operations.md` and D16): a dead box leaves
jobs queued up to GitHub's 24 h limit, and deleting the variable does not move
runs already queued. So: `runnerbox failover --off|--on` (run anywhere with
`gh`) loops `gh variable delete|set CI_RUNNER` over the served repos, then
lists queued runs to cancel and re-run.

### D16. Consumer side (what each served repo changes)

```yaml
runs-on: ${{ (github.actor != 'dependabot[bot]' && vars.CI_RUNNER) || 'ubuntu-latest' }}
timeout-minutes: 30
```

- `CI_RUNNER` is a **repository** variable holding one label, e.g.
  `runnerbox`. Unset → GitHub-hosted. *Assumed: a single string label in
  `runs-on` matches a self-hosted runner carrying it.*
- Dependabot pull requests stay on GitHub-hosted runners. A human re-running a
  Dependabot job changes `github.actor`, so the re-run lands on the box —
  acceptable (same trust as any branch), documented.
- `timeout-minutes` bounds a **running** job only; a queued job on a dead box
  waits until the heartbeat alert and `runnerbox failover --off` (D15).
- Pin actions by commit SHA and job images by digest; prefer `ghcr.io`
  images (D6); keep job names, since required checks match by name.

### D17. Releases and deployment

- Semver tags, and `-rc.N` tags for pre-releases; GitHub releases with
  `runnerbox-<version>.tar.gz` and its SHA-256. Artifact attestation in a later release.
- Consumers pin a release tag in their own infrastructure repo and run the
  provisioner or installer from it.
- `CHANGELOG.md` (Keep a Changelog), `DECISIONS.md` for durable decisions.

### D18. Public-repo basics

- **Licence**: PolyForm Noncommercial 1.0.0 (Q2).
- **Docs in v1**: `README.md` (pitch, "Is it for me?" table including the VM
  vs LXC line, architecture diagram as the hero, threat-model summary, quick
  start); `AGENTS.md` as the single agent file (working on the repo + the
  deploy/operate runbook), no `CLAUDE.md`; `docs/threat-model.md`;
  `docs/operations.md`; one `docs/guide/install.md` covering provisioners,
  router, the outside layer's required rules at router and at hypervisor
  level (D8), and consumers. `AGENTS.md` follows the same rules, so an agent
  can help an operator check or build either outside layer; the project
  builds only the router one. Per-topic guides follow as they grow.
- **CI on GitHub-hosted runners**: ShellCheck, ruff, pytest (which also runs the
  shell scripts, through subprocess), actionlint, gitleaks (allowlisting
  `*.example` and the placeholder pattern), `install.sh --dry-run`. A real
  install on a hosted VM comes in a later release.
- **Dependabot** for GitHub Actions (SHA-pinned, 7-day cooldown); the runner
  tarball is bumped by the scheduled workflow (D5).
- Placeholders: `KEY=[placeholder: what goes here]` in every template.

## 6. Threat model (summary)

Full version in `docs/threat-model.md`.

| Threat | Actor → path | Stopped by | Residual |
|---|---|---|---|
| Read the App key | malicious job → file system | key `runnerbox` 0400 in a 0750 dir; job runs as `rbslotN` | kernel or setuid exploit |
| Reach the LAN, the router, the hypervisor's management | malicious job → network | one outside layer (router zone, or the operator's own firewall on a flat LAN), box nftables, strict reverse-path filtering on the hypervisor; IPv6 off; root probes on a timer | the outside layer misconfigured **and** the job root in the VM, until the next probe run |
| Use the admin's SSH keys | job with root in the VM → a forwarded SSH agent | agent forwarding off for SSH to the box (D14) | an admin who turns it on |
| Reach services that trust the home's public address | malicious job → internet | — (egress allowlist is a non-goal) | any outside service that allowlists the network's public IP trusts jobs too |
| Persist into the next job and take its JIT config | malicious job → cron, at, SSH to localhost, processes under subordinate ids | slot users denied cron/at/SSH; reset kills by uid and subordinate range, verifies, quarantines on failure | kernel exploit |
| Read or tamper with a concurrent job | malicious job → `/proc`, loopback ports, abstract sockets, IPC, files | per-slot user, netns, `/proc` hiding, private IPC/tmp, 0700 homes | kernel exploit |
| Poison an image another job uses | malicious job → local image store | Docker data wiped per job; no shared cache in v1 | upstream registry compromise |
| Steal another repo's job by registering a runner | malicious job → GitHub API | can't mint (no key); its own JIT config is single-use and already used | — |
| Starve other repos | malicious push → many queued jobs | `MAX_SLOTS_PER_REPO`, round-robin | one repo can still use most slots |
| Fill the disk to break the box | malicious job → slot filesystem | slot data on its own filesystem; hand-out refused when low | one slot can starve other slots' disk until a per-slot cap exists |
| Run on a public repo's fork PR | outsider → pull request | private/fork check before every mint; App on selected repos only | — |
| Escape to the hypervisor | job with a kernel exploit | VM is the supported deployment | a VM escape (rare, far harder); **an unsupported LXC install likely reaches the host and every guest** |
| Poison or flood the metrics | malicious push → workflow, job and branch names | only allowlisted repo names and trimmed job names become labels; scraper sample and label limits; no push path | misleading job names in dashboards |
| Take the key from a backup | anyone with backup access | provisioners exclude `/etc/runnerbox` from backups | manual backups made outside the provisioner |
| Abuse the App permission | anyone holding the key | key never leaves the box; App scoped to selected repos | key theft = admin on served repos until revoked |

## 7. Spikes (before the build)

Each is small and throwaway, and its outcome changes the design. **No spike
runs a job until the box sits behind an outside layer of D8 (layer 1 or
layer 2) with the reject set in place.** Steps that need root on the hypervisor, the router or a browser
(App creation) are agent-guided with the owner's explicit yes each time.

| Spike | Question | If it fails |
|---|---|---|
| **S1** isolation in a Proxmox VM | Rootless dockerd per slot user; pull and run an image using uid 65534; a `services:` container; the runner inside the rootlesskit namespace with `--disable-host-loopback`; `ProtectProc`/`hidepid`; `meta skuid` filtering of container traffic; cgroup delegation for `MemoryMax`; a per-slot disk cap; the reset's uid-range kill and verify. Measure RAM/CPU/disk per slot with real consumer jobs. | Redesign D2 (e.g. rootless Podman, option 9). |
| **S2** GitHub App on a personal account | A throwaway App owned by the account, installed on one private repo, mints a repo JIT config; a runner picks up a queued job. Which `runner_group_id` a repo uses (the docs' example shows `1`); whether `self-hosted` is added automatically; whether unused JIT runners expire. | Fine-grained PAT (D3 option 2). |
| **S3** native runner per slot | `ACTIONS_RUNNER_INPUT_JITCONFIG` from the read-only tree (or a per-job copy) runs a `container:` job against the slot's `DOCKER_HOST`; `setup-python` works; count Docker Hub pulls per day of real jobs. | Official image (D5 option 2). Mirror moves into v1 if pulls exceed the threshold. |
| **S4** runner update window | What happens to a `--disableupdate` runner after a release (docs + the deprecation endpoint). | Changes the heartbeat's warning dates. |
| **S5** OpenWrt UCI on fw3 vs fw4 | The same `uci batch` gives the same zone on both. | Two code paths in `network/openwrt/`. |

## 8. Size and order of work

More than ten sessions, so it runs as a **staged rollout** on one integration
branch `feat/<slug>` off `main`. Order, so protection never trails exposure:

1. Spikes S2, S4 (no box needed), then a test box behind an outside layer
   (D8 layer 1 or 2), then S1, S3, S5.
2. Installer core with the nftables layer and `doctor`'s negative probes.
3. Controller, first increment already including the private/fork refusal,
   the ledger and the heartbeat.
4. Slot reset hardening, drain, upgrade path.
5. Provisioners, OpenWrt script.
6. Docs (README, AGENTS.md, threat model, operations, install guide), CI,
   release v0.1.0.

**Done for this repo** = release v0.1.0, installed on a test box by a
provisioner, `doctor` passing including every negative probe, and a real job
from a private test repo run on it (the screenshot for the guide). Deploying
it on the owner's estate and switching the served repos is the owner's
real finish line: it gets its own plan in the owner's private
infrastructure repo, which may name hosts and repos, and which pins a
release of this one. Nothing of that plan is written here.

## 9. Left to the builder

- Names (`runnerbox`, user, unit and path names), module layout inside
  `controller/`, test framework details.
- Exact nftables rule set and how it is loaded; exact systemd hardening set
  after S1.
- How the runner's writable state is redirected (S3).
- Default numbers after S1/S3 measurements (D7), disk thresholds, log-tail
  size.
- The registry mirror (later release, trigger in D6); Debian 13 (later
  release); IPv6 (later).

## 10. Questions for the owner

**Q1. Guest type** — settled 2026-12-19: a VM is the supported deployment; no LXC provisioner (D2, D12).

**Q2. Licence** — settled 2026-12-23: **PolyForm Noncommercial 1.0.0**.
The owner's aim: companies should not use it for free. Outside contributions
need a written agreement first, so that commercial licences can cover them.
Verified by reading the official texts, not reviewed by a lawyer. Rejected:

- *PolyForm Small Business 1.0.0*: companies under 100 people and 1M USD
  revenue would still use it for free.
- *BSL 1.1 with a non-commercial grant*: the grant is custom wording, and each
  version becomes open source within four years.
- *FSL-1.1*: forbids only competing products, so companies may run it
  internally for free.
- *An OSI open-source licence*: the Open Source Definition forbids restricting
  fields of use (assumed: the definition was not re-read).

## 11. Review record

Reviewed 2026-12-19 by four lenses (simplicity; architecture — several
components and interfaces; security — secrets and network access;
operations — an unattended service) and a builder check. No lens found the
design unsound. 28 merged findings; 26 changed the design as above.
Accepted without change, with reasons:

- *Simplicity: move rejected options to `DECISIONS.md`, keep one fallback
  each* — kept here: the owner asked for every option ranked with its reason,
  so a re-proposed option can be found with the reason it lost.
- *Simplicity: OpenWrt fw4 only* — kept fw3 and fw4: the first deployment's
  router runs fw3 (D13).

Builder questions answered in the doc: who runs the spikes (§7), what "done"
means for this repo (§8), how surplus JIT configs are handled (D4 ledger).
Settled by the owner on 2026-12-19: VM as the supported guest (D2), Ubuntu
24.04 for v1 (D9), pull-only metrics (D15). The licence was settled on 2026-12-23 (Q2).
