# S20 — README, threat model, CONTRIBUTING, SECURITY

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S20`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` §1, §2, D2 (guest type), D18 and §6 (threat
> model), as amended by the spikes. Write only what the built code does.

## Goal

Write the repository's front door: the README with its pitch, "Is it for me?"
table and architecture diagram, the full threat model, and the contributor and
security-reporting notes. Remove the spike scripts folder, since its findings
now live in the design and in the code. The operations and install guides
(S21) link to these.

## Steps

- [ ] README: the pitch and the cost and gap reasons, an "Is it for me?" table
  that includes the VM-versus-LXC line, the architecture diagram as the hero,
  a threat-model summary, a quick start pointing at the install guide, and how
  to run the checks.
- [ ] `docs/threat-model.md`: expand design §6 to what was built, one row per
  threat with the control that stops it and the residual risk, and state
  plainly why a VM is the supported guest.
- [ ] `CONTRIBUTING.md`: how to run the check entry point, how tests are
  written, how decisions are recorded.
- [ ] `SECURITY.md`: how to report a problem privately and what is in scope.
- [ ] Remove the spike scripts folder, and any link to it; keep any finding a
  reader needs by moving it into the docs.
- [ ] State that the licence is decided before the repository is published, and
  add no LICENSE file (out of scope).
- [ ] Keep every file free of hostnames, addresses, account and repo names.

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

Record them in `.plan/defaults/S20.md`, written once, never appended to, and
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

- Every relative link in the four files resolves; paste a link-check output.
- Every threat row in `docs/threat-model.md` names a control that exists in
  the tree (a path), and the README's commands match what the code accepts;
  paste the check.
- The spike scripts folder is gone and nothing links to it; paste the listing
  and the search.
- The estate-pattern mode of the check entry point and a search for hostnames
  and addresses find nothing in the new files.

## Artifacts

`README.md`, `docs/threat-model.md`, `CONTRIBUTING.md`, `SECURITY.md`; removes
`spikes/`.
