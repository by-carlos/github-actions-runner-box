# S8 — Native runner spike (§7-S3) on the test VM

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S8`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` D5, D6, D7 and §7-S3. This stage runs root
> commands over SSH on the test VM and runs the first real job; each root step
> needs the operator's yes and a person is present.

## Goal

Prove that the official runner tarball, run natively as a slot user with the
JIT configuration in its environment, takes a job, runs a `container:` job
against the slot's rootless daemon, and runs `setup-python`. Measure the
numbers for design D7 and count Docker Hub pulls. This is where job pickup is
first proven, and only after the isolation spike (S3) has put the network
isolation in place. Amend design D5, D6 and D7, and create the runner pin
file the installer (S11) reads.

## Steps

- [ ] Confirm S3 passed and the test VM is still on the CI segment (S2, D-27);
  run no job before both hold.
- [ ] Pick the current runner release, download the tarball, verify its
  checksum and create the runner pin file described in Frozen decisions.
- [ ] Unpack read-only and try to run straight from the read-only tree with
  writable state redirected into the slot home; if the runner insists on
  writing into its own directory, test the per-job copy and record the cost.
- [ ] Mint a JIT configuration for the private test repo on the operator's
  workstation (reusing the GitHub spike's script) and pass only that
  configuration to the test VM through the runner's environment variable,
  never the command line; confirm it does not appear in the process list. The
  App key never goes onto the test VM. The script prints only the value's
  length and a short hash, and every test registration is deleted after the
  check.
- [ ] Run representative jobs from the test repo's workflow (not real consumer
  jobs): a plain job, a `container:` job on the slot's `DOCKER_HOST`, a
  `services:` job, `setup-python`, and `docker build`.
- [ ] Count Docker Hub pulls per job and record RAM, CPU and disk per slot for
  design D7. These numbers come from the sample jobs above; sizing stays a
  Default for now, revisited in the later estate deployment plan with real
  jobs (the slot-sizing entry of Frozen decisions, D-20).
- [ ] Amend design D5, D6 and D7. If the native runner fails, record the
  official-image fallback of D5 as a pending decision for the operator.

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

Record them in `.plan/defaults/S8.md`, written once, never appended to, and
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

- A job from the private test repo runs to success on the test VM; paste the
  job's final log lines with names and URLs removed.
- The `container:` job, the `services:` job, `setup-python` and `docker build`
  each pass; paste the table.
- The process list during the job shows no JIT configuration; paste the
  check.
- The runner pin file exists and the tarball's checksum matches it; paste the
  verification output.
- Docker Hub pulls per job and the per-slot RAM, CPU and disk numbers are in
  the ledger notes, and design D5, D6 and D7 are amended.

## Artifacts

`spikes/runner/` (scripts, test workflow text, results), `install/runner.pin`,
`docs/design.md` (D5, D6, D7 only). Never committed, never pasted in the
ledger: the JIT configuration, a registration or installation token, the App
key, repo names.
