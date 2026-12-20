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
| S1 GitHub-side spikes §7-S2 and §7-S4 | doing | yes | 2026-12-21 | App approach holds; labels explicit; cut-off 63-80d after next release; expiry check parked |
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

#### Answers (one line each)

- **App on a personal account (§7-S2):** works. An App owned by the user account, installed on one selected private repo, mints repo JIT configs (201).
- **Permissions sufficient (§7-S2):** yes. Administration write and Actions read (GitHub adds Metadata read) cover the JIT call, runner list/get/delete, `actions/runs?status=queued|in_progress`, `rate_limit` and the deprecation endpoint.
- **Runner group (§7-S2):** `runner_group_id: 1` (the default group); `0` is refused with 404. Reading a runner back returns no group field.
- **`self-hosted` label (§7-S2):** NOT added automatically. Labels are exactly the ones passed, all of type `read-only`; no OS or architecture label at registration.
- **Custom labels (§7-S2):** accepted as given; a duplicate runner name on the repo is refused with 409.
- **Expiry of unused JIT configurations (§7-S2):** open. An unused registration is listed `offline` right after minting; one is kept (minted 2026-12-20T20:44Z) and the check is parked with a date (below).
- **Update window (§7-S4):** a version has no dates while current; `runtime_deprecates_at` is set 63-80 days after the next release, and appears some days after that release (none yet 11 days after 2.339.0).
- **Deprecation response shape (§7-S4):** `{runner_version, registration_deprecates_at, runtime_deprecates_at}`, dates ISO 8601 or `null`; `registration_deprecates_at` is `null` for every recent version.
- **Also found:** installation tokens are 383 characters (stateless `ghs_` format), not 40; the installation's core rate limit is 5000/h.

#### For later stages

- **S6 (GitHub client):** treat the installation token as an opaque string of any length; pass `self-hosted` explicitly; `runner_group_id: 1`; handle 409 on a reused name; the JIT response carries the runner id. Design D4 now says this.
- **S8 (runner spike):** check whether the runner adds OS and architecture labels once it connects (design D4, Labels). The test repo holds one `workflow_dispatch`-only workflow with `runs-on: [self-hosted, runnerbox]`; edit it as the spike needs. The App key stays on the operator's workstation; the handoff file names where.
- **S15 (heartbeat):** use the earlier non-null deprecation date; `null` means no cut-off announced (design D5).

#### As built

- `docs/guide/app-manifest.json`: owner-only, webhook inactive, no events, Administration write + Actions read. Its homepage URL is a neutral GitHub docs page: the first draft named the account, the estate-pattern search caught it, and the unpushed commits were rebuilt without it.
- `spikes/github/spike.py` (stdlib + `openssl`): `form`, `convert`, `check`, `deprecations`, `runner`. State dir outside the repo (`--state-dir` / `RUNNERBOX_SPIKE_DIR`).
- Gotcha: the manifest redirect puts `?code=...&state=...` in the address bar; pasting more than the code gives 404 on the conversion. `convert` now takes the whole URL at a hidden prompt and checks `state`.
- Created on the account with the operator's yes: the private test repo and the test App (names only in the local handoff file, D-5 / D-17). No job was run (D-4).

#### Acceptance evidence

Spike run (`spike.py check --repo <owner>/<test repo> --keep`), ids and repo names redacted:

```
== App and installation ==
GET /app                           200
app owner type                     User
app permissions                    {"actions": "read", "administration": "write", "metadata": "read"}
app events                         []
installation target type           User
installation permissions           {"actions": "read", "administration": "write", "metadata": "read"}
repository_selection               selected
installation token                 len=383 sha256=6c7c0b8a886a expires_at=2026-12-20T21:44:24Z
token permissions                  {"actions": "read", "administration": "write", "metadata": "read"}
GET /installation/repositories     200
  repository                       #e1ee88e4 private=True
rate limit (core)                  limit=5000
== Polling calls (design D4) ==
GET runs?status=queued             200 total=0
GET runs?status=in_progress        200 total=0
GET actions/runners                200
== JIT registration (design §7-S2) ==
mint (custom label only)           201
  encoded_jit_config               len=4124 sha256=0a41eb4e0630
  response                         runner #d4735e3a group=1 status=offline ephemeral=None labels=['runnerbox-spike(read-only)']
  GET runner                       200 runner #d4735e3a group=None status=offline ephemeral=None labels=['runnerbox-spike(read-only)']
mint (self-hosted + custom)        201
  encoded_jit_config               len=4124 sha256=01f187b11e08
  response                         runner #4e074085 group=1 status=offline ephemeral=None labels=['runnerbox-spike(read-only)', 'self-hosted(read-only)']
  GET runner                       200 runner #4e074085 group=None status=offline ephemeral=None labels=['runnerbox-spike(read-only)', 'self-hosted(read-only)']
mint duplicate name                409 Already exists - A runner with the name *** already exists.
mint runner_group_id=0             404 Not Found
kept for the expiry check          runner #4e074085 minted 2026-12-20T20:44:35Z
delete                             runner #d4735e3a -> 204
== Runner deprecation (design §7-S4) ==
latest actions/runner              2.339.1
deprecations/2.339.1               200 {"registration_deprecates_at": null, "runner_version": "2.339.1", "runtime_deprecates_at": null}
deprecations/2.300.0               200 {"registration_deprecates_at": "2026-09-29T00:00:00Z", "runner_version": "2.300.0", "runtime_deprecates_at": "2025-01-15T17:39:44Z"}
```

Deprecation dates over the last twelve releases (`spike.py deprecations`):

```
2.339.1                            published=2026-12-16T14:41:58Z prerelease=False registration_deprecates_at=None runtime_deprecates_at=None (200)
2.339.0                            published=2026-12-10T10:41:57Z prerelease=False registration_deprecates_at=None runtime_deprecates_at=None (200)
2.338.2                            published=2026-10-26T14:45:12Z prerelease=False registration_deprecates_at=None runtime_deprecates_at=None (200)
2.338.1                            published=2026-10-22T14:14:46Z prerelease=True registration_deprecates_at=None runtime_deprecates_at=2027-01-04T16:53:28Z (200)
2.338.0                            published=2026-10-06T13:55:11Z prerelease=False registration_deprecates_at=None runtime_deprecates_at=2027-01-04T16:53:28Z (200)
2.337.0                            published=2026-08-26T14:33:29Z prerelease=False registration_deprecates_at=None runtime_deprecates_at=2026-12-25T15:32:22Z (200)
2.336.0                            published=2026-07-20T17:45:55Z prerelease=False registration_deprecates_at=None runtime_deprecates_at=2026-11-05T08:04:55Z (200)
2.335.1                            published=2026-06-09T01:32:05Z prerelease=False registration_deprecates_at=None runtime_deprecates_at=2026-09-24T15:30:55Z (200)
2.335.0                            published=2026-06-08T17:08:55Z prerelease=False registration_deprecates_at=None runtime_deprecates_at=2026-08-14T16:59:37Z (200)
2.334.0                            published=2026-04-21T18:54:03Z prerelease=False registration_deprecates_at=None runtime_deprecates_at=2026-08-10T17:08:55Z (200)
2.333.1                            published=2026-03-27T17:01:07Z prerelease=False registration_deprecates_at=None runtime_deprecates_at=2026-06-30T15:52:45Z (200)
2.333.0                            published=2026-03-18T17:30:37Z prerelease=False registration_deprecates_at=None runtime_deprecates_at=2026-05-29T17:27:54Z (200)
```

Checks:

```
$ git grep -I -n -E -f .git/info/estate-patterns   # estate-pattern search; tools/check.py is not built yet (S0), same pattern file
matches: 0
$ git log -p plan-runner-box..HEAD | grep -E -f .git/info/estate-patterns | grep -v "^Author:"   # the commits this stage pushes
matches: 0
$ git grep -n -e "-----BEGIN" -e "PRIVATE KEY"
matches: 0
$ python3 (manifest check: public, webhook, events, permissions)
public=false, webhook inactive, events=[], permissions={administration: write, actions: read}: OK
$ git diff --stat plan-runner-box -- docs/design.md; changed hunks start at:
 1 file changed, 53 insertions(+), 16 deletions(-)
  old line 267   old line 290   old line 309   old line 318   old line 344   old line 441   old line 444   old line 450 
  (D3 = lines 261-295, D4 = 296-421, D5 = 422-456 of the old file: every hunk is inside them)
```

No installation token and no encoded JIT configuration in the ledger or the spike folder:

```
$ grep -rnE "ghs_[A-Za-z0-9_]{10,}|[A-Za-z0-9+/=]{100,}" .plan/LEDGER.md spikes/github/; echo "exit=$?"
exit=1   (1 = no match)
```

Actuals: 2026-12-20T20:30:54.729Z → 2026-12-20T20:47:51.036Z · 17 min · tokens in=154 out=54268 cache_read=10589921 cache_write=212653 · subagents=1
Artifacts check: outside: .gitignore, controller/runnerbox/__init__.py, controller/runnerbox/__main__.py, controller/runnerbox/cli.py, controller/runnerbox/cmd_doctor.py, controller/runnerbox/cmd_failover.py, controller/runnerbox/cmd_runner_upgrade.py, controller/runnerbox/cmd_status.py, controller/runnerbox/config.py, install/box.env.example, install/install.sh, install/lib/config.sh, install/lib/controller.sh, install/lib/hardening.sh, install/lib/node_exporter.sh, install/lib/packages.sh, install/lib/preflight.sh, install/lib/runner.sh, install/lib/units.sh, install/lib/upgrade.sh, install/lib/users.sh, install/libexec/reset-slot, install/libexec/run-slot, pyproject.toml, tests/box.env.sample, tests/config_cases.txt, tests/test_config.py, tests/test_pre_push.py, tests/test_stubs.py, tools/check.py, tools/hooks/pre-push

#### Parked

- Check on or after 2026-12-22 whether the kept unused JIT registration was removed by GitHub; again on 2027-01-04; then delete it and record the answer in design D4.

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
