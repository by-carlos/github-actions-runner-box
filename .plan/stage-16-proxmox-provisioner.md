# S16 — Proxmox VM provisioner

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S16`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` D1 (the seam), D3 (backups), D8 layer 2 and D12,
> and the test-VM runbook written by S2. This stage writes the provisioner and
> tests it with mocks; running it on the test hypervisor is the live
> verification stage (S23), with the operator's yes for each root step.

## Goal

Write the `proxmox-vm` provisioner: it builds a fresh VM from the Ubuntu cloud
image with the second disk and the hypervisor firewall, excludes it from
backups, copies the release, box config and key over SSH, runs the installer
and prints `doctor`. The install guide (S21) documents it, and the live
verification (S23) runs it.

## Steps

- [ ] Write the script for `qm` and `pvesh`, run as root on the hypervisor:
  cloud image download and checksum, VM creation with a cloud-init drive,
  NIC on the configured bridge and tag with the firewall on, and a second disk
  sized from the box config's slot count and per-slot disk size.
- [ ] Read the same box config as the installer for everything it must size,
  so the two cannot disagree.
- [ ] Derive the outside layer (design D8, D12, D-27): when the hypervisor's
  cluster firewall is enabled, write the VM's firewall file to D8 layer 2
  (`enable: 1`, IPv6 dropped, the full reject set dropped, IP and MAC filter
  on, inbound SSH and the metrics ports only from the trusted range); when it
  is off, write no firewall file and rely on the segment. Never switch the
  cluster firewall on. Preflight reads `net.ipv4.conf.all.rp_filter` and
  refuses when the NIC has a `tag` and reverse-path filtering is not strict.
- [ ] Exclude the VM from backups; boot; wait for SSH; copy the release
  (tarball layout in D-23) and box config; deliver the key by streaming it over
  SSH straight into its place on the VM, never writing it to the hypervisor's
  disk (a staged copy, if one is unavoidable, lives only on a tmpfs); run the
  installer; report its exit code, run `doctor` and exit non-zero when any
  root probe gets through, whichever outside layer is in place. Shredding stays as belt
  and braces, not the control: hypervisor snapshots and backups keep what was
  ever written to a disk.
- [ ] Never change the host's bridge, VLAN or sysctl setup; document the
  `rp_filter` setting and the (rarely needed) VLAN-aware bridge change, each
  with its rollback, in the provisioner's README instead.
- [ ] Add the provisioner config example (placeholders only), a dry-run mode
  that prints every command, and tests with mock `qm` and `pvesh` through
  pytest with subprocess.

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

Record them in `.plan/defaults/S16.md`, written once, never appended to, and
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

- The dry-run prints every `qm` and `pvesh` command in order; paste it.
- Tests with the mocks show: the second disk size follows the slot settings,
  the firewall file contains the whole reject set, drops IPv6, has
  `enable: 1` and scopes the gateway exception to port 53, the preflight
  refuses when the cluster firewall is disabled, the backup exclusion is
  issued, the key is never written to a non-tmpfs path on the host, and a
  failing installer exit is reported; paste the pytest output.
- A test shows the script never edits the host's network bridge configuration.
- ShellCheck and the check entry point exit 0; paste the output.

## Artifacts

`provisioners/proxmox-vm/provision.sh`,
`provisioners/proxmox-vm/provisioner.env.example`,
`provisioners/proxmox-vm/README.md`, `tests/test_provision_proxmox.py`,
`tests/mocks/qm`, `tests/mocks/pvesh`. The key is never written into the tree.
The provisioner's README states that the provisioning account loses root
access at the end of the install (S13).
