# S15 — Heartbeat, health, status file and runner deprecation check

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S15`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` D5 (Updates), D14 and D15, as amended by the
> GitHub spikes' findings in the ledger notes of S1.

## Goal

Make the controller report its own health: the healthy test of design D15, the
dead-man's-switch heartbeat, a secret-free status file for the admin user, and
a daily check of the runner's deprecation dates. The metrics page (S17) and
the `status` command (S18) read what this stage produces.

## Steps

- [x] Health test each cycle: authenticated to GitHub, at least one slot ready
  or busy, and the oldest queued matching job younger than the alert age in
  the extra-config-keys entry (D-22). The test also evaluates `disk-low` (free
  space or inodes on the slot filesystem below the D-22 thresholds) and
  `rate-limited` (the API quota is exhausted or a `Retry-After` is in force),
  so every reason in the set can be produced. It also evaluates the quarantine
  alert: a slot quarantined longer than the quarantine alert time in D-22
  gives the reason the D-10 table maps to `slot-quarantined` (D-26), even
  while other slots are usable.
- [x] Heartbeat: success ping when healthy; a fail ping with a reason from the
  fixed set in design D15 when not; GitHub outage is "degraded" and does not
  fail. Each fail ping carries a link to the matching operations section, taken
  from the reason-to-anchor table in Frozen decisions (D-10), never mapped
  here. Log every failed ping at warning level and record the last ping's
  result and time for the status file.
- [x] While the outside-layer flag exists (path in the box-paths entry,
  D-21; written by the root probe timer, S18), send the fail reason
  `outside-layer-open` (design D15, D-10).
- [x] Status file: write a secret-free status JSON atomically each cycle (slot
  states, last poll, quota, key fingerprint and file age, runner version and
  deprecation dates, the last heartbeat ping's result and time, and whether the
  drain flag is set with its age), readable by the admin group and by no slot.
  Its path and group come from D-21 and design D14.
- [x] Daily deprecation check of the runner version through the endpoint the
  GitHub spike confirmed: warn 14 days before the cut-off and fail 3 days
  before.
- [x] Wire these into the daemon's loop without changing its other behaviour.
- [x] Test with the fake GitHub server and a fake heartbeat receiver; no live
  calls.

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

Record them in `.plan/defaults/S15.md`, written once, never appended to, and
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

- Tests cover each unhealthy reason in the fixed set producing a fail ping
  with its section link, healthy producing a success ping, and a GitHub outage
  producing "degraded" with no fail; paste the pytest output.
- A test shows a slot quarantined past the D-22 alert time produces a fail
  ping linking `slot-quarantined` while another slot is still ready, and one
  quarantined for less time does not.
- Tests show `disk-low` and `rate-limited` each produce their fail ping, that
  each reason links to the anchor the D-10 table gives, and that a failed ping
  is logged and shows in the status file as the last-ping result and time.
- A test asserts the status file holds no key material or token, is written
  atomically, and shows the drain flag and its age.
- Deprecation tests cover 15, 14, 4 and 3 days out and past the date; paste the
  table.
- The check entry point exits 0; paste its output.

## Artifacts

`controller/runnerbox/health.py`, `controller/runnerbox/heartbeat.py`,
`controller/runnerbox/statusfile.py`, `controller/runnerbox/deprecation.py`,
`controller/runnerbox/daemon.py` (wiring only), `tests/test_health.py`,
`tests/test_heartbeat.py`, `tests/test_statusfile.py`,
`tests/test_deprecation.py`.
