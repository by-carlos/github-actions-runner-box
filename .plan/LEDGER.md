# Runner box — build ledger

Statuses: `todo → doing → done`, plus `blocked` (waiting on a human or an
external gate — the stage becomes a runbook) and `skipped` (decided against,
one-line reason). Partial completion is a normal, resumable state.

Keep table rows to **ONE line** — detail goes in the notes block below, never
in a table cell. Sessions read the status table plus only the notes blocks of
the stages they `depend` on (the final review stage reads all of it). Update
your stage's row and notes block at the end of every session (Operating
protocol, finish protocol).

## Status

| Stage | Status | Verified | Date | Result |
|---|---|---|---|---|
| S0 Repo skeleton, strict config parser, check entry point | todo | — | — | — |
| S1 GitHub-side spikes §7-S2 and §7-S4 | doing | — | — | — |
| S2 Test hypervisor: test VM behind the firewall | todo | — | — | — |
| S3 Isolation spike §7-S1 on the test VM | todo | — | — | — |
| S4 OpenWrt spike §7-S5 (fw3 and fw4) | todo | — | — | — |
| S5 CI workflow and required-check ruleset | todo | — | — | — |
| S6 Controller GitHub client | todo | — | — | — |
| S7 Failover command | todo | — | — | — |
| S8 Native runner spike §7-S3 on the test VM | todo | — | — | — |
| S9 Controller demand logic and ledger | todo | — | — | — |
| S10 OpenWrt CI-segment script | todo | — | — | — |
| S11 Installer framework | todo | — | — | — |
| S12 Controller daemon | todo | — | — | — |
| S13 Box hardening step | todo | — | — | — |
| S14 Slot units: reset, run, systemd hardening | todo | — | — | — |
| S15 Heartbeat, health, status file, deprecation check | todo | — | — | — |
| S16 Proxmox VM provisioner | todo | — | — | — |
| S17 Controller metrics page and node_exporter option | todo | — | — | — |
| S18 `doctor` and `status` | todo | — | — | — |
| S19 Upgrade, rollback, drain and `runner-upgrade` | todo | — | — | — |
| S20 README, threat model, CONTRIBUTING, SECURITY | todo | — | — | — |
| S21 Operations guide, install guide, agent runbook | todo | — | — | — |
| S22 Release automation | todo | — | — | — |
| S23 Live verification on a fresh test VM | todo | — | — | — |
| S24 Release v0.1.0 and teardown | todo | — | — | — |
| S25 Carry decisions out of `.plan/` | todo | — | — | — |
| SF Plan review | todo | — | — | — |

## Notes

As-built notes, acceptance evidence, gotchas, handoff notes, parked work. One
block per stage; sessions read only the blocks of their `depends` stages.

### S0 Repo skeleton, strict config parser, check entry point
_(empty)_

### S1 GitHub-side spikes §7-S2 and §7-S4
_(empty)_

### S2 Test hypervisor: test VM behind the firewall
_(empty)_

### S3 Isolation spike §7-S1 on the test VM
_(empty)_

### S4 OpenWrt spike §7-S5 (fw3 and fw4)
_(empty)_

### S5 CI workflow and required-check ruleset
_(empty)_

### S6 Controller GitHub client
_(empty)_

### S7 Failover command
_(empty)_

### S8 Native runner spike §7-S3 on the test VM
_(empty)_

### S9 Controller demand logic and ledger
_(empty)_

### S10 OpenWrt CI-segment script
_(empty)_

### S11 Installer framework
_(empty)_

### S12 Controller daemon
_(empty)_

### S13 Box hardening step
_(empty)_

### S14 Slot units: reset, run, systemd hardening
_(empty)_

### S15 Heartbeat, health, status file, deprecation check
_(empty)_

### S16 Proxmox VM provisioner
_(empty)_

### S17 Controller metrics page and node_exporter option
_(empty)_

### S18 `doctor` and `status`
_(empty)_

### S19 Upgrade, rollback, drain and `runner-upgrade`
_(empty)_

### S20 README, threat model, CONTRIBUTING, SECURITY
_(empty)_

### S21 Operations guide, install guide, agent runbook
_(empty)_

### S22 Release automation
_(empty)_

### S23 Live verification on a fresh test VM
_(empty)_

### S24 Release v0.1.0 and teardown
_(empty)_

### S25 Carry decisions out of `.plan/`
_(empty)_

<!-- One ### S<N> block per stage. Templates for the states you'll hit:

  done      — paste the real acceptance output, then the as-built summary and
              any gotchas the next stage needs to know.
  actuals   — every session on the stage, whatever its outcome, adds one
              `Actuals:` line (`scripts/effortlog.py usage`, its `line` as is);
              `/plan-close` sums them against the estimates. A stage is
              recorded `done` only once `scripts/estimates.py check` passes;
              where `usage` cannot run, an `Actuals waived: <reason>` line
              stands in for the `Actuals:` line.
  artifacts — the finish protocol adds one `Artifacts check:` line
              (`scripts/artifacts_check.py`, its line as is); a record, never
              a gate — the final review judges each `outside` line.
  starting  — only in a plan that changes existing code (Frozen decisions ›
              Starting state): S0's block holds a `#### Starting state`
              heading, filled before S0's first change, never in the status
              table. One `Commit: <sha>` line, then one bullet per check
              command, `` `<command>` — pass | fail | skip ``, each followed
              by the real output tail in a code block (a skip says why it did
              not run). Later stages read it as a record of what already
              failed (PLAN.md, finish protocol); nothing in it is fixed by S0.
              A plan with a `## Repositories` table repeats the block once
              per repository a stage changes, home first, each with its own
              `Commit:` line (PLAN.md, *A stage in another repository*).
  doing     — tick the completed Steps checkboxes in the stage file; write a
              handoff note here (what's left, where to resume).
  blocked   — record exactly what human/external action unblocks it, as a
              runbook the human can follow; no faked progress. Where that row
              and runbook get committed depends on whether the stage branch
              exists yet — see PLAN.md, Operating protocol, "Recording a
              block". A mid-stage block lands on the stage branch, so this
              file's copy on the plan branch keeps reading `doing` and the
              block is recorded in BLOCKED.md instead. Discovered mid-run that
              the stage needs a resource only the local machine has? Use the
              literal reason `needs-local` in the Result cell (or the
              BLOCKED.md section) instead of a generic note — see PLAN.md,
              "Recording a block", "The discovered case".
  skipped   — one-line reason; if this stage owned acceptance/verification
              work nothing else covers, say so here too, so SF sees it.
  parked    — work spotted here that this plan will not do (a shortcut, a
              scope-creep item, a stage left out): one line each under a
              `#### Parked` heading. The finish step adds each as a
              self-contained entry in PARKED.md with `.plan/parked.py
              append`, where the final review sees it (PLAN.md, "Scope
              discipline" and finish step 5). No stage files an issue.
  added     — a stage added after the scaffold opens its notes block with its
              `Added by` line and the scope referee's verdict (PLAN.md,
              "Adding a stage").
-->

### SF Plan review
_(empty)_
