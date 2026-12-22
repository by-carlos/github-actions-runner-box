# Run review — plan-runner-box

RUN: stopped:gated
UPDATED 2026-12-22T12:13:30Z

## Blockers

None.

## What was built

- **Repo skeleton, strict config parser, check entry point (S0)** — Skeleton, strict config readers, stubs, check entry point and pre-push hook; check passes (198 tests)
- **GitHub-side spikes §7-S2 and §7-S4 (S1)** — App approach holds; labels explicit; cut-off 63-80d after next release; expiry check parked
- **Test hypervisor: test VM behind the firewall (S2)** — CI VLAN segment on the router; test VM behind it; 30/30 root probes pass; clean-base snapshot
- **Isolation spike §7-S1 on the test VM (S3)** — Rootless Docker per slot holds in a VM; 95/0 probes; XFS project quota; ProcSubset=pid dropped
- **OpenWrt spike §7-S5 (fw3 and fw4) (S4)** — One code path: same batch, same CI zone on fw3 (21.02.7) and fw4 (25.12.7); D13 amended; VMs removed
- **CI workflow and required-check ruleset (S5)** — CI job check on hosted runners (check entry point, actionlint, gitleaks); ruleset requires it on the plan branch
- **Controller GitHub client (S6)** — GitHub client: App auth, owner guard before every mint, discovery, JIT mint/delete; 35 tests
- **Failover command (S7)** — Failover command: --off/--on over a repo list, queued-run commands printed, dry run; 9 tests with mock gh
- **Native runner spike §7-S3 on the test VM (S8)** — Native runner 2.339.1 runs all sample jobs from an overlay in its own PID namespace; 2 GB/15 GB per slot holds; no mirror
- **Controller demand logic and ledger (S9)** — Demand, round-robin, cleanup and own-prefix rule as pure functions; atomic ledger with rebuild; 76 tests
- **OpenWrt CI-segment script (S10)** — CI-segment script: dry run by default, one batch for fw3 and fw4, re-runnable; stub-tested under dash and BusyBox ash, not run on a router
- **Installer framework (S11)** — Installer framework and first steps: dry run, exit codes 0-4, preflight, packages, users, runner, controller and key, units; 67 tests with stub commands, not run on a real box
- **Controller daemon (S12)** — Daemon loop, slot state from files, atomic JIT hand-off, drain/disk/watchdog, controller unit; 62 tests
- **Box hardening step (S13)** — Hardening step: nftables table on slot ids loaded at boot, IPv6 off, journal cap, SSH for the admin only, provisioning access removed; 37 tests, table loaded in a real kernel namespace, not run on a real box
- **Slot units: reset, run, systemd hardening (S14)** — Slot reset with quarantine, run-slot, hardened unit that needs the firewall table, config drop-in; 75 new tests with stand-ins, not run on a real box
- **Heartbeat, health, status file, deprecation check (S15)** — Heartbeat, health test, status file and daily deprecation check, wired into the daemon; 64 new tests, check passes
- **Proxmox VM provisioner (S16)** — Proxmox provisioner: VM build, strict rp_filter gate, key streamed over SSH, installer and doctor in one session; 66 tests with mocks, not run on a real host
- **Controller metrics page and node_exporter option (S17)** — Metrics page and node_exporter 1.13.1 step; names checked against OpenTelemetry; 1149 tests, not run on a real box
- **`doctor` and `status` (S18)** — Passive and active doctor (root, slot user, slot namespace), 6-hourly root probes, status for the admin user; 164 tests with stubbed probes, not run on a real box
- **Upgrade, rollback, drain and `runner-upgrade` (S19)** — Upgrade hooks: drain, slot-by-slot restart, surplus slots removed; `runner-upgrade` with automatic switch back; 32 new tests with stand-ins, not run on a real box
- **README, threat model, CONTRIBUTING, SECURITY (S20)** — README, threat model, CONTRIBUTING, SECURITY written; spikes/ removed; check passes (1149 tests)
- **Operations guide, install guide, agent runbook (S21)** — Operations guide, install guide, AGENTS.md and changelog written; anchor test added; check passes (1158 tests)
- **Release automation (S22)** — Deterministic tarball builder, release and runner-bump workflows, Dependabot; bump workflow tried on GitHub, release workflow not run (needs a tag)

## What was not verified

- **Live verification on a fresh test VM (S23)** — not run (todo; gate live, which a driver never starts).
- **Release v0.1.0 and teardown (S24)** — not run (waits on S23; gate human, which a driver never starts).
- **Carry decisions out of `.plan/` (S25)** — not run (waits on S23, S24).
- **Plan review (SF)** — not run (waits on S25).

## Defaults taken

- **the controller unit's watchdog and restart pacing** — Controller daemon (S12) took: `WatchdogSec=5min` (the loop pings after every cycle and every half interval while it waits), `Restart=on-failure`, `RestartSec=10s`, `StartLimitBurst=5` in `StartLimitIntervalSec=10min`, `RestartPreventExitStatus=2` for a bad config or unreadable key
  - Alternatives: a shorter watchdog (a single failing request with retries can take over a minute); no start limit
  - Where to look: install/systemd/runnerbox-controller.service
- **the JIT file is published by link, not rename** — Controller daemon (S12) took: `jit.tmp` is written, synced, then hard-linked to `jit` and unlinked; a link refuses to replace an existing `jit`, so a busy slot can never be given a second file
  - Alternatives: `rename` (design D4's wording), which would silently replace a file that appeared in between
  - Where to look: controller/runnerbox/slots.py `write_jit`
- **how long "neither ready nor busy" has lasted** — Controller daemon (S12) took: the controller remembers when it first saw each slot in that state; a controller restart starts the ten minutes over
  - Alternatives: the state directory's modification time, which the reset's own writes also move
  - Where to look: controller/runnerbox/slots.py `SlotReader`
- **the controller unit's sandboxing** — Controller daemon (S12) took: `ProtectSystem=strict` with `ReadWritePaths=/var/lib/runnerbox /run/runnerbox`, no capabilities, `NoNewPrivileges`, `MemoryDenyWriteExecute`, `SystemCallFilter=@system-service` minus `@privileged @resources`; unproven on the box until live verification
  - Alternatives: lighter sandboxing, added back only where the live box needs it
  - Where to look: install/systemd/runnerbox-controller.service
- **the heartbeat's wire format** — Heartbeat, health, status file, deprecation check (S15) took: a POST to `HEARTBEAT_URL` when healthy and to `<url>/fail` when not (the healthchecks.io convention), with a short text body naming each reason and its section; one attempt per cycle, 10 s timeout
  - Alternatives: query parameters such as `?status=down&msg=` (Uptime Kuma's push form), which a service of that kind needs
  - Where to look: controller/runnerbox/heartbeat.py
- **the form of the section link** — Heartbeat, health, status file, deprecation check (S15) took: the repository-relative path `docs/operations.md#<anchor>`
  - Alternatives: a full GitHub URL, which would put the account name in a tracked file
  - Where to look: controller/runnerbox/health.py `section`
- **a GitHub outage and a cut-off warning still ping success** — Heartbeat, health, status file, deprecation check (S15) took: both send a success ping whose body says so; sending nothing would make the dead-man's switch alarm
  - Alternatives: no ping during an outage; a fail ping for the 14-day warning
  - Where to look: controller/runnerbox/heartbeat.py `message`
- **when a box has no usable slots** — Heartbeat, health, status file, deprecation check (S15) took: every slot is quarantined, or neither ready nor busy for more than ten minutes (design D4's "unusable"); a slot resetting between jobs, or held by doctor, does not count against the box
  - Alternatives: D15's "ready or busy" read strictly, which would send a fail ping at every reset on a one-slot box
  - Where to look: controller/runnerbox/health.py `evaluate`
- **how a queued job's age is measured** — Heartbeat, health, status file, deprecation check (S15) took: from the first cycle that saw it queued; a controller restart starts it over
  - Alternatives: the job's `created_at` from GitHub, which needs another field in the client and trusts the box clock
  - Where to look: controller/runnerbox/health.py `QueueAges`
- **how the status file gets its admin group** — Heartbeat, health, status file, deprecation check (S15) took: the controller writes mode 0640 and never calls chown (its unit's system call filter removes it); `/run/runnerbox` must be setgid with group `runnerbox-admin`, which the installer has to set up
  - Alternatives: allow `@chown` again in the controller unit and add the group as a supplementary group
  - Where to look: controller/runnerbox/statusfile.py
- **a box config with no HEARTBEAT_URL** — Heartbeat, health, status file, deprecation check (S15) took: the controller serves jobs, logs an error at start and reports `heartbeat.configured: false`
  - Alternatives: refuse to start with exit 2, as for a missing App key
  - Where to look: controller/runnerbox/daemon.py `run`
- **the network card has no `firewall=1`** — Proxmox VM provisioner (S16) took: the card carries only the bridge and the tag, as D-27, design D12 and the test VM have it; the stage file's older wording ("with the firewall on") predates D-27
  - Alternatives: `firewall=1`, which does nothing while the datacenter firewall is off and adds a firewall bridge
  - Where to look: provisioners/proxmox-vm/provision.sh `create_vm`
- **how the provisioner knows it is talking to the new VM** — Proxmox VM provisioner (S16) took: the VM's SSH host key is read from its serial console, where cloud-init prints it, and SSH accepts only that key; no key on the console stops the run. Not yet tried on a real host
  - Alternatives: accept the first key seen on the network, which another machine on the segment could fake to receive the App key
  - Where to look: provisioners/proxmox-vm/provision.sh `watch_console`, `host_key`
- **the host must be inside TRUSTED_SSH_CIDR** — Proxmox VM provisioner (S16) took: preflight refuses (exit 3) when the host's own address is outside the range, because the box's firewall would cut the install off half-way
  - Alternatives: run the installer detached on the VM and lose its output and the doctor result
  - Where to look: provisioners/proxmox-vm/provision.sh `preflight`
- **the VM after a failed run** — Proxmox VM provisioner (S16) took: it is left as it is, with the commands to remove it printed; only a loose VLAN interface stops it
  - Alternatives: destroy it, which loses the evidence
  - Where to look: provisioners/proxmox-vm/provision.sh `on_exit`
- **how queue time and job duration are learned** — Controller metrics page and node_exporter option (S17) took: a job seen queued is looked up when it leaves the queue and again after its slot was reset; at most 5 lookups per cycle, none below 20% of the API quota
  - Alternatives: list completed workflow runs every cycle (more requests, also counts jobs never seen queued)
  - Where to look: `JobTimes` in `controller/runnerbox/metrics.py`, `job_run` in `controller/runnerbox/github.py`
- **shape of the time metrics** — Controller metrics page and node_exporter option (S17) took: a sum and a count per repository and job (Prometheus summary without quantiles), at most 50 job names per repository, the rest as `other`
  - Alternatives: histograms, with about ten times the series per job
  - Where to look: `render` and `MAX_JOBS_PER_REPO` in `controller/runnerbox/metrics.py`
- **what METRICS_LISTEN accepts** — Controller metrics page and node_exporter option (S17) took: one IPv4 address and a port; a wildcard address or a host name is a config error (exit 2)
  - Alternatives: accept a wildcard and rely on the firewall alone
  - Where to look: `parse_listen` in `controller/runnerbox/metrics.py`
- **where node_exporter listens** — Controller metrics page and node_exporter option (S17) took: port 9100 on the METRICS_LISTEN address, or on the address of the default route when there is no metrics page; setting NODE_EXPORTER back to no removes its unit
  - Alternatives: a config key of its own (would change the config contract)
  - Where to look: `install/lib/node_exporter.sh`
- **which address stands for the hypervisor in the on-link probe** — `doctor` and `status` (S18) took: `PROBE_TRUSTED_TARGET` is tried a second time straight over the wire; the config example asks for a port of the hypervisor itself
  - Alternatives: a config key of its own for the hypervisor, which D-27 and design D11 do not have
  - Where to look: install/box.env.example, controller/runnerbox/cmd_doctor.py `root_probes`
- **a doctor that finds no free slot** — `doctor` and `status` (S18) took: it waits 180 s (`--wait`), then fails, because unproven is not sound; on a busy box the operator runs it again
  - Alternatives: skip the slot probes with a warning
  - Where to look: controller/runnerbox/cmd_doctor.py `held_slot`
- **how often the timer runs the root probes** — `doctor` and `status` (S18) took: two minutes after boot and every six hours
  - Alternatives: hourly, which finds an open router sooner and adds probe traffic
  - Where to look: install/systemd/runnerbox-probe.timer
- **where the spike probe script went** — README, threat model, CONTRIBUTING, SECURITY (S20) took: moved to `docs/dev/probes.sh`, because the test VM guide still needs it before the box is installed
  - Alternatives: delete it and rely on `doctor` alone
  - Where to look: docs/dev/test-vm.md section 5
- **how the test VM guide builds the CI segment** — README, threat model, CONTRIBUTING, SECURITY (S20) took: it follows `network/openwrt/` and adds only the test VM's DHCP reservation by hand
  - Alternatives: keep a copy of the spike's uci batch under `docs/dev/`
  - Where to look: docs/dev/test-vm.md section 2
- **how to report a security problem privately** — README, threat model, CONTRIBUTING, SECURITY (S20) took: GitHub private vulnerability reporting, with a no-detail issue as the fallback
  - Alternatives: a contact address in SECURITY.md, which the no-estate-details rule argues against
  - Where to look: SECURITY.md

## Side-by-side decisions

None.

## Queued posts

None: nothing is waiting to be posted.

## Review findings

None yet: the final review has not recorded findings.
