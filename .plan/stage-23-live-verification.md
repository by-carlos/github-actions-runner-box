# S23 — Live verification on a fresh test VM

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S23`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/guide/install.md`, `docs/operations.md` and
> `docs/dev/test-vm.md`. This stage changes a running system on the test
> hypervisor: every root step, and the creation of the public test repo, needs
> the operator's yes, and nothing else runs at the same time.

## Goal

Prove the Outcome end to end: the provisioner builds a fresh VM from the dist
tarball, the installer finishes, `doctor` passes with every negative probe, a
real job from the private test repo runs, and a job from a public repo is
refused. This is the evidence the release stage (S24) tags.

## Steps

- [ ] Build the tarball with the deterministic builder from this plan
  branch's tip (S20 and S21 have merged, so the tree it ships is final);
  record its checksum and the commit it came from in the ledger notes.
- [ ] The operator creates the public test repository holding only a workflow
  file and installs the test App on it; the private test repo already exists
  from the GitHub spike (S1, the test-repos entry of Frozen decisions, D-17).
  No names enter a tracked file.
- [ ] Follow the install guide exactly: run the provisioner against the test
  hypervisor (a fresh VM, never the spike VM) and note every deviation from
  the guide.
- [ ] Run `doctor` as root; require exit 0 with every negative probe listed
  and passing; run `status` and check the heartbeat reaches a test receiver.
- [ ] Run the reject-set probes as root on the box as well: root is not matched
  by the slot-uid rules, so a pass proves the outside layer on its own. State
  which outside layer this run verifies (the CI segment, D-27); the
  flat-LAN hypervisor-firewall mode is covered by the provisioner's mocks only. Include the gateway on 22, 80 and 443 and the hypervisor's management
  port; each must fail.
- [ ] Reboot the VM, then run root `doctor` again and require every probe to
  pass, which shows the nftables table is loaded at boot before the slots
  start.
- [ ] Run a real job from the private test repo through the consumer
  expression in the guide; confirm it succeeds and the slot resets
  (`ready` returns, nothing left behind).
- [ ] Trigger a job in the public test repo and confirm the controller
  refuses to register a runner for it and says so.
- [ ] Fork refusal is proven by the unit tests of the client only; note that.
- [ ] Run the three failure drills of the drills entry in Frozen decisions
  (D-25) on the test VM: `kill -9` of a running job's runner, a forced slot
  quarantine, and heartbeat silence. For each, check the box's behaviour (slot
  reset or quarantine, the fail ping or its absence, `doctor` and `status`)
  against the `docs/operations.md` anchor the entry names, and note any step
  the runbook text gets wrong.
- [ ] Fix only defects small enough to sit inside an earlier stage's own
  files, each as its own commit with a test; larger ones are recorded as a
  block with the evidence. After any fix, rebuild the tarball from the new
  tip, re-record its sha256 and source commit, and re-run the whole
  verification pass (provisioner on a fresh VM, `doctor`, the root probes, the
  reboot check, the jobs, the drills); only the last full pass's checksum and commit go in
  the ledger notes.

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

Record them in `.plan/defaults/S23.md`, written once, never appended to, and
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

- The provisioner's output ends with the installer's exit code 0 and the
  `doctor` result; paste it with addresses replaced by range names.
- `doctor` as root exits 0 with each negative probe listed as passing; paste
  the full list.
- The root reject-set probes (gateway on 22, 80 and 443, the hypervisor's
  management port, each reject-set range) all failed as expected; paste the
  table with addresses replaced by range names.
- After the reboot, root `doctor` exits 0 with every probe passing; paste the
  list.
- Each of the three D-25 drills ran; paste, per drill, what was observed and
  the runbook anchor it was checked against, and the fixes made to the runbook
  or code if the runbook did not match.
- The private-repo job succeeded on the box; paste the final job lines with
  names and URLs removed, and the slot's state before and after.
- The public-repo job was refused: no runner was registered, the controller's
  log line names the reason; paste both.
- The tarball's checksum and source commit, from the last full verification
  pass after any fix, are in the ledger notes for the release stage to
  compare.
- A search of every pasted block and the tracked tree finds no address,
  hostname, account or repository name.

## Artifacts

No product files are expected. Any small fix lands in the earlier stage's own
files with its test, named in the ledger notes. An optional screenshot of the
passing job for the install guide goes in `docs/guide/img/` with names
redacted, only with the operator's yes.
