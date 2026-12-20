# S19 — Upgrade, rollback, drain and `runner-upgrade`

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S19`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` D4 (Drain), D5 (Updates) and D10 (Upgrade,
> rollback, exit codes).

## Goal

Make re-running the installer a safe upgrade or rollback, and add the command
that installs a newer runner without a full release. Without this, a runner
past its cut-off can only be fixed by a new release. The operations guide
(S21) documents both paths.

## Steps

- [ ] The installer's upgrade logic, written as the three upgrade hooks in
  `install/lib/upgrade.sh` that S11's entry point already calls
  (`step_upgrade_begin`, `step_upgrade_finish`, `step_upgrade_abort`, per the
  stubs entry D-8): begin creates the drain flag and waits (capped by the drain
  wait cap in D-22) until no slot holds a JIT file; the installer's steps then
  replace files and keep the previous runner tree; finish restarts slot by
  slot and removes the drain flag; abort removes the drain flag in every exit
  path. This stage edits no S11 file.
- [ ] Rollback: running an older release's installer follows the same path;
  config keys are only ever added, and a removed key is ignored for one
  release first.
- [ ] Shrinking the slot count stops and removes the surplus slot units and
  users, done inside `upgrade.sh`'s hooks; growing beyond the slot maximum is
  refused with the fix named (provisioner first).
- [ ] `runner-upgrade <version> <sha256>`: drain, unpack the new runner
  read-only, switch the `current` link (D-21), keep the previous tree for
  rollback, undrain. The box pin (D-21) is updated only after the new runner
  passes its first start; the repository's release pin is never touched. If
  the new runner fails its first start, switch the link back to the kept tree
  automatically, leave the box pin unchanged, exit non-zero with a one-line
  message naming the cause, and remove the drain flag.
- [ ] Test the sequencing with fixture slot directories and stub system
  commands, including a timeout while a slot stays busy and a failure midway
  that must still remove the drain flag.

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

Record them in `.plan/defaults/S19.md`, written once, never appended to, and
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

- Tests show the order: drain on, wait for idle slots, replace, restart slot by
  slot, drain off; paste the traced order.
- A test with a busy slot shows the wait times out and the drain flag is
  removed; a test with a midway failure shows the same.
- A rollback test shows the previous runner tree is kept and usable.
- `runner-upgrade` tests cover a good checksum, a wrong checksum (refused, no
  switch) and the box pin updated only after a successful start.
- A test of a runner that unpacks but fails its first start shows the link
  switched back, the box pin unchanged, a non-zero exit with the message, and
  the drain flag removed.
- A test shows an installer re-run after `runner-upgrade` keeps the newer box
  pin (the runner-pin entry, D-9).
- The check entry point exits 0; paste its output.

## Artifacts

`install/lib/upgrade.sh`, `controller/runnerbox/cmd_runner_upgrade.py`,
`tests/test_upgrade.py`, `tests/test_runner_upgrade.py`.
