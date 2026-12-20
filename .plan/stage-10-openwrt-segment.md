# S10 — OpenWrt CI-segment script

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S10`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` D8 layer 1 and D13, as amended by the OpenWrt
> spike's findings in the ledger notes of S4. This stage changes no real
> router; applying it to one is outside this plan.

## Goal

Write the OpenWrt CI-segment script: a dry-run-by-default `uci batch` that
creates the CI interface, DHCP pool and firewall zone, and applies it only
with `--apply`. The install guide (S21) and the README (S20) describe it.

## Steps

- [ ] Write the script compatible with BusyBox ash: dry-run prints the exact
  `uci batch`; `--apply` runs it, then commits and reloads only the affected
  services.
- [ ] Build the zone from the spike's result and design D8 layer 1: family
  `any`, input rejected except DHCP, forward to WAN only with a CI → WAN reject
  for the reject set, IPv6 off on the CI device, DHCP handing out the public
  resolver in `CI_DNS`, trusted-to-CI rules for SSH and, when configured, the
  metrics ports. On DSA, the documented default is a VLAN device on the one
  port the hypervisor uses, never VLAN filtering on the LAN bridge.
- [ ] Take the VLAN device and every address as an input from the config
  file, never guessed; document one step per hardware family (DSA
  `bridge-vlan`, `swconfig`) in the script's README.
- [ ] Add the network config example with every value as a placeholder and the
  README.
- [ ] Parse the config with the strict `KEY=VALUE` rules of the config
  contract, never source it.
- [ ] Test through pytest with subprocess: golden dry-run output, a stub `uci`
  for `--apply`, and a rejected bad config.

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

Record them in `.plan/defaults/S10.md`, written once, never appended to, and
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

- Dry-run output matches the golden file and a run with no flag changes
  nothing (the stub `uci` log is empty); paste both.
- `--apply` against the stub issues exactly the batch from the golden file;
  paste the stub's log.
- ShellCheck passes with the ash-compatible dialect setting; paste the output.
- The check entry point exits 0; paste its output.

## Artifacts

`network/openwrt/ci-segment.sh`, `network/openwrt/network.env.example`,
`network/openwrt/README.md`, `tests/test_openwrt.py`,
`tests/mocks/uci`, `tests/golden/openwrt-dry-run.txt`.
