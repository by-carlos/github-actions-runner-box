# S2 — Test hypervisor: test VM behind the firewall

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S2`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` D8 (layer 1, the reject set, the root probes),
> D12, D13 and §7, and Frozen decisions D-27.
> Every root step on the test hypervisor and every router change needs the
> operator's yes each time. Specifics (addresses, names, the router port, the
> VLAN id) come only from the local-only handoff file and never enter a
> tracked file or the ledger.

## Goal

Stand up the test VM that the isolation, runner and OpenWrt spikes run on:
Ubuntu 24.04, a second disk for the slot filesystem, IPv6 off, on a CI VLAN
behind the router's CI zone (design D8 layer 1, D-27), with strict
reverse-path filtering on the hypervisor, before any job runs. The
datacenter firewall stays off and the hypervisor's main bridge is not
changed. Leave a generic runbook so the same steps can be repeated. The
isolation spike (S3), the OpenWrt spike (S4) and the Proxmox provisioner
(S16) consume it.

## Steps

- [ ] Read the local-only handoff file for the specifics; confirm with the
  operator which node, storage, router port and VLAN id to use.
- [ ] Read-only checks before any change: the router's switch family and the
  port the hypervisor is on; that another path to the router works (Wi-Fi
  admin access) for the rollback; the hypervisor's `rp_filter` values.
- [ ] With the operator's yes: strict reverse-path filtering on the
  hypervisor (`net.ipv4.conf.all.rp_filter=1`, persistent drop-in); record
  the rollback.
- [ ] With the operator's yes, in a quiet window (**RISKY**: a switch driver
  that mishandles the VLAN can drop the hypervisor's port and every guest):
  add the CI segment to the router by hand, to design D8 layer 1 — a VLAN
  device on the hypervisor's port only; the interface with IPv6 off; DHCP
  handing out a public resolver; a zone of family `any` with input DHCP only,
  forward to WAN only, a CI → WAN reject for the reject set, and trusted → CI
  for SSH and the metrics ports. Never turn on VLAN filtering for the LAN
  bridge; never `firewall restart` on that router. Confirm the hypervisor and
  its guests kept their link; roll back over the other path if not, and then
  stop and ask (the fallback in D-27 is not taken by default).
- [ ] Keep the applied batch, with placeholders for every value, as the
  candidate CI-segment batch for the OpenWrt spike (S4) and script (S10).
- [ ] With the operator's yes for each root step, create the test VM from the
  Ubuntu 24.04 cloud image with a cloud-init drive, a second disk for the slot
  filesystem, and its only NIC tagged on the CI VLAN. Never attach it untagged
  to the flat LAN, not even to install packages. No hypervisor firewall file.
- [ ] Disable IPv6 inside the guest and confirm the guest has no global IPv6
  address or route.
- [ ] Run negative probes as root from the VM: each reject-set range, a
  trusted-side `host:port` known to be listening, the router's LAN and public
  addresses, the hypervisor reached on-link through the VM's interface, and a
  private address beyond the WAN must each fail; internet egress to GitHub
  must work and leave straight through the WAN (not a VPN policy route); SSH
  and a metrics port reach the VM from the trusted range.
- [ ] Confirm nothing else broke: the hypervisor's management, file shares and
  metrics still answer from the LAN, and its guests are reachable.
- [ ] Take a clean snapshot so later spikes can restart from a known state.
- [ ] Write the generic runbook, using only the words "the test hypervisor",
  "the test VM" and "the router", and pointing at the local-only file for
  specifics.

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
- The root negative probes each fail as expected (including the listening
  trusted-side target, the on-link hypervisor and the private address beyond
  the WAN), the GitHub probe succeeds through the WAN, and SSH and a metrics
  port reach the VM from the trusted range; paste the probe table with
  addresses replaced by range names.
- The router change, its rollback path and the hypervisor's `rp_filter`
  setting are recorded in the runbook with placeholders; the hypervisor's
  management, file shares and metrics still answer from the LAN.
- The guest has no global IPv6 address or route; paste the check output.
- The snapshot exists; paste its name and creation time.
- A search of the new runbook for addresses, hostnames and account names
  finds nothing; the estate-pattern mode of the check entry point passes.

## Artifacts

`docs/dev/test-vm.md`, `spikes/test-vm/` (generic helper scripts and the
candidate CI-segment `uci batch` with placeholder values). Never committed: addresses,
hostnames, credentials, the local-only handoff file.
