# S18 — `doctor` and `status`

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S18`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` D3 (key lifecycle), D8 (negative probes), D14 and
> D15.

## Goal

Write the two commands an operator uses to know the box is sound: `doctor`
(passive checks as the admin user, and the negative probes as root through a
held slot) and `status`. The installer's last step (S11) calls `doctor`, and
the live verification (S23) requires every negative probe to pass.

## Steps

- [ ] Passive `doctor`, readable by the admin user: read the status file,
  print the kernel version and its age, compare the box clock with GitHub's
  date, fail on any global IPv6 address or route, check file modes of the
  controller's config and key (paths in the box-paths entry, D-21). Also warn
  or fail on: the admin user, or any user the SSH policy admits, having a sudo
  rule; the last heartbeat ping having failed or being older than a few poll
  intervals (anchor `box-silent`); and the drain flag being set longer than
  the drain wait cap in D-22 (anchor from the D-10 table).
- [ ] Root `doctor`: borrow a free slot by writing the hold marker (D-21) so
  the probe does not race a hand-off, then run each negative probe as the slot
  user and require it to fail: the gateway's LAN address, the router's public
  address on 22, 80 and 443, another slot's published port, the controller's
  files, any global IPv6 route, and an attempt to bind a host-namespace port on
  the box address. Run the reject-set and loopback probes both in the host
  namespace and inside the rootlesskit namespace started with the network
  flags from `run-slot --print-net-flags` (S14), so the probes take the path a
  job takes. Release the hold in every exit path.
- [ ] Root probes for the outside layer (design D8, D-27): run as root in the
  box's own namespace, which the slot-uid rules don't match, against the
  reject set, the router's LAN and public addresses, the listening
  trusted-side target in `PROBE_TRUSTED_TARGET` (a required key of design
  D11; S0 is done, so this stage adds it to both parsers' known-key lists and
  the box config example, D-27), the hypervisor reached on-link through the
  box's interface, and a private address beyond the WAN; each must fail, and
  any success fails `doctor`.
- [ ] A root-run systemd timer repeats the root probes (a few times a day);
  on a failure it writes the outside-layer flag (D-21), which stops hand-outs
  (S12) and sends `outside-layer-open` (S15); a later clean run removes it.
- [ ] Print each probe's result and, for any failure, the anchor of the
  operations section that applies, taken from the reason-to-anchor table in
  Frozen decisions (D-10).
- [ ] `status`: slot states, last poll, API quota, key fingerprint and file
  age, runner version and deprecation dates, the last heartbeat ping's result
  and time, and the drain flag with its age, read from the status file.
- [ ] Exit codes the installer maps to its failed-doctor code; no probe may
  print a token or key.
- [ ] Test with stubbed probes and a fixture status file, asserting the hold is
  released on every path; the real probes run on the test VM at S23.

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

Record them in `.plan/defaults/S18.md`, written once, never appended to, and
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

- Tests show each probe reported pass only when its stub fails as expected,
  and a succeeding probe makes `doctor` exit non-zero naming the probe; paste
  the pytest output.
- A test shows the hold marker is removed on success, on probe failure and on
  an exception.
- A test shows the in-namespace probes use exactly the flags printed by
  `run-slot --print-net-flags`, and that the host-port bind probe is part of
  the root probe list.
- Tests show passive `doctor` and `status` warn with `box-silent` on a failed
  or stale last ping, print the drain flag and its age and warn past the cap,
  and fail on an admin sudo rule.
- A test asserts the output of both commands contains no token and no key
  material.
- Passive `doctor` run as a non-root user against the fixture status file
  prints its checks; paste the output.
- The check entry point exits 0; paste its output.

## Artifacts

`controller/runnerbox/cmd_doctor.py`, `controller/runnerbox/cmd_status.py`,
`tests/test_doctor.py`, `tests/test_status.py`.
