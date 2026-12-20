# S12 — Controller daemon

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S12`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` D4 ("Slot units and files", Drain, "Language and
> failure behaviour").

## Goal

Write the controller's main loop that joins the GitHub client and the demand
logic to the slots: poll, decide, hand off the JIT file, derive slot state
from files, honour drain and the disk threshold, and stay alive under
systemd's watchdog. The heartbeat (S15) and the upgrade path (S19) build on
it.

## Steps

- [ ] The loop: each cycle, list repos, discover queued jobs, call the demand
  logic, mint for the shortfall and a ready slot, and write the JIT file as a
  temporary file renamed into place so a half-written file is never seen.
- [ ] Slot state from the files (paths in the box-paths entry, D-21): ready
  without a JIT file and without the `hold` marker is free, a JIT file is
  busy, a slot holding the `hold` marker is never free (root `doctor` is
  probing it), quarantined or neither ready nor busy past ten minutes is
  unusable.
- [ ] Log every quarantined slot at error level each cycle, with how long it
  has been quarantined, so S15 can alert on its age (quarantine alert entry
  of Frozen decisions, D-26).
- [ ] Drain: stop minting while the drain flag or the outside-layer flag
  (both in the box-paths entry, D-21) exists, and say which one in the log,
  with the flag's age, once per cycle while it is set.
- [ ] Disk threshold: refuse to hand out a slot when free space or inodes on
  the slot filesystem are below the thresholds in the extra-config-keys entry
  (D-22), and report it.
- [ ] systemd integration: `Type=notify`, a watchdog ping on each healthy
  loop, reload on `SIGHUP` for key rotation, `Restart=on-failure` with a start
  limit. Write the controller unit file.
- [ ] Behaviour on GitHub trouble: a 401 becomes the "credential rejected"
  state (reported, no crash loop), a 5xx or timeout becomes "degraded".
- [ ] Log one line per cycle summary and per hand-off.
- [ ] Test with the fake GitHub server and temp directories; no root needed.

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

Record them in `.plan/defaults/S12.md`, written once, never appended to, and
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

- Tests cover: a hand-off writes the file atomically (a reader never sees a
  partial one), a busy slot is not given a second file, a slot with the
  `hold` marker is not given a file, drain stops minting and its age is
  logged, low disk stops minting, an unusable slot is reported, a quarantined
  slot is logged at error level with its age, 401 and 5xx states; paste the
  pytest output.
- A test with a fake notify socket shows the ready and watchdog messages are
  sent.
- The controller unit file passes `systemd-analyze verify` where available,
  otherwise a syntax test; paste the result.
- The check entry point exits 0; paste its output.

## Artifacts

`controller/runnerbox/daemon.py`, `controller/runnerbox/slots.py`,
`install/systemd/runnerbox-controller.service`, `tests/test_daemon.py`,
`tests/test_slots.py`.
