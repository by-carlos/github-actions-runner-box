# S22 — Release automation

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S22`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` D5 (Updates), D17 and D18 (Dependabot). This
> stage writes workflow files, which is why it is gated for a person.

## Goal

Automate the release: a deterministic tarball builder so the file verified on
the test VM is the file released, a release workflow that attaches it with its
checksum, a scheduled workflow that proposes a runner bump, and Dependabot for
the workflows' own actions. The live verification (S23) installs from the
tarball this stage builds.

## Steps

- [x] Write the tarball builder: sorted entries, fixed ownership and
  timestamps, a reproducible compression header, in the name and layout of the
  release-tarball entry in Frozen decisions (D-23), excluding `.plan/` and
  local files, plus a checksum file; building twice must give identical bytes (the
  deterministic-build entry in Frozen decisions).
- [x] The release workflow: on a version tag, build with the builder, attach the
  tarball and checksum to a GitHub release, and make no other change; pin
  every action by commit SHA with least-privilege permissions.
- [x] The runner-bump workflow: on a schedule, check for a new runner release
  and open a pull request updating the runner pin file's version and
  checksum; it never merges.
- [x] Dependabot configuration for the workflows' actions with SHA pinning and
  a seven-day cooldown.
- [x] Test the builder (determinism, exclusions, checksum) with pytest; lint the
  workflows with actionlint through the CI from S5.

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

Record them in `.plan/defaults/S22.md`, written once, never appended to, and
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

- The builder run twice produces byte-identical tarballs; paste both checksums.
- Tests show `.plan/`, key files and `*.env` files are excluded; paste the
  archive listing check.
- The three workflow files pass actionlint and the CI check is green on this
  stage's PR; paste the summary with the URL line removed.
- The runner-bump workflow, run by hand on a throwaway branch with the
  operator's yes, opens a pull request changing only the pin file; paste the
  diff stat. Otherwise record why it was not run and park a dated check.

## Artifacts

`tools/dist.py`, `.github/workflows/release.yml`,
`.github/workflows/runner-bump.yml`, `.github/dependabot.yml`,
`tests/test_dist.py`.
