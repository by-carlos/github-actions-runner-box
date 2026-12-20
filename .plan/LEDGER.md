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
| S0 Repo skeleton, strict config parser, check entry point | doing | yes | 2026-12-21 | Skeleton, strict config readers, stubs, check entry point and pre-push hook; check passes (198 tests) |
| S1 GitHub-side spikes §7-S2 and §7-S4 | todo | — | — | — |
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

#### Acceptance evidence (2026-12-21, from the stage worktree)

Check entry point — `python3 tools/check.py`, exit 0:

```
== shellcheck (14 files): ok
== ruff check: ok - All checks passed!
== ruff format --check: ok - 13 files already formatted
== pytest: ok - 198 passed in 0.82s
== installer dry run: ok - install.sh: done (dry run, nothing changed)
check: all 5 checks passed
```

Shared config table, both readers (`python3 -m pytest -v`, grouped per test):

```
tests/test_config.py::test_shared_case  {'PASSED': 120}   # 60 table cases x python, bash
tests/test_config.py::test_case_table_covers_every_kind  {'PASSED': 1}
tests/test_config.py::test_file_case  {'PASSED': 16}      # 8 file cases x python, bash
tests/test_config.py::test_retired_key_is_skipped_with_a_warning  {'PASSED': 1}
tests/test_config.py::test_unreadable_file_is_a_config_error  {'PASSED': 1}
tests/test_config.py::test_lists_agree  {'PASSED': 6}
tests/test_config.py::test_both_readers_know_the_same_keys  {'PASSED': 1}
```

Every D11 and D-22 key in the example, in placeholder form:

```
tests/test_config.py::test_known_keys_are_design_d11_plus_plan_d22  {'PASSED': 1}
tests/test_config.py::test_example_holds_every_key_once_as_a_placeholder  {'PASSED': 1}
tests/test_config.py::test_example_is_refused_until_filled_in  {'PASSED': 2}
```

Installer stubs with `DRY_RUN=1` and `DRY_RUN=0` (return 20, "skipped: not
implemented"), and every other stub's "not implemented" code (20):

```
tests/test_stubs.py::test_every_step_file_is_listed  {'PASSED': 1}
tests/test_stubs.py::test_installer_step_stub  {'PASSED': 22}   # 11 step functions x DRY_RUN 1, 0
tests/test_stubs.py::test_slot_script_stub  {'PASSED': 2}
tests/test_stubs.py::test_subcommand_stub  {'PASSED': 4}
tests/test_stubs.py::test_runnerbox_command_runs_each_subcommand  {'PASSED': 5}
tests/test_stubs.py::test_cli_usage_errors  {'PASSED': 1}
tests/test_stubs.py::test_installer_dry_run_skips_every_stub_step  {'PASSED': 1}
tests/test_stubs.py::test_installer_usage_and_config_errors_exit_2  {'PASSED': 5}
```

`git check-ignore -v x.pem x.env x.key HANDOFF.md`:

```
.gitignore:6:*.pem	x.pem
.gitignore:7:*.env	x.env
.gitignore:8:*.key	x.key
.gitignore:9:HANDOFF.md	HANDOFF.md
```

Pre-push hook — `ls -l tools/hooks/pre-push`:

```
-rwxr-xr-x 1 carlos carlos 1292 Dec 21 09:37 tools/hooks/pre-push
```

It calls `python3 "$root/tools/check.py" --estate-patterns "$patterns" --commits -- <revs>`,
with `$patterns` resolved through `git rev-parse --git-common-dir` so it also
works from a linked worktree. Hook test (planted pattern blocked, clean push through):

```
tests/test_pre_push.py::test_hook_is_tracked_executable_and_calls_the_estate_mode  {'PASSED': 1}
tests/test_pre_push.py::test_clean_push_goes_through  {'PASSED': 1}
tests/test_pre_push.py::test_push_with_planted_pattern_in_a_file_is_refused  {'PASSED': 1}
tests/test_pre_push.py::test_pattern_in_a_commit_message_of_a_new_branch_is_refused  {'PASSED': 1}
tests/test_pre_push.py::test_pattern_removed_later_is_still_refused  {'PASSED': 1}
tests/test_pre_push.py::test_no_pattern_file_skips_with_a_warning  {'PASSED': 1}
tests/test_pre_push.py::test_tracked_file_scan  {'PASSED': 1}
============================= 198 passed in 0.85s ==============================
```

Estate-pattern mode on the tracked files, against the local pattern file:

```
$ python3 tools/check.py --estate-patterns .git/info/estate-patterns
check: no estate patterns in tracked files (6 patterns)
```

#### As built — contracts later stages rely on

- **Config rules** (both readers, `install/lib/config.sh` and
  `controller/runnerbox/config.py`; the rules are documented in the Python
  module): an empty line or a line starting `#` is skipped; a whitespace-only
  line or an indented comment is a `syntax` error; values allow only
  `A-Za-z0-9_./:@,+=%?&~#-` (no spaces, quotes, `$`, `\`, non-ASCII), empty
  allowed; unknown key is an error; `RB_CONFIG_RETIRED_KEYS` / `RETIRED_KEYS`
  (empty now) hold keys ignored with a warning for one release (design D10);
  a duplicate key and a file with a NUL byte are errors. Errors print
  `config error: <path>:<line>: <kind>: <detail>`; the Bash reader returns 2.
  Bash API: `config_load`, `config_get`, `config_list`, `config_dump`; the
  array is `RB_CONFIG`. Python API: `load`, `get_list`, `ConfigError`,
  `KNOWN_KEYS`. A new key goes into both known-key lists and the example, or
  `test_known_keys_are_design_d11_plus_plan_d22` fails.
- **Installer entry skeleton** (`install/install.sh`, for S11 to replace):
  parses `--config`/`--dry-run`, exits 2 on usage or config errors, runs the
  steps in the order `preflight packages users runner controller hardening
  node_exporter units` and logs `[step] <name> ok|changed|skipped (not
  implemented)|fail` per the D-8 contract. It does not call the upgrade hooks.
- **Stub code:** every stub (steps, slot scripts, CLI subcommands) uses 20.
- **CLI:** `runnerbox <sub>` dispatches lazily to a module's
  `main(argv) -> int`: `doctor`, `status`, `failover`, `runner-upgrade` and
  `daemon` → `runnerbox.daemon`. S12: give `daemon.py` a `main(argv)` and
  `runnerbox daemon` works with no `cli.py` change; a missing module reports
  "not implemented" (20).
- **Sample config:** `tests/box.env.sample` (documentation addresses,
  example names) feeds the installer dry run in `tools/check.py`; it is
  outside the declared Artifacts list.
- **Estate patterns:** one fixed string per line, case-insensitive, `#` and
  empty lines skipped; hits are reported by location and pattern line
  number, never the text. `--commits -- --all` covers the full history (S24).
  Without the local pattern file the hook skips with a warning.

#### Workstation tools

Has: bash, git, python3 3.13, shellcheck 0.10.0, ruff 0.17.8, pytest 8.3.5,
gitleaks, jq, gh. **Lacks: bats** (expected, D-6), **actionlint** (S5's CI
workflow lint will run only in CI unless installed), **docker**.

Actuals: 2026-12-20T20:30:31.017Z → 2026-12-20T20:39:16.526Z · 9 min · tokens in=96 out=61476 cache_read=6624631 cache_write=195002 · subagents=0
Artifacts check: outside: .gitignore, tests/box.env.sample

#### Parked

- Design D1's tree and D18's CI list still name `bats`; plan decision D-6
  replaced it with pytest + subprocess. The design text needs the same
  change when the decisions are carried out (S25) or in the README stage.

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
