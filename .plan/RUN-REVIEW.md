# Run review — plan-runner-box

RUN: running
UPDATED 2026-12-21T11:21:53Z

## Blockers

None.

## What was built

- **Repo skeleton, strict config parser, check entry point (S0)** — Skeleton, strict config readers, stubs, check entry point and pre-push hook; check passes (198 tests)
- **GitHub-side spikes §7-S2 and §7-S4 (S1)** — App approach holds; labels explicit; cut-off 63-80d after next release; expiry check parked
- **Test hypervisor: test VM behind the firewall (S2)** — CI VLAN segment on the router; test VM behind it; 30/30 root probes pass; clean-base snapshot
- **Controller GitHub client (S6)** — GitHub client: App auth, owner guard before every mint, discovery, JIT mint/delete; 35 tests
- **Failover command (S7)** — Failover command: --off/--on over a repo list, queued-run commands printed, dry run; 9 tests with mock gh
- **Controller demand logic and ledger (S9)** — Demand, round-robin, cleanup and own-prefix rule as pure functions; atomic ledger with rebuild; 76 tests · PR https://github.com/by-carlos/github-actions-runner-box/pull/9 · diff check: no frozen critical path among 6 changed path(s)

## What was not verified

- **Isolation spike §7-S1 on the test VM (S3)** — not run (todo; gate human, which a driver never starts).
- **OpenWrt spike §7-S5 (fw3 and fw4) (S4)** — not run (todo; gate live, which a driver never starts).
- **CI workflow and required-check ruleset (S5)** — not run (todo; gate human, which a driver never starts).
- **Native runner spike §7-S3 on the test VM (S8)** — not run (waits on S3; gate human, which a driver never starts).
- **OpenWrt CI-segment script (S10)** — not run (waits on S4).
- **Installer framework (S11)** — not run (waits on S3, S8).
- **Controller daemon (S12)** — not run (todo).
- **Box hardening step (S13)** — not run (waits on S3, S11).
- **Slot units: reset, run, systemd hardening (S14)** — not run (waits on S3, S8, S11).
- **Heartbeat, health, status file, deprecation check (S15)** — not run (waits on S12).
- **Proxmox VM provisioner (S16)** — not run (waits on S11).
- **Controller metrics page and node_exporter option (S17)** — not run (waits on S15).
- **`doctor` and `status` (S18)** — not run (waits on S13, S14, S15).
- **Upgrade, rollback, drain and `runner-upgrade` (S19)** — not run (waits on S12, S14).
- **README, threat model, CONTRIBUTING, SECURITY (S20)** — not run (waits on S10, S13, S14, S16, S17, S18, S19).
- **Operations guide, install guide, agent runbook (S21)** — not run (waits on S10, S16, S17, S18, S19).
- **Release automation (S22)** — not run (waits on S5, S11; gate human, which a driver never starts).
- **Live verification on a fresh test VM (S23)** — not run (waits on S16, S17, S18, S19, S20, S21, S22; gate live, which a driver never starts).
- **Release v0.1.0 and teardown (S24)** — not run (waits on S20, S21, S23; gate human, which a driver never starts).
- **Carry decisions out of `.plan/` (S25)** — not run (waits on S3, S4, S5, S8, S10, S11, S12, S13, S14, S15, S16, S17, S18, S19, S20, S21, S22, S23, S24).
- **Plan review (SF)** — not run (waits on S25).

## Defaults taken

None.

## Side-by-side decisions

None.

## Queued posts

None: nothing is waiting to be posted.

## Review findings

None yet: the final review has not recorded findings.
