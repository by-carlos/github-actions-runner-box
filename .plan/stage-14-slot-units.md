# S14 — Slot units: reset, run and systemd hardening

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S14`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` D4 ("Slot units and files"), D5, D6 and the
> amendments from the isolation and runner spikes in the ledger notes of S3
> and S8. The reset runs as root and wipes directories: be exact about what it
> may delete.

## Goal

Write the slot's two scripts and its systemd template unit: the root-run reset
that kills, wipes, verifies and quarantines, the slot-user script that waits
for the JIT file and runs the runner in the slot's namespace, and the unit's
hardening set. This is what makes a slot clean before every job. The doctor
stage (S18) probes it and the live verification (S23) proves it.

## Steps

- [x] All paths (markers, drop and runtime directories, the runner `current`
  link, slot homes) come from the box-paths entry in Frozen decisions (D-21).
- [x] `reset-slot`: remove the ready marker first; kill every process whose
  real, effective or saved uid is the slot user or in its subordinate range
  (scan `/proc`, repeat until none); remove crontab and at jobs; delete and
  recreate the slot home, the runtime directory and the drop directory's
  contents (unlink only, never follow links); delete files owned by the slot
  or its subordinate ids on writable mounts; clear keyrings.
- [x] Verify before ready: no process and no stray file remain. Otherwise write
  the quarantine marker, log the quarantine at error level (slot and cause)
  and fail, so a failed reset is never reused.
- [x] `run-slot`: wait for the JIT file, start the rootless daemon under
  rootlesskit with its own network namespace, start the runner inside it with
  the configuration in the environment variable only, enforce the job timeout
  from job start and the idle timeout until a job arrives. Pass the port
  driver and network flags the isolation spike chose (port driver none, so a
  slot cannot open a listener in the host namespace). Define those network
  flags in one place in `run-slot` and expose them through `run-slot
  --print-net-flags`, so `doctor` (S18) probes through the same path.
- [x] Copy a capped tail of the runner's diagnostic log and the daemon's log
  to the journal before the wipe, tagged with job and repo and marked as
  untrusted text.
- [x] The unit template: the hardening set the isolation spike chose, a
  mandatory memory cap, restart pacing without the start-limit trap, and none
  of the options that break rootless Docker. The template `Requires=` and is
  `After=` the box's nftables unit (`runnerbox-nft.service`, D-21), and an
  `ExecStartPre` checks that the nftables table of D-21 exists and fails the
  slot if it does not, so a slot fails closed.
- [x] Test with a fixture root and stub process listing: ordering of the
  steps, the verification failure path to quarantine, the no-follow-links
  rule on a symlink trap, and the unit file's settings; real behaviour is
  verified on the test VM at S23.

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

Record them in `.plan/defaults/S14.md`, written once, never appended to, and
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

- Tests show the reset removes the ready marker first, kills before it wipes,
  never follows a symlink out of the slot, and writes the quarantine marker
  and a failing exit when verification finds a planted stray file, and that
  the quarantine is logged at error level; paste the pytest output.
- A test asserts the unit file sets every hardening option the spike chose and
  none of the options design D4 lists as breaking rootless Docker.
- A test shows the runner's configuration is passed in the environment and
  never on a command line.
- A test asserts the unit `Requires=` and orders `After=` the nftables unit,
  that the `ExecStartPre` table check exists and fails the slot when the table
  is missing, and that `run-slot` passes the port-driver flag and prints its
  network flags with `--print-net-flags`.
- The log-tail copy is capped and tagged untrusted; paste the test.
- ShellCheck and the check entry point exit 0; paste the output.

## Artifacts

`install/libexec/reset-slot`, `install/libexec/run-slot`,
`install/systemd/runnerbox-slot@.service`, `tests/test_reset_slot.py`,
`tests/test_run_slot.py`, `tests/test_slot_unit.py`.
