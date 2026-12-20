# S6 — Controller GitHub client

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S6`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` D3 and D4 (Discovery, Repo list), as amended by
> the GitHub spikes' findings in the ledger notes of S1.

## Goal

Write the controller's GitHub client: App authentication, repository
discovery with the private and fork check, JIT configuration mint and delete,
and polite use of the API. The demand logic (S9) and the heartbeat (S15)
build on it.

## Steps

- [ ] App authentication: sign the RS256 token with the distro `python3-jwt`
  and `python3-cryptography`, exchange it for an installation token and cache
  it until shortly before expiry.
- [ ] Repository listing from the installation, filtered by the optional
  allowlist, with the guard exposed as a function the caller must use before
  every mint. The guard requires the repository to be private, not a fork,
  and owned by the configured account (`repo.owner.login` equals
  `GITHUB_OWNER`); the single installation is resolved from that account, not
  from any installation the App happens to have.
- [ ] Queued-job discovery calls from design D4: runs queued and in progress,
  then the jobs of those runs, with conditional requests (`If-None-Match`) so
  a 304 costs no quota.
- [ ] JIT configuration mint and runner delete, using the runner group and
  label behaviour recorded by the GitHub spike.
- [ ] Rate limits and failure behaviour: honour `Retry-After` and the
  rate-limit headers, per-request timeouts, retry with backoff, a distinct
  "credential rejected" error for a 401, and "degraded" (not a crash) for a
  5xx or network failure.
- [ ] Test against a fake HTTP server written with the standard library; no
  live calls in tests.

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

Record them in `.plan/defaults/S6.md`, written once, never appended to, and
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

- Tests pass for each behaviour above: token exchange, listing with the
  private and fork refusal (a public repo and a fork are both refused), JIT
  mint and delete, 304 handling, `Retry-After`, 401, 5xx; paste the pytest
  output.
- The refusal test shows the mint function cannot be reached for a public
  repo, a fork, or a private non-fork repo owned by a different account.
  The fork case is proven by this unit test only: one personal account cannot
  fork its own repository, so no live fork check exists (the Done check in
  Requirements says so).
- The check entry point exits 0; paste its output.

## Artifacts

`controller/runnerbox/github.py`, `tests/test_github.py`,
`tests/fakes/github_server.py`. No real key: tests generate a throwaway key at
run time and never write it into the tree.
