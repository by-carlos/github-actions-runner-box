# S0 — Repo skeleton, config parser and check entry point

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S0`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` D1 (layout), D4 "Language and failure behaviour",
> D10 (installer steps) and D11 (configuration).

## Goal

Lay down the repository skeleton from the design's D1 tree, the strict
`KEY=VALUE` config parser in both Bash and Python, the box config example
with every D11 key as a placeholder, a stub for every installer step file and
every CLI subcommand module, and the check entry point. Every later stage
builds on these files and none of them has to share a file with another stage.

## Steps

- [x] Create the D1 tree (`install/`, `controller/runnerbox/`, `tests/`,
  `tools/`, `docs/`) and the Python tooling config (ruff, pytest). The
  `.gitignore` already carries the critical patterns (key files, `*.env`
  files and the local-only handoff file, the plan's `Critical:` line) from the
  scaffold commit; S0 keeps them and only appends what the tooling needs (and `*.key` if it is
  missing).
- [x] Write the strict config parser twice, once for Bash and once for
  Python, to the rules in design D4 and D11: a strict line regex, never
  sourced as shell, lists comma-separated, a clear error naming the line, and
  an unfilled placeholder value rejected as a config error (exit code 2 in the
  installer's scheme).
- [x] Write one shared table of accepted and rejected config lines and run
  both parsers against it, so the two cannot disagree (shell driven through
  pytest with subprocess, per the shell-test decision in Frozen decisions).
- [x] Write the box config example with every D11 key and every key in the
  extra-config-keys entry of Frozen decisions (D-22), each value in the
  placeholder form of design D18, and list the same keys as the known keys of
  both parsers.
- [x] Stub every installer step file (one per D10 step, plus the upgrade and
  node_exporter steps), the slot scripts, and every CLI subcommand module
  (`doctor`, `status`, `failover`, `runner-upgrade`). Each installer stub
  follows the step contract in the stubs entry of Frozen decisions (D-8):
  `step_<name>`, `DRY_RUN` honoured, the fixed return codes, and "skipped: not
  implemented" for a stub; the upgrade stub defines the three upgrade hooks
  named there. Each other stub is importable or runnable and exits with a
  distinct "not implemented" code, so the later stage that owns it replaces
  the whole file.
- [x] Write the check entry point named in Frozen decisions: shellcheck, ruff,
  pytest and the installer dry-run, a clear message naming any tool that is
  missing, and the local-only estate-pattern mode described in that entry.
- [x] Write the tracked pre-push hook, with its one-line opt-in instruction
  as a comment at the top, as the estate-scan entry of Frozen decisions
  (D-24) describes; test the hook against a temporary repository with a
  planted pattern.
- [x] Record in the ledger notes which tools the workstation lacks.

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

Record them in `.plan/defaults/S0.md`, written once, never appended to, and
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

- The check entry point exits 0; paste its full output.
- The shared config table passes for both parsers; paste the test names and
  result.
- A test proves every D11 key and every D-22 key appears in the box config
  example in placeholder form.
- A test runs every installer stub with `DRY_RUN=1` and without, and asserts
  the step-contract return code and message.
- `git check-ignore` confirms `*.pem`, `*.env`, `*.key` and `HANDOFF.md` are
  still ignored; paste the output.
- The tracked pre-push hook exists, is executable and calls the check entry
  point's estate-pattern mode; paste `ls -l` of it.
- The check entry point's estate-pattern mode, run against the local pattern
  file, finds nothing in the tracked files; paste the command and its output.
- Every stub runs or imports and returns its "not implemented" code; paste the
  test that asserts it.
- A test shows the pre-push hook of D-24 blocks a push that carries a planted
  estate pattern and lets a clean one through; paste the test result.

## Artifacts

`.gitignore` (extends the scaffold commit's file), `pyproject.toml`, `install/install.sh`, `install/lib/*.sh`
(`config.sh` plus one stub per installer step), `install/libexec/reset-slot`,
`install/libexec/run-slot`, `install/box.env.example`,
`controller/runnerbox/__init__.py`, `controller/runnerbox/__main__.py`,
`controller/runnerbox/cli.py`, `controller/runnerbox/config.py`,
`controller/runnerbox/cmd_doctor.py`, `controller/runnerbox/cmd_status.py`,
`controller/runnerbox/cmd_failover.py`, `controller/runnerbox/cmd_runner_upgrade.py`,
`tests/test_config.py`, `tests/config_cases.txt`, `tests/test_stubs.py`,
`tests/test_pre_push.py`, `tools/check.py`, `tools/hooks/pre-push`. No secrets: the example holds placeholders only.
