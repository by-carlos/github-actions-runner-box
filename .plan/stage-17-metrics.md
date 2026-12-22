# S17 — Controller metrics page and node_exporter option

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S17`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` D15 (Metrics: pull only, the injection guard) and
> the threat-model row on the metrics (§6).

## Goal

Add the pull-only metrics sources of design D15 that live on the box: the
controller's Prometheus-format page, and the optional node_exporter install.
Names and labels are written by whoever pushes to a repo, so the injection
guard is the heart of the stage. The operations guide (S21) documents the
scraper limits.

## Steps

- [ ] The metrics page: Prometheus text format on the configured listen
  address, with queue time and job duration per repo and job, slot states,
  per-slot CPU and memory from the slot units' cgroups, API quota, heartbeat
  state and runner deprecation dates. Check the metric names against the
  OpenTelemetry CI/CD conventions and record the result.
- [x] The injection guard: only allowlisted repo names and trimmed job names
  become labels (length cap, a fixed set of characters); branch names and
  commit text never do; values are escaped.
- [x] The page binds only to the configured address and serves nothing else;
  it reads the controller's state, never the key.
- [x] Start the metrics listener from the daemon when the listen address is
  set (wiring only in `daemon.py`), and stop it with the daemon; test that the
  daemon serves the page and serves nothing when the address is unset.
- [ ] The node_exporter option: install a pinned version with its own user
  when enabled, listening on the box address only, in the installer's
  node_exporter step.
- [x] Test with hostile names (newlines, quotes, very long strings, label
  syntax) and assert the output stays valid.

<!-- Checkboxes are the resume mechanism: a session that stops mid-stage marks
the row `doing`, ticks the boxes it finished, and writes a handoff note in the
ledger. Re-running the stage resumes from the first unticked box. -->

## Defaults and side-by-sides

Under `run: to-end`, a question the frozen decisions do not settle may take a
default instead of blocking. **Never default** a question on a frozen decision
(or a decision in force), a risk path or a shared contract: that is a block.
Build two variants only when all three hold: the choice is decided by looking,
both fit behind one switch or as two previews, and the cap allows it
(`python3 <plugin>/skills/staged-rollout/scripts/run_review.py cap --plan-dir
.plan`; exit 3 means take a default instead).

Record them in `.plan/defaults/S17.md`, written once, never appended to, and
committed with the stage. One heading per decision, every field on one line:

```markdown
## Default: <what was decided>
- Taken: <the default>
- Alternatives: <the other choices>
- Touches: none
- Where to look: <path, command or link>

## Side by side: <what is being chosen>
- A: <short name of the first variant>
- B: <short name of the second>
- Touches: none
- Where to look A: <path, command or link>
- Where to look B: <path, command or link>
- A changes: <what keeping A means>
- B changes: <what keeping B means>
- Recommendation: <which, and why>
- How to answer: <what the operator says or does>
- After the pick: <the follow-up that removes the other variant and the switch>
```

For each side-by-side, also list its `After the pick` follow-up under this
stage's `#### Parked` heading, so it is not lost when `.plan/` is deleted.

## Acceptance

- Injection tests pass: hostile repo, job and branch strings never appear as
  label content or break the format; a branch name never appears at all; paste
  the pytest output.
- A test parses the page with a Prometheus text parser (or a strict regex
  check where none is available) and finds no error.
- The node_exporter step is idempotent and does nothing when disabled; paste
  both runs against the staged root.
- The check entry point exits 0; paste its output.

## Artifacts

`controller/runnerbox/metrics.py`, `controller/runnerbox/daemon.py` (wiring
only; S15 wrote its own wiring earlier, and S17 depends on S15),
`install/lib/node_exporter.sh`,
`tests/test_metrics.py`, `tests/test_node_exporter.py`.
