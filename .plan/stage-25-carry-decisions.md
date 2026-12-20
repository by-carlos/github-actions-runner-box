# S25 — Carry decisions out of `.plan/`

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts.

Scaffolded ONLY when the plan flags line says `plan-dir: delete`; a plan with
`plan-dir: keep` has no such stage, so delete this file's copy there. It takes
the number just below `SF` and `depends` on every other stage but `SF`. -->

> First read `.plan/PLAN.md` (Frozen decisions + Operating protocol) and
> `.plan/LEDGER.md`, and the `DECISIONS.md` format spec, `decisions-format.md`:
> `.plan/decisions-format.md` when the plan carries a copy, otherwise the
> plugin's `skills/staged-rollout/references/decisions-format.md`. The spec
> defines the keep rule, the entry and ADR shapes and where the record lives —
> this file does not restate them. Also read `docs/design.md` as the spikes
> amended it.

## Goal

This plan deletes `.plan/` at closeout, and its frozen decisions live nowhere
else. Write the root `DECISIONS.md` from the plan's frozen decisions and the
design's decisions that are still current, while every build stage has landed,
so the final review stage (`SF`) finds them already carried and only has to
catch what changed afterwards. The design document keeps its rejected options;
`DECISIONS.md` holds only the rules in force.

## Steps

- [ ] List every frozen decision in `PLAN.md`, including any a stage amended
  (read the ledger notes for amendments), and every decision D1 to D18 of
  `docs/design.md` as the spikes left it. Leave out the method's own entries
  (git strategy, worktree strategy and final review stage). The quarantine
  alert (D-26) amends design D15's alert policy: carry the amended policy
  with D15's entry, never both versions.
- [ ] **Find the target**: the plan's own decisions record the target as the
  root `DECISIONS.md`; create it to the spec, naming no ADR folder unless one
  exists by then.
- [ ] Write the decision map into this stage's ledger notes, one row per
  decision: `<decision> — drop | entry | ADR — <target path>`. Apply the
  spec's keep rule; "drop" needs a one-line reason. A design decision whose
  rule the code already makes plain, or that a later decision replaced, is
  dropped or edited, never carried twice.
- [ ] Attended, show the whole map and get one yes for the batch. Unattended,
  apply the map as proposed: merging the plan→main PR is the approval.
- [ ] Write each approved `entry` and `ADR` to its target path, grouped by area
  with a `Paths:` line for each area (installer, controller, provisioners,
  network, docs and workflows), each entry stating the rule now in force, its
  reason, its revisit condition and its source. An ADR decision also gets an
  entry that links to it.

## Acceptance

- Every frozen decision in `PLAN.md` and every decision D1 to D18 of the design
  appears once in the map in this stage's ledger notes, with exactly one
  outcome and, for `entry` and `ADR`, a target path.
- Each target path in the map exists and holds its entry or ADR
  (`grep -n "<decision title>" <target path>` shows it); `DECISIONS.md` starts
  with the format-version line and has a `Paths:` line under every area.
- No entry names a host, address, account or repository, and the estate-pattern
  mode of the check entry point passes.
- This stage did not change `SF`'s triage or any closeout step: a decision
  amended after this stage ran is `SF`'s to catch.

## Artifacts

`DECISIONS.md` and any ADR files the map names, and this stage's own ledger
notes. Nothing under `.plan/` other than the ledger.
