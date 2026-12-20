# Run review — plan-runner-box

RUN: stopped:run-blocked
UPDATED 2026-12-20T21:26:43Z

## Blockers

- **Controller GitHub client (S6)** — stage-dead: S6 ended with its row still `todo`; nothing was written on its behalf; its session's last words: "I didn't start the controller GitHub client stage (S6). The session is in "don't ask" mode and denied my first Bash call, so I can't run any shell commands. The stage file is `.plan/stage-6-github-client.md`, and it has no linked issue. Everything else the stage needs runs in the shell: - **Before starting:** the preflight script (`.plan/preflight.py`, which fetches and fast-forwards the plan branch), the model and effort check (it reads `CLAUDE_EFFORT`), the estimate script and the usage chec"
  - Where to look: `.plan/LEDGER.md` › notes of S6, and `.plan/BLOCKED.md` › S6 if present
- **Failover command (S7)** — stage-dead: S7 ended with its row still `todo`; nothing was written on its behalf; its session's last words: "I couldn't start the failover stage (S7) because the Bash tool was denied. The session is in "don't ask" mode, so Bash calls aren't approved. The stage can't run without Bash. The protocol needs it for: - the preflight script, `git fetch`, and the worktree creation at protocol step 4; - the commits, the push, the stage PR, and the `finish.py` calls; - the `effortlog.py` spend check and the ticket status write. I haven't written anything. The S7 row is still `todo`, the branch and the worktree"
  - Where to look: `.plan/LEDGER.md` › notes of S7, and `.plan/BLOCKED.md` › S7 if present

Not started because they wait on a blocker: Isolation spike §7-S1 on the test VM (S3) (waits on S2), OpenWrt spike §7-S5 (fw3 and fw4) (S4) (waits on S2), Native runner spike §7-S3 on the test VM (S8) (waits on S3), Controller demand logic and ledger (S9) (waits on S6), OpenWrt CI-segment script (S10) (waits on S4), Installer framework (S11) (waits on S3, S8), Controller daemon (S12) (waits on S9), Box hardening step (S13) (waits on S3, S11), Slot units: reset, run, systemd hardening (S14) (waits on S3, S8, S11), Heartbeat, health, status file, deprecation check (S15) (waits on S12), Proxmox VM provisioner (S16) (waits on S2, S11), Controller metrics page and node_exporter option (S17) (waits on S15), `doctor` and `status` (S18) (waits on S13, S14, S15), Upgrade, rollback, drain and `runner-upgrade` (S19) (waits on S12, S14), README, threat model, CONTRIBUTING, SECURITY (S20) (waits on S10, S13, S14, S16, S17, S18, S19), Operations guide, install guide, agent runbook (S21) (waits on S7, S10, S16, S17, S18, S19), Release automation (S22) (waits on S5, S11), Live verification on a fresh test VM (S23) (waits on S16, S17, S18, S19, S20, S21, S22), Release v0.1.0 and teardown (S24) (waits on S20, S21, S23), Carry decisions out of `.plan/` (S25) (waits on S2, S3, S4, S5, S6, S7, S8, S9, S10, S11, S12, S13, S14, S15, S16, S17, S18, S19, S20, S21, S22, S23, S24), Plan review (SF) (waits on S25).

To carry on once each blocker is cleared: a fresh `/plan-run-local` (`driver run --resume`). To close only what is done, run `/plan-staged-rollout:plan-close` (a partial close).

## What was built

- **Repo skeleton, strict config parser, check entry point (S0)** — Skeleton, strict config readers, stubs, check entry point and pre-push hook; check passes (198 tests)
- **GitHub-side spikes §7-S2 and §7-S4 (S1)** — App approach holds; labels explicit; cut-off 63-80d after next release; expiry check parked

## What was not verified

- **Test hypervisor: test VM behind the firewall (S2)** — not run (todo; gate live, which a driver never starts).
- **Isolation spike §7-S1 on the test VM (S3)** — not run (waits on S2; gate human, which a driver never starts).
- **OpenWrt spike §7-S5 (fw3 and fw4) (S4)** — not run (waits on S2; gate live, which a driver never starts).
- **CI workflow and required-check ruleset (S5)** — not run (todo; gate human, which a driver never starts).
- **Native runner spike §7-S3 on the test VM (S8)** — not run (waits on S3; gate human, which a driver never starts).
- **Controller demand logic and ledger (S9)** — not run (waits on S6).
- **OpenWrt CI-segment script (S10)** — not run (waits on S4).
- **Installer framework (S11)** — not run (waits on S3, S8).
- **Controller daemon (S12)** — not run (waits on S9).
- **Box hardening step (S13)** — not run (waits on S3, S11).
- **Slot units: reset, run, systemd hardening (S14)** — not run (waits on S3, S8, S11).
- **Heartbeat, health, status file, deprecation check (S15)** — not run (waits on S12).
- **Proxmox VM provisioner (S16)** — not run (waits on S2, S11).
- **Controller metrics page and node_exporter option (S17)** — not run (waits on S15).
- **`doctor` and `status` (S18)** — not run (waits on S13, S14, S15).
- **Upgrade, rollback, drain and `runner-upgrade` (S19)** — not run (waits on S12, S14).
- **README, threat model, CONTRIBUTING, SECURITY (S20)** — not run (waits on S10, S13, S14, S16, S17, S18, S19).
- **Operations guide, install guide, agent runbook (S21)** — not run (waits on S7, S10, S16, S17, S18, S19).
- **Release automation (S22)** — not run (waits on S5, S11; gate human, which a driver never starts).
- **Live verification on a fresh test VM (S23)** — not run (waits on S16, S17, S18, S19, S20, S21, S22; gate live, which a driver never starts).
- **Release v0.1.0 and teardown (S24)** — not run (waits on S20, S21, S23; gate human, which a driver never starts).
- **Carry decisions out of `.plan/` (S25)** — not run (waits on S2, S3, S4, S5, S6, S7, S8, S9, S10, S11, S12, S13, S14, S15, S16, S17, S18, S19, S20, S21, S22, S23, S24).
- **Plan review (SF)** — not run (waits on S25).

## Defaults taken

None.

## Side-by-side decisions

None.

## Queued posts

None: nothing is waiting to be posted.

## Review findings

None yet: the final review has not recorded findings.
