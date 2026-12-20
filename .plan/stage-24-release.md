# S24 — Release v0.1.0 and teardown
Issue: #1

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S24`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` D17. Tagging and every teardown step are
> outward-facing and need the operator's yes each time.

## Goal

Publish release v0.1.0 from the exact commit whose tarball passed live
verification (its changelog, written in S21, is already in that tarball), then tear down the throwaway test
infrastructure. This completes the plan's Outcome.

## Steps

- [ ] Confirm the commit the verified tarball came from (ledger notes of S23)
  is on the plan branch and is the commit to tag; no commit lands between
  verification and the tag.
- [ ] With the operator's yes, tag the commit with the release version and
  push the tag; let the release workflow build and attach the asset and
  checksum.
- [ ] Download the released asset and compare its checksum with the verified
  tarball's.
- [ ] With the operator's yes for each item, tear down: the test VMs and the
  spike VM on the test hypervisor, the test repositories, and the test App
  with its key. The CI segment on the router and the hypervisor's
  `rp_filter` setting stay: they are the estate's (D-27).
- [ ] Record in the ledger what was deleted, without names.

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

Record them in `.plan/defaults/S24.md`, written once, never appended to, and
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

- The release exists with the tarball and checksum attached; paste the
  release listing with owner and repository fields removed.
- The released asset's checksum equals the verified tarball's checksum from
  S23; paste both side by side.
- The tag's commit is the one recorded in S23 and is reachable from the plan
  branch; paste the ancestry check.
- Teardown is complete: the VMs, the test repositories and the test App are
  gone, each confirmed by a listing without names, and the App's key file no
  longer exists.
- The changelog entry exists in the tagged tree; the estate-pattern mode of
  the check entry point finds nothing in the tracked files.
- The full-history scan of the estate-scan entry in Frozen decisions (D-24)
  finds nothing; paste the command and its empty result.

## Artifacts

No product files: the changelog was written in S21. The tag and release are repository state, not files; the
teardown changes the test hypervisor, the operator's GitHub account and the
key's local path, none of which are tracked.
