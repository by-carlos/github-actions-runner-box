# S13 — Box hardening step

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S13`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` D8 (layer 3, the reject set, IPv6), D10 step 6
> and D14, as amended by the isolation spike's findings in the ledger notes of
> S3.

## Goal

Write the installer's hardening step: the nftables rules matched on the slot
users' uids, the IPv6 settings, `/proc` hiding, journald limits and SSH access
restriction. This is the third network layer of design D8 and is never the
only layer. The `doctor` stage (S18) probes it and the live verification (S23)
proves it.

## Steps

- [ ] Write the nftables rule template: slot traffic to the reject set
  (including the router's public address when configured) refused; slot
  traffic to the box's own addresses and loopback refused except the DNS
  stub; input policy admitting only SSH and, when enabled, the metrics ports
  from the trusted range.
  The slot-uid reject rules sit before any `ct state established,related`
  accept, so a slot cannot use an accepted flow to answer the trusted side.
- [ ] Render the template from the box config (slot uids, trusted range,
  router address, metrics listen) and load it atomically, with the table and
  family names of D-21.
- [ ] Load the table at boot: write the unit `runnerbox-nft.service` named in
  D-21 (under `install/systemd/`, which the installer's units step installs),
  enabled and ordered before the slot units, so a reboot never leaves slots
  running without the table.
- [ ] IPv6 off in the guest by sysctl, applied and persisted.
- [ ] `/proc` hiding in the form the isolation spike chose (box-wide
  `hidepid` with an exception group, or per unit).
- [ ] Journald: persistent storage with a size cap.
- [ ] SSH: `AllowUsers` the admin user only, key-only, with the admin user
  getting no sudo. Remove cloud-init's passwordless-sudo drop-in
  (`/etc/sudoers.d/90-cloud-init-users`) and every authorized key other than
  the keys file's, so the provisioning account has no root path after the
  install.
- [ ] Test the rendering and the step's idempotence without root; validate
  the ruleset syntax with `nft -c` where available.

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

Record them in `.plan/defaults/S13.md`, written once, never appended to, and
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

- A rendering test shows one reject rule per range of design D8's reject set
  and the optional router address, keyed on every slot uid; paste the
  rendered rule listing.
- The rendered ruleset passes `nft -c` where the tool exists, otherwise the
  stage notes say so and a syntax test stands in; paste the result.
- A second run of the step reports no change (idempotent); paste both logs.
- A test shows the input policy admits SSH and the metrics ports only from
  the trusted range, and not the metrics ports when disabled.
- A test shows every slot-uid reject rule comes before any established or
  related accept in the rendered ruleset.
- A test shows `runnerbox-nft.service` is enabled and ordered before the slot
  units, and that it loads the table named in D-21.
- A test against the staged root shows the cloud-init sudoers drop-in and
  extra authorized keys are removed and that the admin user has no sudo rule;
  paste the output.
- The check entry point exits 0; paste its output.

## Artifacts

`install/lib/hardening.sh`, `install/nftables/runnerbox.nft.in`,
`install/systemd/runnerbox-nft.service`, `install/sysctl/`,
`tests/test_hardening.py`.
