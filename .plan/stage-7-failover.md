# S7 — `runnerbox failover --off|--on`

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S7`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` D15 (Failover for consumers) and D16.

## Goal

Give consumers a one-command way to fail back to GitHub-hosted runners when
the box is down and to return to the box afterwards. The operations guide
(S21) documents it.

## Steps

- [x] Replace the `failover` stub with the subcommand: `--off` deletes the
  consumer's runner-selection repository variable on every served repo and
  `--on` sets it, looping `gh variable delete` or `gh variable set`. The
  variable name and its meaning are in design D16.
- [x] Take the repo list from an explicit argument or file (the command runs
  anywhere `gh` is signed in; it never reads the box's key).
- [x] After the variable change, list the queued runs of each repo and print
  the commands to cancel and re-run them, since changing the variable does not
  move runs already queued. Print, do not run them.
- [x] Add a dry-run mode, report each repo's result on its own line, and exit
  non-zero if any repo failed.
- [x] Test with a mock `gh` on the path, through pytest with subprocess.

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

Record them in `.plan/defaults/S7.md`, written once, never appended to, and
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

- Tests pass for `--off`, `--on`, dry-run, one failing repo, and the queued-run
  listing; paste the pytest output.
- The mock `gh` call log shows the exact commands issued; paste it.
- The check entry point exits 0; paste its output.

## Artifacts

`controller/runnerbox/cmd_failover.py`, `tests/test_failover.py`,
`tests/mocks/gh`.
