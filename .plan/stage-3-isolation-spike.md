# S3 — Isolation spike (§7-S1) on the test VM

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S3`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` D2, D4 (slot units and files), D6, D8 and §7-S1.
> This stage runs root commands over SSH on the test VM; each needs the
> operator's yes, and a person is present throughout.

## Goal

Prove or disprove the isolation model of design D2 on the test VM: a
rootless Docker daemon per slot user in its own network namespace, no path to
the LAN, no view of another slot, a per-slot memory and disk cap, and a reset
that kills by uid range and verifies. Amend design D2, D4, D6 and D8 with what
was measured. The installer (S11), the hardening step (S13) and the slot units
(S14) consume the result, and the runner spike (S8) builds on it.

## Steps

- [ ] Confirm the test VM sits on the CI segment and S2's root probes passed
  (design D8 layer 1, D-27) before anything runs; no job runs without it.
- [ ] Create two slot users with disjoint subordinate id ranges and a
  rootless Docker daemon for each under rootlesskit with its own network
  namespace and the host-loopback option off.
- [ ] Pull and run an image whose process uses uid 65534, and a
  `services:`-style second container; confirm both work.
- [ ] Prove isolation both ways: from a slot, the reject-set ranges, the
  gateway, the box's own addresses and loopback ports all fail (nftables
  `meta skuid` rules included); one slot cannot see the other's processes,
  files, sockets or ports (`ProtectProc`/`hidepid`, private IPC and tmp).
- [ ] Test rootless Docker with the port driver set to none: from a slot, a
  published container port must not open a listener in the host network
  namespace (the slot cannot bind a host port on the box address), while
  `services:`-style ports stay reachable from steps inside the slot's
  namespace. Record the result and the flag set `run-slot` (S14) must use.
- [ ] Prove cgroup delegation lets `MemoryMax` bind a slot, and choose the
  per-slot disk cap mechanism (a volume per slot or project quotas).
- [ ] Prove the reset: processes under the subordinate id range are killed,
  stray files are removed, and verification catches a deliberately left file.
- [ ] Record RAM, CPU and disk observations for design D7.
- [ ] Amend design D2, D4, D6 and D8. If rootless Docker fails the model,
  stop and block with the options of D2 (option 9) for the operator.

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

Record them in `.plan/defaults/S3.md`, written once, never appended to, and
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

- The spike script's pass/fail table, one row per probe above, is pasted into
  the ledger with every row passing, or the failing rows named and the stage
  blocked.
- The negative network probes from inside a slot and from inside a job
  container all fail; paste the output (addresses replaced by range names).
- The port-driver test shows a slot cannot bind or publish a port on the host
  network namespace; paste the output.
- The reset verification catches the planted stray file and quarantines;
  paste the output.
- The measured numbers for design D7 are in the ledger notes.
- Design D2, D4, D6 and D8 are amended; `git diff` of `docs/design.md` shows
  only those sections changed.

## Artifacts

`spikes/isolation/` (scripts, results table, README), `docs/design.md` (D2,
D4, D6, D8 only). Never committed: addresses, hostnames, credentials.
