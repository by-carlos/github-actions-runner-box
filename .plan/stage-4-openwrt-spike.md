# S4 — OpenWrt spike (§7-S5): fw3 versus fw4

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S4`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` D8 layer 1, D13 and §7-S5. This stage creates VMs
> on the test hypervisor; each root step needs the operator's yes.

## Goal

Find out whether one `uci batch` produces the same firewall zone on an fw3
(iptables) and an fw4 (nftables) OpenWrt, and amend design D13 with the
answer. The OpenWrt CI-segment script (S10) consumes it.

## Steps

- [ ] With the operator's yes, create two OpenWrt VMs on the test hypervisor,
  one release that uses fw3 and one that uses fw4. Attach both only to a new
  internal-only bridge that has no physical port, so neither can reach the real
  LAN, and set a root password on each before any network interface is up.
- [ ] Start from the candidate CI-segment batch S2 applied to the real fw3
  router (design D8 layer 1): interface with IPv6 off, DHCP pool handing out a
  public resolver, a zone of family `any` with input rejected except DHCP,
  forward to WAN only with a CI → WAN reject for the reject set, and a
  trusted-to-CI rule for SSH and optionally the metrics ports.
- [ ] Apply the same batch to both and dump the effective firewall rules of
  each.
- [ ] Compare the effective behaviour (what is allowed and rejected), not the
  text of the rules; list every difference and what it needs.
- [ ] Amend design D13 (one code path, or two) with the finding, and note the
  VLAN-device input per hardware family.
- [ ] Remove the OpenWrt VMs and the internal bridge when done, with the
  operator's yes.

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

Record them in `.plan/defaults/S4.md`, written once, never appended to, and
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

- Each VM's network-interface listing shows only the internal bridge and no
  LAN attachment; paste both listings (names only, no addresses).
- Both VMs accepted the same batch; paste the batch and each VM's version
  line.
- The comparison table (behaviour per rule, fw3 versus fw4) is pasted into
  the ledger, with every difference named or "none found".
- Design D13 is amended; `git diff` of `docs/design.md` shows only D13
  changed.
- The OpenWrt VMs and the internal bridge are removed (paste the listing), and
  no address or hostname is tracked.

## Artifacts

`spikes/openwrt/` (the candidate batch, the dump and compare scripts, results),
`docs/design.md` (D13 only).
