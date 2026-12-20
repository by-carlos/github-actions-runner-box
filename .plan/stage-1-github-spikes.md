# S1 — GitHub-side spikes (§7-S2 and §7-S4)

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S1`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` D3, D4, D5 and §7 (spikes §7-S2 and §7-S4).
> The operator's yes is needed before the browser step that creates the test
> App and before anything is created on the operator's GitHub account.

## Goal

Answer the GitHub-side questions of design §7-S2 (App on a personal account,
JIT configuration, runner group, labels, expiry of unused configurations) and
§7-S4 (runner update window) against the real API, and amend design D3, D4 and
D5 with the findings. The controller client stage (S6), the demand logic
(S9) and the health stage (S15) consume the findings.

## Steps

- [ ] With the operator present, create the throwaway test App through the
  App manifest flow (a browser step, one form and one click). Commit the
  pre-filled manifest as the guide's shipped manifest, with `"public": false`,
  the webhook inactive (`hook_attributes.active: false`), no event
  subscriptions, and permissions exactly as in design D3. The App's key stays
  outside the repository, as the test-App entry in Frozen decisions says, and
  on the operator's workstation: the spike script and every JIT configuration
  are minted there, and the key is never copied to the test VM.
- [ ] The operator creates the private test repository holding only a
  workflow file and installs the test App on it; this is the repository the
  runner spike (S8) and live verification (S23) reuse, as the test-repos entry
  of Frozen decisions (D-17) says. No name of either goes in a tracked file.
- [ ] Write a spike script that signs the App's RS256 token, obtains an
  installation token, lists the installation's repositories and mints a repo
  JIT configuration. Record: the `runner_group_id` a repo uses, whether the
  `self-hosted` label is added automatically, how custom labels behave, and
  whether the permissions in design D3 are sufficient. The script never prints
  or pastes the encoded JIT configuration or any token: it prints only the
  value's length and a short hash. Every registration it mints is deleted
  after the check, except the one kept for the next step.
- [ ] Observe whether an unused JIT registration expires on its own. If the
  answer needs more than this session, record the start time and park a dated
  follow-up with the exact check, which also deletes the kept registration.
- [ ] Query the runner deprecation endpoint and record the response shape and
  the update window (§7-S4).
- [ ] Stop at registration: no job is run here (job pickup is proven in the
  runner spike, per the Frozen decisions entry).
- [ ] Amend design D3, D4 and D5 with each finding. If a finding fails the
  App approach, record the fallback as a pending frozen decision for the
  operator; never switch silently.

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

Record them in `.plan/defaults/S1.md`, written once, never appended to, and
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

- The spike script, run against the test App and test repo, prints a
  successful JIT registration (runner id, runner group, labels) with ids
  redacted; paste the redacted output.
- The ledger notes answer, one line each, every question of §7-S2 (runner
  group, `self-hosted` label, expiry of unused configurations, permissions
  sufficient) and the §7-S4 question (update window, deprecation dates shape).
- Design D3, D4 and D5 are amended to match; `git diff` of `docs/design.md`
  shows only those sections changed.
- No key material and no estate detail is tracked: the check entry point's
  estate-pattern mode and a search for PEM headers both find nothing.
- A search of the ledger notes and `spikes/github/` finds no `ghs_` token and
  no encoded JIT configuration; paste the command and its empty result.
- The shipped manifest asserts `public` false, the webhook inactive, no
  subscribed events and the design D3 permissions; paste the check.

## Artifacts

`spikes/github/` (spike script and its README), `docs/guide/app-manifest.json`,
`docs/design.md` (D3, D4, D5 only). Never committed, never pasted in the
ledger: the App's `*.pem` key, any `*.env`, `HANDOFF.md`, an installation
token (`ghs_`), an encoded JIT configuration, a registration token.
