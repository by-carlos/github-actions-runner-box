# S5 — CI workflow and required-check ruleset

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S5`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` D16 (pin actions by commit SHA) and D18 (CI on
> GitHub-hosted runners). Changing the repository's rules needs the
> operator's yes.

## Goal

Add the project's CI on GitHub-hosted runners and, with the operator's yes, a
ruleset on the plan branch that requires it, so `merge: auto` waits for a
green check instead of merging on a missing one. Every later stage's PR runs
through it.

## Steps

- [x] Write the CI workflow: run the check entry point (shellcheck, ruff,
  pytest, installer dry-run), actionlint and gitleaks. Pin every action by
  commit SHA, set least-privilege `permissions`, and use no secrets.
- [x] Write the gitleaks config allowlisting only the placeholder pattern
  (`\[placeholder: [^\]]*\]`), never whole `*.example` files, so templates do
  not trip it while a real value pasted into one still does.
- [x] Open the PR and read the run result; fix the workflow until the check is
  green and a deliberately bad line (in a throwaway branch) turns it red.
- [x] With the operator's yes, create a ruleset on the plan branch requiring
  the CI check by name. Do not touch the default branch's settings and never
  force or bypass.
- [x] Record the check's exact name in the ledger notes for later stages.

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

Record them in `.plan/defaults/S5.md`, written once, never appended to, and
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

- The workflow run on this stage's PR is green; paste the run summary with
  the URL line removed.
- A throwaway branch with a seeded ShellCheck or ruff violation fails the
  check; paste the failing summary line.
- The ruleset exists and requires the check: paste the ruleset's JSON from
  `gh api` with owner and repository fields removed.
- A throwaway branch that puts a fake secret-shaped value into a `*.example`
  file fails gitleaks, while the placeholder form passes; paste both results.
- A search of the workflow and config for secrets or estate patterns finds
  nothing.

## Artifacts

`.github/workflows/ci.yml`, `.gitleaks.toml`. The ruleset is a repository
setting, not a file; its JSON goes in the ledger notes only.
