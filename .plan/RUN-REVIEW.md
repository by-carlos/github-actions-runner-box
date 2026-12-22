# Run review — plan-runner-box

RUN: stopped:run-blocked
UPDATED 2026-12-22T03:09:53Z

## Blockers

- **Heartbeat, health, status file, deprecation check (S15)** — stage-stopped: S15 opened its stage PR but the driver did not merge it: GitHub reads the PR BLOCKED, not mergeable: red or missing required checks, a review rule or a conflict
  - Where to look: https://github.com/by-carlos/github-actions-runner-box/pull/20
- **Installer framework (S11)** — stage-stopped: S11 opened its stage PR but the driver did not merge it: GitHub reads the PR DIRTY, not mergeable: red or missing required checks, a review rule or a conflict
  - Where to look: https://github.com/by-carlos/github-actions-runner-box/pull/21

Not started because they wait on a blocker: Box hardening step (S13) (waits on S11), Slot units: reset, run, systemd hardening (S14) (waits on S11), Proxmox VM provisioner (S16) (waits on S11), Controller metrics page and node_exporter option (S17) (waits on S15), `doctor` and `status` (S18) (waits on S13, S14, S15), Upgrade, rollback, drain and `runner-upgrade` (S19) (waits on S14), README, threat model, CONTRIBUTING, SECURITY (S20) (waits on S13, S14, S16, S17, S18, S19), Operations guide, install guide, agent runbook (S21) (waits on S16, S17, S18, S19), Release automation (S22) (waits on S11), Live verification on a fresh test VM (S23) (waits on S16, S17, S18, S19, S20, S21, S22), Release v0.1.0 and teardown (S24) (waits on S20, S21, S23), Carry decisions out of `.plan/` (S25) (waits on S11, S13, S14, S15, S16, S17, S18, S19, S20, S21, S22, S23, S24), Plan review (SF) (waits on S25).

To carry on once each blocker is cleared: a fresh `/plan-run-local` (`driver run --resume`). To close only what is done, run `/plan-staged-rollout:plan-close` (a partial close).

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
- **OpenWrt CI-segment script (S10)** — CI-segment script: dry run by default, one batch for fw3 and fw4, re-runnable; stub-tested under dash and BusyBox ash, not run on a router · PR https://github.com/by-carlos/github-actions-runner-box/pull/19 · diff check: no frozen critical path among 8 changed path(s)
- **Controller daemon (S12)** — Daemon loop, slot state from files, atomic JIT hand-off, drain/disk/watchdog, controller unit; 62 tests

## What was not verified

- **Box hardening step (S13)** — not run (waits on S11).
- **Slot units: reset, run, systemd hardening (S14)** — not run (waits on S11).
- **Proxmox VM provisioner (S16)** — not run (waits on S11).
- **Controller metrics page and node_exporter option (S17)** — not run (waits on S15).
- **`doctor` and `status` (S18)** — not run (waits on S13, S14, S15).
- **Upgrade, rollback, drain and `runner-upgrade` (S19)** — not run (waits on S14).
- **README, threat model, CONTRIBUTING, SECURITY (S20)** — not run (waits on S13, S14, S16, S17, S18, S19).
- **Operations guide, install guide, agent runbook (S21)** — not run (waits on S16, S17, S18, S19).
- **Release automation (S22)** — not run (waits on S11; gate human, which a driver never starts).
- **Live verification on a fresh test VM (S23)** — not run (waits on S16, S17, S18, S19, S20, S21, S22; gate live, which a driver never starts).
- **Release v0.1.0 and teardown (S24)** — not run (waits on S20, S21, S23; gate human, which a driver never starts).
- **Carry decisions out of `.plan/` (S25)** — not run (waits on S11, S13, S14, S15, S16, S17, S18, S19, S20, S21, S22, S23, S24).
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

## Side-by-side decisions

None.

## Queued posts

None: nothing is waiting to be posted.

## Review findings

None yet: the final review has not recorded findings.
