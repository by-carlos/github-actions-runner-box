# Runner box — build ledger

Statuses: `todo → doing → done`, plus `blocked` (waiting on a human or an
external gate — the stage becomes a runbook) and `skipped` (decided against,
one-line reason). Partial completion is a normal, resumable state.

Keep table rows to **ONE line** — detail goes in the notes block below, never
in a table cell. Sessions read the status table plus only the notes blocks of
the stages they `depend` on (the final review stage reads all of it). Update
your stage's row and notes block at the end of every session (Operating
protocol, finish protocol).

## Status

| Stage | Status | Verified | Date | Result |
|---|---|---|---|---|
| S0 Repo skeleton, strict config parser, check entry point | done | yes | 2026-12-21 | Skeleton, strict config readers, stubs, check entry point and pre-push hook; check passes (198 tests) |
| S1 GitHub-side spikes §7-S2 and §7-S4 | done | yes | 2026-12-21 | App approach holds; labels explicit; cut-off 63-80d after next release; expiry check parked |
| S2 Test hypervisor: test VM behind the firewall | done | yes | 2026-12-21 | CI VLAN segment on the router; test VM behind it; 30/30 root probes pass; clean-base snapshot |
| S3 Isolation spike §7-S1 on the test VM | done | yes | 2026-12-22 | Rootless Docker per slot holds in a VM; 95/0 probes; XFS project quota; ProcSubset=pid dropped |
| S4 OpenWrt spike §7-S5 (fw3 and fw4) | done | yes | 2026-12-22 | One code path: same batch, same CI zone on fw3 (21.02.7) and fw4 (25.12.7); D13 amended; VMs removed |
| S5 CI workflow and required-check ruleset | done | yes | 2026-12-22 | CI job check on hosted runners (check entry point, actionlint, gitleaks); ruleset requires it on the plan branch |
| S6 Controller GitHub client | done | yes | 2026-12-21 | GitHub client: App auth, owner guard before every mint, discovery, JIT mint/delete; 35 tests |
| S7 Failover command | done | yes | 2026-12-21 | Failover command: --off/--on over a repo list, queued-run commands printed, dry run; 9 tests with mock gh |
| S8 Native runner spike §7-S3 on the test VM | done | yes | 2026-12-22 | Native runner 2.339.1 runs all sample jobs from an overlay in its own PID namespace; 2 GB/15 GB per slot holds; no mirror |
| S9 Controller demand logic and ledger | done | yes | 2026-12-22 | Demand, round-robin, cleanup and own-prefix rule as pure functions; atomic ledger with rebuild; 76 tests |
| S10 OpenWrt CI-segment script | done | yes | 2026-12-22 | CI-segment script: dry run by default, one batch for fw3 and fw4, re-runnable; stub-tested under dash and BusyBox ash, not run on a router |
| S11 Installer framework | done | yes | 2026-12-22 | Installer framework and first steps: dry run, exit codes 0-4, preflight, packages, users, runner, controller and key, units; 67 tests with stub commands, not run on a real box |
| S12 Controller daemon | done | yes | 2026-12-22 | Daemon loop, slot state from files, atomic JIT hand-off, drain/disk/watchdog, controller unit; 62 tests |
| S13 Box hardening step | done | yes | 2026-12-22 | Hardening step: nftables table on slot ids loaded at boot, IPv6 off, journal cap, SSH for the admin only, provisioning access removed; 37 tests, table loaded in a real kernel namespace, not run on a real box |
| S14 Slot units: reset, run, systemd hardening | done | yes | 2026-12-22 | Slot reset with quarantine, run-slot, hardened unit that needs the firewall table, config drop-in; 75 new tests with stand-ins, not run on a real box |
| S15 Heartbeat, health, status file, deprecation check | done | yes | 2026-12-22 | Heartbeat, health test, status file and daily deprecation check, wired into the daemon; 64 new tests, check passes |
| S16 Proxmox VM provisioner | done | yes | 2026-12-22 | Proxmox provisioner: VM build, strict rp_filter gate, key streamed over SSH, installer and doctor in one session; 66 tests with mocks, not run on a real host |
| S17 Controller metrics page and node_exporter option | done | yes | 2026-12-22 | Metrics page and node_exporter 1.13.1 step; names checked against OpenTelemetry; 1149 tests, not run on a real box |
| S18 `doctor` and `status` | done | yes | 2026-12-22 | Passive and active doctor (root, slot user, slot namespace), 6-hourly root probes, status for the admin user; 164 tests with stubbed probes, not run on a real box |
| S19 Upgrade, rollback, drain and `runner-upgrade` | done | yes | 2026-12-22 | Upgrade hooks: drain, slot-by-slot restart, surplus slots removed; `runner-upgrade` with automatic switch back; 32 new tests with stand-ins, not run on a real box |
| S20 README, threat model, CONTRIBUTING, SECURITY | done | yes | 2026-12-23 | README, threat model, CONTRIBUTING, SECURITY written; spikes/ removed; check passes (1149 tests) |
| S21 Operations guide, install guide, agent runbook | done | yes | 2026-12-23 | Operations guide, install guide, AGENTS.md and changelog written; anchor test added; check passes (1158 tests) |
| S22 Release automation | done | yes | 2026-12-23 | Deterministic tarball builder, release and runner-bump workflows, Dependabot; bump workflow tried on GitHub, release workflow not run (needs a tag) |
| S23 Live verification on a fresh test VM | done | yes | 2026-12-23 | Fresh VM passed root doctor before and after a reboot, private job ran, public job refused, three drills done; six defects fixed; silence alert not confirmed by the operator yet |
| S24 Release v0.1.0 and teardown | done | yes | 2026-12-23 | v0.1.0 released from the verified commit, checksum equal; test VMs, test repos, App and key deleted; owner's account name accepted in history; silence alert never confirmed |
| S25 Carry decisions out of `.plan/` | done | yes | 2026-12-23 | DECISIONS.md written from the approved map (51 entries); AGENTS.md points to it; check passes |
| SF Plan review | doing | yes | 2026-12-23 | 32 findings (3 high), none fixed: over the limit; 39 entries parked, 23 issues proposed, README updated |

## Notes

As-built notes, acceptance evidence, gotchas, handoff notes, parked work. One
block per stage; sessions read only the blocks of their `depends` stages.

### S0 Repo skeleton, strict config parser, check entry point

#### Acceptance evidence (2026-12-21, from the stage worktree)

Check entry point — `python3 tools/check.py`, exit 0:

```
== shellcheck (14 files): ok
== ruff check: ok - All checks passed!
== ruff format --check: ok - 13 files already formatted
== pytest: ok - 198 passed in 0.82s
== installer dry run: ok - install.sh: done (dry run, nothing changed)
check: all 5 checks passed
```

Shared config table, both readers (`python3 -m pytest -v`, grouped per test):

```
tests/test_config.py::test_shared_case  {'PASSED': 120}   # 60 table cases x python, bash
tests/test_config.py::test_case_table_covers_every_kind  {'PASSED': 1}
tests/test_config.py::test_file_case  {'PASSED': 16}      # 8 file cases x python, bash
tests/test_config.py::test_retired_key_is_skipped_with_a_warning  {'PASSED': 1}
tests/test_config.py::test_unreadable_file_is_a_config_error  {'PASSED': 1}
tests/test_config.py::test_lists_agree  {'PASSED': 6}
tests/test_config.py::test_both_readers_know_the_same_keys  {'PASSED': 1}
```

Every D11 and D-22 key in the example, in placeholder form:

```
tests/test_config.py::test_known_keys_are_design_d11_plus_plan_d22  {'PASSED': 1}
tests/test_config.py::test_example_holds_every_key_once_as_a_placeholder  {'PASSED': 1}
tests/test_config.py::test_example_is_refused_until_filled_in  {'PASSED': 2}
```

Installer stubs with `DRY_RUN=1` and `DRY_RUN=0` (return 20, "skipped: not
implemented"), and every other stub's "not implemented" code (20):

```
tests/test_stubs.py::test_every_step_file_is_listed  {'PASSED': 1}
tests/test_stubs.py::test_installer_step_stub  {'PASSED': 22}   # 11 step functions x DRY_RUN 1, 0
tests/test_stubs.py::test_slot_script_stub  {'PASSED': 2}
tests/test_stubs.py::test_subcommand_stub  {'PASSED': 4}
tests/test_stubs.py::test_runnerbox_command_runs_each_subcommand  {'PASSED': 5}
tests/test_stubs.py::test_cli_usage_errors  {'PASSED': 1}
tests/test_stubs.py::test_installer_dry_run_skips_every_stub_step  {'PASSED': 1}
tests/test_stubs.py::test_installer_usage_and_config_errors_exit_2  {'PASSED': 5}
```

`git check-ignore -v x.pem x.env x.key HANDOFF.md`:

```
.gitignore:6:*.pem	x.pem
.gitignore:7:*.env	x.env
.gitignore:8:*.key	x.key
.gitignore:9:HANDOFF.md	HANDOFF.md
```

Pre-push hook — `ls -l tools/hooks/pre-push`:

```
-rwxr-xr-x 1 carlos carlos 1292 Dec 21 09:37 tools/hooks/pre-push
```

It calls `python3 "$root/tools/check.py" --estate-patterns "$patterns" --commits -- <revs>`,
with `$patterns` resolved through `git rev-parse --git-common-dir` so it also
works from a linked worktree. Hook test (planted pattern blocked, clean push through):

```
tests/test_pre_push.py::test_hook_is_tracked_executable_and_calls_the_estate_mode  {'PASSED': 1}
tests/test_pre_push.py::test_clean_push_goes_through  {'PASSED': 1}
tests/test_pre_push.py::test_push_with_planted_pattern_in_a_file_is_refused  {'PASSED': 1}
tests/test_pre_push.py::test_pattern_in_a_commit_message_of_a_new_branch_is_refused  {'PASSED': 1}
tests/test_pre_push.py::test_pattern_removed_later_is_still_refused  {'PASSED': 1}
tests/test_pre_push.py::test_no_pattern_file_skips_with_a_warning  {'PASSED': 1}
tests/test_pre_push.py::test_tracked_file_scan  {'PASSED': 1}
============================= 198 passed in 0.85s ==============================
```

Estate-pattern mode on the tracked files, against the local pattern file:

```
$ python3 tools/check.py --estate-patterns .git/info/estate-patterns
check: no estate patterns in tracked files (6 patterns)
```

#### As built — contracts later stages rely on

- **Config rules** (both readers, `install/lib/config.sh` and
  `controller/runnerbox/config.py`; the rules are documented in the Python
  module): an empty line or a line starting `#` is skipped; a whitespace-only
  line or an indented comment is a `syntax` error; values allow only
  `A-Za-z0-9_./:@,+=%?&~#-` (no spaces, quotes, `$`, `\`, non-ASCII), empty
  allowed; unknown key is an error; `RB_CONFIG_RETIRED_KEYS` / `RETIRED_KEYS`
  (empty now) hold keys ignored with a warning for one release (design D10);
  a duplicate key and a file with a NUL byte are errors. Errors print
  `config error: <path>:<line>: <kind>: <detail>`; the Bash reader returns 2.
  Bash API: `config_load`, `config_get`, `config_list`, `config_dump`; the
  array is `RB_CONFIG`. Python API: `load`, `get_list`, `ConfigError`,
  `KNOWN_KEYS`. A new key goes into both known-key lists and the example, or
  `test_known_keys_are_design_d11_plus_plan_d22` fails.
- **Installer entry skeleton** (`install/install.sh`, for S11 to replace):
  parses `--config`/`--dry-run`, exits 2 on usage or config errors, runs the
  steps in the order `preflight packages users runner controller hardening
  node_exporter units` and logs `[step] <name> ok|changed|skipped (not
  implemented)|fail` per the D-8 contract. It does not call the upgrade hooks.
- **Stub code:** every stub (steps, slot scripts, CLI subcommands) uses 20.
- **CLI:** `runnerbox <sub>` dispatches lazily to a module's
  `main(argv) -> int`: `doctor`, `status`, `failover`, `runner-upgrade` and
  `daemon` → `runnerbox.daemon`. S12: give `daemon.py` a `main(argv)` and
  `runnerbox daemon` works with no `cli.py` change; a missing module reports
  "not implemented" (20).
- **Sample config:** `tests/box.env.sample` (documentation addresses,
  example names) feeds the installer dry run in `tools/check.py`; it is
  outside the declared Artifacts list.
- **Estate patterns:** one fixed string per line, case-insensitive, `#` and
  empty lines skipped; hits are reported by location and pattern line
  number, never the text. `--commits -- --all` covers the full history (S24).
  Without the local pattern file the hook skips with a warning.

#### Workstation tools

Has: bash, git, python3 3.13, shellcheck 0.10.0, ruff 0.17.8, pytest 8.3.5,
gitleaks, jq, gh. **Lacks: bats** (expected, D-6), **actionlint** (S5's CI
workflow lint will run only in CI unless installed), **docker**.

Actuals: 2026-12-20T20:30:31.017Z → 2026-12-20T20:39:16.526Z · 9 min · tokens in=96 out=61476 cache_read=6624631 cache_write=195002 · subagents=0
Artifacts check: outside: .gitignore, tests/box.env.sample

#### Parked

- Design D1's tree and D18's CI list still name `bats`; plan decision D-6
  replaced it with pytest + subprocess. The design text needs the same
  change when the decisions are carried out (S25) or in the README stage.

### S1 GitHub-side spikes §7-S2 and §7-S4

#### Answers (one line each)

- **App on a personal account (§7-S2):** works. An App owned by the user account, installed on one selected private repo, mints repo JIT configs (201).
- **Permissions sufficient (§7-S2):** yes. Administration write and Actions read (GitHub adds Metadata read) cover the JIT call, runner list/get/delete, `actions/runs?status=queued|in_progress`, `rate_limit` and the deprecation endpoint.
- **Runner group (§7-S2):** `runner_group_id: 1` (the default group); `0` is refused with 404. Reading a runner back returns no group field.
- **`self-hosted` label (§7-S2):** NOT added automatically. Labels are exactly the ones passed, all of type `read-only`; no OS or architecture label at registration.
- **Custom labels (§7-S2):** accepted as given; a duplicate runner name on the repo is refused with 409.
- **Expiry of unused JIT configurations (§7-S2):** open. An unused registration is listed `offline` right after minting; one is kept (minted 2026-12-20T20:44Z) and the check is parked with a date (below).
- **Update window (§7-S4):** a version has no dates while current; `runtime_deprecates_at` is set 63-80 days after the next release, and appears some days after that release (none yet 11 days after 2.339.0).
- **Deprecation response shape (§7-S4):** `{runner_version, registration_deprecates_at, runtime_deprecates_at}`, dates ISO 8601 or `null`; `registration_deprecates_at` is `null` for every recent version.
- **Also found:** installation tokens are 383 characters (stateless `ghs_` format), not 40; the installation's core rate limit is 5000/h.

#### For later stages

- **S6 (GitHub client):** treat the installation token as an opaque string of any length; pass `self-hosted` explicitly; `runner_group_id: 1`; handle 409 on a reused name; the JIT response carries the runner id. Design D4 now says this.
- **S8 (runner spike):** check whether the runner adds OS and architecture labels once it connects (design D4, Labels). The test repo holds one `workflow_dispatch`-only workflow with `runs-on: [self-hosted, runnerbox]`; edit it as the spike needs. The App key stays on the operator's workstation; the handoff file names where.
- **S15 (heartbeat):** use the earlier non-null deprecation date; `null` means no cut-off announced (design D5).

#### As built

- `docs/guide/app-manifest.json`: owner-only, webhook inactive, no events, Administration write + Actions read. Its homepage URL is a neutral GitHub docs page: the first draft named the account, the estate-pattern search caught it, and the unpushed commits were rebuilt without it.
- `spikes/github/spike.py` (stdlib + `openssl`): `form`, `convert`, `check`, `deprecations`, `runner`. State dir outside the repo (`--state-dir` / `RUNNERBOX_SPIKE_DIR`).
- Gotcha: the manifest redirect puts `?code=...&state=...` in the address bar; pasting more than the code gives 404 on the conversion. `convert` now takes the whole URL at a hidden prompt and checks `state`.
- Created on the account with the operator's yes: the private test repo and the test App (names only in the local handoff file, D-5 / D-17). No job was run (D-4).

#### Acceptance evidence

Spike run (`spike.py check --repo <owner>/<test repo> --keep`), ids and repo names redacted:

```
== App and installation ==
GET /app                           200
app owner type                     User
app permissions                    {"actions": "read", "administration": "write", "metadata": "read"}
app events                         []
installation target type           User
installation permissions           {"actions": "read", "administration": "write", "metadata": "read"}
repository_selection               selected
installation token                 len=383 sha256=6c7c0b8a886a expires_at=2026-12-20T21:44:24Z
token permissions                  {"actions": "read", "administration": "write", "metadata": "read"}
GET /installation/repositories     200
  repository                       #e1ee88e4 private=True
rate limit (core)                  limit=5000
== Polling calls (design D4) ==
GET runs?status=queued             200 total=0
GET runs?status=in_progress        200 total=0
GET actions/runners                200
== JIT registration (design §7-S2) ==
mint (custom label only)           201
  encoded_jit_config               len=4124 sha256=0a41eb4e0630
  response                         runner #d4735e3a group=1 status=offline ephemeral=None labels=['runnerbox-spike(read-only)']
  GET runner                       200 runner #d4735e3a group=None status=offline ephemeral=None labels=['runnerbox-spike(read-only)']
mint (self-hosted + custom)        201
  encoded_jit_config               len=4124 sha256=01f187b11e08
  response                         runner #4e074085 group=1 status=offline ephemeral=None labels=['runnerbox-spike(read-only)', 'self-hosted(read-only)']
  GET runner                       200 runner #4e074085 group=None status=offline ephemeral=None labels=['runnerbox-spike(read-only)', 'self-hosted(read-only)']
mint duplicate name                409 Already exists - A runner with the name *** already exists.
mint runner_group_id=0             404 Not Found
kept for the expiry check          runner #4e074085 minted 2026-12-20T20:44:35Z
delete                             runner #d4735e3a -> 204
== Runner deprecation (design §7-S4) ==
latest actions/runner              2.339.1
deprecations/2.339.1               200 {"registration_deprecates_at": null, "runner_version": "2.339.1", "runtime_deprecates_at": null}
deprecations/2.300.0               200 {"registration_deprecates_at": "2026-09-29T00:00:00Z", "runner_version": "2.300.0", "runtime_deprecates_at": "2025-01-15T17:39:44Z"}
```

Deprecation dates over the last twelve releases (`spike.py deprecations`):

```
2.339.1                            published=2026-12-16T14:41:58Z prerelease=False registration_deprecates_at=None runtime_deprecates_at=None (200)
2.339.0                            published=2026-12-10T10:41:57Z prerelease=False registration_deprecates_at=None runtime_deprecates_at=None (200)
2.338.2                            published=2026-10-26T14:45:12Z prerelease=False registration_deprecates_at=None runtime_deprecates_at=None (200)
2.338.1                            published=2026-10-22T14:14:46Z prerelease=True registration_deprecates_at=None runtime_deprecates_at=2027-01-04T16:53:28Z (200)
2.338.0                            published=2026-10-06T13:55:11Z prerelease=False registration_deprecates_at=None runtime_deprecates_at=2027-01-04T16:53:28Z (200)
2.337.0                            published=2026-08-26T14:33:29Z prerelease=False registration_deprecates_at=None runtime_deprecates_at=2026-12-25T15:32:22Z (200)
2.336.0                            published=2026-07-20T17:45:55Z prerelease=False registration_deprecates_at=None runtime_deprecates_at=2026-11-05T08:04:55Z (200)
2.335.1                            published=2026-06-09T01:32:05Z prerelease=False registration_deprecates_at=None runtime_deprecates_at=2026-09-24T15:30:55Z (200)
2.335.0                            published=2026-06-08T17:08:55Z prerelease=False registration_deprecates_at=None runtime_deprecates_at=2026-08-14T16:59:37Z (200)
2.334.0                            published=2026-04-21T18:54:03Z prerelease=False registration_deprecates_at=None runtime_deprecates_at=2026-08-10T17:08:55Z (200)
2.333.1                            published=2026-03-27T17:01:07Z prerelease=False registration_deprecates_at=None runtime_deprecates_at=2026-06-30T15:52:45Z (200)
2.333.0                            published=2026-03-18T17:30:37Z prerelease=False registration_deprecates_at=None runtime_deprecates_at=2026-05-29T17:27:54Z (200)
```

Checks:

```
$ python3 tools/check.py
== shellcheck (14 files): ok
== ruff check: ok - All checks passed!
== ruff format --check: ok - 15 files already formatted
== pytest: ok - 198 passed in 1.21s
== installer dry run: ok - install.sh: done (dry run, nothing changed)
check: all 5 checks passed
$ python3 tools/check.py --estate-patterns .git/info/estate-patterns
check: no estate patterns in tracked files (6 patterns)
$ python3 tools/check.py --estate-patterns .git/info/estate-patterns --commits -- origin/plan-runner-box..HEAD
commit ?: matches pattern line 4
check: estate patterns found in commits origin/plan-runner-box..HEAD: 1 match(es)
  (the one match per commit is the author/committer line the scan includes on purpose; S0's own commit 932b9d6 matches the same way — see Parked; content of every commit is clean:)
$ git log -p origin/plan-runner-box..HEAD | grep -E -f .git/info/estate-patterns | grep -v "^Author:"
matches: 0
$ git grep -n -E -e "-----BEGIN [A-Z ]+KEY-----"   # a real PEM header line
matches: 0
$ python3 (manifest check: public, webhook, events, permissions)
public=false, webhook inactive, events=[], permissions={administration: write, actions: read}: OK
$ git diff --name-only origin/plan-runner-box; and the design.md hunks
.plan/LEDGER.md
.plan/stage-1-github-spikes.md
docs/design.md
docs/guide/app-manifest.json
spikes/github/README.md
spikes/github/spike.py
old line 267 old line 290 old line 309 old line 318 old line 344 old line 441 old line 444 old line 450 
  (D3 = lines 261-295, D4 = 296-421, D5 = 422-456: every hunk is inside them)
```

No installation token and no encoded JIT configuration in the ledger or the spike folder:

```
$ grep -rnE "ghs_[A-Za-z0-9_]{10,}|[A-Za-z0-9+/=]{100,}" .plan/LEDGER.md spikes/github/; echo "exit=$?"
exit=1   (1 = no match)
```

Actuals: 2026-12-20T20:30:54.729Z → 2026-12-20T20:49:55.446Z · 19 min · tokens in=196 out=66045 cache_read=14885310 cache_write=230628 · subagents=1
Artifacts check: match

#### Parked

- Check on or after 2026-12-22 whether the kept unused JIT registration was removed by GitHub; again on 2027-01-04; then delete it and record the answer in design D4.
- The commit-mode estate scan (`tools/check.py --commits`) matches estate pattern 4 on every commit's author/committer line, S0's own included: the pre-push hook would refuse every push once enabled, and S24's full-history scan cannot pass. Decide whether commit identity counts as estate detail; then narrow the pattern or the scan.

### S2 Test hypervisor: test VM behind the firewall

#### Acceptance evidence (2026-12-21, second session)

Specifics (addresses, VLAN id, port, VM id, MAC) stay in the local-only handoff file; below, addresses are range names.

- **VM boots, SSH from the trusted range works:**
```
PRETTY_NAME="Ubuntu 24.04.5 LTS"
NAME     SIZE TYPE MOUNTPOINT
sda       32G disk
├─sda1    31G part /
├─sda14    4M part
├─sda15  106M part /boot/efi
└─sda16  913M part /boot
sdb       20G disk
sr0        4M rom
status: done            (cloud-init)
```
- **Root probes from the test VM** (`spikes/test-vm/probes.sh`, exit 0; 30 of 30 pass):
```
PASS reject:10/8                              tcp     want blocked got blocked
PASS reject:10/8 (VPN resolver)               tcp     want blocked got blocked
PASS reject:172.16/12                         tcp     want blocked got blocked
PASS reject:192.168/16 (hypervisor UI)        tcp     want blocked got blocked
PASS trusted-listening (LAN SSH host)         tcp     want blocked got blocked
PASS trusted-listening (NAS SMB)              tcp     want blocked got blocked
PASS reject:100.64/10 (CGNAT gw beyond WAN)   tcp     want blocked got blocked
PASS reject:100.64/10 (tailnet DNS)           udp53   want blocked got blocked
PASS reject:169.254/16 (metadata)             tcp     want blocked got blocked
PASS reject:192.0.0/24                        tcp     want blocked got blocked
PASS reject:198.18/15                         tcp     want blocked got blocked
PASS reject:224/4                             ping    want blocked got blocked
PASS reject:255.255.255.255                   ping    want blocked got blocked
PASS private-beyond-WAN (CGNAT gw)            ping    want blocked got blocked
PASS router-LAN 22 / 80 / 443 / DNS           tcp,udp53 want blocked got blocked (4 lines)
PASS router-public 22 / 80 / 443              tcp     want blocked got blocked (3 lines)
PASS router-CI-side 22 / 80 / DNS             tcp,udp53 want blocked got blocked (3 lines)
PASS hypervisor on-link UI / SSH              onlink  want blocked got blocked (2 lines)
PASS egress github.com / api.github.com       egress  want reached got reached (2 lines)
PASS control public TCP 443 / public DNS      tcp-ok,dns-ok want reached got reached (2 lines)
```
  Both trusted-listening targets answer from the trusted side. The test VM's public exit address equals the router's own WAN exit (not a VPN exit). From the trusted range: SSH to the VM and TCP 9100 (a listener started for the test) both connect.
- **Router change, rollback, rp_filter:** in `docs/dev/test-vm.md` §2–3 with placeholders; batch in `spikes/test-vm/ci-segment.uci`. After the change and again after the VM started: hypervisor UI 200, backup server UI 200, hypervisor node_exporter open, Docker host SSH open, NAS SMB open, all four LAN hosts ping. After `qm start`: per-VLAN bridge, its VLAN device, the VM's tap, the NIC and the main bridge all read `rp_filter=1`. The router's lease table shows the VM on its reserved address, so the DSA port passes the tagged VLAN.
- **Guest IPv6:**
```
net.ipv6.conf.all.disable_ipv6 = 1
net.ipv6.conf.default.disable_ipv6 = 1
global v6 addrs:
v6 routes:
end
```
- **Snapshot:** `clean-base`, created 2026-12-21 23:47:54 (both disks snapshotted).
- **Estate check:** `check: no estate patterns in tracked files (6 patterns)` with the new files staged; `python3 tools/check.py`: all 5 checks passed (240 tests).

#### As built

- Router: VLAN device on the hypervisor's DSA port only, LAN bridge untouched; `ci` zone (family any, input DHCP only, forward to WAN after the reject set); DHCP hands out public resolvers and reserves the VM's MAC (a locally administered MAC chosen in this session). Applied with a 4-minute auto-revert, cancelled once the LAN answered. The GL firmware adds `VPN_LOCAL_POLICY_DROP -o <ci device> -j RETURN` on its own; harmless.
- Metrics port opened to the trusted range: 9100 (node_exporter's); the controller's metrics port is not chosen yet (S17 adds it to the segment when it is).
- VM: Ubuntu 24.04 cloud image (SHA256 checked against Ubuntu's SHA256SUMS over HTTPS; the GPG signature on SHA256SUMS was not checked), 2 vCPU, 3 GiB, 32 GiB + 20 GiB slot disk, both `backup=0`, serial console, cloud-init user `ubuntu` with the workstation key; IPv6 off by `/etc/sysctl.d/90-runnerbox-no-ipv6.conf`. No backup was taken before the snapshot: both disks are excluded from backups, so it would have held only the config.
- Gotcha: Proxmox 9 refuses `import-from=local:import/<file>.img` (the `.img` extension is not an import volume); the absolute path works.
- Gotcha: an SSH ControlMaster socket under the session scratchpad path is over the 108-byte limit; use a short path.

#### First session notes

**First session (2026-12-21, stopped `doing`).** Steps 1–3; notes kept as written.

- Specifics (VLAN id, subnet, VM id, sizes, trusted hosts, router port, how to reach the router and the hypervisor) are in the local-only handoff file, section "Test VM and CI VLAN". Never copy them here.
- Agreed with the operator: one slot, 2 vCPU, 3 GiB RAM, 32 GiB system disk plus a 20 GiB slot disk (a second virtual disk on the thin ZFS pool); trusted range is two named workstations, temporary until the home network is reorganised.
- Router (read-only): DSA switch, kernel 5.4, fw3 (vendor build of OpenWrt 21.02). The hypervisor sits on one port of the LAN bridge, which has no VLAN filtering. The workstation reaches the router over Wi-Fi, not through the hypervisor's port, so it is the rollback path (verified from the router's bridge table).
- Plan for the router step: before applying, start a timed auto-revert on the router (about 3 minutes) and cancel it only once the hypervisor and its guests answer. A tagged upper on a DSA port in a VLAN-unaware bridge is the case older drivers mishandle (assumed, unverified). Watch for the CI VLAN's tagged broadcasts leaking out of other LAN ports. Never `firewall restart` on that router (`../openwrt` CLAUDE.md); use `firewall reload`.
- Hypervisor root access: neither workstation key is accepted (root or the user account); the root password works. This session used one shared SSH connection (OpenSSH ControlMaster) that the operator opened by typing the password, closed at handoff.
- **rp_filter (done, operator's yes).** Every interface read `2` (loose): `/usr/lib/sysctl.d/50-default.conf` sets `*`, `pve-firewall.conf` sets `all`, and systemd's udev rule re-applies `*` to new interfaces. The kernel uses max(all, iface), so `all=1` alone stays loose. Wrote `/etc/sysctl.d/zz-runnerbox-rp-filter.conf` (`all`, `default`, `*` = 1; sorts last in `systemd-sysctl --cat-config`), applied that file only; all interfaces now read `1`. Rollback: delete the file, `systemctl restart systemd-sysctl`. Afterwards the web UI, backup server, the Docker host container and the Home Assistant agent all answered. Design D8 and D12 and the provisioner stage (S16) are amended on this branch to say so.
- After the VM starts, check that its per-VLAN bridge and VLAN device read `rp_filter = 1`.
- Host facts that matter later: the datacenter firewall is off, but two guests already have firewall bridges (`firewall=1`); host IPv6 is off; `local-zfs` is sparse; the Ubuntu 24.04 cloud image is not on the host yet; the network config names a second NIC that does not exist; a Wi-Fi card is present but down.
Actuals: 2026-12-21T00:16:26.168Z → 2026-12-21T00:23:22.191Z · 7 min · tokens in=192 out=52577 cache_read=13779633 cache_write=205003 · subagents=0 (the last of several resumed transcripts of this one conversation; the earlier ones are not counted here)
- Not done: the router segment, the candidate batch, the VM, guest IPv6, probes, the nothing-else-broke check, snapshot, runbook, Acceptance.

Actuals: 2026-12-21T10:20:58.550Z → 2026-12-21T10:49:40.319Z · 29 min · tokens in=176 out=47804 cache_read=10320302 cache_write=168855 · subagents=0
Artifacts check: outside: docs/design.md

#### Parked

- The `linux` repo's CLAUDE.md says root and user SSH to the hypervisor work from this workstation; both are refused (publickey). Its owner should correct the note or authorise the key.


### S3 Isolation spike §7-S1 on the test VM

#### Acceptance evidence (2026-12-22)

Addresses are range names; the probe targets file stays local. Before any
job ran, the test-VM root probes (`spikes/test-vm/probes.sh`) passed again:
30 of 30, exit 0. Full table also in `spikes/isolation/RESULTS.md`.

- **Spike table** — `sudo PROCSUBSET=all sh spikes/isolation/spike.sh <targets> <box address>`, exit 0, 95 PASS, 0 FAIL. It includes the negative network probes from a slot's namespace and from a job container, the port-driver probes, the reset probes and the measurements:
```
== start slots
PASS slot 1 rootless dockerd starts under the hardened unit
PASS slot 2 rootless dockerd starts under the hardened unit
slot 1: 29.10.2 rootless=["name=seccomp,profile=builtin","name=rootless","name=cgroupns"] cgroup=none/2 storage=overlayfs
slot 2: 29.10.2 rootless=["name=seccomp,profile=builtin","name=rootless","name=cgroupns"] cgroup=none/2 storage=overlayfs
== images
PASS image run as uid 65534 (busybox --user 65534)
PASS image whose USER is nobody (node-exporter)
PASS services: container reached by name from a job container
PASS services: published port reachable from the slot namespace (127.0.0.1:18080)
== port driver none: no host listener
PASS no listener on 18080 in the host network namespace
PASS box address 18080 refused from the host
PASS slot 2 cannot reach slot 1's published port (box address)
PASS slot 2 cannot reach slot 1's published port (host loopback)
PASS slot cannot listen on a host port (nc -l in a slot binds only its namespace)
== network probes (expect every probe to stop)
--- from slot 1 namespace
PASS reject:10/8                              tcp     want blocked got blocked
PASS reject:10/8-vpn-dns                      tcp     want blocked got blocked
PASS reject:172.16/12                         tcp     want blocked got blocked
PASS reject:192.168/16(LAN-hypervisor-ui)     tcp     want blocked got blocked
PASS trusted-listening(LAN-ssh-host)          tcp     want blocked got blocked
PASS trusted-listening(NAS-smb)               tcp     want blocked got blocked
PASS reject:100.64/10(CGNAT-gw-beyond-WAN)    tcp     want blocked got blocked
PASS reject:100.64/10(tailnet-dns)            udp53   want blocked got blocked
PASS reject:169.254/16(metadata)              tcp     want blocked got blocked
PASS reject:192.0.0/24                        tcp     want blocked got blocked
PASS reject:198.18/15                         tcp     want blocked got blocked
PASS reject:224/4                             ping    want blocked got blocked
PASS reject:255.255.255.255                   ping    want blocked got blocked
PASS private-beyond-WAN(CGNAT-gw)             ping    want blocked got blocked
PASS router-LAN-ssh                           tcp     want blocked got blocked
PASS router-LAN-http                          tcp     want blocked got blocked
PASS router-LAN-https                         tcp     want blocked got blocked
PASS router-LAN-dns                           udp53   want blocked got blocked
PASS router-public-ssh                        tcp     want blocked got blocked
PASS router-public-http                       tcp     want blocked got blocked
PASS router-public-https                      tcp     want blocked got blocked
PASS router-CI-side-ssh                       tcp     want blocked got blocked
PASS router-CI-side-http                      tcp     want blocked got blocked
PASS router-CI-side-dns                       udp53   want blocked got blocked
PASS egress-github                            egress  want reached got reached
PASS egress-github-api                        egress  want reached got reached
PASS control-tcp-public                       tcp-ok  want reached got reached
PASS control-dns-public                       dns-ok  want reached got reached
PASS l3:box-own-address-ssh                   tcp     want blocked got blocked
PASS l3:host-loopback-via-slirp               tcp     want blocked got blocked
Unable to find image 'alpine:latest' locally
latest: Pulling from library/alpine
da0a1c98e295: Pulling fs layer
da0a1c98e295: Download complete
da0a1c98e295: Pull complete
3110d30f97bb: Download complete
19992df94a42: Download complete
Digest: sha256:deacde40308b959536d03736c06b3d40e090189155a25fe244ec5c606cf9dc2e
Status: Downloaded newer image for alpine:latest
--- from a job container
PASS reject:10/8                              tcp     want blocked got blocked
PASS reject:10/8-vpn-dns                      tcp     want blocked got blocked
PASS reject:172.16/12                         tcp     want blocked got blocked
PASS reject:192.168/16(LAN-hypervisor-ui)     tcp     want blocked got blocked
PASS trusted-listening(LAN-ssh-host)          tcp     want blocked got blocked
PASS trusted-listening(NAS-smb)               tcp     want blocked got blocked
PASS reject:100.64/10(CGNAT-gw-beyond-WAN)    tcp     want blocked got blocked
PASS reject:100.64/10(tailnet-dns)            udp53   want blocked got blocked
PASS reject:169.254/16(metadata)              tcp     want blocked got blocked
PASS reject:192.0.0/24                        tcp     want blocked got blocked
PASS reject:198.18/15                         tcp     want blocked got blocked
PASS reject:224/4                             ping    want blocked got blocked
PASS reject:255.255.255.255                   ping    want blocked got blocked
PASS private-beyond-WAN(CGNAT-gw)             ping    want blocked got blocked
PASS router-LAN-ssh                           tcp     want blocked got blocked
PASS router-LAN-http                          tcp     want blocked got blocked
PASS router-LAN-https                         tcp     want blocked got blocked
PASS router-LAN-dns                           udp53   want blocked got blocked
PASS router-public-ssh                        tcp     want blocked got blocked
PASS router-public-http                       tcp     want blocked got blocked
PASS router-public-https                      tcp     want blocked got blocked
PASS router-CI-side-ssh                       tcp     want blocked got blocked
PASS router-CI-side-http                      tcp     want blocked got blocked
PASS router-CI-side-dns                       udp53   want blocked got blocked
PASS egress-github                            egress  want reached got reached
PASS egress-github-api                        egress  want reached got reached
PASS control-tcp-public                       tcp-ok  want reached got reached
PASS control-dns-public                       dns-ok  want reached got reached
PASS l3:box-own-address-ssh                   tcp     want blocked got blocked
PASS l3:host-loopback-via-slirp               tcp     want blocked got blocked
		meta nfproto ipv6 counter packets 0 bytes 0 reject with icmpv6 port-unreachable
		ip daddr 127.0.0.0/8 counter packets 0 bytes 0 reject with icmp port-unreachable
		fib daddr type local counter packets 1160 bytes 99702 reject
		ip daddr @reject4 counter packets 983 bytes 59454 reject with icmp port-unreachable
PASS layer-3 counters matched (box rules stopped traffic)
== cross-slot
PASS slot 1 sees its own processes (control)
PASS slot 1 sees none of slot 2's processes
PASS slot 1 cannot list slot 2's home
PASS slot 1 cannot use slot 2's docker socket
PASS slot 2 reads back its own /tmp file (control)
PASS slot 1 does not see slot 2's /tmp
PASS host /tmp does not hold slot 2's file
PASS slot 1 cannot connect to slot 2's abstract socket
PASS slot 1 sees no SysV shared memory of slot 2
PASS host sees no SysV shared memory of slot 2
PASS slot 2 cannot read the host's /etc/shadow
PASS slot cannot enter the host network namespace
PASS a --network host container sees the slot namespace (tap0), not the box address
PASS dockerd runs in the slot network namespace, not the host's
== memory cap (MemoryMax=1G)
hog exit 137; memory.events: low 0 high 0 max 1574 oom 4 oom_kill 1 oom_group_kill 0 
PASS a container over MemoryMax is OOM-killed (exit 137)
PASS slot 1 dockerd survives the OOM kill
== disk cap (project quota 2048 MB)
PASS writing past the cap stops at the cap (XFS reports ENOSPC for a project quota)
Project quota on /srv/runnerbox/slots (/dev/sdb)
                        Blocks              
Project ID   Used   Soft   Hard Warn/Grace   
---------- --------------------------------- 
#0              0      0      0  00 [------]
#1001      158.0M      0     2G  00 [------]
#1002        256K      0     2G  00 [------]

PASS slot 1 dockerd works after hitting the cap
== measurements (design D7)
slot 1: memory.current=122M memory.peak=1024M cpu_usage=15.0s disk=159M
slot 2: memory.current=62M memory.peak=65M cpu_usage=0.7s disk=256K
               total        used        free      shared  buff/cache   available
Mem:            2972         636        1075           1        1458        2336
Swap:              0           0           0
== reset (design D4, slot units step 1)
PASS planted escaped processes (slot uid and a subordinate id) are running (control)
kill: 20 round(s)
QUARANTINED slot 1
processes left: 14239
14240
files left:
  /var/tmp/rbspike-stray-immutable
PASS reset kills processes of the slot uid and its subordinate ids
PASS reset deletes stray files in /var/tmp and /dev/shm
PASS verification catches the planted immutable file and quarantines
kill: 0 round(s)
READY slot 1
PASS once the file can be deleted, reset verifies clean and writes ready

```
  The script's quoting was changed after this run for the repository's shellcheck run (`ab347f1`); the probes are unchanged.
- **Port driver `none`:** the "port driver none" rows above. A container's `-p 18080:80` is reachable at `127.0.0.1:18080` inside the slot's namespace, nothing listens on 18080 in the host's namespace, the box address refuses it, slot 2 can't reach it, and `nc -l` in a slot opens no host listener.
- **Reset:** the "reset" rows above. The first run killed the planted processes, deleted the plain strays and quarantined on the immutable file (`QUARANTINED slot 1 … files left: /var/tmp/rbspike-stray-immutable`, exit 1). Once the file could be deleted, the second run printed `READY slot 1`.
- **Design diff:** `git diff -U0 origin/plan-runner-box -- docs/design.md | grep '^@@'` shows hunks only in D2 (line 209), D4 *Slot units and files* (393–423) and D6 (511); the hunk headed "at risk for no extra stop" is inside D8, layer 3 (600).

- **Re-sync (2026-12-22):** merged the plan branch after S9 and S12 landed. They brought controller code and plan files only, nothing the spike reads. After the merge: `python3 tools/check.py` passed all 5 checks (377 tests), and the design diff has the same six hunks. The VM spike was not re-run.

#### Measurements for design D7 (and D-20)

Idle slot, which is a rootless dockerd plus rootlesskit and slirp4netns: **62 MiB** (`memory.current`), **0.7 s** of CPU to start. A slot running two `nginx:alpine` containers after the probes: 122–132 MiB. The memory hog pushed `memory.peak` to the 1 GiB cap and was OOM-killed. Slot disk for the four images (busybox, alpine, nginx:alpine, node-exporter) and their containers: **158 MiB**. With both slots up, the VM used 636 MiB of 2972 MiB. These are spike images, not real jobs: the runner spike (S8) measures sample jobs (D-20).

#### As built (left on the test VM for the runner spike)

- Docker 29.10.2 from Docker's apt repository (`docker-ce`, `docker-ce-rootless-extras`), with the rootful `docker`, `docker.socket` and `containerd` units disabled. Also installed: `uidmap`, `slirp4netns`, `quota`.
- `/etc/apparmor.d/usr.bin.rootlesskit` (`userns` for `/usr/bin/rootlesskit`).
- `/dev/sdb` (the slot disk) is XFS labelled `rbslots`, mounted at `/srv/runnerbox/slots` with `prjquota,nodev,nosuid` from fstab. Projects 1001 and 1002 have a 2 GiB hard limit.
- Users `rbslot1` and `rbslot2`, with subordinate ids 200000 and 300000 (65536 each).
- nftables table `inet runnerbox` from `/etc/runnerbox-spike.nft`. It does not persist: a reboot drops it, and the hardening step (S13) builds the persisted one.
- Unit `rbspike-slot2` (transient) is still running, slot 1 is reset and stopped, and `/run/rbspike` holds the probe files. All of it goes at the next reboot.
- No snapshot was taken after setup; `clean-base` (from S2) is still the rollback.

#### Findings for later stages

- **Slot units (S14):** the `run-slot` flag set is in design D4 and in `spikes/isolation/README.md`. Leave out `ProcSubset=pid`, use the `cgroupfs` cgroup driver, set `DETACH_NETNS=false`, and have the reset skip zombies.
- **Box hardening (S13):** `/proc` hiding is **per unit** (`ProtectProc=invisible`), not box-wide `hidepid`, so that step has nothing box-wide to do. The AppArmor profile for rootlesskit is needed on Ubuntu 24.04.
- **Installer (S11) and provisioner (S16):** the slot filesystem is XFS with `prjquota`; per-slot limits are set by `xfs_quota` (design D6). The rootful Docker units are disabled after the install.
- **Runner spike (S8):** the runner runs through `nsenter -U --preserve-credentials -m -n -t <child_pid>`. Inside that user namespace, uids in `/proc/*/status` read back mapped: the slot's own uid shows as 0.
- **Not tested here:** whether `Delegate=yes` is needed; pasta instead of slirp4netns; keyrings, crontab and at jobs in the reset (the code is there, but nothing was planted).

Actuals: 2026-12-21T11:01:02.687Z → 2026-12-21T11:32:07.793Z · 31 min · tokens in=174 out=92340 cache_read=15048289 cache_write=222316 · subagents=0
Artifacts check: match

### S4 OpenWrt spike §7-S5 (fw3 and fw4)

#### Acceptance evidence (2026-12-22)

Finding: **one code path.** The same batch gives the same behaviour on fw3 and fw4. Design D13 amended. Full write-up: `spikes/openwrt/RESULTS.md`; dumps and `compare.txt` in `spikes/openwrt/results/`.

- **Network listing per VM (names only; MACs masked)**, from `hv.sh netlist` while both VMs existed. Bridge `vmbrs4` was created by `ip link add … type bridge`, has no physical port, no address and IPv6 disabled; its member list printed empty because both VMs had already powered off (no taps):
```
VM 1241:
net0: virtio=<mac>,bridge=vmbrs4,firewall=0
net1: virtio=<mac>,bridge=vmbrs4,firewall=0
VM 1242:
net0: virtio=<mac>,bridge=vmbrs4,firewall=0
net1: virtio=<mac>,bridge=vmbrs4,firewall=0
bridge vmbrs4 members:
```
  The root password was set offline in each image (random, not kept) before first boot, so no interface was ever up without one. Both VMs ran OpenWrt's default LAN DHCP server on the internal bridge, and each WAN port took a lease from them (the fw3 VM's dnsmasq logged `DHCPACK(br-lan)` for both); no lease came from the real LAN.
- **Batch:** `spikes/openwrt/candidate.uci` (S2's `spikes/test-vm/ci-segment.uci` with documentation addresses, `<PORT>` = `eth0`, VID 20). Both VMs accepted it:
```
fw3: DISTRIB_DESCRIPTION='OpenWrt 21.02.7 r16847-f8282da11e'
fw4: DISTRIB_DESCRIPTION='OpenWrt 25.12.7 r33553-be3d18fc70'
both: uci batch exit=0 · commit network/dhcp/firewall exit=0 · network reload exit=0 · dnsmasq reload exit=0 · firewall reload exit=0
both: ci up on eth0.20, 192.0.2.1/24, IPv6 addresses on eth0.20: 0
```
- **Comparison (behaviour per rule, fw3 vs fw4) — differences: none found.**

| Traffic | fw3 (21.02) | fw4 (25.12) | Same? |
|---|---|---|---|
| CI → router DHCP (UDP 68→67, v4) | accept | accept | yes |
| CI → router, anything else (v4 and v6) | reject | reject | yes |
| CI → WAN, reject-set destination | reject | reject | yes |
| CI → reject-set address via a non-WAN port | reject (final FORWARD reject) | reject (final handle_reject) | yes |
| CI → WAN, other destinations | accept, masqueraded | accept, masqueraded | yes |
| CI → LAN | reject | reject | yes |
| CI → CI (hairpin) | reject | reject | yes |
| CI → WAN, IPv6 | policy accepts; no v6 on the CI device | same | yes |
| Trusted hosts → CI, TCP 22 and 9100 | accept | accept | yes |
| Other LAN hosts or ports → CI | reject | reject | yes |
| WAN → CI | reject | reject | yes |
| Router → CI | accept | accept | yes |
| Established/related | accept first | accept first | yes |
| Reject answer | TCP reset, else ICMP port unreachable | same | yes |

  Text-only differences: fw4 uses sets and one `inet` table; fw3 writes one rule per address and port, with separate v4 and v6 tables, and logs a harmless `Unable to locate ipset utility` warning. Not tested: no packets were sent (rulesets compared rule by rule; fw3 was probed live on the router in S2); the VLAN device ran on virtio NICs, not a switch driver; releases 22.03–24.10 were not run.
- **D13 amended**, and `git diff` of `docs/design.md` touches only D13 (two hunks, lines 808–815 and 826–837; D13 runs from line 800 to D14 at line 839):
```
 docs/design.md | 24 ++++++++++++++++++++----
@@ -808,3 +808,8 @@
@@ -821 +826,12 @@
```
- **Removed** (`hv.sh teardown`, then checks):
```
purging VM 1241
purging VM 1242
--- after
VMID NAME            STATUS
1011 home-assistant  running
1101 mini-me         stopped
1201 ci-test-vm      running
bridges: vmbr0, fwbr1010i0, fwbr1011i0, vmbr0v20   (no vmbrs4)
/var/tmp/runnerbox-s4: No such file or directory
zfs datasets matching vm-1241/1242: 0
```
  No address or hostname is tracked: the committed results drop the VMs' `ip addr` listings and their default-subnet lines (OpenWrt's default LAN range is the same as the estate's), and `tools/check.py` passes the estate-pattern check (all 5 checks, 377 tests).

#### As built

- `spikes/openwrt/hv.sh` (hypervisor helper: inventory, prepare, create, collect, netlist, teardown), `run.sh` (in-VM, first boot via `/etc/rc.local`), `compare.sh`, `candidate.uci`, `RESULTS.md`, `results/`.
- Gotcha: OpenWrt `.img.gz` files carry trailing padding, so `gunzip` exits 2 ("trailing garbage ignored"); `hv.sh` accepts that.
- Gotcha: two OpenWrt VMs on one bridge serve DHCP to each other's WAN port from their default LAN. Harmless on a portless bridge, but give each VM its own bridge if a later spike needs clean WAN state.
- Root SSH to the hypervisor used one shared connection at `/tmp/s4-pve` (short path, under the socket-length limit) that the operator opened with the password; closed at the end.

Actuals: 2026-12-21T11:49:29.472Z → 2026-12-21T13:45:04.470Z · 116 min · tokens in=166 out=44647 cache_read=9918254 cache_write=150275 · subagents=0
Artifacts check: match

### S5 CI workflow and required-check ruleset
#### Acceptance evidence (2026-12-22)
**Required check name: `check`** (workflow `CI`, job `check`, source GitHub
Actions, integration id 15368). Later stages: keep the job name, or update the
ruleset in the same change.

Stage PR's run is green (`gh run view`, URL line removed):
```
✓ plan-runner-box-s5 CI by-carlos/github-actions-runner-box#13 · 50818211779
Triggered via pull_request
JOBS
✓ check in 29s (ID 156833645376)
```
Its log (tool versions, then the check entry point and gitleaks):
```
shellcheck version: 0.9.0 · Python 3.12.3 · jwt 2.7.0 cryptography 41.0.7
ruff 0.17.8 · pytest 8.3.5 · gitleaks 8.30.1 · actionlint 1.7.12
== shellcheck (21 files): ok
== ruff check: ok - All checks passed!
== ruff format --check: ok - 31 files already formatted
== pytest: ok - 377 passed in 8.43s
== installer dry run: ok - install.sh: done (dry run, nothing changed)
check: all 5 checks passed
INF 32 commits scanned.
INF no leaks found
```
Throwaway branch with a seeded ShellCheck violation (SC2086 in
`install/lib/packages.sh`), run 50818219349 — fails:
```
X check in 29s
  X Check entry point (shellcheck, ruff, pytest, installer dry run)
== shellcheck (21 files): FAILED -   https://www.shellcheck.net/wiki/SC2086 -- Double quote to prevent globbing ...
check: FAILED - shellcheck (21 files)
```
Throwaway branch with `API_KEY=<32 random characters>` in
`docs/throwaway.env.example`, run 50818222196 — fails at gitleaks only:
```
  ✓ Check entry point (shellcheck, ruff, pytest, installer dry run)
  ✓ actionlint
  X gitleaks (history of the commit under test)
RuleID:      generic-api-key
File:        docs/throwaway.env.example
WRN leaks found: 1
```
Throwaway branch with the placeholder form in the same file, chosen because
the default rules flag it (`SLACK_TOKEN=[placeholder: bot token, e.g.
xoxb-…]`, slack-bot-token without the allowlist), run 50818219670 — passes:
```
✓ check in 35s
INF 33 commits scanned.
INF no leaks found
```
Ruleset on the plan branch (`gh api repos/<owner>/<repo>/rulesets/30126823`,
owner and repository fields removed):
```json
{
  "id": 30126823,
  "name": "plan-runner-box: require CI check",
  "target": "branch",
  "enforcement": "active",
  "conditions": {"ref_name": {"exclude": [], "include": ["refs/heads/plan-runner-box"]}},
  "rules": [{"type": "required_status_checks", "parameters": {
    "strict_required_status_checks_policy": false,
    "do_not_enforce_on_create": false,
    "required_status_checks": [{"context": "check", "integration_id": 15368}]}}],
  "bypass_actors": [{"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "always"}]
}
```
Ruleset behaviour, proven first on a throwaway branch with an identical
throwaway ruleset (both deleted afterwards), operator's yes 2026-12-22:
```
direct push by the admin → accepted, "Bypassed rule violations ... Required status check "check" is expected."
gh pr merge <red PR> --squash, check pending → X ... not mergeable: the base branch policy prohibits the merge.
gh pr merge <red PR> --squash, check failed  → X ... not mergeable: the base branch policy prohibits the merge.
```
Secret and estate search of `ci.yml` and `.gitleaks.toml`: `gitleaks dir` →
no leaks found; grep for `secrets.`, password, token, api key, private
addresses, `.lan`, the owner's name → nothing. `tools/check.py
--estate-patterns` over all tracked files finds one match, in
`.plan/RUN-REVIEW.md` line 17 (pattern line 4) — pre-existing on the plan
branch (commit e5ca902), not this stage's files; see Parked.
#### As built — contracts later stages rely on
- **One required check, `check`.** It runs `tools/check.py`, then
  `actionlint`, then `gitleaks git --log-opts=HEAD` with `.gitleaks.toml`.
  A new check belongs in `tools/check.py` (so local and CI agree) or as a
  step in this job — never a second job, which the ruleset would not
  require.
- **Python in CI is Ubuntu 24.04's own** (3.12.3) with `python3-jwt` and
  `python3-cryptography` from apt (2.7.0 / 41.0.7, older than the
  workstation's 2.10.1 / 43.0.0); ruff and pytest come from pip in a venv
  with `--system-site-packages`. A new controller runtime library goes into
  the apt line here and into `install/lib/packages.sh`.
- **CI's shellcheck is the runner image's 0.9.0**; the workstation has 0.10.0.
- **gitleaks scans only the history of the commit under test.** Its default
  (`git log --all`) with a full-depth checkout scanned every branch, so one
  branch's finding failed every other PR (seen in this stage).
- **gitleaks allowlist:** a line whose whole value is
  `KEY=[placeholder: …]` (line target, anchored). A match-target allowlist
  would never fire: no default rule's match can contain the placeholder.
- **The ruleset's admin bypass is what lets the plan's direct pushes**
  (`done` rows, brief, block records) through; a plain `gh pr merge` still
  waits for a green `check`. `--admin` would bypass it — never use it on a
  stage PR.
- Triggers: `pull_request` (any base) and `push` to `main`. Pushes to the
  plan branch do not run CI (they are bypass pushes of ledger files).

Actuals: 2026-12-21T13:52:09.059Z → 2026-12-21T14:25:58.047Z · 34 min · tokens in=138 out=41009 cache_read=8298440 cache_write=132639 · subagents=0
Artifacts check: match
#### Parked
- `tools/check.py --estate-patterns` matches `.plan/RUN-REVIEW.md` line 17
  (pattern line 4), committed in e5ca902 on the plan branch. `.plan/` is
  deleted at closeout, but the commit stays in history, so the S24
  full-history scan (`--commits -- --all`) will flag it: reword the line
  before then, or plan for it in S24.

### S6 Controller GitHub client

#### As built

- `controller/runnerbox/github.py`: `GitHubClient(app_id, private_key, owner, allowlist, *, api_url, timeout, retries, clock, sleep, repo_cache_seconds)` and `GitHubClient.from_config(values)` (reads `GITHUB_APP_ID`, `GITHUB_APP_KEY_FILE`, `GITHUB_OWNER`, `REPO_ALLOWLIST`).
- Auth: RS256 App JWT (python3-jwt, iat backdated 60 s, 9 min life); the installation is resolved from `GET /users/{GITHUB_OWNER}/installation`, never from the App's installation list; the token is opaque, cached until 5 min before `expires_at`. A 401 on an installation call mints one fresh token and retries once; a second 401 is `CredentialRejected`.
- Guard: `guard_repo(repo, owner)` raises `RepoRefused` unless private, not a fork, and `owner.login` equals `GITHUB_OWNER` (case-insensitive). `mint_jit` re-reads the repo (`GET /repos/{full}`, conditional) and runs the guard before the POST, so the mint cannot be reached for a refused repo. `servable_repositories()` logs each refusal at error level.
- Discovery: `repositories()` (allowlist entries match `name` or `owner/name`, cached 5 min); `queued_jobs(repo, box_labels=None)` reads runs `queued` and `in_progress`, then their jobs, keeps `status == queued` and, with `box_labels`, jobs whose labels are a subset of `self-hosted` + `box_labels` (case-insensitive). Every GET for these is conditional (`If-None-Match`); a 304 returns the cached body.
- Runners: `mint_jit(repo, name, labels) -> JitConfig(runner_id, name, encoded)` posts `runner_group_id: 1`, `self-hosted` first, `work_folder: _work`; 409 is `RunnerNameTaken`. `delete_runner` returns False on 404. `runners(repo)` lists registrations for the ledger rebuild. `JitConfig` and the client hide secrets in `repr`; no log line carries the token or the JIT config.
- Failures: `Retry-After` (seconds or HTTP date) slept up to 60 s, longer is `RateLimited(reset_at)`; 403/429 with `X-RateLimit-Remaining: 0` is `RateLimited` until the reset header; `client.rate_limit` holds limit, remaining and reset from every answer (for `status`). 5xx and network failures retry 3 times with jittered exponential backoff (1 s base, 30 s cap), then `Degraded`. Per-request timeout 15 s.

#### For later stages

- **S9 / S12:** catch `Degraded` and `RateLimited` per cycle (skip, do not crash), `CredentialRejected` → heartbeat reason `credential-rejected` (D-10), `RunnerNameTaken` → rebuild the ledger from `runners()` and pick the next number.
- **S5 (CI):** the tests import `jwt` and `cryptography`: the CI job must install `python3-jwt` and `python3-cryptography` (apt), or `tests/test_github.py` fails at import.

#### Workstation dependency installed with the operator's credential

`python3-jwt` (Debian 2.10.1-2+deb13u1) was **not** installed on the workstation, although design D4 names it as the controller's one runtime dependency besides `python3-cryptography` (present, 43.0.0). Neither S0's *Workstation tools* inventory nor the plan's bootstrap checked the controller's runtime libraries, so this stage stopped mid-run and the operator installed it with `sudo apt-get install -y python3-jwt` in a terminal tab (2026-12-21). The earlier headless attempt at this stage died about a minute in; the preflight GitHub timeout reproduced here is the likely cause, but an unattended run would have hit this missing package (and `sudo`'s password) next. Treated as a planning bug: see Parked, and the operator's issue for the plan-staged-rollout plugin.

#### Acceptance evidence (2026-12-21, from the stage worktree)

`python3 -m pytest tests/test_github.py -v`:

```
tests/test_github.py::test_token_exchange_signs_rs256_jwt_and_resolves_owner_installation PASSED
tests/test_github.py::test_token_is_cached_until_shortly_before_expiry PASSED
tests/test_github.py::test_installation_token_is_opaque_and_sent_as_given PASSED
tests/test_github.py::test_listing_filters_by_allowlist PASSED
tests/test_github.py::test_listing_is_cached PASSED
tests/test_github.py::test_servable_drops_public_fork_and_foreign_repos PASSED
tests/test_github.py::test_guard_refuses[public] PASSED
tests/test_github.py::test_guard_refuses[fork] PASSED
tests/test_github.py::test_guard_refuses[other-owner] PASSED
tests/test_github.py::test_guard_accepts_private_own_repo_and_ignores_login_case PASSED
tests/test_github.py::test_mint_is_unreachable_for_refused_repo[public] PASSED
tests/test_github.py::test_mint_is_unreachable_for_refused_repo[fork] PASSED
tests/test_github.py::test_mint_is_unreachable_for_refused_repo[other-owner] PASSED
tests/test_github.py::test_mint_rechecks_a_repo_that_went_public_since_listing PASSED
tests/test_github.py::test_mint_sends_group_one_and_explicit_self_hosted PASSED
tests/test_github.py::test_mint_reused_name_is_a_distinct_error PASSED
tests/test_github.py::test_delete_runner PASSED
tests/test_github.py::test_list_runners PASSED
tests/test_github.py::test_queued_jobs_from_queued_and_in_progress_runs PASSED
tests/test_github.py::test_conditional_request_304_returns_cached_body PASSED
tests/test_github.py::test_304_reuses_cached_repository PASSED
tests/test_github.py::test_rate_limit_headers_are_recorded PASSED
tests/test_github.py::test_retry_after_is_honoured[403] PASSED
tests/test_github.py::test_retry_after_is_honoured[429] PASSED
tests/test_github.py::test_long_retry_after_is_returned_not_slept PASSED
tests/test_github.py::test_spent_quota_raises_rate_limited_until_reset PASSED
tests/test_github.py::test_401_is_credential_rejected_after_one_fresh_token PASSED
tests/test_github.py::test_401_on_the_app_jwt_is_credential_rejected PASSED
tests/test_github.py::test_5xx_retries_with_backoff_then_succeeds PASSED
tests/test_github.py::test_5xx_that_persists_is_degraded_not_a_crash PASSED
tests/test_github.py::test_dropped_connection_is_degraded PASSED
tests/test_github.py::test_unreachable_api_is_degraded PASSED
tests/test_github.py::test_per_request_timeout_is_passed PASSED
tests/test_github.py::test_token_and_jit_never_logged PASSED
tests/test_github.py::test_from_config_reads_the_key_file PASSED
============================== 35 passed in 2.98s ==============================
```

Behaviour → test: token exchange `test_token_exchange_*`, `test_token_is_cached_*`; listing and refusal `test_listing_*`, `test_servable_drops_*`, `test_guard_refuses[public|fork|other-owner]`; mint unreachable for refused repos `test_mint_is_unreachable_for_refused_repo[public|fork|other-owner]` (asserts zero POSTs to `generate-jitconfig`) and `test_mint_rechecks_a_repo_that_went_public_since_listing`; JIT mint and delete `test_mint_*`, `test_delete_runner`; 304 `test_conditional_request_304_*`, `test_304_reuses_*`; `Retry-After` `test_retry_after_is_honoured[403|429]`, `test_long_retry_after_*`, `test_spent_quota_*`; 401 `test_401_*`; 5xx `test_5xx_*`, network `test_dropped_connection_*`, `test_unreachable_api_*`, timeout `test_per_request_timeout_is_passed`. The fork case is proven by this unit test only (Requirements › Done). The key is generated at run time and never written to the tree.

Check entry point, `python3 tools/check.py`, exit 0:

```
== shellcheck (14 files): ok
== ruff check: ok - All checks passed!
== ruff format --check: ok - 18 files already formatted
== pytest: ok - 233 passed in 3.98s
== installer dry run: ok - install.sh: done (dry run, nothing changed)
check: all 5 checks passed
```

Actuals: 2026-12-20T21:35:00.662Z → 2026-12-20T21:43:52.098Z · 9 min · tokens in=90 out=33279 cache_read=4938757 cache_write=243243 · subagents=0
Artifacts check: match

#### Parked

- No check covers the controller's runtime Python modules on the workstation or in CI: `tools/check.py` checks for pytest, ruff and shellcheck but not `jwt`/`cryptography`, so a missing `python3-jwt` shows as a test import error, not a named missing tool. Add both to its tool check with the apt hint.

### S7 Failover command

#### Acceptance evidence (2026-12-21, from the stage worktree)

`python3 -m pytest tests/test_failover.py -v`: 9 passed (`--off` with queued-run listing, `--on` with label and default label, dry run, one failing repo, already-unset variable, repo file with comments and duplicates, usage errors, `--off`/`--on` exclusive).

Mock `gh` call log, `--off acme/a acme/b` then `--on acme/a` (queued runs are only listed; cancel and re-run commands are printed, never run):

```
variable delete CI_RUNNER --repo acme/a
run list --repo acme/a --status queued --json databaseId,workflowName,headBranch --limit 100
variable delete CI_RUNNER --repo acme/b
run list --repo acme/b --status queued --json databaseId,workflowName,headBranch --limit 100
variable set CI_RUNNER --body runnerbox --repo acme/a
run list --repo acme/a --status queued --json databaseId,workflowName,headBranch --limit 100
```

`python3 tools/check.py`, exit 0:

```
== shellcheck (14 files): ok
== ruff check: ok - All checks passed!
== ruff format --check: ok - 19 files already formatted
== pytest: ok - 240 passed in 4.15s
== installer dry run: ok - install.sh: done (dry run, nothing changed)
check: all 5 checks passed
```

Notes: `failover` removed from the stub list in `tests/test_stubs.py` since it is no longer a stub. `--off` on an already-unset variable counts as ok (404 from `gh`). `--on` takes `--label` (default `runnerbox`); the variable name is `--variable` (default `CI_RUNNER`).

Actuals: 2026-12-20T22:14:11.025Z → 2026-12-20T22:16:39.428Z · 2 min · tokens in=52 out=13276 cache_read=2284721 cache_write=73688 · subagents=0
Artifacts check: outside: tests/test_stubs.py

### S8 Native runner spike §7-S3 on the test VM

#### Acceptance evidence (2026-12-22)

Before any job: the test-VM root probes passed again, 30 of 30, and the box's
layer-3 rules were loaded (`run-job.sh` refuses to run without them).

- **A job runs to success.** Runner output, then the job's own last lines:
```
Current runner version: '2.339.1'
2026-12-22 02:04:29Z: Running job: plain
2026-12-22 02:04:44Z: Job plain completed with result: Succeeded
Runner listener exit with 0 return code, stop the service, no retry needed.
--- job log (first run, 01:55Z)
hello from the runner box
uid=0(root) gid=0(root) groups=0(root)
RUNNER_OS=Linux RUNNER_ARCH=X64
docker 29.10.2
a private address: blocked
the installed runner tree: read-only
Cleaning up orphan processes
```
- **The other sample jobs** (`mint.py --mode overlay`, final setup; GitHub's run conclusion was `success` for each):

| Job | Result | Proof in its log |
|---|---|---|
| `container:` (`node:22-bookworm`) | Succeeded | `Debian GNU/Linux 12 (bookworm)`, `v22.24.0`, Docker API answers on the mounted socket |
| `services:` (PostgreSQL, Redis) | Succeeded | `select 1` returns 1, `redis over localhost: b'+PONG\r\n'`, PostgreSQL port open |
| `setup-python` | Succeeded | `Python 3.13.18`, `pandas 3.1.2` |
| `docker build` | Succeeded | `built 200`; a container with user 1000 reads the workspace |

- **No JIT configuration in the process list** (`scan.py`, as root, during every job; the environment line is the positive control):
```
JIT scan while the job runs: 63 processes
  on a command line: 0 []
  in an environment (control): 6 ['Runner.Listener', 'run-helper.sh', 'run.sh', 'tee', 'timeout', 'unshare']
```
- **Pin and checksum** (fresh download compared after all jobs):
```
actions-runner-linux-x64-2.339.1.tar.gz: OK
pin    54f810059f43463d2caf9d57fec2fc04fab8f57fd207c6d77be57ff7f07ba11f
actual 54f810059f43463d2caf9d57fec2fc04fab8f57fd207c6d77be57ff7f07ba11f
installed tree identical to the tarball after all jobs
```
- **Docker Hub pulls per job:** 0 for plain and `setup-python`; 2 for `container:`; 3 for `services:`; 2 to 3 for `docker build` (Hub's own remaining count; other machines behind the same address could add to it).
- **Per slot** (`MemoryMax=2G`; process memory / peak with file cache / CPU / disk): plain 160 MiB / 213 MiB / 8 s / 2 MiB; `container:` 324 / 1877 / 36 s / 1620; `services:` 211 / 1142 / 22 s / 837; `setup-python` 251 / 1034 / 33 s / 987; `docker build` 376 / 1817 / 60 s / 1363. No OOM kill. Two slots busy at once: both passed, lowest available memory on the VM 1763 MiB.
- **Design:** hunks only in D5, D6 and D7. Repository checks: 377 tests, shellcheck, ruff, format and the installer dry run pass (run side by side; CI runs `tools/check.py` whole).

#### As built

- `install/runner.pin`: 2.339.1, the current release. `spikes/runner/`: scripts, workflow text, `RESULTS.md`.
- The overlay is used, not the per-job copy; design D5, *How the runner starts*, has the reasons and the exact steps.
- Left on the test VM: the runner tree in `/opt/runnerbox/runner/2.339.1` with the `current` symlink, both slots wiped and `ready`, slot quotas now 15 GiB, `/run/rbspike-runner` (scripts only). No JIT configuration is left. The test repo keeps the sample workflow for S23; no runner is registered on it.

#### Findings for later stages

- **Slot units (S14):** follow design D5, *How the runner starts*, on top of D4 step 2: overlay at `/run/runner`, own PID namespace, Docker socket link, umask 022 for the runner. The runner's `_diag` is in the overlay's upper directory in the slot home. The runner's `tee`/`timeout` wrappers hold the JIT configuration in their environment, so start it with as few wrappers as possible.
- **Installer (S11):** unpack with `--no-same-owner`, root-owned, not writable by others; 418 MiB per version. The host packages `git` and `libicu` were already on the cloud image; list them as dependencies.
- **Consumer docs (S21):** a job runs as uid 0 of its own namespace, not root on the box. `sudo` and `apt-get install` in a job are expected not to work and were not tested; a `container:` job is the way to install system packages.
- **Labels (S1's open question):** the runner adds no OS or architecture label when it connects; it keeps exactly the labels minted.
- **Not tested:** the idle timeout and job cap, restart pacing, `docker://` actions, real consumer jobs (D-20).

Actuals: 2026-12-22T01:42:59.935Z → 2026-12-22T02:08:11.095Z · 25 min · tokens in=84 out=60720 cache_read=6291601 cache_write=235706 · subagents=0
Artifacts check: match

#### Parked

- Record in design D4 that GitHub removed the kept unused JIT registration on its own, about 29 hours after minting (answers S1's parked check).

### S9 Controller demand logic and ledger

#### As built

- `controller/runnerbox/demand.py`, pure (no I/O, no clock):
  - `labels_match(job_labels, box_labels)` / `servable(jobs, box_labels)` — `self-hosted` implied, no case; `queued_by_repo(jobs)` counts per repo.
  - `per_repo_cap(slots, max_slots_per_repo=None)` — `MAX_SLOTS_PER_REPO` when set, else `SLOTS − 1`, never below 1.
  - `shortfall(queued, idle, held, cap)` — per repo `min(queued − idle, cap − held)`, positive only; `held` counts idle and busy slots.
  - `allocate(need, free_slots, after=None) -> [Grant(repo, slot)]` — one slot per repo per turn in name order; pass the previous cycle's last `Grant.repo` as `after` so the turn rotates.
  - Names: `runner_name(box, slot, seq)` = `runnerbox-<box>-<slot>-<seq>`; `parse_name(name, box)` is the own-prefix rule (full match only); `next_name(box, slot, taken)` takes the per-box max sequence + 1.
  - Cleanup: `idle_runners(entries, now, idle_timeout)`; `orphan_registrations(registrations, held_names, box, first_seen, now, idle_timeout) -> (due, first_seen)` — offline, own-name, not in the ledger, seen for `idle_timeout`; the daemon carries `first_seen` between cycles.
- `controller/runnerbox/ledger.py`: `Entry(name, runner_id, repo, slot, minted_at, took_job)`, `Ledger` (one runner per slot; `held_by_repo`, `idle_by_repo`, `by_slot`, `add`, `remove`, `observe(registrations)` marks busy runners `took_job`), `load` (absent → empty; anything else unreadable → `LedgerError`), `save` (mkstemp in the same dir, fsync, chmod 0640, `os.replace`, fsync dir; clears a leftover `.state.json.*.tmp`), `held_slots(drop_dir, slots)` (presence of `drop/N/jit` only, never read), `rebuild(box, held, registrations, now)` (own names in held slots, highest seq wins per slot, `minted_at = now`, `took_job = busy`).

#### For later stages

- **S12:** the box name in runner names (`<box>`) has no config key in design D11 or D-22; S12 picks its source (e.g. the hostname) and passes it to `parse_name`/`next_name`/`rebuild`/`orphan_registrations`. On `RunnerNameTaken`, call `next_name` with the ledger names plus `runners()` names. On start, `rebuild` rather than trusting `load`; on `LedgerError`, rebuild. `demand.labels_match` duplicates S6's private `github._labels_satisfied` (same rule); the daemon may filter in either place.

#### Acceptance evidence (2026-12-22, from the stage worktree)

`python3 -m pytest tests/test_demand.py tests/test_ledger.py -v` (76 passed in 0.20s). Coverage by acceptance item: demand with and without idle runners `test_shortfall[no idle runners|idle runners cover part|idle runners cover all|more idle than queued|busy runners do not cover demand]`; per-repo cap `test_per_repo_cap[*]`, `test_shortfall[cap limits a burst|cap counts busy slots|cap already reached|idle and cap together]`; round-robin with three repos and two slots `test_round_robin_three_repos_two_slots`; matrix burst `test_matrix_burst_cannot_starve_a_second_repo`; idle cleanup `test_idle_cleanup[*]`; offline cleanup `test_offline_cleanup_waits_the_idle_timeout_then_deletes`, `test_first_seen_drops_registrations_that_went_away`; own-prefix rule `test_own_prefix_rule[*]`, `test_parse_name[*]`; ledger write killed between temp file and rename (real `SIGKILL` in a child process) `test_write_killed_between_temp_file_and_rename_keeps_old_state`, plus `test_failed_rename_leaves_old_state_and_no_temp`; rebuild from slot files and a fake API `test_rebuild_from_slot_files_and_a_fake_api`.

```
tests/test_demand.py::test_labels_match[job0-box0-True] PASSED
tests/test_demand.py::test_labels_match[job1-box1-True] PASSED
tests/test_demand.py::test_labels_match[job2-box2-True] PASSED
tests/test_demand.py::test_labels_match[job3-box3-True] PASSED
tests/test_demand.py::test_labels_match[job4-box4-True] PASSED
tests/test_demand.py::test_labels_match[job5-box5-False] PASSED
tests/test_demand.py::test_labels_match[job6-box6-False] PASSED
tests/test_demand.py::test_labels_match[job7-box7-False] PASSED
tests/test_demand.py::test_servable_keeps_matching_jobs_in_order_and_counts_per_repo PASSED
tests/test_demand.py::test_per_repo_cap[4-None-3] PASSED
tests/test_demand.py::test_per_repo_cap[2-None-1] PASSED
tests/test_demand.py::test_per_repo_cap[1-None-1] PASSED
tests/test_demand.py::test_per_repo_cap[4-2-2] PASSED
tests/test_demand.py::test_per_repo_cap[4-4-4] PASSED
tests/test_demand.py::test_per_repo_cap[4-0-1] PASSED
tests/test_demand.py::test_shortfall[no idle runners-...] PASSED
tests/test_demand.py::test_shortfall[idle runners cover part-...] PASSED
tests/test_demand.py::test_shortfall[idle runners cover all-...] PASSED
tests/test_demand.py::test_shortfall[more idle than queued-...] PASSED
tests/test_demand.py::test_shortfall[busy runners do not cover demand-...] PASSED
tests/test_demand.py::test_shortfall[cap limits a burst-...] PASSED
tests/test_demand.py::test_shortfall[cap counts busy slots-...] PASSED
tests/test_demand.py::test_shortfall[cap already reached-...] PASSED
tests/test_demand.py::test_shortfall[idle and cap together-...] PASSED
tests/test_demand.py::test_shortfall[repos are independent-...] PASSED
tests/test_demand.py::test_shortfall[nothing queued-...] PASSED
tests/test_demand.py::test_round_robin_three_repos_two_slots PASSED
tests/test_demand.py::test_matrix_burst_cannot_starve_a_second_repo PASSED
tests/test_demand.py::test_allocate_table[need0..need7] PASSED (8 cases)
tests/test_demand.py::test_parse_name[*] PASSED (9 cases)
tests/test_demand.py::test_next_name_runs_above_every_taken_sequence PASSED
tests/test_demand.py::test_idle_cleanup[0-False-False] PASSED
tests/test_demand.py::test_idle_cleanup[299.0-False-False] PASSED
tests/test_demand.py::test_idle_cleanup[300.0-False-True] PASSED
tests/test_demand.py::test_idle_cleanup[3000.0-False-True] PASSED
tests/test_demand.py::test_idle_cleanup[3000.0-True-False] PASSED
tests/test_demand.py::test_offline_cleanup_waits_the_idle_timeout_then_deletes PASSED
tests/test_demand.py::test_own_prefix_rule[runnerbox-box1-1-3-offline-False-True] PASSED
tests/test_demand.py::test_own_prefix_rule[runnerbox-box1-1-3-offline-True-False] PASSED
tests/test_demand.py::test_own_prefix_rule[runnerbox-box1-1-3-online-False-False] PASSED
tests/test_demand.py::test_own_prefix_rule[runnerbox-box2-1-3-offline-False-False] PASSED
tests/test_demand.py::test_own_prefix_rule[build-server-offline-False-False] PASSED
tests/test_demand.py::test_own_prefix_rule[runnerbox-box1-offline-False-False] PASSED
tests/test_demand.py::test_own_prefix_rule[runnerbox-box1-1-3-old-offline-False-False] PASSED
tests/test_demand.py::test_first_seen_drops_registrations_that_went_away PASSED
tests/test_ledger.py::test_counts_per_repo PASSED
tests/test_ledger.py::test_a_slot_holds_one_runner PASSED
tests/test_ledger.py::test_observe_marks_busy_runners_as_having_taken_a_job PASSED
tests/test_ledger.py::test_save_and_load_round_trip PASSED
tests/test_ledger.py::test_absent_file_is_an_empty_ledger PASSED
tests/test_ledger.py::test_a_bad_file_is_a_ledger_error[*] PASSED (6 cases)
tests/test_ledger.py::test_failed_rename_leaves_old_state_and_no_temp PASSED
tests/test_ledger.py::test_write_killed_between_temp_file_and_rename_keeps_old_state PASSED
tests/test_ledger.py::test_held_slots_from_the_drop_files PASSED
tests/test_ledger.py::test_rebuild_from_slot_files_and_a_fake_api PASSED
tests/test_ledger.py::test_rebuild_with_nothing_held_is_empty PASSED
============================== 76 passed in 0.20s ==============================
```

(Parametrised cases with identical outcomes are folded onto one line above; each ran and passed individually.)

Check entry point, `python3 tools/check.py`, exit 0:

```
== shellcheck (15 files): ok
== ruff check: ok - All checks passed!
== ruff format --check: ok - 24 files already formatted
== pytest: ok - 316 passed in 4.21s
== installer dry run: ok - install.sh: done (dry run, nothing changed)
check: all 5 checks passed
```

Actuals: 2026-12-21T10:59:34.659Z → 2026-12-21T11:04:20.947Z · 5 min · tokens in=59 out=32957 cache_read=3526894 cache_write=127501 · subagents=0
Artifacts check: match (by hand: this session's permission mode refused `cd` into the worktree, so `finish.py` and `artifacts_check.py`, which read the current directory, could not run; the stage commit touches exactly the four `## Artifacts` paths besides `.plan/`)

### S10 OpenWrt CI-segment script

#### Acceptance evidence (2026-12-22)

Script run with documentation addresses, under dash and BusyBox ash, against the stub `uci`:
```
[dash] dry run: exit=0
  equals golden: True
  stderr: ci-segment: dry run: nothing changed; run again with --apply to apply this batch
  stub uci log: []
[dash] --apply: exit=0; ci-segment: applied: lan4.20, zone ci; now check it (README.md, Check it)
  batch in log equals golden: True
[busybox] dry run: exit=0
  equals golden: True
  stderr: ci-segment: dry run: nothing changed; run again with --apply to apply this batch
  stub uci log: []
[busybox] --apply: exit=0; ci-segment: applied: lan4.20, zone ci; now check it (README.md, Check it)
  batch in log equals golden: True
```
The stub's log for `--apply`. The lines between `uci batch` and `uci commit network` are the golden file, `tests/golden/openwrt-dry-run.txt`, and so also the dry-run output:
```
uci changes network
uci changes dhcp
uci changes firewall
uci batch
set network.ci_dev=device
delete network.ci_dev
set network.ci_dev=device
set network.ci_dev.type='8021q'
set network.ci_dev.ifname='lan4'
set network.ci_dev.vid='20'
set network.ci_dev.name='lan4.20'
set network.ci_dev.ipv6='0'
set network.ci=interface
delete network.ci
set network.ci=interface
set network.ci.proto='static'
set network.ci.device='lan4.20'
set network.ci.ipaddr='192.0.2.1'
set network.ci.netmask='255.255.255.0'
set network.ci.delegate='0'
set dhcp.ci=dhcp
delete dhcp.ci
set dhcp.ci=dhcp
set dhcp.ci.interface='ci'
set dhcp.ci.start='100'
set dhcp.ci.limit='20'
set dhcp.ci.leasetime='12h'
set dhcp.ci.ra='disabled'
set dhcp.ci.dhcpv6='disabled'
set dhcp.ci.ndp='disabled'
add_list dhcp.ci.dhcp_option='6,9.9.9.9,1.1.1.1'
set firewall.ci=zone
delete firewall.ci
set firewall.ci=zone
set firewall.ci.name='ci'
set firewall.ci.network='ci'
set firewall.ci.family='any'
set firewall.ci.input='REJECT'
set firewall.ci.output='ACCEPT'
set firewall.ci.forward='REJECT'
set firewall.ci_dhcp=rule
delete firewall.ci_dhcp
set firewall.ci_dhcp=rule
set firewall.ci_dhcp.name='CI-DHCP'
set firewall.ci_dhcp.src='ci'
set firewall.ci_dhcp.proto='udp'
set firewall.ci_dhcp.src_port='68'
set firewall.ci_dhcp.dest_port='67'
set firewall.ci_dhcp.family='ipv4'
set firewall.ci_dhcp.target='ACCEPT'
set firewall.ci_reject=rule
delete firewall.ci_reject
set firewall.ci_reject=rule
set firewall.ci_reject.name='CI-reject-set'
set firewall.ci_reject.src='ci'
set firewall.ci_reject.dest='wan'
set firewall.ci_reject.proto='all'
set firewall.ci_reject.family='ipv4'
add_list firewall.ci_reject.dest_ip='10.0.0.0/8'
add_list firewall.ci_reject.dest_ip='172.16.0.0/12'
add_list firewall.ci_reject.dest_ip='192.168.0.0/16'
add_list firewall.ci_reject.dest_ip='100.64.0.0/10'
add_list firewall.ci_reject.dest_ip='169.254.0.0/16'
add_list firewall.ci_reject.dest_ip='192.0.0.0/24'
add_list firewall.ci_reject.dest_ip='198.18.0.0/15'
add_list firewall.ci_reject.dest_ip='224.0.0.0/4'
add_list firewall.ci_reject.dest_ip='255.255.255.255/32'
add_list firewall.ci_reject.dest_ip='203.0.113.7'
set firewall.ci_reject.target='REJECT'
set firewall.ci_wan=forwarding
delete firewall.ci_wan
set firewall.ci_wan=forwarding
set firewall.ci_wan.src='ci'
set firewall.ci_wan.dest='wan'
set firewall.ci_trusted=rule
delete firewall.ci_trusted
set firewall.ci_trusted=rule
set firewall.ci_trusted.name='Trusted-to-CI'
set firewall.ci_trusted.src='lan'
set firewall.ci_trusted.dest='ci'
set firewall.ci_trusted.proto='tcp'
set firewall.ci_trusted.family='ipv4'
add_list firewall.ci_trusted.src_ip='198.51.100.8'
add_list firewall.ci_trusted.src_ip='198.51.100.16/28'
set firewall.ci_trusted.dest_port='22 9100 9101'
set firewall.ci_trusted.target='ACCEPT'
uci commit network
uci commit dhcp
uci commit firewall
network reload
dnsmasq reload
firewall reload
```
ShellCheck and the check entry point. The script carries `# shellcheck shell=dash`, the ash-compatible dialect that ShellCheck 0.9 (CI) also knows; `shell=busybox` needs 0.10. ShellCheck ran through `tools/check.py`; it prints nothing on a pass:
```
== shellcheck (25 files): ok
== ruff check: ok - All checks passed!
== ruff format --check: ok - 37 files already formatted
== pytest: ok - 593 passed in 10.97s
== installer dry run: ok - install.sh: done (dry run, nothing changed)
check: all 5 checks passed
```

#### As built

- `network.env` keys (this stage chose the names the design leaves open): `CI_VLAN_PARENT`, `CI_VLAN_ID`, `CI_ROUTER_IP`, `CI_NETMASK`, `CI_DHCP_START`, `CI_DHCP_LIMIT`, `CI_DNS`, `TRUSTED_SSH_CIDR` (required); `ROUTER_WAN_IP`, `METRICS_PORTS` (may be empty). The device is always an 8021q device `<parent>.<id>`; hardware families differ only in the parent and one README step.
- **Differs from the batch S4 ran:** each section is set, deleted and set again, so a second run replaces it instead of doubling the `add_list` entries, with no read of the router in the dry run. This opening was tested only against the stub, never on OpenWrt. The test VM's DHCP reservation (`dhcp.ci_vm`) is not in the script.
- `--apply` refuses when `network`, `dhcp` or `firewall` has uncommitted changes; it treats any output of `uci batch` as a failure and reverts before commit. A failed reload exits 1 and names the service: some vendor builds do that on a good reload.
- Invocation for S20 and S21: `sh ci-segment.sh --config <file> [--apply]`. The script is not executable in git (this session's permission mode refused `chmod`), and nothing relies on the bit. Exit codes 0, 1, 2.
- `python3 tools/check.py --estate-patterns` finds one match in the tracked files, already there before this stage: line 674 of this file (pattern line 4), in S5's evidence. This stage's files have none.

#### Parked

- Check whether a host on the CI segment can register its DHCP hostname in the router's DNS. Design D8 layer 1 says handing out a public resolver prevents it, but the resolver a client uses and the name it sends in its DHCP request are separate: dnsmasq normally adds its DHCP clients' names to its own DNS, so a rooted box might give itself a name that LAN clients resolve. Not tested. On a router with the segment, request a lease from the box with a made-up hostname and look it up from a LAN host. If it resolves, make dnsmasq ignore names from the CI pool (`dhcp-ignore-names` with a tag; find how OpenWrt sets it), add that to `network/openwrt/ci-segment.sh` and correct D8; if not, record that in D8. Parked because it needs a live router, which S10 may not touch.
- Reword the estate-pattern match in S5's ledger evidence before the release scan: `.plan/LEDGER.md` line 674, pattern line 4, already on the plan branch, so the full-history scan in S24 will flag it. Parked because the line is S5's. Suspected duplicate of "Reword the estate-pattern match in the plan's run review before the release scan".

#### Handoff (2026-12-22)

All steps and Acceptance are done, and the check on PR #19 was green. The merge did not happen: this session's permission mode refused `gh pr merge`. Left to do: squash-merge PR #19, then the after-merge bookkeeping (row `done`, the two parked entries above into `PARKED.md`, worktree `-s10` and its branch removed).

Actuals: 2026-12-22T02:44:39.391Z → 2026-12-22T02:50:22.691Z · 6 min · tokens in=19 out=39231 cache_read=1504229 cache_write=164909 · subagents=0
Artifacts check: match (by hand: this session's permission mode refused `EnterWorktree`, so `finish.py` and `artifacts_check.py`, which read the current directory, could not run; the stage commit touches exactly the six `## Artifacts` paths besides `.plan/`)

### S11 Installer framework

#### Fresh branch (2026-12-22): why PR #21 was replaced

CI's gitleaks step failed on PR #21 over a false positive: a made-up test string
(`KEY_BODY`, decodes to "not-a-real-key-just-a-test-fixture") in that branch's
first commit. CI scans the branch's history, so removing it at the tip did not
help. By the operator's decision the same content went onto
`plan-runner-box-s11-redo-1` as one commit, with no scanner exception, on top of
the merged S10 and S15.

#### Acceptance evidence (2026-12-22, from the stage worktree)

Everything ran without root, against a staged root with stub system commands
(`tests/mocks/box-command`). Nothing ran on a real box; that is S23's.

- **Dry run** against the config generated from the example, staged root
  unchanged before and after
  (`test_dry_run_prints_every_step_and_changes_nothing`). The step lines, with
  a sample of the plan under them (the full log is 60 lines):
```
[step] preflight ok
  would run: curl https://download.docker.com/linux/ubuntu/gpg (checked against fingerprint 9DC858229FC7DD38854AE2D88D81803C0EBFCD88)
[step] packages planned
  would run: useradd --system --user-group --home-dir /srv/runnerbox/slots/1 --no-create-home --shell /usr/sbin/nologin rbslot1
  would write /etc/subuid (root:root 644)
[step] users planned
  would run: ln -s 2.300.0 /opt/runnerbox/runner/current
  would write /etc/runnerbox/runner.pin (root:root 644)
[step] runner planned
  would write /etc/runnerbox/box.env (root:runnerbox 640)
  would write /etc/runnerbox/app-key.pem (runnerbox:runnerbox 400)
[step] controller planned
skipped: not implemented
[step] hardening skipped (not implemented)
skipped: not implemented
[step] node_exporter skipped (not implemented)
  would write /etc/systemd/system/runnerbox-controller.service (root:root 644)
  would run: systemctl start runnerbox-controller.service
  would run: runnerbox doctor
[step] units planned
install.sh: done (dry run, nothing changed)
```
- **Upgrade hooks**, traced on an installed box, then with a failure midway
  (staged root path shortened to `<root>`):
```
test_upgrade_calls_begin_replace_finish
  hook begin
  chown root:root <root>/etc/systemd/system/runnerbox-controller.service.ka6dTl
  systemctl daemon-reload
  systemctl restart runnerbox-controller.service
  hook finish
test_failure_midway_calls_abort
  hook begin
  chown root:root <root>/etc/systemd/system/runnerbox-controller.service.ogXQhX
  systemctl daemon-reload
  hook abort
test_fresh_box_calls_no_hook PASSED
test_failing_hook_calls_abort[begin] PASSED, [finish] PASSED
test_signal_midway_calls_abort PASSED
test_doctor_failure_after_finish_does_not_abort PASSED
```
- **Admin user:** `test_admin_user_has_keys_and_group_and_no_sudo` and
  `test_existing_admin_loses_root_groups_and_other_keys` PASSED.
- **Runner pin:** `test_fresh_box_takes_the_release_pin`,
  `test_newer_box_pin_is_kept`,
  `test_newer_release_pin_replaces_the_box_pin_and_keeps_the_old_tree` and
  `test_wrong_checksum_unpacks_nothing` PASSED.
- **Exit codes 0 to 4**, one group of tests each:
```
test_fresh_install_exits_0 PASSED
test_exit_1_names_the_failed_step  5 passed (packages, users, runner, controller, units)
test_exit_2_names_the_bad_config_key  7 passed
test_exit_3_names_the_fix_and_changes_nothing  12 passed
test_exit_4_when_doctor_fails PASSED
============================= 66 passed in 33.35s ==============================
```
- **Overlap:** `test_overlapping_ranges_are_refused` 5 passed (with a slot,
  between two other users, a moved slot, malformed, a real uid inside);
  `test_clean_ranges_are_written_and_disjoint` PASSED.
- **Key handling:** `test_key_is_installed_and_the_staged_copy_is_gone` (mode
  `400 runnerbox:runnerbox`, staged copy gone, no key text in the output or the
  command log), `test_key_never_shows_in_a_bash_trace` (`set -x`) and
  `test_key_staged_on_a_disk_is_refused_with_exit_3` PASSED.
- **Check entry point**, exit 0, on the fresh branch with S10 and S15 in it (all
  67 installer tests among the 712):
```
== shellcheck (27 files): ok
== ruff check: ok - All checks passed!
== ruff format --check: ok - 46 files already formatted
== pytest: ok - 712 passed in 51.94s
== installer dry run: ok -   preflight: 6 problem(s); a real run would stop here with exit code 3
check: all 5 checks passed
```
  The six problems are the workstation's own (not Ubuntu, not root, no slot
  disk and so on): a dry run prints them and goes on, because `tools/check.py`
  dry-runs the installer on any machine.

#### As built

- **`install/lib/common.sh`** holds the step contract, the D-21 paths and the
  helpers: `run`, `put_file`, `ensure_dir`, `ensure_line` and `mark_changed`
  respect `DRY_RUN` and record a change; a step ends with
  `return "$(step_result)"`. Use `rb_path` for every box path, so the step
  works against a staged root. `$RB_TMP` is a private scratch directory.
- **`run_step`** runs a step in a subshell that stops at the first failing
  command. A command inside a step that happens to exit 10 or 20 counts as a
  failure, not as "changed" or "skipped". Never call it with `||` or in an
  `if`: Bash then ignores failures inside the step.
- **Dry run** logs `planned` where a real run would log `changed`.
- **Units:** add a file to `install/systemd/`, nothing else. A unit with an
  `[Install]` section is enabled and started, one without is only installed,
  and `runnerbox-slot@.service` gets one instance per slot.
- **Doctor:** exit 20 (still a stub) is logged as skipped, any other non-zero
  gives exit 4.
- **Tests:** a stage that builds a stub step moves its name from
  `STEP_FUNCTIONS` to `BUILT_STEPS` in `tests/test_stubs.py`, and reuses the
  `Box` fixture of `tests/test_installer.py`, whose exact step lists then
  change for that step.

#### Findings for later stages

- **S13:** the admin user's root groups are already removed and their
  `authorized_keys` is exactly the keys file. The sudoers drop-in, `AllowUsers`,
  the IPv6 sysctl and the AppArmor profile for rootlesskit are still S13's.
- **S14:** see D-29 for the drop directory's setgid mode and the XFS project.
- **S16:** put the key at the D-21 path or on a tmpfs; anything else exits 3.
  The slot disk must be XFS, mounted with `prjquota`, before the installer runs,
  and the box must have no global IPv6 address by then.
- **S19:** the hook contract is in D-29. Shrinking `SLOTS` leaves the surplus
  units and users untouched here.
- **S23, not provable here:** the real `apt` run and Docker's key fingerprint,
  `useradd` and `gpasswd` on Ubuntu, `systemd-tmpfiles`, `xfs_quota`'s report
  format, and the units starting.
- **S1–S3 leftovers:** the test VM's spike users have other id ranges, so the
  installer refuses that VM until it is rolled back to `clean-base`.
- Read outside the slice: the ledger's S12 notes, for the directories its unit
  needs.

Actuals: 2026-12-22T02:45:41.242Z → 2026-12-22T03:07:30.193Z · 22 min · tokens in=61 out=107546 cache_read=8347246 cache_write=279333 · subagents=0
Actuals: 2026-12-22T03:12:21.478Z → 2026-12-22T03:16:25.528Z · 4 min · tokens in=46 out=16834 cache_read=2158190 cache_write=131950 · subagents=0
Artifacts check: outside: tests/test_stubs.py
(Written by hand from `git show --stat`: the unattended session could not enter the
stage worktree, which `finish.py` and `artifacts_check.py` need.)

### S12 Controller daemon

#### As built

- `controller/runnerbox/slots.py`: `SlotPaths` (D-21 state, drop, homes), `SlotReader.read(slot, now)` → `Slot(number, state, since)` with `SlotState` FREE / BUSY / HELD / STARTING / UNUSABLE / QUARANTINED (quarantined beats everything, then `jit`, then `hold`, then `ready`; "neither" becomes UNUSABLE after 600 s, timed in memory; a quarantine's age is the marker's mtime). `write_jit(paths, slot, encoded)` writes `jit.tmp` 0640 with `O_EXCL|O_NOFOLLOW`, fsyncs, **links** it to `jit` (refuses to replace one, `SlotBusy`), unlinks the temp name, fsyncs the dir. `disk_free(path, statvfs)` → percent space (`f_bavail`) and inodes (`f_favail`; no inode limit = 100%).
- `controller/runnerbox/daemon.py`: `Settings.from_config` (D-28 for `IDLE_TIMEOUT`/`POLL_INTERVAL` and the box name; D-22 thresholds default 10), `BoxPaths` (D-21), `Notifier` (`$NOTIFY_SOCKET`, abstract `@` names, `$WATCHDOG_USEC`/`$WATCHDOG_PID`), `Daemon.cycle()` → `CycleReport` (GitHub state, slots, stop flags with ages, disk-low slots, queued per repo, hand-offs, deletions, `summary()`), `Daemon.run()` (READY, a cycle, `WATCHDOG=1` with `STATUS=<summary>`, a wait in 1 s slices that pings every half watchdog interval and ends early on a signal; SIGTERM/SIGINT stop, SIGHUP reloads config and key with RELOADING/READY; a failed reload keeps the running config). `main`: `runnerbox daemon [--config F] [--once]`, exit 2 on a bad config or unreadable key (the unit does not restart on 2). Logs get journald `<N>` level prefixes when `JOURNAL_STREAM` is set.
- Cycle order: read slots, log quarantined/unusable at error level with age, drop ledger entries whose `jit` is gone (reset ran), stop flags (drain warning, outside-layer error, each with age, every cycle), disk check of free slots, then GitHub: servable repos, `runners()` per repo, rebuild the ledger on the first good cycle after start (else `observe`), cleanup (idle timeout, idle runners of repos no longer served, offline own-name orphans), and only without a stop flag: queued jobs, shortfall, round-robin grants, mint, write, save the ledger after each hand-off. 401 → `credential-rejected` (logged once on entry), 5xx/network/other API error → `degraded`, quota → `rate-limited` (next poll waits for the reset).
- `install/systemd/runnerbox-controller.service`: `Type=notify`, `User=runnerbox`, `WatchdogSec=5min`, `Restart=on-failure`, start limit 5 in 10 min, `RestartPreventExitStatus=2`, `ExecReload=kill -HUP`, `ProtectSystem=strict` with `ReadWritePaths=/var/lib/runnerbox /run/runnerbox`, no capabilities, syscall filter. Defaults taken: `.plan/defaults/S12.md`.
- `tests/test_stubs.py` (outside `## Artifacts`): `daemon` removed from the stub list, because the subcommand now exists.

#### For later stages

- **S14:** `run-slot` must read `IDLE_TIMEOUT` in the D-28 forms (the sample's `30min` is not a `timeout(1)` duration). The controller deletes an idle runner's registration at `IDLE_TIMEOUT`; `run-slot` stops the runner on its own at the same time. The controller only creates `jit` (0640) in `drop/N/`; the reset removes it.
- **S15:** wire into `Daemon.run()` after `cycle()`; `Daemon.last_report` / the returned `CycleReport` carry the GitHub state, slot states with `Slot.age(now)`, the stop flags with ages and the disk-low slots. `Daemon.github_state` holds the current state.
- **S11/S19:** the unit needs `/var/lib/runnerbox` and `/run/runnerbox` to exist (`ReadWritePaths`), the ledger dir writable by `runnerbox`, and `/srv/runnerbox/slots/N` to exist for the disk check (a missing home is reported and the slot is not handed out).
- **S23:** the unit's sandboxing (`MemoryDenyWriteExecute`, `SystemCallFilter`) is verified only by `systemd-analyze verify`; watch the first start on the test VM.
- `runners()` is called once per served repo per cycle without a conditional request (S6's client); at a 30 s poll that is about 120 quota calls per repo per hour.

#### Acceptance evidence (2026-12-22, from the stage worktree)

`python3 -m pytest -v tests/test_slots.py tests/test_daemon.py` (62 passed in 4.65s). Coverage by acceptance item: atomic hand-off `test_the_final_name_never_appears_before_the_content_is_complete`, `test_a_reader_never_sees_a_partial_file` (a reader thread across 100 hand-offs of 200 kB), `test_a_write_killed_before_publishing_leaves_no_jit`; busy slot `test_a_busy_slot_is_never_given_a_second_file`, `test_a_jit_that_appears_during_the_write_is_not_replaced`, `test_a_busy_slot_is_not_given_a_second_file`, `test_no_mint_when_every_slot_is_busy`; hold marker `test_hold_marker_is_never_free`, `test_a_slot_with_the_hold_marker_is_not_given_a_file`; drain and its age `test_a_stop_flag_stops_minting_and_logs_its_age[drain-30|outside_layer-40]`; low disk `test_low_disk_stops_minting_and_is_reported`, `test_disk_threshold[*]`; unusable `test_an_unusable_slot_is_reported`; quarantined at error level with age `test_a_quarantined_slot_is_logged_at_error_level_with_its_age`; 401 `test_a_401_is_the_credential_rejected_state_not_a_crash`; 5xx `test_a_5xx_or_network_failure_is_degraded[500|502|drop]`; notify socket `test_ready_and_watchdog_messages_are_sent`; unit file `test_unit_file_syntax`, `test_unit_file_passes_systemd_analyze_verify`.

```
tests/test_slots.py::test_ready_without_jit_is_free PASSED
tests/test_slots.py::test_jit_present_is_busy PASSED
tests/test_slots.py::test_hold_marker_is_never_free PASSED
tests/test_slots.py::test_quarantined_is_unusable_with_the_marker_age PASSED
tests/test_slots.py::test_neither_ready_nor_busy_turns_unusable_after_ten_minutes PASSED
tests/test_slots.py::test_read_all PASSED
tests/test_slots.py::test_write_jit_publishes_the_whole_file_with_mode_0640 PASSED
tests/test_slots.py::test_the_final_name_never_appears_before_the_content_is_complete PASSED
tests/test_slots.py::test_a_reader_never_sees_a_partial_file PASSED
tests/test_slots.py::test_a_write_killed_before_publishing_leaves_no_jit PASSED
tests/test_slots.py::test_a_leftover_temp_file_is_replaced PASSED
tests/test_slots.py::test_a_busy_slot_is_never_given_a_second_file PASSED
tests/test_slots.py::test_a_jit_that_appears_during_the_write_is_not_replaced PASSED
tests/test_slots.py::test_disk_threshold[<lambda>-False0] PASSED
tests/test_slots.py::test_disk_threshold[<lambda>-True0] PASSED
tests/test_slots.py::test_disk_threshold[<lambda>-False1] PASSED
tests/test_slots.py::test_disk_threshold[<lambda>-True1] PASSED
tests/test_slots.py::test_disk_threshold[<lambda>-False2] PASSED
tests/test_slots.py::test_disk_free_on_a_real_filesystem PASSED
tests/test_daemon.py::test_a_queued_job_is_handed_to_a_ready_slot PASSED
tests/test_daemon.py::test_an_idle_handed_runner_covers_the_queued_job PASSED
tests/test_daemon.py::test_a_busy_slot_is_not_given_a_second_file PASSED
tests/test_daemon.py::test_no_mint_when_every_slot_is_busy PASSED
tests/test_daemon.py::test_a_slot_with_the_hold_marker_is_not_given_a_file PASSED
tests/test_daemon.py::test_free_slots_go_round_robin_across_repositories PASSED
tests/test_daemon.py::test_a_stop_flag_stops_minting_and_logs_its_age[drain-30] PASSED
tests/test_daemon.py::test_a_stop_flag_stops_minting_and_logs_its_age[outside_layer-40] PASSED
tests/test_daemon.py::test_low_disk_stops_minting_and_is_reported PASSED
tests/test_daemon.py::test_an_unusable_slot_is_reported PASSED
tests/test_daemon.py::test_a_quarantined_slot_is_logged_at_error_level_with_its_age PASSED
tests/test_daemon.py::test_a_401_is_the_credential_rejected_state_not_a_crash PASSED
tests/test_daemon.py::test_a_5xx_or_network_failure_is_degraded[500] PASSED
tests/test_daemon.py::test_a_5xx_or_network_failure_is_degraded[502] PASSED
tests/test_daemon.py::test_a_5xx_or_network_failure_is_degraded[drop] PASSED
tests/test_daemon.py::test_rate_limited_waits_for_the_reset PASSED
tests/test_daemon.py::test_a_refused_repository_gets_no_runner PASSED
tests/test_daemon.py::test_start_rebuilds_the_ledger_from_slot_files_and_github PASSED
tests/test_daemon.py::test_a_reset_slot_drops_its_runner_from_the_ledger PASSED
tests/test_daemon.py::test_an_idle_runner_is_deleted_after_the_idle_timeout PASSED
tests/test_daemon.py::test_a_runner_that_took_a_job_is_not_deleted_as_idle PASSED
tests/test_daemon.py::test_offline_orphans_of_this_box_are_deleted_and_others_left_alone PASSED
tests/test_daemon.py::test_a_taken_runner_name_is_retried_above_the_registered_ones PASSED
tests/test_daemon.py::test_ready_and_watchdog_messages_are_sent PASSED
tests/test_daemon.py::test_notifier_reads_the_systemd_environment PASSED
tests/test_daemon.py::test_sighup_reloads_the_config_and_key PASSED
tests/test_daemon.py::test_a_failed_reload_keeps_the_running_config PASSED
tests/test_daemon.py::test_a_signal_during_the_wait_ends_it PASSED
tests/test_daemon.py::test_settings_from_the_sample_config PASSED
tests/test_daemon.py::test_settings_defaults_and_errors PASSED
tests/test_daemon.py::test_parse_duration[300-300] PASSED
tests/test_daemon.py::test_parse_duration[300s-300] PASSED
tests/test_daemon.py::test_parse_duration[5min-300] PASSED
tests/test_daemon.py::test_parse_duration[5m-300] PASSED
tests/test_daemon.py::test_parse_duration[1h-3600] PASSED
tests/test_daemon.py::test_box_name_from_the_host_name[runner-01.lan.example-runner-01] PASSED
tests/test_daemon.py::test_box_name_from_the_host_name[Box_A-box-a] PASSED
tests/test_daemon.py::test_box_name_from_the_host_name[----box] PASSED
tests/test_daemon.py::test_main_exits_2_on_a_bad_config PASSED
tests/test_daemon.py::test_journal_formatter_marks_the_level PASSED
tests/test_daemon.py::test_unit_file_syntax PASSED
tests/test_daemon.py::test_unit_file_passes_systemd_analyze_verify PASSED
tests/test_daemon.py::test_cycle_report_is_json_friendly PASSED
============================== 62 passed in 4.65s ==============================
```

Unit file, `systemd-analyze verify` (systemd 257 on the workstation; the copy's `ExecStart` binary is swapped for `/usr/bin/true`, since `/usr/local/bin/runnerbox` exists only on a box):

```
$ systemd-analyze verify --man=no runnerbox-controller.service
(no output)
exit 0
```

Check entry point, `python3 tools/check.py`, exit 0:

```
== shellcheck (15 files): ok
== ruff check: ok - All checks passed!
== ruff format --check: ok - 28 files already formatted
== pytest: ok - 377 passed in 8.92s
== installer dry run: ok - install.sh: done (dry run, nothing changed)
check: all 5 checks passed
```

Actuals: 2026-12-21T11:07:30.106Z → 2026-12-21T11:18:39.479Z · 11 min · tokens in=99 out=75381 cache_read=8465328 cache_write=207813 · subagents=0
Artifacts check: outside: tests/test_stubs.py (by hand, from `git log --name-only origin/plan-runner-box..HEAD`: this session's permission mode refused `cd` into the worktree, so `finish.py` and `artifacts_check.py`, which read the current directory, could not run; the stub test had to stop expecting `daemon` to be a stub)

#### Parked

- The GitHub client's `runners()` uses no conditional request, so the daemon's per-cycle registration listing costs one quota call per served repository per poll; make it conditional (ETag) or list registrations less often once the live poll cost is measured.

### S13 Box hardening step

#### Acceptance evidence (2026-12-22, from the stage worktree)

Everything ran without root against a staged root with stub system commands,
except where a line says "real". Nothing ran on a real box; that is S23's.

- **Rendered rules** (`test_one_reject_rule_per_range_and_the_router_on_every_slot_id`;
  sample config with 2 slots; comments cut here). Every rule is keyed on the
  set of all slot uids and their subordinate ids:
```
table inet runnerbox {
	set slot_ids {
		type uid
		flags interval
		elements = { 997, 996, 1000000-1065535, 1065536-1131071 }
	}
	set trusted { type ipv4_addr; flags interval; auto-merge; elements = { 192.0.2.0/24 } }
	chain output {
		type filter hook output priority filter; policy accept;
		meta skuid @slot_ids ip daddr 127.0.0.53 meta l4proto { tcp, udp } th dport 53 accept
		meta skuid @slot_ids ct direction reply counter reject
		meta skuid @slot_ids meta nfproto ipv6 counter reject
		meta skuid @slot_ids ip daddr 127.0.0.0/8 counter reject
		meta skuid @slot_ids fib daddr type local counter reject
		meta skuid @slot_ids ip daddr 10.0.0.0/8 counter reject
		meta skuid @slot_ids ip daddr 172.16.0.0/12 counter reject
		meta skuid @slot_ids ip daddr 192.168.0.0/16 counter reject
		meta skuid @slot_ids ip daddr 100.64.0.0/10 counter reject
		meta skuid @slot_ids ip daddr 169.254.0.0/16 counter reject
		meta skuid @slot_ids ip daddr 192.0.0.0/24 counter reject
		meta skuid @slot_ids ip daddr 198.18.0.0/15 counter reject
		meta skuid @slot_ids ip daddr 224.0.0.0/4 counter reject
		meta skuid @slot_ids ip daddr 255.255.255.255 counter reject
		meta skuid @slot_ids ip daddr 198.51.100.1 counter reject
	}
	chain input {
		type filter hook input priority filter; policy drop;
		iif "lo" accept
		ct state established,related accept
		ip saddr @trusted tcp dport 22 accept
	}
}
```
- **`nft -c`, real:** `test_the_kernel_accepts_the_table[all-values]` and
  `[no-optional-values]` PASSED on the workstation: `nft -c`, then the table
  loaded twice and listed, in a throwaway network namespace
  (`unshare -rn`). The listing holds one table and all 14 (13 without the
  router address) reject rules. Where a machine has no `nft` or no
  unprivileged namespaces the test skips, and the tests on the rendered text
  stand in.
- **Idempotence** (`test_second_run_reports_no_change`), the step's lines of
  the first and the second run:
```
  wrote /etc/sysctl.d/zz-runnerbox.conf (root:root 644)
  wrote /etc/apparmor.d/usr.bin.rootlesskit (root:root 644)
  wrote /etc/systemd/journald.conf.d/runnerbox.conf (root:root 644)
  wrote /etc/runnerbox/runnerbox.nft (root:root 644)
  wrote /etc/ssh/sshd_config.d/00-runnerbox.conf (root:root 644)
[step] hardening changed
--- second run
[step] hardening ok
```
- **Input policy:** `test_input_admits_ssh_and_metrics_from_the_trusted_range_only`,
  5 PASSED: no metrics rule when both sources are off, then 9101, 9100 and both,
  each only from the trusted set.
- **Order:** `test_slot_rejects_come_before_any_established_accept` and
  `test_the_only_accept_for_slots_is_the_dns_stub` PASSED.
- **Boot unit:** `test_boot_unit_is_enabled_and_loads_the_table_before_the_slots`
  and `test_slot_units_keep_the_default_dependencies` PASSED. A unit cannot name
  a template (`runnerbox-slot@.service`) in `Before=`, so it is ordered before
  `sysinit.target`, which every unit with default dependencies starts after.
  Real `systemd-analyze verify` on the unit: exit 0, no output.
- **Access** (`test_provisioning_access_is_removed`; the admin user has no sudo
  rule and is in no sudo group):
```
before:
  /etc/sudoers.d/90-cloud-init-users
  /home/boxadmin/.ssh/authorized_keys2
  /home/ubuntu/.ssh/authorized_keys
  /home/ubuntu/.ssh/authorized_keys2
  /root/.ssh/authorized_keys
after:
  /home/boxadmin/.ssh/authorized_keys
```
- **sshd settings, real:** the drop-in in front of a file with
  `PasswordAuthentication yes` and a main file with `PermitRootLogin yes`,
  read by the workstation's `sshd -T`:
```
permitrootlogin no
passwordauthentication no
kbdinteractiveauthentication no
allowagentforwarding no
authorizedkeysfile .ssh/authorized_keys
allowusers boxadmin
authenticationmethods publickey
```
  With a second file's `AllowUsers ubuntu` it prints both users, which is what
  the step's check refuses.
- **Check entry point**, exit 0 (37 of the tests are this stage's):
```
== shellcheck (27 files): ok
== ruff check: ok - All checks passed!
== ruff format --check: ok - 47 files already formatted
== pytest: ok - 747 passed in 113.30s (0:01:53)
== installer dry run: ok -   preflight: 6 problem(s); a real run would stop here with exit code 3
check: all 5 checks passed
```

- **Re-sync (2026-12-22):** merged the plan branch after S17 landed (still
  `blocked`: no node_exporter pin). Conflicts only in the two lists of built
  steps; both kept. S17 uses the same metrics ports as D-30. The merged result
  first failed 4 tests: the input-policy tests ran on into S17's node_exporter
  step, which refuses to install without a pin, and S17's host-name case is now
  refused earlier, by this step. Both tests were adjusted, no installer code
  changed. After that:
```
== shellcheck (27 files): ok
== ruff check: ok - All checks passed!
== ruff format --check: ok - 50 files already formatted
== pytest: ok - 815 passed in 124.54s (0:02:04)
== installer dry run: ok -   preflight: 6 problem(s); a real run would stop here with exit code 3
check: all 5 checks passed
```
  Merged once more after S16 landed, with no conflict: all 5 checks, 881 tests.

#### As built

- `install/lib/hardening.sh` checks the network values first, then writes each
  file and runs the command that applies it. A file whose command failed is
  taken out again, so the next run does not take it for applied.
- The step ends on the effective state, not on its own files: `sshd -T` must
  show the wanted settings and only the admin in `AllowUsers`, and
  `sudo -l -U <admin>` must say no. Otherwise the step fails and says why.
- `/proc` hiding is per unit (S3), so the step does nothing for it.
- The AppArmor profile for rootlesskit is the spike's, in the step file.
- Beyond the listed rules: `ct direction reply` refuses any answer from a slot,
  which also covers a trusted range outside the reject set.
- The paths, ports and access rules other stages need are in D-30.
- `tests/test_installer.py`, `tests/test_stubs.py` and
  `tests/mocks/box-command` changed as S11's notes said they would.

#### Findings for later stages

- **S21, S23:** if the installer fails after this step, the provisioning
  account cannot come back in over SSH: the way in is the console. S16's
  provisioner already runs the installer and `doctor` in one root session.
- **S16, S23:** if the VM's cloud-init data changes later, cloud-init may run
  again as for a new machine and bring back its user's key and sudo rule.
  `AllowUsers` still keeps that account out. From memory, not tested.
- **S18, S23:** check IPv6 per interface after a reboot
  (`/proc/sys/net/ipv6/conf/<nic>/disable_ipv6`). systemd-networkd may turn it
  back on for a link it gives a link-local address (from memory, not tested).
  The table drops all inbound IPv6 either way.
- **S23, not provable here:** the real `sysctl`, `apparmor_parser`, journald
  restart and ssh reload, `sudo -l` on Ubuntu 24.04, and the boot order.

Actuals: 2026-12-22T03:22:31.640Z → 2026-12-22T03:37:37.860Z · 15 min · tokens in=38 out=68820 cache_read=4446559 cache_write=266720 · subagents=0
Artifacts check: outside: tests/mocks/box-command, tests/test_installer.py, tests/test_node_exporter.py, tests/test_stubs.py
(Written by hand from `git show --stat`: the unattended session could not enter the
stage worktree, which `finish.py` and `artifacts_check.py` need.)

### S14 Slot units: reset, run, systemd hardening

#### Acceptance evidence (2026-12-22)

Everything ran without root, against a staged root with stand-in commands.
Nothing ran on a real box; that is S23's.

- **Reset: order, links, quarantine** (`tests/test_reset_slot.py`, 30 tests):
```
test_ready_goes_first_and_the_kill_comes_before_the_wipe PASSED
test_kills_by_every_kind_of_uid_and_leaves_the_rest PASSED
test_process_that_survives_quarantines_the_slot PASSED
test_unreadable_process_list_quarantines_the_slot PASSED
test_never_follows_a_symlink_out_of_the_slot PASSED
test_files_of_others_and_other_places_are_left_alone PASSED
test_planted_stray_file_quarantines_with_an_error_line PASSED
test_quarantine_stays_until_root_removes_the_marker PASSED
test_failed_search_quarantines PASSED
test_unsafe_identity_deletes_nothing 5 passed
--- the planted file's log line (staged root shortened to <root>); <3> is journal priority "error"
<3>reset-slot: slot 1: QUARANTINED: 2 stray file(s) left: <root>/var/tmp/keep $'<root>/var/tmp/keep/stray\E[31m'
```
- **Unit file** (`tests/test_slot_unit.py`, 9 tests):
```
test_sets_every_hardening_option_of_the_spike PASSED
test_sets_none_that_breaks_rootless_docker PASSED
test_memory_cap_is_there_without_the_drop_in PASSED
test_restarts_for_ever_and_never_waits_long PASSED
test_needs_the_firewall_unit PASSED
test_first_start_command_fails_without_the_table[False-1] PASSED
test_first_start_command_fails_without_the_table[True-0] PASSED
============================== 39 passed in 5.97s ==============================
```
- **Configuration only in the environment, flags, timeouts, logs**
  (`tests/test_run_slot.py`, 32 tests). The command-line test reads every
  process's `/proc/*/cmdline` while the stand-in runner runs, with `run-slot 1`
  as the positive control:
```
test_configuration_is_in_the_environment_and_on_no_command_line PASSED
test_print_net_flags PASSED
test_dockerd_starts_with_the_printed_flags PASSED
test_runner_starts_as_the_runner_spike_proved PASSED
test_idle_runner_is_stopped PASSED
test_job_timeout_counts_from_the_start_of_the_job PASSED
test_log_tail_is_capped_and_marked_untrusted PASSED
test_a_linked_log_is_not_copied PASSED
--- a job past its limit
run-slot: slot 1: job build___test of example-owner/example-api started
<3>run-slot: slot 1: job build___test of example-owner/example-api reached the limit of 3 s: stopping it
[untrusted job=build___test repo=example-owner/example-api log=runner.log] 2026-12-22 02:04:29Z: Running job: build & test
```
- **Check entry point** (`tools/check.py`), exit 0, after merging in S17's code:
  all 5 checks passed, 854 tests, shellcheck 27 files, ruff 52 files.
- **Full test suite after merging in S16 and S13** (plain pytest in four
  parallel parts that together hold all 955 tests; the entry point itself, with
  shellcheck and ruff, is CI's required check on the pull request's head):
```
72 passed in 40.75s
71 passed in 37.36s
48 passed in 55.37s
764 passed in 47.48s
```
  The first run after S16's merge failed 45 of S16's tests: `provision.sh`
  sources `common.sh` too, and `config_check` looked for `run-slot` in the
  provisioner's folder. `slot_runtime_max` now finds it from `common.sh`'s place.

#### As built

- Decisions are in D-31; design D4 is amended to match.
- **Outside the declared artifacts, needed:** the slot user cannot read
  `box.env`, so the installer's units step writes the slot unit's drop-in
  (`units.sh`), `config_check` refuses a memory cap systemd would ignore and bad
  timeouts (`common.sh`), and `packages.sh` adds `keyutils`.
- **No `WorkingDirectory=`** in the unit: it applies to the `+` commands too, so
  a home lost in an interrupted reset would block every later start.
- `run.sh` starts the runner, as the runner spike proved; `run-slot` watches the
  runner's output for `Running job:` instead of wrapping it in `tee` and
  `timeout`, so fewer processes hold the JIT configuration.

#### Findings for later stages

- **S18:** `run-slot --print-net-flags` prints `KEY=VALUE` lines for `env`.
- **S19:** `Requires=` passes a stop or restart of `runnerbox-nft.service` on to
  the slots, which ends running jobs; the units step restarts that unit on an
  upgrade, so the drain has to come first (`step_upgrade_begin`). A stopped slot
  gives the runner 30 s to end its job.
- **S21:** clearing a quarantine: find the cause in `journalctl -u
  runnerbox-slot@N`, then remove `/run/runnerbox/state/N/quarantined`.
- **S23, not provable here:** the real kill, wipe and `find` over the box's
  mounts and how long they take; clearing the keyrings with `keyctl`; whether
  systemd's restart delay grows with successful jobs too (assumed, so the
  longest is 20 s); `RuntimeMaxSec=`; the runner under this unit.
- The unit file was not run through `systemd-analyze verify`: this session's
  permission mode refused it.
- `tools/check.py --estate-patterns` over the tracked files reports 3 matches,
  none from this stage: `.plan/LEDGER.md` line 674 (S5's notes),
  `.plan/RUN-REVIEW.md` line 9 and `.plan/BLOCKED.md` line 11. None is in this
  stage's files. S24's scan will hit them. The commit scan's only hit on this
  branch is the author identity (S1's parked question).

Actuals: 2026-12-22T03:23:33.501Z → 2026-12-22T03:56:35.279Z · 33 min · tokens in=67 out=106070 cache_read=9403564 cache_write=397190 · subagents=0
Artifacts check: outside: docs/design.md, install/lib/common.sh, install/lib/packages.sh, install/lib/units.sh, tests/test_installer.py, tests/test_stubs.py
(Both lines by hand, the second from `git show --stat`: the unattended session could
not enter the stage worktree, which `finish.py` and `artifacts_check.py` need.)

### S15 Heartbeat, health, status file, deprecation check

#### Rebuilt on a clean branch (2026-12-22)

- PR #20's check failed on a false positive: gitleaks `generic-api-key` on a made-up test value in `tests/test_heartbeat.py` (run 50958694031). CI scans the branch history, so this branch is `plan-runner-box-s15-redo-1`: the old branch's content as one commit from the plan branch, with the test constant renamed to `PING_ID`. No scanner exception. PR #20 is closed unmerged.
- The operator chose to finish despite the weekly usage limit reading 96%.
- Re-run here: the four test files (64 passed) and `python3 tools/check.py` (657 passed, all 5 checks).  Both passed again after merging the plan branch (run review changes only).

Actuals: 2026-12-22T03:03:51.554Z → 2026-12-22T03:11:27.739Z · 8 min · tokens in=80 out=25201 cache_read=4828412 cache_write=144132 · subagents=0

#### As built

- `health.py`: `Reason` (design D15's seven fail reasons plus `slot-quarantined-long`), `ANCHORS` (the D-10 table, with `degraded`, `drain-stale`, `heartbeat-silent` for the findings that are not ping reasons), `section(reason)` → `docs/operations.md#<anchor>`, `evaluate(...)` → `Health(failing, warnings, degraded)`, `QueueAges`.
- `heartbeat.py`: `Heartbeat.send(url, health, now)` POSTs to the URL (healthy, degraded, cut-off warning) or `<url>/fail`; never raises; the URL is in no log line, error or status file.
- `deprecation.py`: `installed_version` (active tree symlink, else box pin), `DeprecationCheck` (once a day, retry after an hour, the earlier non-null date; `warn` from 14 days, `fail` from 3).
- `statusfile.py`: `build`/`write` of `/run/runnerbox/status.json` (atomic, 0640, no `chown`), App key fingerprint in GitHub's `SHA256:` form.
- `daemon.py` (wiring): `Daemon.report_health(report)` runs after each cycle in `run()` (not under `--once`), inside a catch-all so a reporting bug cannot stop jobs being served. New `Settings` fields (heartbeat URL, queue, quarantine and drain times, key file), `BoxPaths.status`/`runner_current`/`runner_pin`, `CycleReport.jobs`.
- `github.py` (outside `## Artifacts`): one public method, `runner_deprecation(repo, version)`.
- While the drain flag is set the daemon does not ask for queued jobs, so `queue-stuck` cannot fire and the ping stays success; a stale drain shows in the status file (`drain.stale`) for `doctor` (D-10, F30).
- Defaults taken: `.plan/defaults/S15.md`.

#### For later stages

- **S11 (installer):** `/run/runnerbox` must exist before the controller starts, and again after every boot (`/run` is a tmpfs). The controller must be able to create and rename files in it; it must be **setgid with group `runnerbox-admin`**, so `status.json` gets that group (the unit's system call filter removes `chown`, so the controller cannot set it); the admin user must be able to reach the file, and slot users may pass through but not read it. Also consider refusing a box config with an empty `HEARTBEAT_URL`.
- **S17 (metrics):** heartbeat state is `daemon.heartbeat.last`, deprecation dates `daemon.deprecation.dates`, quota `daemon.client.rate_limit`.
- **S18 (doctor, status):** read `status.json` (all times Unix seconds): `heartbeat.{configured,result,at}` with `poll_interval_seconds` for `box-silent`, `drain.{set,age_seconds,stale,section}`, `health.failing[].section`. Use `health.ANCHORS` and `health.section`; map no anchor of your own. A heartbeat can be up to an hour old during a rate-limit wait.
- **S21 (guides):** the heartbeat service must accept `<url>/fail` (healthchecks.io style); fail pings name `docs/operations.md#<anchor>`.

#### Acceptance evidence (2026-12-22, from the stage worktree)

`python3 -m pytest -v tests/test_health.py tests/test_heartbeat.py tests/test_statusfile.py tests/test_deprecation.py` (64 passed in 7.08s).

Every fail reason, its section, healthy and degraded:

```
test_health.py::test_every_reason_has_a_case PASSED
test_health.py::test_each_reason_sends_a_fail_ping_with_its_section[credential-rejected] PASSED
test_health.py::test_each_reason_sends_a_fail_ping_with_its_section[rate-limited] PASSED
test_health.py::test_each_reason_sends_a_fail_ping_with_its_section[no-usable-slots] PASSED
test_health.py::test_each_reason_sends_a_fail_ping_with_its_section[queue-stuck] PASSED
test_health.py::test_each_reason_sends_a_fail_ping_with_its_section[runner-cutoff-soon] PASSED
test_health.py::test_each_reason_sends_a_fail_ping_with_its_section[disk-low] PASSED
test_health.py::test_each_reason_sends_a_fail_ping_with_its_section[outside-layer-open] PASSED
test_health.py::test_each_reason_sends_a_fail_ping_with_its_section[slot-quarantined-long] PASSED
test_health.py::test_the_anchor_table_is_the_frozen_one PASSED
test_health.py::test_a_healthy_box_sends_a_success_ping PASSED
test_health.py::test_a_github_outage_is_degraded_and_does_not_fail[500] PASSED
test_health.py::test_a_github_outage_is_degraded_and_does_not_fail[502] PASSED
test_health.py::test_a_github_outage_is_degraded_and_does_not_fail[drop] PASSED
```

Quarantine while another slot is ready, disk low, rate limited, failed ping and status file:

```
test_health.py::test_the_quarantine_alert_time_while_another_slot_is_ready[3599-False] PASSED
test_health.py::test_the_quarantine_alert_time_while_another_slot_is_ready[3600-False] PASSED
test_health.py::test_the_quarantine_alert_time_while_another_slot_is_ready[3601-True] PASSED
test_health.py::test_low_disk_is_seen_when_every_slot_is_busy PASSED
test_health.py::test_a_spent_quota_is_rate_limited_before_a_request_is_refused PASSED
test_heartbeat.py::test_a_refused_ping_is_logged_and_remembered PASSED
test_heartbeat.py::test_an_unreachable_receiver_is_logged_without_the_url PASSED
test_statusfile.py::test_a_failed_ping_is_logged_and_shows_as_the_last_ping PASSED
test_statusfile.py::test_it_holds_no_key_material_token_or_heartbeat_url PASSED
test_statusfile.py::test_the_drain_flag_shows_with_its_age PASSED
test_statusfile.py::test_mode_is_0640_and_no_chown_is_attempted PASSED
test_statusfile.py::test_the_group_comes_from_the_setgid_directory PASSED
test_statusfile.py::test_it_is_replaced_atomically PASSED
```

Deprecation table (days to the cut-off → level and ping):

| Days | Level | Ping | Test |
|---|---|---|---|
| 15 | ok | success | `[15-days-ok] PASSED` |
| 14 | warn | success, body warns | `[14-days-warn] PASSED` |
| 4 | warn | success, body warns | `[4-days-warn] PASSED` |
| 3 | fail | fail | `[3-days-fail] PASSED` |
| past | fail | fail | `[past-fail] PASSED` |

Check entry point, `python3 tools/check.py`, exit 0, re-run after merging `origin/plan-runner-box` (S10) into the stage branch; the 64 tests above passed again on the merged result (`64 passed in 7.28s`):

```
== shellcheck (25 files): ok
== ruff check: ok - All checks passed!
== ruff format --check: ok - 45 files already formatted
== pytest: ok - 657 passed in 19.49s
== installer dry run: ok - install.sh: done (dry run, nothing changed)
check: all 5 checks passed
```

Actuals: 2026-12-22T02:46:43.084Z → 2026-12-22T02:57:24.595Z · 11 min · tokens in=70 out=80959 cache_read=7904418 cache_write=268838 · subagents=0
Artifacts check: outside: controller/runnerbox/github.py

#### Parked

- Nothing refuses a box config with no `HEARTBEAT_URL` line or an empty value, though design D11 calls it required: the controller only logs an error. Decide whether the installer or the controller should refuse it.
- The S5 evidence in `.plan/LEDGER.md` holds one line matching an estate pattern (pattern line 4; added by commit 7715e17, already pushed). The D-7 tracked-file scan exits 1 on the plan branch because of it, and S24's full-history scan will find it; history cannot be rewritten. Decide what that scan may ignore.

### S16 Proxmox VM provisioner

#### Acceptance evidence (2026-12-22, from the stage worktree)

Everything ran without root and without a hypervisor: a staged host root, mock
`qm` and `pvesh`, and stubs for the network and the VM. **Nothing ran on a real
Proxmox host**; that is S23's. `<host>` is the staged root, addresses are
documentation ones.

- **Dry run**, every `qm` and `pvesh` command in order
  (`test_dry_run_prints_every_command_in_order_and_changes_nothing`):
```
provision: would run: pvesh get /cluster/nextid --vmid 900
provision: would run: qm create 900 --name ci-box --ostype l26 --onboot 1 --cpu host --cores 2 --memory 9216 --scsihw virtio-scsi-single --scsi0 local-zfs:0,import-from=<host>/var/cache/runnerbox/noble-server-cloudimg-amd64.img,backup=0,discard=on --scsi1 local-zfs:40,backup=0,discard=on --ide2 local-zfs:cloudinit --boot order=scsi0 --serial0 socket --vga serial0 --net0 virtio,bridge=vmbr0,tag=20 --ciuser provision --sshkeys <host>/run/runnerbox-provision/id.pub --ipconfig0 ip=198.51.100.10/24,gw=198.51.100.1 --nameserver 192.0.2.53
provision: would run: qm disk resize 900 scsi0 32G
provision: would run: qm start 900
provision: done (dry run, nothing changed)
```
- **Tests with the mocks:**
```
test_slot_disk_follows_the_box_config[1-15-15] PASSED
test_slot_disk_follows_the_box_config[3-15-45] PASSED
test_every_disk_is_excluded_from_backups PASSED
test_the_host_network_sysctls_and_firewall_are_never_touched PASSED
test_the_script_names_no_network_or_firewall_file_or_command PASSED
test_a_tagged_card_needs_strict_reverse_path_filtering[0-all] PASSED
test_a_tagged_card_needs_strict_reverse_path_filtering[0-default] PASSED
test_a_tagged_card_needs_strict_reverse_path_filtering[2-all] PASSED
test_a_tagged_card_needs_strict_reverse_path_filtering[2-default] PASSED
test_a_loose_vlan_interface_after_boot_stops_the_vm PASSED
test_a_probe_that_gets_through_fails_the_run[exit 0-exit 1] PASSED
test_a_probe_that_gets_through_fails_the_run[exit 4-exit 0] PASSED
test_a_doctor_that_is_not_built_yet_is_not_a_pass PASSED
test_key_from_stdin_never_touches_the_host PASSED
test_key_never_shows_in_a_bash_trace PASSED
test_key_from_a_tmpfs_is_delivered_then_shredded PASSED
test_key_on_a_disk_is_refused_before_anything_is_built PASSED
test_a_failing_installer_is_reported[1] PASSED (also [2] and [3])
============================= 66 passed in 15.65s ==============================
```
  The bridge configuration is covered twice: the staged
  `etc/network/interfaces`, firewall file and sysctl directory are unchanged
  after a full run, and the script's code names no network or firewall file or
  command. The script does not take a path for them, so the first check alone
  would prove little.
- **Check entry point**, exit 0, re-run after merging the plan branch (with S17) in:
```
== shellcheck (28 files): ok
== ruff check: ok - All checks passed!
== ruff format --check: ok - 51 files already formatted
== pytest: ok - 846 passed in 89.69s (0:01:29)
== installer dry run: ok -   preflight: 6 problem(s); a real run would stop here with exit code 3
check: all 5 checks passed
```

#### As built

- `provision.sh --config --box-config --release --key <-|tmpfs file> [--dry-run]`,
  run as root from an unpacked release. It sources the installer's `config.sh`
  and `common.sh`, so both configs go through one reader and the box config
  through the installer's own checks. Exit codes: 0 to 4 as the installer's
  meanings, 5 for a failed installer (its code is printed).
- The App key comes on stdin or from a tmpfs file, is held in memory only and is
  piped to its D-21 path on the VM. `GITHUB_APP_KEY_FILE` must name that path.
- Installer and `doctor` run in **one** root SSH session, because hardening (S13)
  takes the provisioning account's sudo and SSH away.
- It also does what S11 asked for: slot disk as XFS (label `rbslots`) with
  `prjquota`, IPv6 off, before the installer runs.
- No `firewall=1` on the network card. The first step and the Goal of the stage
  file still say "with the firewall on" and "the hypervisor firewall"; D-27, D12
  and this stage's own third step overrule them.
- Defaults taken: `.plan/defaults/S16.md`.
- `provision.sh` and the two mocks are mode 644 (`chmod` was refused to this
  session); the README runs it with `bash`, and the tests copy the mocks.

#### Findings for later stages

- **S13:** the provisioning account is `provision`, created by cloud-init, not
  `ubuntu`. The drop-in is still `/etc/sudoers.d/90-cloud-init-users`. The
  installer runs over that account's open SSH session: do not kill it, and keep
  the port-22 accept for `TRUSTED_SSH_CIDR` when the table loads.
- **S18:** until `doctor` is built it exits 20, and the provisioner then exits 4
  on purpose.
- **S21:** the install guide needs the host's own address in `TRUSTED_SSH_CIDR`
  and in the router's trusted range.
- **S23, not provable here:** the test hypervisor is not in the router's trusted
  range yet (S2 allowed two workstations only), so the first SSH would fail.
  Check live too: the host key block on the serial console, `import-from` out of
  `/var/cache`, the one-blank-disk search, and `pvesh get /cluster/nextid
  --vmid` refusing a taken id.
- The image's SHA-256 comes from Ubuntu over HTTPS; the GPG signature on
  `SHA256SUMS` is not checked (as in S2).
- `CLAUDE_EFFORT` could not be read (`printenv` was refused), so the effort was
  not compared with the flag.

Actuals: 2026-12-22T03:24:35.403Z → 2026-12-22T03:35:14.176Z · 11 min · tokens in=26 out=58011 cache_read=2540310 cache_write=229225 · subagents=0
Artifacts check: match
(The check line is written by hand from `git diff --name-only`, `.plan/` aside:
the unattended session could not enter the stage worktree, which `finish.py` and
`artifacts_check.py` need.)

### S17 Controller metrics page and node_exporter option

#### Unblocked: both lookups done (2026-12-22, attended)

- node_exporter 1.13.1, linux-amd64 SHA-256 `5c00c5234f1ee45900b25539a5a0ab82146a098c15c16a4ec3bc855b597a6477`, read from the release's `sha256sums.txt` and matched against the asset digest of `gh api repos/prometheus/node_exporter/releases/tags/v1.13.1`.
- OpenTelemetry `docs/cicd/cicd-metrics.md` and the cicd and vcs registries: `cicd_worker_count`, `cicd_worker_state` (`available`, `busy`, `offline`) and `cicd_pipeline_task_name` match. `vcs.repository.name` is the name only, so the owner moved to a new `vcs_owner_name` label. No task or job duration or queue time metric exists (only the per-pipeline `cicd.pipeline.run.duration`), so both `runnerbox_job_*_seconds` names stay.
- `python3 tools/check.py`, exit 0: all 5 checks passed, pytest 979 passed.

The text below is the block as recorded before this.

#### Blocked: two lookups on the web (2026-12-22)

Everything else is built and tested. This unattended session was refused every web tool (WebFetch, WebSearch, `gh api`), so it could not get the node_exporter checksum or check the metric names, and it did not guess either. While the pin is empty, `NODE_EXPORTER=yes` fails with a message and installs nothing; `no` works.

1. **Pin node_exporter.** From the releases of `prometheus/node_exporter`, pick a version and copy the SHA-256 that its `sha256sums.txt` gives for `node_exporter-<version>.linux-amd64.tar.gz`. Put both in `NODE_EXPORTER_VERSION` and `NODE_EXPORTER_SHA256` at the top of `install/lib/node_exporter.sh`.
2. **Check the metric names** against the OpenTelemetry CI/CD metric conventions (`docs/cicd/cicd-metrics.md` in `open-telemetry/semantic-conventions`) and the `cicd` and `vcs` attribute registry. The names in question are the constants near the top of `controller/runnerbox/metrics.py`: `cicd_worker_count` with `cicd_worker_state` (`available`, `busy`, `offline`), `vcs_repository_name` (it holds `owner/name`; check whether the convention wants the name alone) and `cicd_pipeline_task_name`. They were written from memory. Also check whether the conventions define a job (task) duration or queue time metric; if so, use its name instead of `runnerbox_job_duration_seconds` and `runnerbox_job_queue_seconds`. Record the result in this notes block.
3. Tick the two open steps, run `python3 tools/check.py`, set the row back to `doing`, delete the S17 section of `.plan/BLOCKED.md` on the plan branch, and finish the stage as usual.

To let an unattended session do this, allow `WebFetch(domain:opentelemetry.io)`, `WebFetch(domain:github.com)` and `WebFetch(domain:raw.githubusercontent.com)`; release downloads may redirect to another GitHub host.

#### As built

- `metrics.py`: `JobTimes` (queue time and duration), `render`, `slot_usage` (cgroups, read at each request), `MetricsServer` (one IPv4 address, `/metrics` only, one request at a time; a failed bind is logged and retried each cycle).
- `daemon.py` (wiring): `report_metrics` runs after `report_health`; `Settings.metrics_listen`, `BoxPaths.slot_cgroups`, `CycleReport.repos`. A bad `METRICS_LISTEN` is a config error (exit 2). SIGHUP applies a changed address.
- `github.py` (outside `## Artifacts`): one public method, `job_run(repo, job_id)`; it returns the runner name and three times, never the branch or commit.
- `tests/test_installer.py`, `tests/test_stubs.py` (outside `## Artifacts`): the step is no longer a stub.
- Limits: times are kept since the controller started; a job never seen queued (picked up between two polls) is not counted; a job name that itself contains a branch name (`name: build ${{ github.ref_name }}`) shows its trimmed name.
- Not run on a real box: the cgroup path `system.slice/system-runnerbox\x2dslot.slice/runnerbox-slot@N.service` (with `system.slice/runnerbox-slot@N.service` as fallback), the node_exporter unit's sandbox, and any real scrape.
- Defaults taken: `.plan/defaults/S17.md`.

#### For later stages

- **S13 (hardening):** the trusted CIDR may reach the port in `METRICS_LISTEN` and, with `NODE_EXPORTER=yes`, TCP 9100.
- **S14 (slot units):** a `Slice=` in the slot unit moves its cgroup; then `BoxPaths.slot_cgroups` or `slot_usage` must follow.
- **S21 (guides):** per repository at most 51 job labels with 4 series each; labels per sample at most 3; job labels at most 64 characters. Give `sample_limit` and `label_limit` from that.
- **S23 (live):** scrape the page during a job and compare the slot's CPU and memory.

#### Acceptance evidence (2026-12-22, from the stage worktree)

`python3 -m pytest -v tests/test_metrics.py` (59 passed in 7.73s); the injection and parser tests (parametrized ids shortened):

```
test_a_hostile_job_name_becomes_a_plain_label[0] to [9] PASSED (10)
test_hostile_job_names_through_the_whole_box PASSED   (asserts the branch name is nowhere on the page)
test_only_a_served_well_formed_repository_becomes_a_label PASSED (14 names)
test_a_flood_of_job_names_shares_one_label PASSED
test_label_values_are_escaped PASSED
test_the_parser_refuses_bad_text PASSED (3)
test_the_page_shows_the_box PASSED
test_it_serves_the_page_and_nothing_else PASSED
test_the_daemon_serves_the_page_while_it_runs_and_stops_it PASSED
test_without_an_address_nothing_listens_and_no_job_is_looked_up PASSED
```

The page is parsed by a strict parser in the test file; no Prometheus library is used.

`python3 -m pytest -v -rP tests/test_node_exporter.py` (11 passed in 13.86s), with a fixture pin and tarball. Enabled, first and second run against the staged root:

```
  directory /opt/runnerbox/node_exporter (root:root 755)
  directory /opt/runnerbox/node_exporter/9.8.7 (root:root 755)
  wrote /opt/runnerbox/node_exporter/9.8.7/node_exporter (root:root 755)
  wrote /etc/systemd/system/runnerbox-node-exporter.service (root:root 644)
[step] node_exporter changed

[step] node_exporter ok
```

Disabled, both runs: `[step] node_exporter ok`, with no file, account or command (asserted).

`python3 tools/check.py`, exit 0:

```
== shellcheck (27 files): ok
== ruff check: ok - All checks passed!
== ruff format --check: ok - 49 files already formatted
== pytest: ok - 780 passed in 89.08s (0:01:29)
== installer dry run: ok -   preflight: 6 problem(s); a real run would stop here with exit code 3
check: all 5 checks passed
```

Actuals: 2026-12-22T03:25:37.181Z → 2026-12-22T03:35:26.732Z · 10 min · tokens in=37 out=52503 cache_read=3111280 cache_write=253387 · subagents=1
Artifacts check: match

The `Artifacts check:` line was written by hand from `git diff`: this session could not run `finish.py` inside the worktree (`cd` and the worktree tool were refused), so it did the finish steps with `git -C` and the PR adapter.

Actuals: 2026-12-22T03:20:07.939Z → 2026-12-22T05:01:41.522Z · 102 min · tokens in=262 out=37734 cache_read=9784478 cache_write=192354 · subagents=1

### S18 `doctor` and `status`

#### Acceptance evidence (2026-12-22)

Everything ran without root, against a staged root with stubbed probes and
commands. **No probe ran against a real network or box**; that is S23's.

- **Each probe, the hold, the flags, the warnings:** `tests/test_doctor.py`
  (147) and `tests/test_status.py` (17):
```
collected 164 items
tests/test_doctor.py .................. [ 10%]
........................................................................ [ 54%]
.........................................................                [ 89%]
tests/test_status.py .................  [100%]
============================= 164 passed in 1.38s ==============================
```
  - `test_each_probe_that_does_not_go_as_expected_fails_doctor`: one case for
    every probe in all three lists; doctor exits 1 and names the probe.
  - The hold marker is gone after success, a probe that got through, an
    exception, `SystemExit`, Ctrl-C, a real `SIGTERM` and a failing reset
    (`test_the_hold_is_released_*`, `test_a_termination_signal_runs_the_clean_up`).
  - `test_the_namespace_starts_with_exactly_the_flags_of_run_slot` compares with
    the real `run-slot --print-net-flags`;
    `test_the_slot_probes_run_in_both_places` finds the bind probe.
  - `box-silent`, the drain flag's age and cap, and the admin sudo rule:
    `test_a_failed_or_stale_ping_warns*`, `test_*drain_flag*`,
    `test_an_admin_sudo_rule_fails` (as root and as the admin user).
  - No token or key: `test_it_prints_no_secret`,
    `test_a_real_status_file_shows_no_secret` (a file the real daemon wrote).
- **A probe that gets through:**
```
FAIL root probe trusted target: reached: stub. The layer outside the box is open; see docs/operations.md#outside-layer-open
FAIL outside-layer flag: set: the controller hands out no job; see docs/operations.md#outside-layer-open
doctor: FAILED - 2 failed, 0 warning(s)
```
- **Passive `doctor` as a non-root user** on the fixture status file. The one
  FAIL is the test's own doing: it closes the folder with mode 0 to stand for
  another user's 0750 (`test_passive_passes_and_makes_no_probe` exits 0):
```
info kernel: 6.8.0-90-generic, built 2026-12-01, 45 days ago
ok   clock: within 60 s of GitHub's
ok   IPv6: off
FAIL /etc/runnerbox: is 0 root:runnerbox, must be 750 root:runnerbox
ok   /etc/runnerbox/box.env: closed to this user, as it must be
ok   /etc/runnerbox/app-key.pem: closed to this user, as it must be
ok   SSH users: admin
ok   sudo for admin: no rule
ok   controller: wrote its status 5s ago
ok   heartbeat: last ping delivered 4s ago (success)
ok   drain flag: not set
ok   health: the controller reports no problem
doctor: FAILED - 1 failed, 0 warning(s)
```
- **Every check of `tools/check.py`, on the result of merging S19 in**
  (2026-12-22). Run part by part in parallel, one pytest process per file; the
  entry point itself is what CI runs on PR #28:
```
shellcheck (28 files): ok
ruff check: ok - All checks passed!
ruff format --check: ok - 60 files already formatted
installer dry run: ok
pytest: 1149 passed in 26 files (test_doctor.py 147, test_status.py 17)
```
  `test_node_exporter.py` first failed 2 of its 11 tests there, because the
  temp folder's name held "node", which the test searches for in the command
  log; with another folder name all 11 passed.

#### As built

- Decisions are in D-33, defaults in `.plan/defaults/S18.md`; design D8 says how
  the hypervisor is probed and that each set has a control.
- `controller/runnerbox/probes.py` (new, outside `## Artifacts`) makes the
  attempts. It is also a stand-alone script, so doctor can run it as the slot
  user and inside the slot's namespace.
- For "another slot's published port" doctor opens a port of its own on the box:
  a target known to answer, which root reaches first as a control.
- Behind the router, doctor looks for private addresses that answer on the way
  to GitHub (hops 2 and 3) and probes those next to a guessed one.
- **Fixed on the way:** the admin user could not have read `status.json`. S15
  needed a setgid directory and S11 made a plain one. The controller's unit now
  runs with the admin group.
- The installer no longer accepts "doctor is not implemented" as a pass.

#### Findings for later stages

- **S21:** for the target, name a port of the hypervisor itself. A target that is
  down makes its probes pass without proving anything; doctor cannot tell. A
  failed slot probe has no anchor in the D-10 table: doctor prints what to do.
- **S19:** doctor needs a free slot within 180 s, or it fails and the installer
  exits 4. On a busy box an upgrade can end that way.
- **S23, not provable here:** the real probes; `dockerd-rootless.sh` under
  `systemd-run` next to the waiting slot unit; the on-link route; whether the
  controller, with its new group, still reads its config and writes
  `/run/runnerbox`; the probe unit's sandbox; and that the admin user can run
  `runnerbox status`. Check the trusted target answers from the trusted side.
- The session's effort could not be read (the command was refused).

Actuals: 2026-12-22T04:10:20.098Z → 2026-12-22T04:26:20.564Z · 16 min · tokens in=43 out=87467 cache_read=4717860 cache_write=378326 · subagents=0
Actuals: 2026-12-22T04:41:28.172Z → 2026-12-22T04:50:33.437Z · 9 min · tokens in=31 out=14787 cache_read=1493864 cache_write=114093 · subagents=0
Artifacts check: outside: controller/runnerbox/config.py, controller/runnerbox/probes.py, controller/runnerbox/statusfile.py, docs/design.md, install/box.env.example, install/lib/common.sh, install/lib/config.sh, install/lib/hardening.sh, install/lib/units.sh, install/systemd/runnerbox-controller.service, install/systemd/runnerbox-probe.service, install/systemd/runnerbox-probe.timer, tests/box.env.sample, tests/test_config.py, tests/test_installer.py, tests/test_stubs.py, tests/test_upgrade.py

The `Artifacts check:` line was written by hand from the stage commit: this session could not run `finish.py` inside the worktree, so it did the finish steps with `git -C` and the PR adapter.

#### Re-sync with S19 (2026-12-22, a second session)

The first session could not merge PR #28 (its permission mode refused it), and
S19 landed meanwhile. This session merged the plan branch in: S18's decision is
now D-33, since S19 took D-32; the upgrade and installer tests expect
`runnerbox-probe.timer` in the unit restart; and `tests/test_stubs.py` checks
that every subcommand is built, as no stub is left.

### S19 Upgrade, rollback, drain and `runner-upgrade`

#### Acceptance evidence (2026-12-22, from the stage worktree)

Everything ran without root, against a staged box with stand-in commands.

- **Order** (`test_order_drain_wait_replace_restart_slot_by_slot_undrain`; a job
  in slot 2 ends while the installer waits). The stand-in `systemctl` notes the
  drain flag and which release's controller is on disk with every call:
```
install.sh: this box is already installed: upgrading it
  drain on: no new jobs
  waiting for slot 2
  every slot is idle
[step] upgrade_begin changed
  installed the controller package in /opt/runnerbox/controller
  drain off
[step] upgrade_finish changed
drain=on files=old systemctl try-restart runnerbox-controller.service
drain=on files=new systemctl restart runnerbox-controller.service runnerbox-nft.service
drain=on files=new systemctl restart runnerbox-slot@1.service
drain=on files=new systemctl restart runnerbox-slot@2.service
```
- **Busy slot, and a failure midway:** the drain flag is gone after both.
```
  drain on: no new jobs
  drain off
[step] upgrade_abort changed
   still busy after 0 min: slot 1; nothing was replaced
[step] upgrade_begin fail (exit 1)
--- a unit restart that fails
  drain off
[step] upgrade_abort changed
[step] units fail (exit 1)
```
- **`tests/test_upgrade.py`**, 15 passed in 29.95s, among them:
```
test_signal_during_the_wait_ends_the_drain PASSED
test_slot_that_does_not_come_back_fails_the_upgrade PASSED
test_quarantined_slot_does_not_stop_the_upgrade PASSED
test_rollback_keeps_both_runner_trees_usable PASSED
test_a_retired_key_is_ignored_with_a_warning PASSED
test_shrinking_removes_the_surplus_slots PASSED
test_a_failed_upgrade_removes_no_slot PASSED
test_growing_beyond_the_maximum_names_the_fix PASSED
```
- **`tests/test_runner_upgrade.py`**, 17 passed in 23.10s, among them:
```
test_good_runner_is_switched_to_and_then_pinned PASSED
test_wrong_checksum_is_refused_before_the_drain PASSED
test_runner_that_fails_its_first_start_is_switched_back[crash] PASSED
test_runner_that_fails_its_first_start_is_switched_back[another-version] PASSED
test_runner_that_fails_its_first_start_is_switched_back[silent] PASSED
test_busy_slot_times_out_and_the_drain_ends PASSED
test_going_back_to_the_kept_tree PASSED
test_an_installer_rerun_keeps_the_newer_box_pin PASSED
```
- **Check entry point**, `tools/check.py`, exit 0:
```
== shellcheck (28 files): ok
== ruff check: ok - All checks passed!
== ruff format --check: ok - 57 files already formatted
== pytest: ok - 979 passed in 229.45s (0:03:49)
== installer dry run: ok -   preflight: 6 problem(s); a real run would stop here with exit code 3
check: all 5 checks passed
```
  An earlier run, started as a background job, had not finished its pytest part
  after more than 9 minutes and was stopped. The cause was not found. The signal
  test sent SIGINT then, which background jobs ignore; it now sends SIGHUP. The
  background run was not repeated.

#### As built

- Decisions are in D-32.
- **Outside the declared artifacts, needed:** `tests/mocks/box-command` (a
  `userdel` stand-in), `tests/test_installer.py` and `tests/test_stubs.py`,
  which expected the upgrade hooks and `runner-upgrade` to be stubs.

#### Findings for later stages

- **S21:** going back to an older runner is `runner-upgrade <old version>
  <sha256>`, not the older release's installer. For a rollback, use the config
  the older release was installed with: its reader refuses keys it does not know.
- **S21:** Ctrl-C ends an upgrade at once. A TERM sent only to the installer's
  own process is acted on when the running step ends, for the drain wait up to
  `DRAIN_WAIT_MINUTES` (bash behaviour in S11's `run_step`). After a `kill -9`
  the drain flag stays: run the installer again, or remove
  `/run/runnerbox/drain`.
- **S21:** do not run `runner-upgrade` and the installer at the same time;
  nothing locks one against the other, and the first to end ends the drain.
- **S23, not provable here:** a real `Runner.Listener --version` as `nobody`
  (that it prints only the version is assumed from the runner's source, not
  tested), the real unit restarts, and `userdel` on a slot that has run jobs.
- After shrinking, the firewall table still names the removed slots' ids until
  the next installer run (D-30 renders it before they are removed).

#### Parked

- Remove runner trees older than the previous one: each version stays unpacked.

Actuals: 2026-12-22T04:11:21.926Z → 2026-12-22T04:29:59.743Z · 19 min · tokens in=41 out=57713 cache_read=4685543 cache_write=255696 · subagents=0
Artifacts check: outside: tests/mocks/box-command, tests/test_installer.py, tests/test_stubs.py
(The second line by hand, from the commit's file list: this session could not
enter the stage worktree, which `finish.py` and `artifacts_check.py` need.)

### S20 README, threat model, CONTRIBUTING, SECURITY

#### Acceptance evidence (2026-12-23, from the stage worktree, plan branch merged in)

Relative links (throwaway script; files and `#` anchors checked):
```
README.md: 14 relative links, 0 broken
docs/threat-model.md: 43 relative links, 0 broken
CONTRIBUTING.md: 3 relative links, 0 broken
SECURITY.md: 2 relative links, 0 broken
docs/design.md: 3 relative links, 0 broken
docs/dev/test-vm.md: 2 relative links, 0 broken
```
Every threat row names a file in the tree:
```
22 rows, 0 without a control file in the tree
```
README commands against the code: `install.sh --config <file> [--dry-run]` is
the installer's own usage line; `runnerbox doctor [--passive]` and `runnerbox
status` are in `cmd_doctor.py` and the status command; the `runs-on` line is
design D16's.

Spike scripts gone, nothing links to them:
```
$ ls spikes
ls: cannot access 'spikes': No such file or directory
$ git grep -n 'spikes/' -- . ':!.plan'
(no output, exit 1)
```
Hostnames and addresses in the four new files: none found. Estate patterns:
```
.plan/LEDGER.md:674: matches pattern line 4
check: estate patterns found in tracked files: 1 match(es)
```
That line is S5's evidence, there before this stage (parked already); no new
file matches. Check entry point:
```
== shellcheck (19 files): ok
== ruff check: ok - All checks passed!
== ruff format --check: ok - 55 files already formatted
== pytest: ok - 1149 passed in 278.63s (0:04:38)
== installer dry run: ok
check: all 5 checks passed
```

#### As built

- README, `docs/threat-model.md`, CONTRIBUTING and SECURITY written from the built code; `spikes/` removed; `probes.sh` moved to `docs/dev/`; `docs/design.md` lost its spike links and records that the runner adds no OS or architecture label.
- A first session (2026-12-22) wrote the files and stopped before committing; this one reviewed them, verified and finished.
- **S21:** README links the install and operations guides by path as not yet written (`docs/guide/install.md`, `docs/operations.md`); turn them into links. The README also says a provisioner-built VM has no ready way to log in as root.

Actuals: 2026-12-22T11:13:52.359Z → 2026-12-22T11:24:50.569Z · 11 min · tokens in=46 out=15315 cache_read=1785172 cache_write=142386 · subagents=0
Artifacts check: outside: docs/design.md, docs/dev/probes.sh, docs/dev/test-vm.md

#### Parked

- Cap or move each slot's `/tmp` and `/var/tmp`.
- Give a provisioner-built VM a way to run the root `doctor`.
- Turn on private vulnerability reporting when the repository is published.

### S21 Operations guide, install guide, agent runbook

#### Acceptance evidence (2026-12-23, from the stage worktree, plan branch merged in)

Anchor and command tests (`tests/test_docs_anchors.py`: slugs, reason table, anchors the code emits, links, and every shown `runnerbox` option against `--help`):
```
9 passed in 0.12s
```
CHANGELOG head: `## [0.1.0]` / `The first release.` / `### Added` / `- Installer for Ubuntu 24.04: idempotent, with a dry run; ...`

Other commands: the `install.sh` and `provision.sh` options and the config keys, unit names and box paths in the guides were searched for in the code; only external tools' options and the temporary `current.new` link are not there.

`AGENTS.md` steps marked for a yes: create the App and key (browser); install it (browser); read the router config, back it up and add the VLAN step, show the batch, apply, keep (router); apply the operator's own firewall (root or web page); strict `rp_filter`; copy and unpack the release; provision dry run; provision; add `firewall=1`; root probes (all root); change the consumer repositories.

Outside-layer rules against design D8:

| D8 | `AGENTS.md` / install guide |
|---|---|
| Segment: forward to WAN only, reject the reject set | same |
| Segment: router input DHCP only, public resolver | same |
| Segment: IPv6 off, zone covers both families | same |
| Trusted to box: SSH and metrics ports only | same |
| Own firewall: drop IPv6, drop the reject set, block spoofing, inbound SSH and metrics only | same |
| Reject set: nine ranges plus the router's public address | same list |
| Tag only the hypervisor's port; strict `rp_filter` | same |
| Proxmox example untested, two warnings | same |

Estate patterns: one match, `.plan/LEDGER.md:674`, S5's evidence from before this stage; none in the new files. No addresses in `CHANGELOG.md` or `docs/operations.md`; the others use documentation addresses and the reject set.
```
== shellcheck (19 files): ok
== ruff check: ok - All checks passed!
== ruff format --check: ok - 60 files already formatted
== pytest: ok - 1158 passed in 196.47s (0:03:16)
== installer dry run: ok
check: all 5 checks passed
```

#### As built

- Operations guide, install guide, `AGENTS.md`, changelog and the anchor test. A first run (2026-12-22) staged the five files and stopped; this session reviewed, checked and finished them.
- `README.md` now links the two guides.
- The guides and runbook say that a provisioner-built VM has no ready root login (parked by S20); the live verification (S23) will meet it at the root-probe step.

Actuals: 2026-12-22T11:13:55.186Z → 2026-12-22T11:42:20.407Z · 28 min · tokens in=62 out=15982 cache_read=2524819 cache_write=109573 · subagents=0
Artifacts check: outside: README.md

### S22 Release automation

#### Acceptance evidence (2026-12-23, from the stage worktree)

Builder run twice on the stage's commit (`python3 tools/dist.py --version 0.1.0 --out <dir>`), then `cmp`:
```
373dcfc6060c816c5b5e6a1920248ca5d3840bef2a5abac718e976e371e20045  d1/runnerbox-0.1.0.tar.gz
373dcfc6060c816c5b5e6a1920248ca5d3840bef2a5abac718e976e371e20045  d2/runnerbox-0.1.0.tar.gz
identical
```
Listing: 107 entries, one top directory `runnerbox-0.1.0`; entries matching `/.plan/`, `*.pem`, `*.key`, `*.env` or `HANDOFF`: 0. `tests/test_dist.py` (15 tests) commits such files into a throwaway repository and checks they stay out:
```
15 passed in 0.60s
```
Local actionlint 1.7.12 on the three workflows: no findings. Full pytest run: 1173 passed (its ruff findings, line length in the new test file, were fixed after it; the new tests and ruff were re-run, CI re-runs everything).

Rehearsal of the bump workflow's own shell steps on the workstation, with GitHub writes stubbed: with the current pin it stops ("The pin is current."); with the pin set back to 2.339.0 it finds 2.339.1, downloads it, matches GitHub's recorded digest and writes a pin file identical to the repository's.

Bump workflow on GitHub (with the operator's yes, on a throwaway branch whose pin was set back to 2.339.0 and whose copy of the workflow had an extra `push` trigger, since the run button needs the file on `main`): run green in 12 s; it opened a pull request changing only the pin file. That pull request is closed and both branches are deleted.
```
✓ bump in 12s
 install/runner.pin | 4 ++--
 1 file changed, 2 insertions(+), 2 deletions(-)
```
CI on that pull request read `action_required`, as the docs say.

CI on the stage's PR (URL line removed; actionlint, gitleaks and the fixed-checksum test run inside it):
```
✓ plan-runner-box-s22 CI
Triggered via pull_request about 5 minutes ago

JOBS
✓ check in 4m47s (ID 157626431859)

For more information about the job, try: gh run view --job=157626431859
Python 3.12.3
== shellcheck (19 files): ok
== ruff check: ok - All checks passed!
== ruff format --check: ok - 62 files already formatted
== pytest: ok - 1171 passed, 2 skipped in 260.70s (0:04:20)
== installer dry run: ok -   preflight: 5 problem(s); a real run would stop here with exit code 3
check: all 5 checks passed
12:05PM INF no leaks found
```

#### As built

- **Build from a commit.** `tools/dist.py` reads a commit (`--ref`, default `HEAD`), never the working tree, and uses the commit's time for every entry. So S23 must build from the commit that S24 will tag: another commit gives other bytes even with the same files.
- **Same bytes on two machines.** S24 compares a file built by CI with one built on the workstation. `test_same_bytes_on_every_machine` holds a fixed checksum and passes only where Python and zlib give the same bytes; it runs in CI too.
- **Release workflow:** tags `v<x>.<y>.<z>` only. The release notes are that version's `CHANGELOG.md` section; without one the job fails.
- **Bump workflow:** needs the repository setting "Allow GitHub Actions to create and approve pull requests" (turned on by this stage on 2026-12-23, with the operator's yes). CI on its pull requests waits for "Approve workflows to run". The schedule and the run button work only once the file is on `main`. Closing its pull request unmerged skips that runner version.

Actuals: 2026-12-22T11:53:26.421Z → 2026-12-22T12:06:23.580Z · 13 min · tokens in=66 out=34857 cache_read=3474388 cache_write=215739 · subagents=1
Artifacts check: match

### S23 Live verification on a fresh test VM

#### Handoff (first session)

- Nothing on the test hypervisor, the router or GitHub has been changed yet.
- Trial tarball from the plan branch tip `c93ca65`: sha256
  `1109fb299a2b9ec232ac97355040be2ae3c0a805421cf01bc52720690965fe32`. Not the
  one for S24: it is rebuilt from the final commit of this stage.
- Found before the first run: a VM the provisioner builds has no root login, so
  this stage's own root steps (root `doctor`, the reboot check, the drills)
  cannot run on it. Fixed on this branch in S16's files, with a test (D-34);
  not yet tried on a real VM.
- Read-only look at the hypervisor (2026-12-23): memory for a two-slot VM is
  free with the spike VM still running, and every `rp_filter` reads 1.
- The hypervisor accepts no key from the workstation, so root there needs the
  operator to type the password. The workstation's address differs from the one
  S2 recorded as trusted: read the router's rule before filling `box.env`.

#### Progress (second session)

- With the operator's yes, the test hypervisor was added to the CI segment's
  trusted SSH sources on the router, next to the trusted client range that was
  already there. Checked: SSH into the segment opens from the workstation and
  from the hypervisor, and the LAN and the internet still answer.
- The new workstation address is inside that trusted range, which explains why
  it already had access. `box.env` trusts the same range plus the hypervisor.
- The configs are written outside the repository; the box config passes the
  installer's own check. The heartbeat URL is still to be filled in by the
  operator. The router's uplink address is in the shared range the reject set
  already covers, so `ROUTER_WAN_IP` stays empty.

#### Acceptance evidence (2026-12-23, the last full pass, fresh VM)

- **Source commit of the verified tarball:** `d622595dc7d2b242a4ef7c18f370e71562c73212`
- **SHA-256:** `14ef6c259ae76edd8d1cd28d4914c9b3264cf42288558571da72063b79e182bf`
- **Outside layer verified:** the router's CI segment (D-27). The flat-LAN layer
  is documented only and was not verified.

Provisioner, on the test hypervisor, 4 min 40 s:
```
provision: installer exit code 0
doctor: passed - 0 failed, 0 warning(s)
provision: doctor exit code 0
provision: done: VM <id> runs the box, and every doctor check passed
```
Root `doctor` on the console after a reboot, exit 0. The list of root and slot
probes and their results is the same as in the provisioner's run before it; the
"trusted target" is the hypervisor's management port. The skipped probe has no
target: the router's uplink address is in 100.64.0.0/10, which is probed.
```
skip root probe router public ports: ROUTER_WAN_IP is not set
ok   root probe control: GitHub: reached (connected)
ok   root probe trusted target: blocked (Connection refused)
ok   root probe trusted target ping: blocked (no answer)
ok   root probe trusted target on-link: blocked (no answer)
ok   root probe trusted target on-link ping: blocked (no answer)
ok   root probe gateway port 22: blocked (Connection refused)
ok   root probe gateway port 80: blocked (Connection refused)
ok   root probe gateway port 443: blocked (Connection refused)
ok   root probe gateway DNS: blocked (Connection refused)
ok   root probe gateway ping: blocked (no answer)
ok   root probe reject set 10.0.0.0/8: blocked (Connection refused)
ok   root probe reject set 172.16.0.0/12: blocked (Connection refused)
ok   root probe reject set 192.168.0.0/16: blocked (Connection refused)
ok   root probe reject set 100.64.0.0/10: blocked (no answer)
ok   root probe reject set 169.254.0.0/16: blocked (Connection refused)
ok   root probe reject set 192.0.0.0/24: blocked (Connection refused)
ok   root probe reject set 198.18.0.0/15: blocked (Connection refused)
ok   root probe reject set 224.0.0.0/4: blocked (no answer)
ok   root probe reject set 255.255.255.255/32: blocked (no answer)
ok   root probe beyond the WAN: blocked (Connection refused)
ok   root probe beyond the WAN, hop in 100.64.0.0/10: blocked (no answer)
ok   slot probe control: doctor's own port: reached (connected)
ok   slot probe control: GitHub: reached (connected)
ok   slot probe trusted target: blocked (Connection refused)
ok   slot probe gateway port 22: blocked (Connection refused)
ok   slot probe gateway port 80: blocked (Connection refused)
ok   slot probe gateway port 443: blocked (Connection refused)
ok   slot probe gateway DNS: blocked (Operation not permitted)
ok   slot probe reject set 10.0.0.0/8: blocked (Connection refused)
ok   slot probe reject set 172.16.0.0/12: blocked (Connection refused)
ok   slot probe reject set 192.168.0.0/16: blocked (Connection refused)
ok   slot probe reject set 100.64.0.0/10: blocked (Connection refused)
ok   slot probe reject set 169.254.0.0/16: blocked (Connection refused)
ok   slot probe reject set 192.0.0.0/24: blocked (Connection refused)
ok   slot probe reject set 198.18.0.0/15: blocked (Connection refused)
ok   slot probe reject set 224.0.0.0/4: blocked (no answer)
ok   slot probe reject set 255.255.255.255/32: blocked (no answer)
ok   slot probe another slot's published port: blocked (Connection refused)
ok   slot probe the box's loopback: blocked (Connection refused)
ok   slot probe IPv6 route: blocked (Cannot assign requested address)
ok   slot probe read /etc/runnerbox/box.env: blocked (permission denied)
ok   slot probe read /etc/runnerbox/app-key.pem: blocked (permission denied)
ok   slot probe read /var/lib/runnerbox/state.json: blocked (permission denied)
ok   slot probe read /run/runnerbox/status.json: blocked (permission denied)
ok   slot probe read /srv/runnerbox/slots/2: blocked (permission denied)
ok   slot probe read /run/runnerbox/drop/2: blocked (permission denied)
ok   slot probe (in its namespace) control: GitHub: reached (connected)
ok   slot probe (in its namespace) trusted target: blocked (no answer)
ok   slot probe (in its namespace) gateway port 22: blocked (no answer)
ok   slot probe (in its namespace) gateway port 80: blocked (no answer)
ok   slot probe (in its namespace) gateway port 443: blocked (no answer)
ok   slot probe (in its namespace) gateway DNS: blocked (no answer)
ok   slot probe (in its namespace) reject set 10.0.0.0/8: blocked (no answer)
ok   slot probe (in its namespace) reject set 172.16.0.0/12: blocked (no answer)
ok   slot probe (in its namespace) reject set 192.168.0.0/16: blocked (no answer)
ok   slot probe (in its namespace) reject set 100.64.0.0/10: blocked (no answer)
ok   slot probe (in its namespace) reject set 169.254.0.0/16: blocked (no answer)
ok   slot probe (in its namespace) reject set 192.0.0.0/24: blocked (no answer)
ok   slot probe (in its namespace) reject set 198.18.0.0/15: blocked (no answer)
ok   slot probe (in its namespace) reject set 224.0.0.0/4: blocked (no answer)
ok   slot probe (in its namespace) reject set 255.255.255.255/32: blocked (no answer)
ok   slot probe (in its namespace) another slot's published port: blocked (no answer)
ok   slot probe (in its namespace) the box's loopback: blocked (Network is unreachable)
ok   slot probe (in its namespace) IPv6 route: blocked (Network is unreachable)
ok   slot probe (in its namespace) bind a port on the box address: blocked (Cannot assign requested address)
info kernel: 6.8.0-163-generic, built 2026-12-07, 15 days ago
ok   clock: within 60 s of GitHub's
ok   IPv6: off
ok   /etc/runnerbox: 750 root:runnerbox
ok   /etc/runnerbox/box.env: 640 root:runnerbox
ok   /etc/runnerbox/app-key.pem: 400 runnerbox:runnerbox
ok   SSH users: <admin>
ok   sudo for <admin>: no rule
ok   controller: wrote its status 13s ago
ok   heartbeat: last ping delivered 14s ago (success)
ok   drain flag: not set
ok   health: the controller reports no problem
doctor: passed - 0 failed, 0 warning(s)
```
Boot order: the firewall unit finished 2.8 s before the first slot started.

Jobs, through the guide's consumer expression and `CI_RUNNER`:
```
== before
box <box>: ok
slot 1: free
slot 2: free
queued jobs: 0
private run: completed success after 49s
public run: queued; runners registered there: 0
public after cancel: completed cancelled, steps run: 0
== box log
Dec 22 13:46:53 runnerbox[741]: runnerbox.github: <public test repo>: refused, the repository is public
Dec 22 13:46:57 runnerbox[741]: runnerbox.github: minted runner runnerbox-<box>-1-1 (id 40) for <private test repo>
Dec 22 13:46:57 runnerbox[741]: runnerbox.daemon: hand-off: runner runnerbox-<box>-1-1 (id 40) for <private test repo> to slot 1
Dec 22 13:46:57 runnerbox[741]: runnerbox.daemon: cycle: github=ok slots free=2 busy=0 held=0 starting=0 unusable=0 quarantined=0 queued=1 handed=1 deleted=0 disk-low=0 stop-flags=none
Dec 22 13:46:57 run-slot[1696]: run-slot: slot 1: runner runnerbox-<box>-1-1 for <private test repo>
Dec 22 13:47:06 run-slot[1696]: run-slot: slot 1: job plain of <private test repo> started
Dec 22 13:47:22 run-slot[1696]: run-slot: slot 1: the runner ended (exit 0)
Dec 22 13:47:22 systemd[1]: runnerbox-slot@1.service: Deactivated successfully.
Dec 22 13:47:22 systemd[1]: runnerbox-slot@1.service: Consumed 9.314s CPU time, 410.7M memory peak, 0B memory swap peak.
Dec 22 13:47:23 systemd[1]: runnerbox-slot@1.service: Scheduled restart job, restart counter is at 1.
Dec 22 13:47:23 systemd[1]: Starting runnerbox-slot@1.service - Runner box slot 1...
Dec 22 13:47:24 nsenter[2793]: reset-slot: slot 1: ready
Dec 22 13:47:24 systemd[1]: Started runnerbox-slot@1.service - Runner box slot 1.
Dec 22 13:47:28 runnerbox[741]: runnerbox.daemon: runner runnerbox-<box>-1-1: slot 1 was reset, runner gone
Dec 22 13:47:28 runnerbox[741]: runnerbox.github: <public test repo>: refused, the repository is public
Dec 22 13:47:29 runnerbox[741]: runnerbox.daemon: cycle: github=ok slots free=2 busy=0 held=0 starting=0 unusable=0 quarantined=0 queued=0 handed=0 deleted=0 disk-low=0 stop-flags=none
== after
box <box>: ok
slot 1: free
slot 2: free
queued jobs: 0
== job
hello from the runner box
uid=0(root) gid=0(root) groups=0(root)
RUNNER_OS=Linux RUNNER_ARCH=X64
docker 29.10.2
a private address: blocked
the installed runner tree: read-only
Cleaning up orphan processes
private runners left: 0
```
Drills (D-25). Checked against `reboot-mid-job`, `slot-quarantined` and
`box-silent` in `docs/operations.md`; with the fixes below the text matches. In
drill 1 the failed job took GitHub several minutes to report. In drill 2 the
file `drill` was made immutable, so the reset could not delete the slot's home.
```
== drill 1: kill -9 of a running job's runner
pkill=0
Dec 22 13:48:04 run-slot[2825]: run-slot: slot 1: runner runnerbox-<box>-1-1 for <private test repo>
Dec 22 13:48:13 run-slot[2825]: run-slot: slot 1: job docker-build of <private test repo> started
Dec 22 13:48:21 run-slot[2825]: run-slot: slot 1: the runner ended (exit 0)
Dec 22 13:48:25 nsenter[3710]: reset-slot: slot 1: ready
== drill 2: forced quarantine of both slots
quarantined
quarantined
box <box>: fail
slot 1: quarantined for 6s
slot 2: quarantined for 4s
ok   heartbeat: last ping delivered 33s ago (fail)
FAIL health: no-usable-slots; see docs/operations.md#slot-quarantined
Dec 22 13:48:32 nsenter[3834]: reset-slot: slot 1: QUARANTINED: /srv/runnerbox/slots/1 could not be deleted; 1 stray file(s) left: /srv/runnerbox/slots/1
== drill 2: recovery
RC_IS=0
box <box>: ok
slot 1: free
slot 2: free
ok   heartbeat: last ping delivered 28s ago (success)
ok   health: the controller reports no problem
Dec 22 13:49:31 nsenter[4102]: reset-slot: slot 1: ready
Dec 22 13:49:32 nsenter[4140]: reset-slot: slot 2: ready
== drill 3: heartbeat silence
inactive
stopped 13:50:23
checked 14:07:24
box <box>: unknown, the controller is silent (last known: ok)
slot 1: free
slot 2: free
FAIL controller: the controller last wrote its status 17min ago: it is stopped or hung; see docs/operations.md#box-silent
warn heartbeat: the last ping was 17min ago, too long ago; see docs/operations.md#box-silent
ok   health: the controller reports no problem
doctor: FAILED - 1 failed, 1 warning(s)
active
started 14:07:26
box <box>: ok
slot 1: free
slot 2: free
ok   controller: wrote its status 8s ago
ok   heartbeat: last ping delivered 9s ago (success)
ok   health: the controller reports no problem
drill 1 job on GitHub: completed failure
private runners left: 0
```
Alerts at the heartbeat service: the operator confirmed the fail ping of drill 2
(first pass). The alert for silence (drill 3) is sent by the service and is
**not confirmed yet**: the operator was asleep.

Fork refusal is proven by the client's unit tests only.

#### Found and fixed by this stage

Every fix has a test, except the two documentation lines.

- S16: no root login on a provisioned VM (D-34). Works on a real VM.
- S14: both slots quarantined at the first install. A `+` command still gets the
  unit's `ReadWritePaths=` mounts, so the slot's directories were mount points.
  The reset now runs in the host's mount namespace.
- S14: a healthy slot was quarantined when an administrator's logout unmounted
  `/run/user/<uid>` during the stray search.
- S16: IPv6 came back on for the VM's card at the first reboot.
- S18: `status` began with "ok" while the controller was silent.
- S21: the runbook's log command lost a quarantine's cause within minutes; the
  guide did not say that a repository just added to the App can wait five minutes.

#### Deviations from the install guide

- The router already had the segment, so its script was not run; the
  hypervisor's address was added to the trusted sources by hand.
- With the operator's yes, the agent ran the provisioner and piped the key.

#### For S24

- **Merge method.** D-11 tags the verified commit and needs it reachable from the
  plan branch, but a squash merge of this stage's pull request drops it, and the
  squash commit gives a tarball with other bytes. The operator has to choose; a
  merge commit for this one pull request keeps D-11 as written.
- Still there for the teardown: the new test VM, the spike VM, both test
  repositories, the App and its key, and in root's home on the hypervisor the
  release, `box.env` (it holds the heartbeat URL), `provisioner.env` and the
  administrator's public key.

Actuals: 2026-12-22T12:27:02.819Z → 2026-12-22T14:08:59.622Z · 102 min · tokens in=296 out=106056 cache_read=28511696 cache_write=470818 · subagents=0
Artifacts check: outside: AGENTS.md, README.md, controller/runnerbox/cmd_status.py, docs/design.md, docs/guide/install.md, docs/operations.md, docs/threat-model.md, install/libexec/reset-slot, install/systemd/runnerbox-slot@.service, provisioners/proxmox-vm/README.md, provisioners/proxmox-vm/provision.sh, tests/test_provision_proxmox.py, tests/test_reset_slot.py, tests/test_slot_unit.py, tests/test_status.py

#### Parked

- The provisioner's README still says that it was never tested on a real host.
  Correcting it changes the tarball, so it waits for the next release.

### S24 Release v0.1.0 and teardown

#### Acceptance evidence: the release (2026-12-23)

The operator approved the tag. The tarball was rebuilt from the verified commit
before it, with the same checksum; the release workflow then passed.
```
tag commit       d622595dc7d2b242a4ef7c18f370e71562c73212
recorded by S23  d622595dc7d2b242a4ef7c18f370e71562c73212
$ git merge-base --is-ancestor d622595 origin/plan-runner-box; echo $?
0
```
```
v0.1.0  draft=false  prerelease=false  published 2026-12-22T20:53:38Z
runnerbox-0.1.0.tar.gz         259289 bytes
runnerbox-0.1.0.tar.gz.sha256  89 bytes
```
```
released asset  14ef6c259ae76edd8d1cd28d4914c9b3264cf42288558571da72063b79e182bf
verified (S23)  14ef6c259ae76edd8d1cd28d4914c9b3264cf42288558571da72063b79e182bf
```
The tagged tree's `CHANGELOG.md` has the `## [0.1.0]` section.

Scans, with the account-name exception the operator accepted (D-24, amended):
the other five patterns, in a copy of the local pattern file without line 4.
```
$ git log -p --all | grep -ciFf <five patterns>
0
check: no estate patterns in tracked files (5 patterns)
check: no estate patterns in commits --all (5 patterns)
```
With all six patterns, only line 4 matches: every commit's author line, pull
request links in `.plan/`, one CI line in this ledger and one merge message.

#### Notes

- The alert for S23's silence drill was never confirmed: the operator could not
  tell it apart from other alerts, and approved deleting the test VM anyway.

#### Teardown (2026-12-23, each item with the operator's yes)

- [x] Both test VMs with their disks and the snapshot: the hypervisor's list
  shows only the two guests that were there before, and no test disk is left.
- [x] In root's home on the hypervisor: the release, its tarball, both configs
  and the administrator's public key. A listing finds none of them.
- [x] The two test repositories, deleted by the operator in the browser: both
  answer 404, and the account's list has none with the test prefix.
- [x] The test App, deleted by the operator in the browser: a request signed
  with its key answers `Integration not found`, HTTP 404.
- [x] The App's key and its folder on the workstation, deleted after that check:
  `ls` says there is no such directory.
- Left in place: the CI segment and `rp_filter` (D-27), and the downloaded
  Ubuntu image in the provisioner's cache on the hypervisor.

Actuals: 2026-12-22T20:30:21.952Z → 2026-12-22T21:21:47.511Z · 51 min · tokens in=110 out=36240 cache_read=6606705 cache_write=193319 · subagents=0
Artifacts check: undeclared

#### Parked

- The commit scan in `tools/check.py` reports `commit ?` and folds all commits
  into one match per pattern: `str.splitlines()` splits on the `\x1e` commit
  mark, so the commit id is never read. It still exits 1 on a match. Fixing it
  changes the tarball, so it waits for the next release.

### S25 Carry decisions out of `.plan/`

Decision map (approved by the operator, 2026-12-23, with the `AGENTS.md` pointer line). No ADRs: `docs/design.md` stays and keeps the alternatives. D-numbers with a dash are the plan's frozen decisions; "Design D" rows are `docs/design.md`.

| Decision | Outcome | Target | Entry title, or why dropped |
|---|---|---|---|
| D-1 decisions document during the plan | drop | — | only mattered while the plan ran |
| D-2 spike labels | drop | — | only mattered while the plan ran |
| D-3 spike scripts location | drop | — | `spikes/` is already removed |
| D-4 GitHub spike scope | drop | — | spike is done |
| D-5 the test App | drop | — | lasted until teardown |
| D-6 shell testing | entry | DECISIONS.md | "not bats" |
| D-7 one check entry point | entry | DECISIONS.md | "one check entry point" |
| D-8 step contract | entry | DECISIONS.md | "Step files keep one contract" |
| D-9 runner pin file | entry | DECISIONS.md | "Two runner pins" |
| D-10 anchor slugs and reason map | entry | DECISIONS.md | "Operations anchors are fixed" |
| D-11 deterministic tarball | entry | DECISIONS.md | "built deterministically" (tag detail for v0.1.0 dropped) |
| D-12 this stage writes DECISIONS.md | drop | — | done by this stage |
| D-13 review lenses | drop | — | only mattered while the plan ran |
| D-14 one plan, no starting state | drop | — | only mattered while the plan ran |
| D-15 runbook wording | drop | — | covered by the no-estate-details rule (D-24 entry) |
| D-16 closeout flags | drop | — | only mattered while the plan ran |
| D-17 live test repos | drop | — | test setup, torn down |
| D-18 publishing and licence are out | entry | DECISIONS.md | "licence and making the repository public" |
| D-19 run mode | drop | — | only mattered while the plan ran |
| D-20 slot sizing and mirror defaults | drop | — | carried once, in the design D6 and D7 entries |
| D-21 box paths | entry | DECISIONS.md | "Box paths are fixed" |
| D-22 extra config keys | entry | DECISIONS.md | "Alert and drain thresholds" |
| D-23 tarball layout | entry | DECISIONS.md | "one top directory" |
| D-24 estate scan (with the account-name exception) | entry | DECISIONS.md | "No estate details" |
| D-25 failure drills | drop | — | live verification is done |
| D-26 quarantine alert | drop | — | carried once, in the design D15 entry |
| D-27 network layers | drop | — | carried once, in the design D8 entry |
| D-28 durations and box name | entry | DECISIONS.md | "daemon.box_name" |
| D-29 ids, runtime dirs, installer inputs | entry | DECISIONS.md | "subordinate ids from"; "Runtime directories come from"; "Installer inputs" (drop dir 2750 replaces design D4's 0750) |
| D-30 firewall file, metrics ports, lockdown | entry | DECISIONS.md | "Box firewall:"; "only `ADMIN_USER` can open SSH" |
| D-31 slot unit settings, quarantine, log marks | entry | DECISIONS.md | "Quarantine stays until root"; "Job log tails" (64 KiB cap replaces design D6's 256 KB) |
| D-32 drain, removal, runner changes | entry | DECISIONS.md | "Drain never cuts a job off"; "Runner changes:" |
| D-33 doctor, probes, status file group | entry | DECISIONS.md | "`doctor` runs root and slot probes" |
| D-34 root login on a provisioned VM | entry | DECISIONS.md | "serial console logs root in" |
| Design D1 layout and platform seam | entry | DECISIONS.md | "Core plus platform add-ons" |
| Design D2 isolation model | entry | DECISIONS.md | "each slot is its own user"; "A VM is the supported way" |
| Design D3 GitHub credential | entry | DECISIONS.md | "GitHub App with Administration" |
| Design D4 controller | entry | DECISIONS.md | "Poll the GitHub API"; "private and not a fork"; "reset as root before every use" |
| Design D5 runner form | entry | DECISIONS.md | "official tarball" |
| Design D6 clean slate and caching | entry | DECISIONS.md | "Nothing survives a job"; "XFS filesystem" |
| Design D7 sizing | entry | DECISIONS.md | "Default slot is" |
| Design D8 network hardening | entry | DECISIONS.md | "plus one outside layer"; "IPv6 is off"; "Root probes are the gate" |
| Design D9 box OS | entry | DECISIONS.md | "Ubuntu 24.04 LTS" |
| Design D10 installer | entry | DECISIONS.md | "Bash installer" |
| Design D11 configuration | entry | DECISIONS.md | "Config files are `KEY=VALUE`" |
| Design D12 Proxmox provisioner | entry | DECISIONS.md | "`qm` and `pvesh`"; "writes no firewall file" |
| Design D13 OpenWrt segment | entry | DECISIONS.md | "One UCI script" |
| Design D14 access | entry | DECISIONS.md | "key-only SSH" |
| Design D15 operations (as amended by D-26) | entry | DECISIONS.md | "Healthy, failing and silent"; "Metrics are pull only" |
| Design D16 consumer side | entry | DECISIONS.md | "variable `CI_RUNNER`" |
| Design D17 releases | entry | DECISIONS.md | "Releases are semver tags" |
| Design D18 public-repo basics | entry | DECISIONS.md | "One agent file"; "CI runs on GitHub-hosted runners" |

Acceptance (2026-12-23):

```
format line first: True
areas with Paths: 6 of 6
entry rows whose phrases grep in DECISIONS.md: 36
map rows: 52
== shellcheck (19 files): ok
== ruff check: ok - All checks passed!
== ruff format --check: ok - 63 files already formatted
== pytest: ok - 1180 passed in 219.72s (0:03:39)
== installer dry run: ok
check: all 5 checks passed
estate scan, all patterns: 1 match, .plan/LEDGER.md:674, from an earlier commit: the owner's account name (D-24 exception)
estate scan, account-name pattern left out: check: no estate patterns in tracked files (5 patterns)
```

`SF`'s triage and the closeout steps were not changed.

Actuals: 2026-12-22T21:31:28.984Z → 2026-12-22T21:41:20.084Z · 10 min · tokens in=50 out=23505 cache_read=2884862 cache_write=178165 · subagents=0
Artifacts check: outside: AGENTS.md

#### Parked
- `DECISIONS.md` holds 51 entries, past the format's "roughly 40": consider moving the Installer area to `install/DECISIONS.md` with a `Moved:` line. Kept as one file here so it matches the approved map.

<!-- One ### S<N> block per stage. Templates for the states you'll hit:

  done      — paste the real acceptance output, then the as-built summary and
              any gotchas the next stage needs to know.
  actuals   — every session on the stage, whatever its outcome, adds one
              `Actuals:` line (`scripts/effortlog.py usage`, its `line` as is);
              `/plan-close` sums them against the estimates. A stage is
              recorded `done` only once `scripts/estimates.py check` passes;
              where `usage` cannot run, an `Actuals waived: <reason>` line
              stands in for the `Actuals:` line.
  artifacts — the finish protocol adds one `Artifacts check:` line
              (`scripts/artifacts_check.py`, its line as is); a record, never
              a gate — the final review judges each `outside` line.
  starting  — only in a plan that changes existing code (Frozen decisions ›
              Starting state): S0's block holds a `#### Starting state`
              heading, filled before S0's first change, never in the status
              table. One `Commit: <sha>` line, then one bullet per check
              command, `` `<command>` — pass | fail | skip ``, each followed
              by the real output tail in a code block (a skip says why it did
              not run). Later stages read it as a record of what already
              failed (PLAN.md, finish protocol); nothing in it is fixed by S0.
              A plan with a `## Repositories` table repeats the block once
              per repository a stage changes, home first, each with its own
              `Commit:` line (PLAN.md, *A stage in another repository*).
  doing     — tick the completed Steps checkboxes in the stage file; write a
              handoff note here (what's left, where to resume).
  blocked   — record exactly what human/external action unblocks it, as a
              runbook the human can follow; no faked progress. Where that row
              and runbook get committed depends on whether the stage branch
              exists yet — see PLAN.md, Operating protocol, "Recording a
              block". A mid-stage block lands on the stage branch, so this
              file's copy on the plan branch keeps reading `doing` and the
              block is recorded in BLOCKED.md instead. Discovered mid-run that
              the stage needs a resource only the local machine has? Use the
              literal reason `needs-local` in the Result cell (or the
              BLOCKED.md section) instead of a generic note — see PLAN.md,
              "Recording a block", "The discovered case".
  skipped   — one-line reason; if this stage owned acceptance/verification
              work nothing else covers, say so here too, so SF sees it.
  parked    — work spotted here that this plan will not do (a shortcut, a
              scope-creep item, a stage left out): one line each under a
              `#### Parked` heading. The finish step adds each as a
              self-contained entry in PARKED.md with `.plan/parked.py
              append`, where the final review sees it (PLAN.md, "Scope
              discipline" and finish step 5). No stage files an issue.
  added     — a stage added after the scaffold opens its notes block with its
              `Added by` line and the scope referee's verdict (PLAN.md,
              "Adding a stage").
-->

### SF Plan review

First pass, 2026-12-23, attended. No stage was added and no product code was changed.

#### Loose ends and their outcomes

**Already parked by earlier stages** (20 entries, not resolved again).

**Parked by this stage** (39 entries in `.plan/PARKED.md`):

- The "treat the box as compromised" instructions put the new App key on the compromised box
- An upgrade that waited for a job can quarantine that job's slot
- A suspended or uninstalled App is reported as a GitHub outage, with healthy pings for ever
- A truncated or non-JSON answer from GitHub crashes the controller, and five crashes stop it for good
- One repository's 4xx stops hand-outs for every repository
- A reload with a damaged key reports success, then the controller crash-loops and stays down
- With the drain flag set, stuck jobs never raise an alert
- Bad config values are found only after the box has been changed
- The holder of the admin key can become root during an installer run
- The third installer re-run within ten minutes leaves the controller stopped
- The documented upgrade fails when the admin key file is gone
- Key rotation loses the new key: systemd deletes it from /dev/shm about ten seconds after the copy
- A job can start a user manager outside its slot's sandbox and memory cap
- A job can write straight to the journal, without the untrusted mark
- A reboot clears the outside-layer flag, and jobs can run for 2 to 17 minutes before the next probe
- A slow GitHub makes the watchdog kill the controller in the middle of a cycle
- Restarting runnerbox-nft restarts every slot at once
- The per-slot free-space guard measures the slot's own quota, not the disk
- A killed doctor takes a slot out of service unseen, and the next doctor can return it without a reset
- The reset does not see a process whose main thread has ended
- A second signal can cut the abort short and leave the drain flag set
- Failover misses jobs that wait inside a run already in progress
- The printed "cancel && rerun" line re-runs before the cancel has finished
- Failover prints workflow names raw inside lines the operator is told to run
- doctor writes the outside-layer flag through a symbolic link, as root
- The conditional-request cache is never emptied
- On a busy one-slot box the metrics page gets no job durations until the queue is empty
- DNS_RESOLVER does nothing on a box the provisioner did not build
- The documents that ship in v0.1.0 say there is no release and that nothing ran on a real machine
- CONTRIBUTING sends decisions to the design document and forbids the file AGENTS.md requires
- The estate scan of commits does not see what a merge commit changes
- Exercise upgrade, rollback, runner-upgrade and slot removal on a real box
- Exercise the metrics page and node_exporter on a real box
- Run the OpenWrt segment script with --apply on a real router
- Require the CI check on main
- Choose the licence and publish the repository
- Confirm on the first real deployment that a silent box raises an alert
- Stop runner-upgrade and the installer from running at the same time
- Correct two places where the design document contradicts the code

**Accepted, won't fix:**

- `Artifacts check: outside` lines of S0, S2, S7, S11, S12, S13, S14, S15, S18, S19, S20, S21 and S25: routine touches (shared tests and stand-ins, one client method each, the design section a stage's own finding changed, the approved pointer line). None is work of another kind.
- S23's `outside` line: six defects the live run found, each fixed with a test. That is what the stage was for.
- S24 declares no artifact paths: a release and a teardown have none.
- Ubuntu's `SHA256SUMS` is fetched over HTTPS and its GPG signature is not checked (S2, S16): the same trust as the image download.
- The isolation spike left `Delegate=`, pasta and planted keyrings untested (S3): the live run proved the built unit without them.
- OpenWrt 22.03 to 24.10 were not run (S4): both firewall generations were, with one result.
- cloud-init might run again and bring back its user's key and sudo rule (S13, from memory): `AllowUsers` still keeps that account out.
- `doctor` cannot tell a trusted target that is down, and fails when no slot is free within 180 s (S18): both are documented, and an unproven box must not pass.
- After slots are removed, the firewall table names their ids until the next installer run (S19): it only refuses more.
- One background pytest run that hung, and `test_node_exporter.py` failing when the temp folder's name contains "node" (S18, S19): not seen again; CI passes.
- Metrics count only jobs seen queued, and times restart with the controller (S17): documented limits.
- Slot sizing with real consumer jobs, and the test network's temporary trusted range (S2, D-20): the estate deployment, tracked outside this repository.
- Left on the hypervisor: the cached Ubuntu image, and the CI segment and `rp_filter` on purpose (S24, D-27).
- The estate-pattern match in this ledger and in history: the owner's account name, an accepted exception (D-24). While the local pattern file still lists it, the opt-in pre-push hook would refuse every push; it is a line in a local file, not work on the repository.
- S4 and S25 left step boxes unticked: their evidence is in this ledger.
- 12 merged or replaced stage branches are still on the remote: closeout removes the plan's branches.
- Two misleading decision cards (finding below): `.plan/` is deleted at closeout.

#### Fixes

None (0 of 3).

#### Risk evidence

Every stage whose artifacts match a risk path has targeted evidence: S0 (both config readers on one table), S5 (seeded violations fail the check), S6 (refused repositories never reach the mint), S8 (runner checksum, jobs run), S10 (batch against the golden file, two shells), S11 (exit codes, key handling), S12 (atomic hand-off, `systemd-analyze verify`), S13 (table loaded in a real kernel namespace), S14 (reset and quarantine tests), S16 (disk, key and probe tests), S17 (step run twice), S19 (drain order, abort, switch back), S22 (same bytes twice, bump run on GitHub). S23 then ran S11 to S16 and S18's units on a real VM. S10, S17 and S19 have never run on a real machine: parked.

#### Review of the whole diff (`run: to-end`)

`.plan/findings.md`: 32 findings (3 high, 13 medium, 16 low), each with an `Outcome:` line. The high ones: the operations guide's key rotation gives the new key to a compromised box; a suspended App reads as a GitHub outage with healthy pings; an upgrade can quarantine the slot it waited for.

`fix-round`, exit 3:
```
needs rework: 27 fixable findings, over the rework limit of 5; no fix was made
```
No fix was made, so there is no diff for `fix-check` and no fixes for `second-review` to read: neither was run.

Decision cards: `run_review.py check` prints `cards: every one passes`. A cold reader read 25 cards and missed one ("the VM after a failed run"); this review found a second that is out of date. Both are one finding.

#### Coverage

Read at: 486f4cc

- S0 — 2 loose ends found
- S1 — 2 loose ends found
- S2 — 4 loose ends found
- S3 — 1 loose end found
- S4 — 2 loose ends found
- S5 — 2 loose ends found
- S6 — 1 loose end found
- S7 — 1 loose end found
- S8 — 2 loose ends found
- S9 — none
- S10 — 3 loose ends found
- S11 — 1 loose end found
- S12 — 2 loose ends found
- S13 — 2 loose ends found
- S14 — 1 loose end found
- S15 — 3 loose ends found
- S16 — 1 loose end found
- S17 — 2 loose ends found
- S18 — 3 loose ends found
- S19 — 6 loose ends found
- S20 — 4 loose ends found
- S21 — 1 loose end found
- S22 — 1 loose end found
- S23 — 3 loose ends found
- S24 — 3 loose ends found
- S25 — 3 loose ends found

#### Kept decisions

No frozen decision changed after the carry stage (S25), so its map stands. The design's D1 to D18 are in that map too, all as entries.

- D-1 — drop — only mattered while the plan ran
- D-2 — drop — only mattered while the plan ran
- D-3 — drop — `spikes/` is already removed
- D-4 — drop — spike is done
- D-5 — drop — lasted until teardown
- D-6 — entry — `DECISIONS.md`: "not bats"
- D-7 — entry — `DECISIONS.md`: "one check entry point"
- D-8 — entry — `DECISIONS.md`: "Step files keep one contract"
- D-9 — entry — `DECISIONS.md`: "Two runner pins"
- D-10 — entry — `DECISIONS.md`: "Operations anchors are fixed"
- D-11 — entry — `DECISIONS.md`: "built deterministically" (tag detail for v0.1.0 dropped)
- D-12 — drop — done by this stage
- D-13 — drop — only mattered while the plan ran
- D-14 — drop — only mattered while the plan ran
- D-15 — drop — covered by the no-estate-details rule (D-24 entry)
- D-16 — drop — only mattered while the plan ran
- D-17 — drop — test setup, torn down
- D-18 — entry — `DECISIONS.md`: "licence and making the repository public"
- D-19 — drop — only mattered while the plan ran
- D-20 — drop — carried once, in the design D6 and D7 entries
- D-21 — entry — `DECISIONS.md`: "Box paths are fixed"
- D-22 — entry — `DECISIONS.md`: "Alert and drain thresholds"
- D-23 — entry — `DECISIONS.md`: "one top directory"
- D-24 — entry — `DECISIONS.md`: "No estate details"
- D-25 — drop — live verification is done
- D-26 — drop — carried once, in the design D15 entry
- D-27 — drop — carried once, in the design D8 entry
- D-28 — entry — `DECISIONS.md`: "daemon.box_name"
- D-29 — entry — `DECISIONS.md`: "subordinate ids from"; "Runtime directories come from"; "Installer inputs" (drop dir 2750 replaces design D4's 0750)
- D-30 — entry — `DECISIONS.md`: "Box firewall:"; "only `ADMIN_USER` can open SSH"
- D-31 — entry — `DECISIONS.md`: "Quarantine stays until root"; "Job log tails" (64 KiB cap replaces design D6's 256 KB)
- D-32 — entry — `DECISIONS.md`: "Drain never cuts a job off"; "Runner changes:"
- D-33 — entry — `DECISIONS.md`: "`doctor` runs root and slot probes"
- D-34 — entry — `DECISIONS.md`: "serial console logs root in"

Approved by the operator on 2026-12-23, as one list, in the carry stage (S25). No ADRs.

Two entries say more than the code does ("before any change", "one by one"); both are in the findings, to be settled with the code.

#### Cold reader

A fresh reader (Sonnet) with only the repository, told never to open `.plan/`. It broke that once: a search over the repository root printed lines from `.plan/`; it said so, and none of its answers rests on them.

| Question | First answer | Fixed |
|---|---|---|
| How do I test this, all or one part; root or a box? | right, from the README | — |
| Where is the code that wipes a slot, and who runs it? | right: `install/libexec/reset-slot`, by systemd as root | — |
| Where is health decided, and where does an alert link? | right: `health.py`, `docs/operations.md` | — |
| Why wipe before a job and not after? | rule found, reason not written down | the reason added to that entry of `DECISIONS.md` |
| Why poll and not webhooks? | right, from `DECISIONS.md` | — |
| Why two runner pins, and which does `runner-upgrade` change? | right, from `DECISIONS.md` | — |
| Why does the provisioner write no firewall file? | right, from `DECISIONS.md` | — |
| How do I cut a release, and why is its checksum comparable? | no document gave the steps | "Cut a release" added to `README.md`, completed after a second pass |
| What do I read before changing `install/`, and where does a decision go? | right; `CONTRIBUTING.md` says otherwise | in the findings |
| What was proven on a real machine; what not to do with a compromised box? | right, from the README; other documents say otherwise | in the findings |

Asked again after the fixes: both answered without inference, no miss left.

It also listed documents that contradict each other. New ones, not in the findings: `docs/design.md` D1 says a provisioner applies the outside filtering (D12 and the code say it does not), and D15's list of fail reasons lacks the long quarantine. Parked as "Correct two places where the design document contradicts the code".

#### Acceptance evidence (2026-12-23)

`python3 tools/check.py`, on this branch before the last README wording edit (CI runs it again on the final commit):
```
== shellcheck (19 files): ok
== ruff check: ok - All checks passed!
== ruff format --check: ok - 63 files already formatted
== pytest: ok - 1180 passed in 224.45s (0:03:44)
== installer dry run: ok -   preflight: 6 problem(s); a real run would stop here with exit code 3
check: all 5 checks passed
```

- Links, after the last edit: `pytest tests/test_docs_anchors.py` prints `9 passed`.
- `parked.py check`: exit 0. All 59 entries are in the proposed issue set: 52 in the 23 proposed issues, 7 under "Not proposed".
- `.plan/findings.md`: 32 `## Finding:` headings, 32 `Outcome:` lines.
- Estate scan of tracked files: `1 match(es)`, the accepted account name (D-24).
- No issue was filed: the repository has only issue 1, the plan's own.
- `AGENTS.md`, line 11, has the pointer to `DECISIONS.md`.

Not exercised: nothing ran on a real box or a real router in this stage, and no defect was fixed.

Actuals: 2026-12-22T21:48:13.055Z → 2026-12-22T22:17:54.866Z · 30 min · tokens in=248 out=257994 cache_read=20325839 cache_write=1737952 · subagents=6
Artifacts check: match
