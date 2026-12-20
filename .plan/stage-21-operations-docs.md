# S21 — Operations guide, install guide and agent runbook

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S21`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` D3 (key lifecycle, backups), D14, D15, D16 and
> D18, and the READMEs of the provisioner and the OpenWrt script.

## Goal

Write the three documents an operator or an agent follows: the operations
guide with its symptom-to-action table, the install guide covering
provisioner, router and consumers, and `AGENTS.md` with the deploy and
operate runbook that asks for an explicit yes before each risky step. The
live verification (S23) follows the install guide as written.

## Steps

- [ ] `docs/operations.md`: one section per anchor slug in Frozen decisions,
  each with symptom, how to confirm, action and when to escalate; the
  heartbeat reasons and the `doctor` and `status` output must point at these
  anchors, through the reason-to-anchor table in Frozen decisions (D-10). The
  `jobs-queue-nothing-starts` section lists "drain flag present" (its age is
  shown by `status` and `doctor`) with the command to remove it once no
  upgrade is running; the `box-silent` section covers a failed last heartbeat
  ping.
- [ ] Add the sections on key rotation (add, replace, reload, `doctor`, delete
  old), restore (re-provision and re-install the key), failover for consumers,
  and the runner upgrade path, which includes the manual command that switches
  the runner `current` link back to the kept tree (also linked from the
  `runner-cutoff-soon` section).
- [ ] `CHANGELOG.md` (Keep a Changelog) with the v0.1.0 entry, written here so
  it is in the tree before the live verification builds the tarball it ships
  in; the release stage (S24) only tags and compares checksums.
- [ ] `docs/guide/install.md`: provisioner, the outside layer (router segment
  recommended; on a flat LAN, the rules the operator's own firewall must
  enforce at hypervisor or router level, with a Proxmox example marked
  untested and its two warnings from design D8 layer 2; the hypervisor's
  `rp_filter`; SSH without agent forwarding, D8 and D14), the trusted-side
  scraper settings (with the sample and label limits), and what each consumer
  repo changes (the `runs-on` expression, the repository variable, timeouts,
  SHA pinning, Dependabot behaviour), all with placeholder values.
- [ ] `AGENTS.md`: how to work on this repository, then the deploy and operate
  runbook as numbered steps, each risky step marked as needing the operator's
  explicit yes; no `CLAUDE.md`. Include the outside-layer steps for both
  cases, from the same rules as the install guide: check or build the router
  segment, or guide the operator through their own firewall on a flat LAN,
  then run the root probes as the pass/fail gate.
- [ ] Add a test that every anchor slug exists as a heading in the operations
  guide and that every anchor the code emits is one of them.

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

Record them in `.plan/defaults/S21.md`, written once, never appended to, and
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

- The anchor test passes: all anchor slugs in Frozen decisions exist as
  headings, every anchor in the reason-to-anchor table is one of them, and no
  anchor emitted by the code is missing; paste the pytest output.
- `CHANGELOG.md` has the v0.1.0 entry; paste its head.
- Every command shown in the guides is accepted by the code's `--help` or
  dry-run; paste the check.
- `AGENTS.md` marks each root, browser and router step as needing an explicit
  yes; paste the list of those steps.
- The outside-layer rules in `AGENTS.md` and the install guide match design
  D8 (layers 1 and 2, the reject set); paste the side-by-side list.
- The estate-pattern mode of the check entry point and a search for hostnames
  and addresses find nothing in the new files.

## Artifacts

`docs/operations.md`, `docs/guide/install.md`, `AGENTS.md`, `CHANGELOG.md`,
`tests/test_docs_anchors.py`.
