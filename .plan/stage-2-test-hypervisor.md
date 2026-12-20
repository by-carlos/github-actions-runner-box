# S2 — Test hypervisor: test VM behind the firewall

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S2`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` D8 (layers 2 and 3, the reject set), D12 and §7.
> Every root step on the test hypervisor needs the operator's yes each time.
> Specifics (addresses, names) come only from the local-only handoff file and
> never enter a tracked file or the ledger.

## Goal

Stand up the test VM that the isolation, runner and OpenWrt spikes run on:
Ubuntu 24.04, a second disk for the slot filesystem, IPv6 off, and the
hypervisor firewall with the full reject set of design D8 layer 2 in place
before any job runs. Leave a generic runbook so the same steps can be
repeated. The isolation spike (S3), the OpenWrt spike (S4) and the Proxmox
provisioner (S16) consume it.

## Steps

- [ ] Read the local-only handoff file for the test hypervisor's specifics;
  confirm with the operator which node, bridge and storage to use.
- [ ] With the operator's yes for each root step, create the test VM from the
  Ubuntu 24.04 cloud image with a cloud-init drive, a second disk for the slot
  filesystem and the NIC firewall enabled.
- [ ] Apply the hypervisor firewall for the VM: drop all IPv6, drop outbound
  IPv4 to the full reject set except the gateway's DNS, IP and MAC filter on,
  inbound only SSH from the trusted range.
- [ ] Disable IPv6 inside the guest and confirm the guest has no global IPv6
  address or route.
- [ ] Run negative probes from the VM: each reject-set range, the router's
  addresses and the hypervisor's management port must fail; internet egress to
  GitHub must work.
- [ ] Take a clean snapshot so later spikes can restart from a known state.
- [ ] Write the generic runbook, using only the words "the test hypervisor"
  and "the test VM" and pointing at the local-only file for specifics.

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

Record them in `.plan/defaults/S2.md`, written once, never appended to, and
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

- The VM boots and SSH works from the trusted range; paste the OS release
  line and the block-device listing showing the second disk (no addresses).
- The negative probes each fail as expected and the GitHub probe succeeds;
  paste the probe table with addresses replaced by range names.
- The guest has no global IPv6 address or route; paste the check output.
- The snapshot exists; paste its name and creation time.
- A search of the new runbook for addresses, hostnames and account names
  finds nothing; the estate-pattern mode of the check entry point passes.

## Artifacts

`docs/dev/test-vm.md`, `spikes/test-vm/` (generic helper scripts and a
firewall rule template with placeholder values). Never committed: addresses,
hostnames, credentials, the local-only handoff file.
