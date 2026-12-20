# S11 — Installer framework

<!-- This stage's flags (depends / mode / exec / model / effort / gate /
estimate) live ONLY in the PLAN.md stage index — the single authoritative home. Do not restate them
here; a copy is what drifts. -->

> First read `.plan/PLAN.md` (Requirements › Outcome and Out of scope, Frozen
> decisions, Operating protocol) and this stage's ledger slice
> (`python3 .plan/ledger_slice.py --stage S11`). Follow the protocol,
> including the finish protocol: this stage ends when its Acceptance passes.
> Also read `docs/design.md` D2 (guest type), D3 (key handling), D10 and the
> amended D2 and D6 from the isolation spike's findings. This stage runs as
> root only on the test VM, and only at the live verification stage (S23);
> here everything is tested without root.

## Goal

Fill in the installer's framework and its first steps: the entry point with
dry-run, logging and exit codes, preflight, packages, users and subordinate
ids, the runner unpack, the controller and key install, and the generic
units-start-doctor step that later stages feed by adding unit files. The
hardening step (S13), the slot units (S14) and the upgrade path (S19) plug
into it.

## Steps

- [ ] Replace the entry stub: `--config <file>` and `--dry-run`, idempotent
  step functions logged as `[step] … ok/changed/fail`, the exit codes of
  design D10 (0 ok, 1 failed step, 2 bad config, 3 preflight failed with the
  fix named, 4 doctor failed). Hold every step to the step contract in the
  stubs entry of Frozen decisions (D-8), including a not-implemented step
  logged as skipped. All box paths come from the box-paths entry (D-21): this
  stage may revise a default there by amending it.
- [ ] Upgrade hooks: when the box is already installed, call
  `step_upgrade_begin` before any step replaces files, and call
  `step_upgrade_finish` in place of the plain start-all of the units step; trap
  every exit path to call `step_upgrade_abort`. The hooks live in
  `install/lib/upgrade.sh`, which S19 fills; this stage only wires them, and
  while they are stubs (skipped) a re-install restarts the slots plainly and
  logs that. A fresh install calls none of them.
- [ ] Preflight: OS, root, systemd, user namespaces, nft, free disk, the slot
  filesystem (refused unless the shared-disk override is set), the available
  id range for the slot maximum, IPv6 off, and the container refusal unless
  the shared-kernel override is set.
- [ ] Packages: Docker CE from Docker's apt repository with the rootless
  extras, `uidmap`, `python3-jwt`, `python3-cryptography`, `jq`, `git`,
  `curl`.
- [ ] Users: the controller user and one system user per slot with the
  nologin shell, subordinate ranges written by the installer itself and
  verified disjoint from each other, from existing ranges and from real uids;
  cron and at denied; no lingering and no user manager. Also the admin
  account of design D14: create `ADMIN_USER` with no sudo, install
  `ADMIN_SSH_KEYS_FILE` as its authorized keys, create the `runnerbox-admin`
  group and add the admin user to it.
- [ ] Runner: unpack the version and checksum from the release pin (the runner
  pin entry in Frozen decisions), verify, install read-only, and copy the
  release pin to the box pin path in D-21 unless the box pin already holds a
  newer version, in which case keep it and unpack that version instead.
- [ ] Controller and key: install the Python package and the config
  (`root:runnerbox` 0640), take the key from a path with the modes of design
  D3, never echo it. The staged copy is accepted only from a tmpfs path (for
  example under `/run`); any other staging path is refused with exit code 3
  naming the fix. Shred the staged copy afterwards as belt and braces, not as
  the control: hypervisor snapshots and backups keep what was ever written to
  a disk.
- [ ] Units step: install every unit file found under `install/systemd/`,
  enable one slot instance per configured slot, start, then run `doctor` and
  map its failure to exit 4. Later stages only add unit files.
- [ ] Tests run the steps through pytest with subprocess against a staged
  root directory and stub system commands on the path; the real run is S23's.
  The dry-run test runs against a test-only copy of the box config generated
  at run time from the example (placeholders replaced with test values under
  `tests/`), never against an edited example file.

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

Record them in `.plan/defaults/S11.md`, written once, never appended to, and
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

- The installer's dry-run against the generated test copy of the box config
  prints every step as planned (a stubbed step as `skipped (not
  implemented)`, without failing) and changes nothing in the staged root;
  paste the log.
- A test shows an already-installed box calls the upgrade hooks in order
  (begin, replace, finish) and calls the abort hook on a failure midway, and a
  fresh box calls none; paste the traced order.
- A users test against the staged root shows the admin user exists with no
  sudo rule, holds the authorized keys from the keys file, and belongs to the
  `runnerbox-admin` group.
- A runner-pin test shows the release pin is copied to the box pin on a fresh
  install, and an existing newer box pin is kept on a re-run.
- Each exit code 0 to 4 is produced by a test and named in the output; paste
  the pytest result.
- The overlap test: two overlapping subordinate ranges are refused; a clean
  set passes.
- A key-handling test shows the staged key's final modes, that the staged
  copy is gone, that the key never appears in the log, and that a staging path
  not on a tmpfs is refused with exit code 3.
- The check entry point exits 0; paste its output.

## Artifacts

`install/install.sh`, `install/lib/common.sh`, `install/lib/preflight.sh`,
`install/lib/packages.sh`, `install/lib/users.sh`, `install/lib/runner.sh`,
`install/lib/controller.sh`, `install/lib/units.sh`, `tests/test_installer.py`,
`tests/mocks/` (stub system commands). The key is never written into the tree.
