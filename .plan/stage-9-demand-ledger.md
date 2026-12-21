# S9 — Controller demand logic and ledger

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S9`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` D4 (Discovery, "The ledger and the hand-off").

## Goal

Write the controller's decision logic as pure, table-tested functions: which
queued jobs the box can serve, how many runners to mint for each repo, and
which handed-out runners to clean up. Add the ledger that records what was
handed out, with atomic writes and a rebuild on restart. The daemon (S12)
calls these functions.

## Steps

- [x] Label matching: keep queued jobs whose labels the box can satisfy,
  treating `self-hosted` as implied (as the GitHub spike's findings say).
- [x] Demand: per repo, queued matching jobs minus runners handed out and
  still idle, never above the per-repo cap (default `SLOTS − 1`, minimum 1).
- [x] Allocation: free slots are given round-robin across repos with demand,
  so one matrix cannot starve the rest.
- [x] Cleanup decisions: a runner that took no job within the idle timeout is
  to be stopped and deleted; offline registrations with the controller's own
  name prefix that no slot holds are deleted after the idle timeout; names of
  other runners are never touched.
- [x] Ledger: per handed-out runner record name, runner id, repo, slot,
  minted-at and whether it took a job; write it atomically (temp file and
  rename); rebuild from the slot files and the API on restart.
- [x] Keep every function free of I/O so tests need no clock, network or disk
  beyond a temp directory.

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

Record them in `.plan/defaults/S9.md`, written once, never appended to, and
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

- Table-driven tests cover: demand with and without idle runners, the per-repo
  cap, round-robin with three repos and two slots, a matrix burst that cannot
  starve a second repo, idle and offline cleanup, and the own-prefix rule;
  paste the pytest output.
- A ledger test kills a write between temp file and rename and shows the old
  state intact; another rebuilds the ledger from slot files and a fake API.
- The check entry point exits 0; paste its output.

## Artifacts

`controller/runnerbox/demand.py`, `controller/runnerbox/ledger.py`,
`tests/test_demand.py`, `tests/test_ledger.py`.
