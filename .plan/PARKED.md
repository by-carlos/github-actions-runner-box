# Parked work — runner-box

<!-- `.plan/PARKED.md`: one list for the work this plan found and will not
do. Nobody files an issue from it while the plan runs: no stage session files
one, the final review (SF) included.

- Stages add entries under "## Entries", at the finish step, in the same
  direct commit on the plan branch that records the stage `done` (PLAN.md,
  finish step 5). A rejected push is replayed, never force-pushed.
- Add them with `python3 .plan/parked.py append --file <entry.md>`, never by
  hand: text added at the end of this file lands under "## Proposed issue
  set", which SF rewrites from scratch.
- An entry is self-contained: a reader who never opens the ledger can act on
  it. A stage never edits another stage's entry. A suspected duplicate is a
  new entry with a `Duplicates:` line naming the other entry's title.
- SF, on its clean pass only, rewrites "## Proposed issue set" from scratch
  (`.plan/parked-analysis.md`).
- `/plan-close` presents that set, files it in one batch after a person's
  yes, and fills each entry's `Went to:` line before the final PR body is
  written, so a re-run never files twice. Unattended, it files nothing.

Findings are not issues: 100 entries may become 2 issues or 200. -->

## Entries

<!-- `.plan/parked.py append` adds below; never reorder or rewrite. One block
per entry:

### <title: the work, in plain words>
- **From:** <stage id> · <YYYY-MM-DD>
- **What:** <the work, what it touches and why it matters, enough to act on
  without the ledger>
- **Why parked:** <why this stage did not do it: out of scope, a different
  plan, a wait measured in days, ...>
- **Duplicates:** <title of an earlier entry> (only when suspected)
- **Dated:** <date> · check: <exact check> · pass: <condition, with the basis
  for its threshold> · on failure: <action> (only for a wait measured in days)
- **Went to:** <filled by /plan-close: an issue link | later plan: <plan> |
  dropped because <reason>>
-->

### Update the design document's test-tool references from bats to pytest
- **From:** S0 · 2026-12-21
- **What:** `docs/design.md` still names `bats` for shell tests in two places: the proposed tree in D1 ("tests/ shell (bats) and Python (pytest)") and the CI list in D18 ("ShellCheck, `bats`, ruff and pytest"). Plan decision D-6 replaced bats with pytest driving shell through subprocess (bats is not on the workstation, and the run-to-end allow list refuses direct `bash`). Both lines should say pytest + subprocess so a reader of the design does not add bats to CI.
- **Why parked:** S0 only builds files; the design text belongs to the decision-carry stage (S25) or the README stage, and S0's Artifacts do not include `docs/design.md`.
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/57

### Find out whether GitHub removes an unused JIT runner registration on its own
- **From:** S1 · 2026-12-20
- **What:** The GitHub spike kept one unused JIT registration on the private test repository (minted 2026-12-20T20:44Z, name prefix `runnerbox-spike-`, labels `self-hosted` and `runnerbox-spike`). Whether GitHub deletes it on its own decides whether the controller's deletion of offline registrations (design D4, "Offline registrations") is the mechanism or only a safety net. Run `python3 spikes/github/spike.py runner` with the state directory the local handoff file names: a 404 means GitHub removed it. Record the answer and the age in design D4, then delete the registration with `spike.py runner --delete` if it is still there.
- **Why parked:** the answer needs a wait of a day or more, longer than the stage session.
- **Dated:** 2026-12-22 and again 2027-01-04 · check: `spike.py runner` prints `GET runner 404` · pass: gone by either date (removed on its own; D4 keeps controller deletion as the safety net) · on failure: still listed on 2027-01-04 means no automatic expiry within 15 days; record that in D4 and delete it with `spike.py runner --delete`.
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/57

### Decide whether commit author identity counts as an estate detail in the history scan
- **From:** S1 · 2026-12-20
- **What:** `python3 tools/check.py --estate-patterns <file> --commits -- <revs>` scans each commit's author and committer lines on purpose, and pattern line 4 of the local estate-pattern file matches the author identity on every commit in this repository (S0's merged commit 932b9d6 included; content of every commit is clean). Consequences: the tracked pre-push hook (`tools/hooks/pre-push`, opt-in) would refuse every push once enabled, and the full-history scan in the release stage (S24, frozen decision D-24) cannot pass. The operator decides whether the author identity is meant to be an estate detail; then either the pattern is narrowed, or the scan leaves out identity lines and the identity is checked another way.
- **Why parked:** it changes S0's merged check entry point and a frozen decision's check (D-24), both outside the GitHub spike stage.
- **Went to:** dropped because already decided: the owner's account name is an accepted exception in the estate scans (amended decision D-24), and the release scan passed with it.

### Make the check entry point name missing controller runtime modules
- **From:** S6 · 2026-12-21
- **What:** `tools/check.py` checks that pytest, ruff and shellcheck are present, but not the controller's runtime modules `jwt` (`python3-jwt`) and `cryptography` (`python3-cryptography`) from design D4. When one is missing, the run shows a test import error instead of a named missing tool with its apt hint. S6 hit this: `python3-jwt` was not on the workstation and the operator had to install it with sudo mid-stage. Add both modules to the tool check, with the hint `apt install python3-jwt python3-cryptography`.
- **Why parked:** `tools/check.py` belongs to S0, outside S6's declared artifacts.
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/55

### Correct the hypervisor SSH note in the linux repo's CLAUDE.md
- **From:** S2 · 2026-12-21
- **What:** The sibling `linux` repo's CLAUDE.md says root and user SSH to the Proxmox hypervisor work from the operator's workstation by key. Both are refused (publickey); only the root password works, so every agent session needs the operator to type it into a shared SSH connection. Either authorise the workstation key on the hypervisor or correct the note, so agents stop assuming key access.
- **Why parked:** It belongs to the `linux` repo and its owner's access policy, not to this plan.
- **Went to:** dropped because not this repository's work, and it describes a private machine. It is still open: the note still says key access works. The operator should correct it, or authorise the key, in the `linux` repository.

### Make the controller's runner-registration listing a conditional request
- **From:** S12 · 2026-12-22
- **What:** The controller's GitHub client `runners()` call sends no conditional request (no ETag / If-None-Match), so the daemon's per-cycle registration listing costs one API quota call per served repository on every poll. Make it conditional (ETag, where a 304 does not count against the quota) or list registrations less often, once the live poll cost has been measured on the test VM.
- **Why parked:** The controller daemon stage (S12) kept to its scope; the poll cost is only measurable once the daemon runs live.
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/52

### Reword the estate-pattern match in the plan's run review before the release scan
- **From:** S5 · 2026-12-22
- **What:** `python3 tools/check.py --estate-patterns .git/info/estate-patterns` matches `.plan/RUN-REVIEW.md` line 17 (pattern line 4 of the local pattern file), committed in e5ca902 on `plan-runner-box`. `.plan/` is deleted at closeout, but the commit stays in history, so the full-history scan before release (`--commits -- --all`, S24) will flag it. Reword that line now, or plan the history finding into S24.
- **Why parked:** outside S5's files (`ci.yml`, `.gitleaks.toml`); the plan-review file belongs to the run review, not this stage.
- **Went to:** dropped because superseded by the same exception; the release scan passed, and the file goes away with `.plan/`.

### Record in design D4 that GitHub removes an unused JIT registration after about a day
- **From:** S8 · 2026-12-22
- **What:** The unused JIT registration kept by the GitHub spike (minted 2026-12-20T20:44Z) was still listed at 2026-12-22T01:46Z and gone at 02:06Z, about 29 hours after minting; `spike.py runner` printed `GET runner 404`. Nothing in this plan deleted it. Design D4, "Offline registrations", should say that GitHub removes them after about a day, so the controller's deletion after the idle timeout is what keeps the list clean in the short term and GitHub's is the safety net. D4 can also say that the runner adds no OS or architecture label when it connects.
- **Why parked:** the runner spike may only change D5, D6 and D7 of the design. One observation, not a documented limit.
- **Duplicates:** Find out whether GitHub removes an unused JIT runner registration on its own
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/57

### Check whether a CI-segment host can register its DHCP name in the router's DNS
- **From:** S10 · 2026-12-22
- **What:** Design D8 layer 1 says handing out a public resolver prevents this, but the resolver a client uses and the name it sends in its DHCP request are separate: dnsmasq normally adds its DHCP clients' names to its own DNS, so a rooted box might give itself a name that LAN clients resolve. Not tested. On a router with the segment, request a lease from the box with a made-up hostname and look it up from a LAN host. If it resolves, make dnsmasq ignore names from the CI pool (`dhcp-ignore-names` with a tag; find how OpenWrt sets it), add that to `network/openwrt/ci-segment.sh` and correct D8; if not, record that in D8.
- **Why parked:** needs a live router, which S10 may not touch.
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/59

### Reword the estate-pattern match in S5's ledger evidence before the release scan
- **From:** S10 · 2026-12-22
- **What:** `.plan/LEDGER.md` line 674 matches line 4 of the local estate-pattern file and is already on `plan-runner-box`, so the full-history scan before release (S24) will flag it. Reword the line now, or plan the history finding into S24.
- **Why parked:** the line belongs to S5, not S10.
- **Duplicates:** Reword the estate-pattern match in the plan's run review before the release scan
- **Went to:** dropped because the same match and the same answer as the entry above.

### Refuse a box config with no heartbeat URL
- **From:** S15 · 2026-12-22
- **What:** Nothing refuses a box config with no `HEARTBEAT_URL` line or an empty value, though design D11 calls it required: the controller only logs an error and runs with no heartbeat. Decide whether the installer or the controller should refuse it.
- **Why parked:** changes config validation outside the heartbeat stage's scope.
- **Went to:** dropped because already done: `config_check` in `install/lib/common.sh` requires `HEARTBEAT_URL`, and `runnerbox status` warns if it is removed later.

### Decide what the history scan may ignore for the estate match in S5's ledger evidence
- **From:** S15 · 2026-12-22
- **What:** One line of the S5 evidence in `.plan/LEDGER.md` matches line 4 of the local estate-pattern file (commit 7715e17, already pushed). The tracked-file scan exits 1 on `plan-runner-box` because of it, and the full-history scan before release (S24) will find it; history cannot be rewritten. Decide what that scan may ignore.
- **Why parked:** the line belongs to S5.
- **Duplicates:** Reword the estate-pattern match in S5's ledger evidence before the release scan
- **Went to:** dropped because decided by the same exception.

### Remove runner trees older than the previous one
- **From:** S19 · 2026-12-22
- **What:** `runner-upgrade` and the installer unpack each GitHub Actions runner version into its own tree on the box, and nothing ever deletes one. Only the current tree and the previous one (the way back) are needed, so older trees use up disk with every upgrade. Delete trees older than the previous one after a successful upgrade, never the tree the box pin names or the one before it.
- **Why parked:** the upgrade stage (S19) kept to its scope; the box works without it and disk use grows only with each runner version.
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/54

### Cap or move each slot's temporary directories
- **From:** S20 · 2026-12-23
- **What:** The slot unit (`install/systemd/runnerbox-slot@.service`) uses `PrivateTmp=yes`, so a job's `/tmp` and `/var/tmp` are on the root filesystem with no quota. A job can fill the root filesystem, which stops the controller's records and the journal from being written. Read from the unit file, not tried on a box. Put them on the slot's quota filesystem or a size-capped tmpfs, then update the disk row in `docs/threat-model.md`. Trying it on the live test VM (S23) would confirm it.
- **Why parked:** a documentation stage changes no unit files.
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/45

### Give a provisioner-built VM a way to run the root doctor
- **From:** S20 · 2026-12-23
- **What:** Neither `install/install.sh` nor `provisioners/proxmox-vm/provision.sh` sets a console password, and the admin user has no sudo, so on a VM the provisioner built there is no ready way to log in as root and run `runnerbox doctor` with its break-out probes (the timer still runs them) or `runner-upgrade`. Decide the supported way, implement or document it, and update the note in `README.md`.
- **Why parked:** a documentation stage changes no provisioner behaviour.
- **Went to:** dropped because already done: the provisioned VM's serial console logs root in (D-34), and `README.md`, the provisioner's README and `DECISIONS.md` say so.

### Turn on private vulnerability reporting when the repository is published
- **From:** S20 · 2026-12-23
- **What:** `SECURITY.md` tells reporters to use GitHub's private vulnerability reporting (Security tab). It is a repository setting and has to be on when the repository is made public, together with the licence decision.
- **Why parked:** publishing is out of this plan's scope.
- **Dated:** 2027-01-22 · check: `gh api repos/<owner>/<repo>/private-vulnerability-reporting` · pass: `enabled` is true once the repository is public · on failure: enable it in the repository's security settings
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/61

### Check that the weekly runner bump and Dependabot really run once the files are on main
- **From:** S22 · 2026-12-23
- **What:** `.github/workflows/runner-bump.yml` (Mondays 06:23 UTC) and `.github/dependabot.yml` (weekly, 7-day cooldown) only take effect on the default branch. The bump workflow was proven once from a throwaway branch through a temporary push trigger; its schedule and its run button, and Dependabot reading its file, were never seen working. If they silently don't run, the pinned runner ages until GitHub's cut-off.
- **Why parked:** the files reach `main` only with the plan's final merge.
- **Dated:** the first Tuesday at least 7 days after the plan's final merge to `main` · check: `gh run list --workflow runner-bump.yml --event schedule --limit 1` and the repository's Insights › Dependency graph › Dependabot page · pass: one scheduled run with conclusion success, and a Dependabot check of github-actions without an error (both are weekly, so one full week is enough) · on failure: read the run's log, and check that the setting "Allow GitHub Actions to create and approve pull requests" is still on
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/60

### Correct the Proxmox provisioner's README: it has been tested on a real host
- **From:** S23 · 2026-12-23
- **What:** `provisioners/proxmox-vm/README.md` still says that the provisioner was never tested on a real host. The live verification ran it there three times, the last two with a clean `doctor`. Say so, and name what was not covered: the flat-LAN firewall layer.
- **Why parked:** changing a file in the tarball changes its checksum, and v0.1.0 has to be the tarball that was verified.
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/56

### Report every matching commit in the estate-pattern history scan
- **From:** S24 · 2026-12-23
- **What:** `python3 tools/check.py --estate-patterns <file> --commits -- <revs>` prints `commit ?` and one match per pattern, however many commits match. `scan_commits` marks each commit with `\x1e`, and `str.splitlines()` splits on that character, so the commit id is never read. The exit code is still right. Split on `\n` instead, and add a test with two matching commits that expects both ids.
- **Why parked:** the fix changes the verified tarball, so it waits for the next release.
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/55

### Split DECISIONS.md: move the Installer area into install/
- **From:** S25 · 2026-12-23
- **What:** The root `DECISIONS.md` holds 51 entries; its format says an area that sits in one folder moves to its own file past roughly 40. Move the Installer area to `install/DECISIONS.md` in the same format and leave `Moved: install/DECISIONS.md` under the root heading.
- **Why parked:** The approved decision map named one target file, and 40 is a soft limit.
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/57

### The "treat the box as compromised" instructions put the new App key on the compromised box
- **From:** SF · 2026-12-23
- **What:** Severity high, defect. Files: `docs/operations.md`, `AGENTS.md`. Where: docs/operations.md:145-147 (slot-quarantined, Escalate), :294-295 (outside-layer-open, Escalate), :299-320 (Key rotation), :329-330 (Restore step 2); AGENTS.md:128-129. Problem: a hostile job got root on the box. The operator follows "rotate the App key and rebuild the box" in that order. Key rotation steps 2-5 copy the new key to `/dev/shm` on that box, install it as `/etc/runnerbox/app-key.pem` and have the box use it; only then is the old key deleted. The attacker now holds the new key, and the rebuilt box uses the same one. Restore step 2 links to the same procedure. AGENTS.md makes it firmer for an agent: "Before deleting an App key, confirm the box polls GitHub with the new one." Checked: re-read by the final review. Fix: add a "box may be compromised" order to Key rotation and link the two Escalate lines and Restore step 2 to it: delete the old key on GitHub, destroy the VM, generate a new key, give it only to the new box. Limit the AGENTS.md sentence to a routine rotation.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/39

### An upgrade that waited for a job can quarantine that job's slot
- **From:** SF · 2026-12-23
- **What:** Severity high, defect. Files: `install/lib/upgrade.sh`, `install/lib/users.sh`, `install/libexec/reset-slot`. Where: upgrade.sh:50 `busy_slots` and :59 `wait_until_idle`; users.sh:168-172 (`ensure_dir "$RB_SLOTS_DIR/$slot"` in `step_users`); reset-slot:190-199 `wipe`, :219 and :226-235 in `verify`. Problem: "Idle" means only that no `jit` file exists. The reset deletes the home, then the `jit` file, and then still searches every writable mount twice, which takes seconds. The installer goes on as soon as `jit` is gone, and `step_users` finds the home missing and creates it again, owned by the slot user. The running reset sees that directory as something that survived and writes the `quarantined` marker. The slot stays out until root removes the marker or the box reboots; `restart_slot` treats a quarantine as acceptable, and `doctor` then reports it. This is the normal upgrade path when a job was running, and only that path: slots that were already waiting are not affected. The same window exists for `xdg/N` when `install_runtime_dirs` runs `systemd-tmpfiles --create` (only when SLOTS changes). Checked: reproduced on a staged root with a slowed disk search (9 of 16 rounds); not run on a real box. Fix: do not create the slot home in `step_users`. The reset already creates it and joins it to the disk quota project, so `slot_disk_cap` only has to set the limit, looking the mount up from `$RB_SLOTS_DIR`. For `xdg/N` too, count a slot as idle only once it is `ready` or `quarantined` as well as without a `jit`.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/40

### A suspended or uninstalled App is reported as a GitHub outage, with healthy pings for ever
- **From:** SF · 2026-12-23
- **What:** Severity high, defect. Files: `controller/runnerbox/daemon.py`, `controller/runnerbox/github.py`, `docs/operations.md`. Where: daemon.py:403 (`cycle`, `except (Degraded, ApiError)`); github.py:305 (`installation_token`) and :381 (`_send`, only 401 is `CredentialRejected`); health.py:134 and :148; docs/operations.md:183. Problem: the installation is suspended or removed, so the cached token gets a 401 and `POST /app/installations/<id>/access_tokens` then answers 403 or 404. That is an `ApiError`, which `cycle` turns into `degraded`. `degraded` is a success ping, and `queue-stuck` cannot fire because `report.jobs` stays None. The box serves nothing and the heartbeat stays green indefinitely. `docs/operations.md` lists "App suspended or uninstalled" under `credential-rejected`, and design D3 names "suspended App" as that state. The same happens for any other lasting 4xx, such as a missing App permission. Checked: reproduced against the repository's own fakes; re-run by the final review; the exact status GitHub sends is assumed. Fix: raise `CredentialRejected` for 403 (not a rate limit) and 404 on the two App-JWT calls, the installation lookup and the token mint.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/41

### A truncated or non-JSON answer from GitHub crashes the controller, and five crashes stop it for good
- **From:** SF · 2026-12-23
- **What:** Severity medium, defect. Files: `controller/runnerbox/github.py`, `controller/runnerbox/daemon.py`, `install/systemd/runnerbox-controller.service`. Where: github.py:410 (`_once`: `e.read()` runs inside an `except` clause, so its sibling clauses do not cover it); :348 (`_request`, `resp.json()`); daemon.py:724 (`run`, `cycle()` has no guard). Problem: a 502 whose body is cut off or stalls raises `IncompleteRead` or `TimeoutError`; a 200 with an HTML body raises `JSONDecodeError`. `cycle` catches neither, so the process dies. A TLS error while reading an answer (`ssl.SSLError`, a plain `OSError`) is not in `_once`'s list either. If GitHub keeps answering that way, `RestartSec=10s` with `StartLimitBurst=5` in 10 minutes puts the unit in `failed`, and the box stays down after GitHub recovers. The daemon's docstring says "GitHub trouble never crashes the loop". Checked: reproduced against the repository's own fakes; re-run by the final review. Fix: read the error body inside a guarded block, catch `OSError` there, and turn an undecodable 2xx body into `Degraded`.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/41

### One repository's 4xx stops hand-outs for every repository
- **From:** SF · 2026-12-23
- **What:** Severity medium, defect. Files: `controller/runnerbox/daemon.py`. Where: daemon.py:498 and :511 (`_github`, per-repository calls with no guard); :530-545 (`_hand_off`, no `except ApiError`). Problem: two repositories have queued jobs, and GitHub refuses the JIT mint (or the runner list) of one with a 403, 404 or 422. The `ApiError` ends the whole cycle. `_last_repo` does not change, so the same repository goes first in every cycle and the healthy one never gets a slot. The state is `degraded`, so the ping stays green. A repository deleted or taken out of the installation does the same to all others for up to `REPO_CACHE_SECONDS` (5 minutes). Checked: reproduced against the repository's own fakes; re-run by the final review. Fix: catch `ApiError` per repository in the listing and in `_hand_off`, log it and go on with the others.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/41

### A reload with a damaged key reports success, then the controller crash-loops and stays down
- **From:** SF · 2026-12-23
- **What:** Severity medium, defect. Files: `controller/runnerbox/daemon.py`, `controller/runnerbox/github.py`. Where: daemon.py:367-384 (`reload`) and :767 (`load`); github.py:270 (`from_config` only reads the text) and :289 (`app_jwt`). Problem: during key rotation a truncated or wrong PEM is installed and the unit reloaded. `reload` logs "reloaded the config and the App key" and drops the working client. The next request raises `jwt.exceptions.InvalidKeyError`, which `cycle` does not catch. Each restart hits the same error, with exit code 1 instead of 2, until the start limit stops the unit. The code promises "reload failed, keeping the running config", and the unit's comment promises exit 2 for an unreadable key. A key file with non-ASCII bytes (DER) fails earlier, with an uncaught `UnicodeDecodeError` in `reload` itself. Checked: reproduced against the repository's own fakes; re-run by the final review. Fix: parse the key in `GitHubClient.from_config` and raise `ConfigError` when that fails; `reload` and `main` already handle that error.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/41

### With the drain flag set, stuck jobs never raise an alert
- **From:** SF · 2026-12-23
- **What:** Severity medium, defect. Files: `controller/runnerbox/daemon.py`, `controller/runnerbox/health.py`, `docs/operations.md`. Where: daemon.py:509 (`_github` returns before it lists the queued jobs); :609 (`report_health` gets `jobs=None`); docs/operations.md:77-84. Problem: an installer killed with `kill -9` leaves `/run/runnerbox/drain`. From then on the box hands out nothing, but each cycle has `jobs=None`, so `oldest_queued` is None and the ping is "healthy", however long jobs wait. `drain-stale` is only a warning in `status` and `doctor`, which nobody is prompted to run. Design D15 defines healthy as "the oldest queued matching job is younger than `QUEUE_ALERT_MINUTES`", and the operations page gives the drain flag as the first cause to check for a `queue-stuck` alert. `runnerbox status` also says `queued jobs: 0` meanwhile. Checked: reproduced against the repository's own fakes; re-run by the final review. Fix: list the queued jobs before the `if not report.minting: return`, and skip only the hand-out.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/44

### Bad config values are found only after the box has been changed
- **From:** SF · 2026-12-23
- **What:** Severity medium, defect. Files: `install/lib/common.sh`, `install/lib/hardening.sh`, `install/lib/node_exporter.sh`, `DECISIONS.md`. Where: common.sh:214 `config_check`; hardening.sh:26 `read_network_config`, called at :229; node_exporter.sh:107-115. Problem: `TRUSTED_SSH_CIDR`, `ROUTER_WAN_IP` and `METRICS_LISTEN` are checked in the sixth step. By then the new package, slot scripts and `box.env` are in place. An upgrade with a typo exits 1 (not 2, "bad config") and leaves the bad file installed. The old controller keeps running until its next restart, and with a bad `METRICS_LISTEN` it then refuses the file and stays down. The clash between `METRICS_LISTEN` port 9100 and `NODE_EXPORTER=yes` is found one step later still. Values only the controller reads, such as `POLL_INTERVAL=30s`, are never checked: the units step stops the working controller and the new one exits 2, so the box goes silent. DECISIONS.md, Installer: "bad network config values stop the installer before any change". Checked: reproduced with the real installer on a staged root. Fix: call `read_network_config` and the node_exporter checks from `config_check`, so they exit 2 before `step_upgrade_begin`. For the controller's own keys, load the new config with the release's `Settings.from_config` before anything is replaced, or add those keys to `config_check`.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/43

### The holder of the admin key can become root during an installer run
- **From:** SF · 2026-12-23
- **What:** Severity medium, defect. Files: `install/lib/users.sh`, `install/lib/common.sh`. Where: users.sh:137-138 `ensure_admin`; common.sh:161-166 `put_file` and :142 `ensure_dir`. Problem: root writes `authorized_keys` through a temporary file inside `~/.ssh`, which the admin user owns. Between `mktemp` and the following `cat >`, `chown` and `chmod`, a process of the admin user can replace the temporary file with a link. Root then writes through the link and gives the target to the admin user, for example `/etc/sudoers` or `/usr/local/bin/runnerbox`. The kernel's protected-symlinks rule does not apply, since the directory is not sticky. The admin only has to change `authorized_keys` first, so that the installer writes it, and leave a loop running until the next upgrade. DECISIONS.md (Access) and the threat model say this account has no way to root and that a stolen key only reads the journal and status. Checked: the overwrite reproduced as one user; the change of owner read only. Fix: write the keys as the admin user (`setpriv --reuid --regid --clear-groups`), or keep them in a root-owned file such as `/etc/ssh/authorized_keys.d/<admin>` and point `AuthorizedKeysFile` there. The second also needs a change in `harden_ssh` and in the clean-up of old keys.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/42

### The third installer re-run within ten minutes leaves the controller stopped
- **From:** SF · 2026-12-23
- **What:** Severity medium, defect. Files: `install/systemd/runnerbox-controller.service`, `install/lib/upgrade.sh`, `install/lib/units.sh`, `controller/runnerbox/cmd_runner_upgrade.py`. Where: runnerbox-controller.service:8-9; upgrade.sh:91; units.sh:48 `restart_all`; cmd_runner_upgrade.py:140. Problem: the unit allows five starts in ten minutes, and systemd counts manual ones. Each re-run starts the controller twice, `runner-upgrade` once. A fresh install and two re-runs use all five, for example while fixing what `doctor` reports. The third re-run's first restart stops the controller and is refused the start; the installer prints only a warning and goes on, and `restart_all` then fails with exit 1. The controller stays failed, a further re-run fails the same way, and the box hands out nothing until the ten minutes pass or someone runs `systemctl reset-failed`, which no guide mentions. Checked: systemd's limit reproduced with a throwaway user unit; starts per run counted from the code. Fix: run `systemctl reset-failed runnerbox-controller.service` (ignoring its result) just before each of the three restarts. It clears the counter.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/43

### The documented upgrade fails when the admin key file is gone
- **From:** SF · 2026-12-23
- **What:** Severity medium, defect. Files: `install/lib/preflight.sh`, `install/lib/controller.sh`, `install/lib/hardening.sh`, `docs/operations.md`, `docs/guide/install.md`. Where: preflight.sh:128-130 `_check_inputs`; controller.sh:47-52 `install_config` (rewrites only the App key's path); hardening.sh:207-214 `end_provisioning_access`. Problem: `ADMIN_SSH_KEYS_FILE` must exist on every run, but nothing keeps it. (a) If it names a login account's file, such as `/home/ubuntu/.ssh/authorized_keys` or `/root/.ssh/authorized_keys`, the first install deletes that file itself. (b) If it was staged on `/run` beside the App key, it is gone after a reboot. The upgrade in operations.md (`--config /etc/runnerbox/box.env`) then stops with exit 3, "no SSH public key". So does a re-run after a first install that failed late. Checked: reproduced on a staged root. Fix: treat it like the App key: copy it to `/etc/runnerbox/admin-keys.pub`, have `install_config` write that path, and accept the installed copy in preflight when the configured file is missing.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/43

### Key rotation loses the new key: systemd deletes it from /dev/shm about ten seconds after the copy
- **From:** SF · 2026-12-23
- **What:** Severity medium, defect. Files: `docs/operations.md`. Where: docs/operations.md:303-314 (Key rotation, steps 2 and 3). Problem: step 2 runs `scp` as the admin user to `/dev/shm/new-key.pem`; step 3 is done as root on the console. When the `scp` session ends and the admin has no other session, systemd-logind's `RemoveIPC=yes` (the default) removes every file that user owns in `/dev/shm`, after `UserStopDelaySec` (10 s). Step 3's `install` then fails with "cannot stat", and it fails again on every retry. The likely workaround is to put the key on a disk, which the project forbids. Checked: from systemd's manual and source; not tried on a box. Fix: tell the operator to open an SSH session to the box first and keep it open until step 3 is done, and say why.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/39

### A job can start a user manager outside its slot's sandbox and memory cap
- **From:** SF · 2026-12-23
- **What:** Severity medium, design. Files: `install/systemd/runnerbox-slot@.service`, `install/libexec/reset-slot`, `install/lib/users.sh`. Where: runnerbox-slot@.service:47-55 (nothing hides `/run/dbus`); users.sh:106-112 `restrict_user` (removes the linger file only when the installer runs); reset-slot:190 `wipe` (does not touch it). Problem: a job calls `SetUserLinger` for its own uid on the system bus. logind's shipped policy allows that for any user. logind then writes `/var/lib/systemd/linger/rbslotN` and starts `user@<uid>.service`, where the job can run programs outside the slot unit: no `MemoryMax=`, no process hiding, no private `/tmp`. The firewall still holds, since it matches the uid. The reset kills those processes, but `/run/user/<uid>` is a mounted directory owned by the slot user, so the search should report it as a stray and quarantine the slot. The linger file belongs to root, so the reset never sees it, and logind starts the manager again at boot: the documented "a reboot clears the marker" would not help. Design D10 says "no lingering, no `user@` manager". Checked: checked in parts, not end to end. Fix: needs a decision: `InaccessiblePaths=-/run/dbus` in the slot unit is the likely one (rootless Docker here uses cgroupfs and should not need the bus), to be proven with a real job. Also remove `/var/lib/systemd/linger/$user` in the reset.
- **Why parked:** found by the final review; fixing it needs a choice, which that stage does not make.
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/45

### A job can write straight to the journal, without the untrusted mark
- **From:** SF · 2026-12-23
- **What:** Severity medium, design. Files: `install/systemd/runnerbox-slot@.service`, `AGENTS.md`, `docs/threat-model.md`. Where: runnerbox-slot@.service:47-55; run-slot:103-112 `copy_tail` (the only place that adds the mark). Problem: `/run/systemd/journal/socket` and `/dev/log` are open to every user and stay reachable from the slot. A job can log `reset-slot: slot 1: ready`, or an instruction aimed at an agent, and `journalctl -u runnerbox-slot@1` shows it among the box's own lines with no `[untrusted ...]` mark. It also gets around the 64 KiB cap on each log file. AGENTS.md tells agents to recognise job text by that mark, and the threat model lists the mark as the control against forged lines. Checked: the sockets are reachable under the unit's main sandbox settings; not tried from a real slot. Fix: needs a decision: hide the sockets from the slot (`InaccessiblePaths=` on `socket`, `dev-log`, `stdout` and `syslog` in `/run/systemd/journal`; the unit's own output is connected before that applies), or say in AGENTS.md and the threat model that only lines from another `_UID` are the box's own.
- **Why parked:** found by the final review; fixing it needs a choice, which that stage does not make.
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/45

### A reboot clears the outside-layer flag, and jobs can run for 2 to 17 minutes before the next probe
- **From:** SF · 2026-12-23
- **What:** Severity medium, design. Files: `controller/runnerbox/daemon.py`, `controller/runnerbox/cmd_doctor.py`, `install/systemd/runnerbox-probe.timer`, `docs/operations.md`, `docs/threat-model.md`. Where: daemon.py:209 (the flag lives in `/run`) and :451 (`_stop_flags`: no flag means minting); cmd_doctor.py:543; runnerbox-probe.timer (`OnBootSec=2min`, `RandomizedDelaySec=15min`). Problem: a probe got through and hand-outs stopped. The box reboots, `/run` is empty, and the controller mints from its first cycle although the layer is still open. The random delay applies to `OnBootSec=` too, so the first probe comes 2 to 17 minutes after boot; the threat model says two. The operations page says "The box hands out no job until a clean probe run", which a reboot breaks. The box's own nftables rules still hold in that window. Checked: the loss of the flag reproduced; the delay from systemd's manual. Fix: needs a decision: keep the flag on disk (for instance in `/var/lib/runnerbox`), or have boot start with the flag set so the first clean probe run opens the box. Either way, take the random delay off the boot trigger.
- **Why parked:** found by the final review; fixing it needs a choice, which that stage does not make.
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/46

### A slow GitHub makes the watchdog kill the controller in the middle of a cycle
- **From:** SF · 2026-12-23
- **What:** Severity medium, design. Files: `controller/runnerbox/daemon.py`, `controller/runnerbox/github.py`, `install/systemd/runnerbox-controller.service`. Where: daemon.py:724-730 (`run` pings only after the whole cycle and while it waits); github.py:373-403 (`_send` may take 4 x 15 s plus backoff, or 3 x 60 s of `Retry-After`, per request); `WatchdogSec=5min`. Problem: during a brownout each request succeeds on its fourth try, or each gets one `Retry-After: 60`. Every request stays inside the client's own limits, but about six of the first kind or five of the second pass 300 s without a `WATCHDOG=1`. systemd aborts the controller, the next run meets the same GitHub, and no cycle finishes: no heartbeat, no status file, and hand-outs only if the kill comes late enough. An outage that should read `degraded` looks like a dead box. Checked: 454 simulated seconds without a ping reproduced; the kill read only. Fix: needs a decision: ping the watchdog between requests and during the client's sleeps (simple, but then only a hung request is caught), or give the cycle a time budget below `WatchdogSec` and end it as `degraded`.
- **Why parked:** found by the final review; fixing it needs a choice, which that stage does not make.
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/47

### Restarting runnerbox-nft restarts every slot at once
- **From:** SF · 2026-12-23
- **What:** Severity low, defect. Files: `docs/operations.md`, `DECISIONS.md`, `install/lib/units.sh`, `install/systemd/runnerbox-slot@.service`. Where: docs/operations.md:142 and :361-362; DECISIONS.md, Installer, "Slots restart one by one"; units.sh:47 `restart_all`; runnerbox-slot@.service:8 (`Requires=runnerbox-nft.service`). Problem: systemd passes a restart on to units that `Requires=` the restarted one. (1) The operations page tells the operator to run `systemctl restart runnerbox-nft` for one unusable slot, and does not say that it cuts off every running job. (2) In an upgrade, `restart_all` restarts that unit, so all slots restart together before the slot-by-slot pass, and "one by one" does not hold. The box is drained then, so no job is lost. Checked: from systemd's manual and plan decision D-30. Fix: warn in the operations page (or use `nft -f /etc/runnerbox/runnerbox.nft`, which cuts nothing off), and correct the DECISIONS.md line.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/56

### The per-slot free-space guard measures the slot's own quota, not the disk
- **From:** SF · 2026-12-23
- **What:** Severity low, defect. Files: `controller/runnerbox/daemon.py`, `controller/runnerbox/slots.py`. Where: daemon.py:466 (`_disk_low`, `statvfs` on the slot home); :674 (`_slot_filesystem_low`, the right path, used for health only); install/lib/users.sh:100-101 and reset-slot:263 set the project quota on that home. Problem: on XFS with an enforced project quota, `statvfs` on the slot home returns the quota's numbers. On Linux 6.8, Ubuntu 24.04's release kernel, free space is the quota minus what the slot uses, even when the disk has less. A free slot has just been wiped, so it always looks nearly 100 % free. With the slot disk at 5 % the health check fails with `disk-low`, but the slot is still handed out and the job runs out of space. Plan D-22 and the operations page say no slot is handed out below the threshold. Checked: read in the Linux 6.8 source; not measured on a box. Fix: treat every free slot as low when `_slot_filesystem_low()` is true, besides the per-home check.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/48

### A killed doctor takes a slot out of service unseen, and the next doctor can return it without a reset
- **From:** SF · 2026-12-23
- **What:** Severity low, defect. Files: `controller/runnerbox/cmd_doctor.py`, `controller/runnerbox/slots.py`. Where: cmd_doctor.py:554 (`_take_hold` takes over a dead process's marker) and :602-615 (`held_slot` resets only when `used`); slots.py:49 (`usable` includes `HELD`). Problem: `doctor` is killed with SIGKILL during the slot probes. Its `hold` marker stays, the slot is never handed out, and no health reason names it. The next root `doctor` takes the marker over. If the controller then finishes no cycle in time (it may be waiting out a rate limit), `_confirmed` is False, so the marker is removed without a reset. The slot is `free` again with what the first run left, possibly its Docker daemon, which may live up to 600 s in the same runtime directory. "The slot is reset as root before every use" no longer holds; the leftovers are doctor's, not a job's. Checked: reproduced against the repository's own fakes; re-run by the final review. Fix: have `_take_hold` report a take-over, and in that case run `_give_back` before the marker is removed.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/50

### The reset does not see a process whose main thread has ended
- **From:** SF · 2026-12-23
- **What:** Severity low, defect. Files: `install/libexec/reset-slot`. Where: reset-slot:115-141 `slot_pids`, the test at :131. Problem: a process whose first thread has exited while others still run shows `State: Z` in `/proc/<pid>/status`. `slot_pids` skips every `Z`, so the reset neither kills it nor counts it, and can mark the slot ready beside it. systemd normally kills everything in the slot's control group first, so this needs a process outside that group (see the user manager finding). It does break the rule that the reset verifies and quarantines whatever survives. Checked: reproduced. Fix: also read the `Threads:` line and skip a `Z` only when it is 1 or less. `Threads:` comes after `Uid:`, so the loop must not stop at `Uid:`.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/45

### A second signal can cut the abort short and leave the drain flag set
- **From:** SF · 2026-12-23
- **What:** Severity low, defect. Files: `install/install.sh`. Where: install.sh:71-84 `on_exit` and the traps. Problem: `on_exit` leaves HUP, INT and TERM active. A second signal to the process group within a few milliseconds, as a closing terminal can send, kills the subshell that is about to remove the drain flag, and the installer exits without retrying. The box then takes no job until root removes the flag; `status` shows it. `cmd_runner_upgrade.py:237` guards against exactly this. Checked: reproduced, rare (2 of 63 rounds). Fix: `trap '' HUP INT TERM` as the first line of `on_exit` after `rc=$?`; the subshell inherits it.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/49

### Failover misses jobs that wait inside a run already in progress
- **From:** SF · 2026-12-23
- **What:** Severity low, defect. Files: `controller/runnerbox/cmd_failover.py`. Where: cmd_failover.py:66 (`queued_run_commands`, `--status queued` only). Problem: the box dies while a run has one finished job and a second one queued for the box. GitHub lists that run as `in_progress`, so `failover --off` prints "no queued runs" and the job waits up to 24 hours. The controller knows this case: `github.py:505` reads both states because "a multi-job run's later jobs queue while the run is in progress". Checked: read in the code; not run. Fix: list `in_progress` runs too and name those that have a queued job.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/51

### The printed "cancel && rerun" line re-runs before the cancel has finished
- **From:** SF · 2026-12-23
- **What:** Severity low, defect. Files: `controller/runnerbox/cmd_failover.py`. Where: cmd_failover.py:78 (`queued_run_commands`). Problem: `gh run cancel` returns once GitHub accepts the request, not once the run has ended, and GitHub refuses to re-run a run that has not completed. The second half of the line can then fail, which leaves the run cancelled and not re-run. Checked: read in the code; GitHub's timing is assumed. Fix: print `gh run cancel <id> ...; gh run watch <id> ...; gh run rerun <id> ...`, so the re-run waits for the end.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/51

### Failover prints workflow names raw inside lines the operator is told to run
- **From:** SF · 2026-12-23
- **What:** Severity low, defect. Files: `controller/runnerbox/cmd_failover.py`. Where: cmd_failover.py:77 (`queued_run_commands`) and :141. Problem: anyone with write access to a repository chooses the workflow's name, and a quoted YAML name can hold a newline. A name such as `"ci\ncurl ... | sh"` ends the `#` comment and puts its own command among the lines under "To move queued runs, run these". Terminal control characters pass too. `status` and `doctor` clean such text with `cmd_status.clean`; this command does not. Checked: reproduced against the repository's own fakes; re-run by the final review; whether GitHub keeps a newline in a name is not known. Fix: pass both names through `cmd_status.clean`.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/51

### doctor writes the outside-layer flag through a symbolic link, as root
- **From:** SF · 2026-12-23
- **What:** Severity low, defect. Files: `controller/runnerbox/cmd_doctor.py`. Where: cmd_doctor.py:543-544 (`run_root_probes`). Problem: `/run/runnerbox` is writable by the controller's group. A compromised controller plants `outside-layer-open` as a dangling link; when a probe gets through, an interactive root `doctor` creates the link's target, with fixed text, anywhere on the box. The timer's sandbox confines its own runs. `install/lib/upgrade.sh:19` guards the drain flag against exactly this ("a link planted under the flag's name is replaced, never followed"). Checked: reproduced against the repository's own fakes; re-run by the final review. Fix: write a temporary file and rename it over the flag, as `drain_on` does.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/46

### The conditional-request cache is never emptied
- **From:** SF · 2026-12-23
- **What:** Severity low, defect. Files: `controller/runnerbox/github.py`. Where: github.py:349-350 (`_request`, `self._etags`). Problem: every workflow run ever seen queued or in progress leaves its decoded job list in memory until the next reload or restart. That is about 33 MiB per 1000 runs of four 12-step jobs. All runs of the served repositories count, those on hosted runners too, and the controller's unit has no memory limit. A busy account can use up the 1 GB meant for the box itself. Checked: reproduced against the repository's own fakes; re-run by the final review. Fix: after each `queued_jobs`, drop that repository's `/runs/<id>/jobs` entries whose run is no longer listed.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/52

### On a busy one-slot box the metrics page gets no job durations until the queue is empty
- **From:** SF · 2026-12-23
- **What:** Severity low, defect. Files: `controller/runnerbox/demand.py`, `controller/runnerbox/metrics.py`. Where: demand.py:160 (`next_name` counts from the names in use now); metrics.py:219 (`observe`: a job is looked up again once its runner's name is no longer held). Problem: when the previous runner is gone, the sequence starts again at 1, so each runner is `runnerbox-<box>-1-1`. The metrics code sees that name still held and never looks up the finished job. While one job follows another, `runnerbox_job_duration_seconds` stays still; past 500 jobs waiting for a lookup, new ones are dropped. With two or more slots a name can come back too, whenever no other runner is held at that moment. Checked: reproduced against the repository's own fakes; re-run by the final review. Fix: in `Daemon`, keep the highest sequence number used and pass it to `next_name`, so a name is not reused while the controller runs.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/53

### DNS_RESOLVER does nothing on a box the provisioner did not build
- **From:** SF · 2026-12-23
- **What:** Severity low, defect. Files: `install/box.env.example`, `docs/guide/install.md`. Where: box.env.example:37 ("the DNS resolver jobs may use"); docs/guide/install.md:170 and :226-236. Problem: on the "Without Proxmox" path the operator sets a public resolver in `box.env`. The installer never applies or checks it, and the steps do not say to set the VM's resolver. The VM keeps its DHCP resolver, normally the router. Behind a correct outside layer that address is refused, so name resolution fails even though the config looks right; without one, jobs can query the LAN's names through the box's DNS stub. The threat model mentions the second case; the key and the guide suggest the opposite. Checked: read in the code; not run. Fix: say in the example that only the provisioner applies it, and add "set the VM's DNS resolver to a public one" to the guide's own-VM steps.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/56

### The documents that ship in v0.1.0 say there is no release and that nothing ran on a real machine
- **From:** SF · 2026-12-23
- **What:** Severity low, defect. Files: `README.md`, `SECURITY.md`, `docs/threat-model.md`. Where: README.md:11-15; SECURITY.md:19; docs/threat-model.md:113-114. Problem: README says "Status: before the first release" and that the tests never ran on a real machine; SECURITY says "There is no release yet"; the threat model says the installer, controller, hardening step and `doctor` "have been tested against stand-ins only". v0.1.0 is tagged and passed a live run on a VM. A reader cannot tell what was proven, or which parts still were not (upgrades, runner-upgrade, node_exporter, the metrics page, the OpenWrt script on a router). Checked: re-read by the final review. Fix: update the three passages with what the live run covered and what it did not.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/56

### CONTRIBUTING sends decisions to the design document and forbids the file AGENTS.md requires
- **From:** SF · 2026-12-23
- **What:** Severity low, defect. Files: `CONTRIBUTING.md`, `AGENTS.md`, `DECISIONS.md`. Where: CONTRIBUTING.md, "Recording decisions". Problem: it says to edit the entry in `docs/design.md` and "Do not add a second copy elsewhere", and never names `DECISIONS.md`. AGENTS.md:11 and the head of DECISIONS.md require an entry there in the same pull request. A contributor who follows CONTRIBUTING leaves the rules in force out of date. Checked: re-read by the final review. Fix: point the section to `DECISIONS.md`, with `docs/design.md` for the options weighed.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/57

### The estate scan of commits does not see what a merge commit changes
- **From:** SF · 2026-12-23
- **What:** Severity low, defect. Files: `tools/check.py`, `tools/hooks/pre-push`. Where: check.py:92 `scan_commits` (`git log -p` without `-m`, `-c` or `--cc`). Problem: a private host name typed while resolving a merge conflict exists only in the merge commit. `git log -p` prints no patch for merges, so both the pre-push hook and the full-history scan pass, and pushed history is never rewritten. The scan of tracked files would find it, but the hook does not run that one. Checked: checked on a merge commit of this repository. Fix: add `--cc` (or `-m`) to the `git log` call.
- **Why parked:** found by the final review, which found 27 fixable defects, over its limit of 5, so it fixed none (needs rework).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/55

### Exercise upgrade, rollback, runner-upgrade and slot removal on a real box
- **From:** SF · 2026-12-23
- **What:** The live verification covered a fresh install, a reboot, jobs and three drills. Never run on a real box: an installer re-run as an upgrade (drain, slot-by-slot restart), going back to an older release, `runner-upgrade` with a real `Runner.Listener --version` as `nobody`, removing slots that have run jobs (`userdel`, quota), a runner stopped by its idle timeout or its job time limit, and `docker://` actions. Build a box, run each once, and record the output. Do it after the upgrade defects found by the final review are fixed, since at least one of them (a slot quarantined after waiting for a job) is on this path.
- **Why parked:** it needs a live box, and the test VM was removed after the release.
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/58

### Exercise the metrics page and node_exporter on a real box
- **From:** SF · 2026-12-23
- **What:** Both are tested with stand-ins only. On a real box, set `METRICS_LISTEN` and `NODE_EXPORTER=yes`, scrape both from a trusted address during a job, and check that the slot's CPU and memory match its cgroup (`system.slice/system-runnerbox\x2dslot.slice/runnerbox-slot@N.service`), that node_exporter starts under its unit's sandbox, and that an address outside `TRUSTED_SSH_CIDR` is refused.
- **Why parked:** it needs a live box, and the live verification did not cover it.
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/58

### Run the OpenWrt segment script with --apply on a real router
- **From:** SF · 2026-12-23
- **What:** `network/openwrt/ci-segment.sh` was tested against a stub `uci` only. The batch it is based on ran on fw3 and fw4 VMs and, by hand, on one fw3 router; the script opens each section with set, delete, set, which never ran on OpenWrt. Two of the three hardware families in `network/openwrt/README.md` are untested. Run it with the timed revert, twice in a row, on one router, then run the root probes.
- **Why parked:** it changes a live router, which no code stage may touch.
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/59

### Require the CI check on main
- **From:** SF · 2026-12-23
- **What:** The ruleset "plan-runner-box: require CI check" covers only the plan branch, and `main` has no rule at all (checked on 2026-12-23). Once the plan branch is merged and deleted the ruleset protects nothing, and a pull request with a red `check` can be merged into `main`. Point the ruleset at the default branch, or make one like it there, requiring the status check `check` from GitHub Actions, then delete the old one.
- **Why parked:** it changes repository settings, and `ci.yml` reaches `main` only with the plan's final merge.
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/60

### Choose the licence and publish the repository
- **From:** SF · 2026-12-23
- **What:** The repository is private and has no LICENSE file. The owner chooses the licence; then add `LICENSE`, update the licence lines in `README.md` and `CONTRIBUTING.md` and the entry in `DECISIONS.md`, and make the repository public. Fix the high-severity findings of the final review first.
- **Why parked:** the licence is the owner's call and publishing is out of the plan's scope (decision D-18).
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/61

### Confirm on the first real deployment that a silent box raises an alert
- **From:** SF · 2026-12-23
- **What:** In the live verification the controller was stopped for 17 minutes, but the operator could not tell the heartbeat service's alert apart from other alerts, so silence has never been seen to reach a person. The fail ping was confirmed. On the first real box, give the check its own name and grace time, stop `runnerbox-controller` for longer than that, and confirm the alert arrives.
- **Why parked:** the test VM is gone, and the alert is sent by the operator's own heartbeat service.
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/58

### Stop runner-upgrade and the installer from running at the same time
- **From:** SF · 2026-12-23
- **What:** Nothing locks one against the other. Both use the same drain flag, and the first to end removes it, so the other can replace files while jobs are handed out. The guide only warns against it. Take one lock (`flock` on a file in `/run/lock`) in `install/install.sh` and `controller/runnerbox/cmd_runner_upgrade.py`, and refuse with a clear message when it is held.
- **Why parked:** the upgrade stage documented it and kept to its scope.
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/49

### Correct two places where the design document contradicts the code
- **From:** SF · 2026-12-23
- **What:** `docs/design.md`, lines 173-174 (D1), says a provisioner produces a box "with the outside filtering applied"; D12 (lines 853-857), `DECISIONS.md` and `provisioners/proxmox-vm/provision.sh` say it applies none and only checks it. Lines 949-953 (D15) list the reasons for a fail ping without the slot quarantined longer than `QUARANTINE_ALERT_MINUTES`, which `controller/runnerbox/health.py` sends and `DECISIONS.md` names. Correct both.
- **Why parked:** the design document is outside the final review's files.
- **Went to:** https://github.com/by-carlos/github-actions-runner-box/issues/57

## Proposed issue set

### P1 — Fix the App key rotation steps: a compromised box must never get the new key
- **Kind:** issue
- **Absorbs:** The "treat the box as compromised" instructions put the new App key on the compromised box; Key rotation loses the new key: systemd deletes it from /dev/shm about ten seconds after the copy
- **Shared cause:** the Key rotation section of `docs/operations.md` was written for a routine rotation only, and nobody walked through it on a box.
- **Links:** none
- **Body:** High severity. Two faults in `docs/operations.md`, section "Key rotation".
  1. **Compromised box.** The Escalate lines of `slot-quarantined` and `outside-layer-open`, and step 2 of "Restore", send the operator to Key rotation when a job may have got root. Its steps copy the new key to that same box and delete the old key last, so the attacker gets the new key, and the rebuilt box uses it too. `AGENTS.md` (last lines of "Operate") makes it firmer: "Before deleting an App key, confirm the box polls GitHub with the new one." Add a separate order for "the box may be compromised": delete the old key on GitHub, destroy the VM, generate a new key, give it only to the new box. Link the two Escalate lines and Restore step 2 to it, and limit the `AGENTS.md` sentence to a routine rotation.
  2. **Routine rotation.** Step 2 copies the key with `scp` to `/dev/shm` as the admin user. When that session ends and the admin has no other, systemd-logind (`RemoveIPC=yes`, the default) removes the user's files there after about 10 seconds, so step 3 fails with "cannot stat". Tell the operator to open an SSH session first and keep it open until step 3 is done, and say why. This comes from systemd's manual and source, not from a box: try it once.

  When done, remove the matching line from "Known problems" in `README.md`.

### P2 — An upgrade that waited for a running job can quarantine that job's slot
- **Kind:** issue
- **Absorbs:** An upgrade that waited for a job can quarantine that job's slot
- **Shared cause:** the installer calls a slot idle while its reset is still running, and both create the slot's home. The upgrade path was only tested against stand-ins.
- **Links:** none
- **Body:** High severity; this is the normal upgrade path when a job was running. `busy_slots` and `wait_until_idle` in `install/lib/upgrade.sh` take a slot as idle once its `jit` file is gone. `install/libexec/reset-slot` removes that file and then still searches every writable mount for seconds. Meanwhile `step_users` in `install/lib/users.sh` recreates the missing slot home; the reset sees it as something that survived and writes the `quarantined` marker. The slot stays out until root removes the marker or the box reboots. The same window exists for `/run/runnerbox/xdg/N` when `install_runtime_dirs` runs `systemd-tmpfiles --create` (only when `SLOTS` changes). Reproduced on a staged root with a slowed search (9 of 16 rounds), not on a real box.

  Fix: do not create the slot home in `step_users`. The reset already creates it and joins it to the quota project, so `slot_disk_cap` only sets the limit, looking the mount up from `$RB_SLOTS_DIR`. Also count a slot as idle only when it has no `jit` and is `ready` or `quarantined`. Add a test with a reset that is still running. When done, remove the matching line from "Known problems" in `README.md`.

### P3 — Make every GitHub or key failure end in the right state, not a crash or a false "healthy"
- **Kind:** issue
- **Absorbs:** A suspended or uninstalled App is reported as a GitHub outage, with healthy pings for ever; A truncated or non-JSON answer from GitHub crashes the controller, and five crashes stop it for good; One repository's 4xx stops hand-outs for every repository; A reload with a damaged key reports success, then the controller crash-loops and stays down
- **Shared cause:** the client (`controller/runnerbox/github.py`) and the cycle (`controller/runnerbox/daemon.py`) have no complete rule for which failure means what, so some fall into `degraded` (a success ping) and others are caught by nobody.
- **Links:** none
- **Body:** The first item is high severity, the others medium. All were reproduced against the fakes in `tests/fakes/`. The rule to reach: a rejected App is `credential-rejected`, one repository's refusal affects only that repository, GitHub trouble is `degraded`, a bad key is a config error, and none of them ends the process.
  1. **Suspended or uninstalled App.** Only a 401 raises `CredentialRejected`. A 403 or 404 on the App-JWT calls becomes an `ApiError`, which `cycle` turns into `degraded`: the box serves nothing and the heartbeat stays green for ever. Raise `CredentialRejected` for a 403 that is not a rate limit, and for a 404, on the installation lookup and the token mint (`installation_token`). The exact status GitHub sends is assumed.
  2. **Broken answers.** A cut-off or stalled error body (`_once`: `e.read()` inside an `except` clause), a TLS error while reading, or a 2xx with a non-JSON body (`_request`) raises something `cycle` does not catch. Five crashes in ten minutes leave the unit `failed`, even after GitHub recovers. Read the error body in a guarded block, catch `OSError`, and turn an undecodable 2xx into `Degraded`.
  3. **One repository's 4xx.** An `ApiError` from one repository's listing (`_github`) or JIT mint (`_hand_off`) ends the whole cycle, and the same repository goes first next time, so the others get no slot. Catch it per repository, log it and go on.
  4. **Damaged key on reload.** `GitHubClient.from_config` only reads the text, so `reload` reports success and the next request crashes with `InvalidKeyError`, again after each restart; a non-ASCII file raises `UnicodeDecodeError` in `reload` itself. Parse the key in `from_config` and raise `ConfigError`, which `reload` (keeps the running config) and `main` (exit 2) already handle.

  Add a test for each. When item 1 is done, remove the matching line from "Known problems" in `README.md`.

### P4 — Stop the admin user from becoming root during an installer run
- **Kind:** issue
- **Absorbs:** The holder of the admin key can become root during an installer run
- **Shared cause:** root writes a file inside a directory that a lower privilege owns.
- **Links:** none
- **Body:** Medium severity, security. `ensure_admin` in `install/lib/users.sh` writes `authorized_keys` through `put_file` (`install/lib/common.sh`), which makes a temporary file inside the admin's own `~/.ssh`. Between `mktemp` and the `cat >`, `chown` and `chmod` that follow, a process of the admin user can swap that file for a link; root then overwrites the target, for example `/etc/sudoers`, and gives it to the admin. The admin only has to change `authorized_keys` and leave a loop running until the next upgrade. `DECISIONS.md` and `docs/threat-model.md` say this account has no way to root. The overwrite was reproduced as one user; the change of owner was only read in the code.

  Fix, one of two: write the keys as the admin user (`setpriv --reuid --regid --clear-groups`), or keep them in a root-owned file such as `/etc/ssh/authorized_keys.d/<admin>` with `AuthorizedKeysFile` pointing there, which also changes `harden_ssh` and the clean-up of old keys. Check the other uses of `put_file` and `ensure_dir` for directories that root does not own.

### P5 — Make the documented installer re-run work on a box that is already running
- **Kind:** issue
- **Absorbs:** Bad config values are found only after the box has been changed; The third installer re-run within ten minutes leaves the controller stopped; The documented upgrade fails when the admin key file is gone
- **Shared cause:** the installer was proven live as a fresh install only; what a re-run finds on a working box was tested with stand-ins.
- **Links:** relates to P2
- **Body:** Medium severity. Three ways a re-run (upgrade, rollback or repair) fails or leaves the box down.
  1. **Config checked too late.** `TRUSTED_SSH_CIDR`, `ROUTER_WAN_IP` and `METRICS_LISTEN` are first checked in the sixth step (`read_network_config`, `install/lib/hardening.sh`), and the clash of `METRICS_LISTEN` port 9100 with `NODE_EXPORTER=yes` in `install/lib/node_exporter.sh`. By then the new code and `box.env` are in place, and the exit code is 1, not 2. Keys only the controller reads, such as `POLL_INTERVAL=30s`, are never checked: the working controller is stopped and the new one exits 2. Call those checks from `config_check` in `install/lib/common.sh`, before `step_upgrade_begin`, and load the new config with the release's `Settings.from_config` (`controller/runnerbox/daemon.py`) before anything is replaced. `DECISIONS.md` already promises "bad network config values stop the installer before any change". Reproduced on a staged root.
  2. **Start limit.** `runnerbox-controller.service` allows five starts in ten minutes, and manual ones count. A re-run starts the controller twice and `runner-upgrade` once, so a fresh install plus two re-runs use all five; the third leaves the controller stopped and exits 1. Run `systemctl reset-failed runnerbox-controller.service`, ignoring its result, just before each of the three restarts: `step_upgrade_begin` in `install/lib/upgrade.sh`, `restart_all` in `install/lib/units.sh`, and `controller/runnerbox/cmd_runner_upgrade.py`. The limit was reproduced with a throwaway unit; the starts were counted from the code.
  3. **Admin key file gone.** `_check_inputs` in `install/lib/preflight.sh` needs `ADMIN_SSH_KEYS_FILE` on every run, but the first install may delete it (`end_provisioning_access` in `install/lib/hardening.sh`, when it is a login account's own file), and a copy on `/run` is gone after a reboot. The upgrade in `docs/operations.md` then exits 3, "no SSH public key". Treat it like the App key: copy it to `/etc/runnerbox/admin-keys.pub`, have `install_config` in `install/lib/controller.sh` write that path into `box.env`, and accept the installed copy when the configured file is missing. Update `docs/operations.md` and `docs/guide/install.md`. Reproduced on a staged root.

### P6 — Alert on stuck jobs while the drain flag is set
- **Kind:** issue
- **Absorbs:** With the drain flag set, stuck jobs never raise an alert
- **Shared cause:** the cycle leaves early when it may not hand out jobs, before it collects what the health check needs.
- **Links:** relates to P11
- **Body:** Medium severity. An installer killed with `kill -9` leaves `/run/runnerbox/drain`. From then on `_github` in `controller/runnerbox/daemon.py` returns before it lists the queued jobs, so the health check (`controller/runnerbox/health.py`) gets `jobs=None`: the ping stays healthy however long jobs wait, and `runnerbox status` says `queued jobs: 0`. `docs/operations.md` names the drain flag as the first cause to check for a `queue-stuck` alert, which never comes. Reproduced against the fakes.

  Fix: list the queued jobs before the `if not report.minting: return`, and skip only the hand-out. Test that a drained box with a job older than `QUEUE_ALERT_MINUTES` sends a fail ping.

### P7 — Close the ways a job reaches outside its slot's sandbox
- **Kind:** issue
- **Absorbs:** A job can start a user manager outside its slot's sandbox and memory cap; A job can write straight to the journal, without the untrusted mark; Cap or move each slot's temporary directories; The reset does not see a process whose main thread has ended
- **Shared cause:** `install/systemd/runnerbox-slot@.service` hides processes and other slots, but leaves some of the host's services and an uncapped filesystem within reach; the reset trusts that nothing runs outside the unit.
- **Links:** none
- **Body:** Three of the four change the slot unit, and options there can break rootless Docker, so prove them together with real jobs on a box (plain, `container:`, `services:`, `docker build`). The firewall holds in all four cases, since it matches the uid.
  1. **User manager (medium, needs a decision).** A job can call `SetUserLinger` for its own uid on the system bus. logind then starts `user@<uid>.service`, outside the slot's `MemoryMax=`, process hiding and private `/tmp`, and again at every boot, because the reset never removes `/var/lib/systemd/linger/rbslotN`. The likely fix is `InaccessiblePaths=-/run/dbus` in the slot unit (rootless Docker here uses cgroupfs and should not need the bus), plus removing the linger file in `wipe` in `install/libexec/reset-slot`. Checked in parts, not end to end.
  2. **Journal (medium, needs a decision).** `/dev/log` and the sockets in `/run/systemd/journal` are reachable from a slot, so a job can log lines without the `[untrusted ...]` mark that `AGENTS.md` and `docs/threat-model.md` rely on, and past the 64 KiB cap. Either hide `socket`, `dev-log`, `stdout` and `syslog` with `InaccessiblePaths=`, or say in both documents that only lines from the box's own `_UID`s are its own. Not tried from a real slot.
  3. **Temporary directories.** `PrivateTmp=yes` puts a job's `/tmp` and `/var/tmp` on the root filesystem with no cap, so a job can fill it and stop the controller's records and the journal. Move them to the slot's quota filesystem or a size-capped tmpfs, and update the disk row in `docs/threat-model.md`. Read from the unit file, not tried.
  4. **Reset blind spot (low).** `slot_pids` in `install/libexec/reset-slot` skips every process in state `Z`, but one whose first thread has ended while others run shows `Z` too, so it is neither killed nor counted. Skip a `Z` only when `Threads:` is 1 or less; that line comes after `Uid:`, so the loop must not stop there. Reproduced. It matters for processes outside the unit's control group, as in item 1.

### P8 — Keep the outside-layer flag across a reboot, and write it safely
- **Kind:** issue
- **Absorbs:** A reboot clears the outside-layer flag, and jobs can run for 2 to 17 minutes before the next probe; doctor writes the outside-layer flag through a symbolic link, as root
- **Shared cause:** the flag that stops hand-outs is a plain file in `/run/runnerbox`, which a reboot empties and the controller's group can write to.
- **Links:** none
- **Body:** Where the flag lives settles both, so decide that first.
  1. **Reboot (medium, needs a decision).** A probe got through and hand-outs stopped; after a reboot the flag is gone, and `_stop_flags` in `controller/runnerbox/daemon.py` lets the first cycle hand out jobs with the layer still open. `RandomizedDelaySec=15min` in `install/systemd/runnerbox-probe.timer` applies to `OnBootSec=2min` too, so the first probe comes 2 to 17 minutes after boot. `docs/operations.md` promises no job until a clean probe run, and `docs/threat-model.md` says two minutes. The box's own nftables rules still hold meanwhile. Either keep the flag on disk (for instance in `/var/lib/runnerbox`), or start each boot with it set so the first clean probe run opens the box. Either way, take the random delay off the boot trigger and correct both documents.
  2. **Link (low).** `run_root_probes` in `controller/runnerbox/cmd_doctor.py` writes the flag through whatever is at its path. A compromised controller can plant a dangling link there, and an interactive root `doctor` then creates the link's target. Write a temporary file and rename it over the flag, as `drain_on` in `install/lib/upgrade.sh` does. Reproduced against the fakes.

### P9 — Stop the watchdog from killing the controller when GitHub is slow
- **Kind:** issue
- **Absorbs:** A slow GitHub makes the watchdog kill the controller in the middle of a cycle
- **Shared cause:** the client limits the time of each request, but nothing limits a whole cycle, and the watchdog is pinged only between cycles.
- **Links:** relates to P3
- **Body:** Medium severity, needs a decision. `run` in `controller/runnerbox/daemon.py` pings systemd only after a full cycle, while `_send` in `controller/runnerbox/github.py` may take 4 x 15 s plus backoff, or 3 x 60 s of `Retry-After`, per request. About five or six such requests pass `WatchdogSec=5min` in `install/systemd/runnerbox-controller.service`. systemd then kills the controller and the next run meets the same GitHub: no heartbeat and no status file, so an outage that should read `degraded` looks like a dead box. 454 simulated seconds without a ping were reproduced; the kill was only read.

  Options: ping between requests and during the client's sleeps (simple, but then only a hung request is caught), or give the cycle a time budget below `WatchdogSec` and end it as `degraded`.

### P10 — Do not hand out a slot when the slot disk is low
- **Kind:** issue
- **Absorbs:** The per-slot free-space guard measures the slot's own quota, not the disk
- **Shared cause:** `statvfs` on a directory under an XFS project quota returns the quota's numbers, not the disk's.
- **Links:** none
- **Body:** Low severity. `_disk_low` in `controller/runnerbox/daemon.py` checks each free slot's home. That slot has just been wiped, so it always looks nearly empty, even with the slot disk at 5 % free. The health check fails with `disk-low`, but slots are still handed out and jobs run out of space. `docs/operations.md` says no slot is handed out below the threshold. Fix: treat every free slot as low when `_slot_filesystem_low()` is true, besides the per-home check, and test it. Read in the Linux 6.8 source, not measured on a box.

### P11 — Give the drain flag one owner at a time, and always clear it on abort
- **Kind:** issue
- **Absorbs:** A second signal can cut the abort short and leave the drain flag set; Stop runner-upgrade and the installer from running at the same time
- **Shared cause:** the installer and `runner-upgrade` share one drain flag, `/run/runnerbox/drain`, and nothing records who set it.
- **Links:** relates to P6
- **Body:** Low severity.
  1. **Lock.** The installer and `runner-upgrade` can run together, and the first to end removes the flag, so the other may replace files while jobs are handed out. `docs/operations.md` ("Upgrading the runner") only warns against it. Take one lock (`flock` on a file in `/run/lock`) in `install/install.sh` and `controller/runnerbox/cmd_runner_upgrade.py`, refuse with a clear message when it is held, and update the guide.
  2. **Second signal.** `on_exit` in `install/install.sh` leaves HUP, INT and TERM active, so a second signal within milliseconds, as a closing terminal can send, kills the subshell that removes the flag; the box then takes no job until root removes it. Put `trap '' HUP INT TERM` right after `rc=$?`, as `cmd_runner_upgrade.py` already guards itself. Reproduced, rare (2 of 63 rounds).

### P12 — Reset a slot that a killed doctor left on hold
- **Kind:** issue
- **Absorbs:** A killed doctor takes a slot out of service unseen, and the next doctor can return it without a reset
- **Shared cause:** `doctor` takes over a dead run's hold marker without treating the slot as used.
- **Links:** none
- **Body:** Low severity. When `doctor` is killed with SIGKILL during the slot probes, its `hold` marker stays: the slot is never handed out, and no health reason names it. The next root `doctor` takes the marker over (`_take_hold` in `controller/runnerbox/cmd_doctor.py`), and if the controller finishes no cycle in time, `held_slot` removes it without a reset. The slot is `free` with the first run's leftovers, possibly its Docker daemon, which breaks the rule in `DECISIONS.md` that a slot is reset before every use. Reproduced against the fakes.

  Fix: have `_take_hold` report a take-over, and in that case run `_give_back` before the marker is removed. Also show a hold whose process is dead in `runnerbox status`.

### P13 — Make `runnerbox failover` list every waiting run and print safe, working commands
- **Kind:** issue
- **Absorbs:** Failover misses jobs that wait inside a run already in progress; The printed "cancel && rerun" line re-runs before the cancel has finished; Failover prints workflow names raw inside lines the operator is told to run
- **Shared cause:** `queued_run_commands` in `controller/runnerbox/cmd_failover.py` was built on its own early in the project, without what the GitHub client and `status` learned later.
- **Links:** none
- **Body:** Low severity, one function.
  1. It lists runs with `--status queued` only. A run with one finished job and one queued for the box is `in_progress`, so the command says "no queued runs" and the job waits up to 24 hours. List `in_progress` runs too, and name those that have a queued job, as `queued_jobs` in `controller/runnerbox/github.py` does.
  2. `gh run cancel` returns before the run has ended, and GitHub refuses to re-run an unfinished run. Print `gh run cancel <id> ...; gh run watch <id> ...; gh run rerun <id> ...`. GitHub's timing is assumed: try it once.
  3. Workflow names are printed raw. A name with a newline can put its own command among the lines the operator is told to run. Pass both printed names through `cmd_status.clean`. Reproduced against the fakes; whether GitHub keeps a newline in a name is not known.

### P14 — Use conditional requests for the runner list, and empty their cache
- **Kind:** issue
- **Absorbs:** Make the controller's runner-registration listing a conditional request; The conditional-request cache is never emptied
- **Shared cause:** the ETag cache in `controller/runnerbox/github.py` was added for the job listings only, with no rule for what goes in or when it leaves.
- **Links:** none
- **Body:** Low severity, both in `controller/runnerbox/github.py`.
  1. `self._etags` keeps the job list of every run ever seen until a reload or restart: about 33 MiB per 1000 runs of four 12-step jobs, hosted runs included, on a box with 1 GB for itself and no memory limit on the controller. After each `queued_jobs`, drop that repository's `/runs/<id>/jobs` entries whose run is no longer listed. Reproduced against the fakes.
  2. `runners()` sends no ETag, so each poll costs one API call per served repository. Make it conditional (a 304 does not count against the quota), or list registrations less often. Measure the poll cost on a live box before choosing.

### P15 — Record job durations on a busy one-slot box
- **Kind:** issue
- **Absorbs:** On a busy one-slot box the metrics page gets no job durations until the queue is empty
- **Shared cause:** runner names are reused as soon as they are free, while the metrics code takes a name as unique.
- **Links:** relates to P20
- **Body:** Low severity. `next_name` in `controller/runnerbox/demand.py` counts from the names in use now, so on a one-slot box every runner has the same name. `observe` in `controller/runnerbox/metrics.py` looks a job up only once its runner's name is no longer held, so while jobs follow each other `runnerbox_job_duration_seconds` stays still, and past 500 waiting lookups new ones are dropped. It can happen with more slots too. Fix: keep the highest sequence number used in `Daemon` (`controller/runnerbox/daemon.py`) and pass it to `next_name`, so a name is not reused while the controller runs. Reproduced against the fakes.

### P16 — Delete runner versions older than the previous one
- **Kind:** issue
- **Absorbs:** Remove runner trees older than the previous one
- **Shared cause:** the upgrade keeps the previous version as the way back, but nothing decides when an older one goes.
- **Links:** none
- **Body:** `runner-upgrade` (`controller/runnerbox/cmd_runner_upgrade.py`) and the installer unpack each GitHub Actions runner version into its own tree in `/opt/runnerbox/runner/`, and nothing deletes one, so disk use grows with every version. After a successful upgrade, delete the trees older than the previous one. Never delete the tree the box pin (`/etc/runnerbox/runner.pin`) names, the one `current` points to, or the one before it, which "Going back to the kept runner" in `docs/operations.md` needs.

### P17 — Fix the gaps in `tools/check.py`: merge commits, commit ids and missing modules
- **Kind:** issue
- **Absorbs:** Report every matching commit in the estate-pattern history scan; The estate scan of commits does not see what a merge commit changes; Make the check entry point name missing controller runtime modules
- **Shared cause:** `tools/check.py` was written in the first stage, and later stages could report its gaps but not change it.
- **Links:** none
- **Body:** Low severity. Do the first item before the repository is published.
  1. `scan_commits` runs `git log -p`, which prints no patch for merges, so a private name typed while resolving a conflict passes both the pre-push hook (`tools/hooks/pre-push`) and the history scan. Add `--cc` (or `-m`), with a test on a merge commit, then scan the full history again.
  2. The same function prints `commit ?` and one match per pattern, because `splitlines()` also splits on the `\x1e` commit mark. Split on `\n`, and test that two matching commits give both ids. The exit code is right today.
  3. `full_check` names a missing pytest, ruff or shellcheck, but a missing `jwt` or `cryptography` shows up as a test import error. Add both, with the hint `apt install python3-jwt python3-cryptography`.

### P18 — Bring the user guides in line with what v0.1.0 does and what was tested
- **Kind:** issue
- **Absorbs:** Correct the Proxmox provisioner's README: it has been tested on a real host; The documents that ship in v0.1.0 say there is no release and that nothing ran on a real machine; DNS_RESOLVER does nothing on a box the provisioner did not build; Restarting runnerbox-nft restarts every slot at once
- **Shared cause:** the guides were written before the live verification, and the verified release tarball then could not change.
- **Links:** none
- **Body:** Low severity, documentation only.
  1. **What was tested.** `SECURITY.md` ("There is no release yet"), the end of "What has been verified" in `docs/threat-model.md` ("tested against stand-ins only") and `provisioners/proxmox-vm/README.md` ("never on a real host") are out of date. `README.md` has the right text under "Status". Covered live: three provisioner runs on a real Proxmox host, the last two with a clean `doctor`, a reboot, real jobs, a refused public repository and three drills. Not covered: upgrade, rollback, `runner-upgrade`, slot removal, the metrics page, node_exporter, the flat-LAN firewall, and `network/openwrt/ci-segment.sh` on a real router.
  2. **`DNS_RESOLVER`.** Only the Proxmox provisioner applies it. On a VM built by hand it does nothing: the VM keeps its DHCP resolver, which a correct outside layer blocks, or which answers with the LAN's names when there is none. Say so in `install/box.env.example` and in the key table of `docs/guide/install.md`, and add "set the VM's DNS resolver to a public one" to the guide's "Without Proxmox" steps.
  3. **`runnerbox-nft`.** The slots require that unit, so `systemctl restart runnerbox-nft`, which `docs/operations.md` gives for one unusable slot, cuts off every running job. Warn there, or give `nft -f /etc/runnerbox/runnerbox.nft` instead. For the same reason "Slots restart one by one" in `DECISIONS.md` (Installer) does not hold in an upgrade: `restart_all` in `install/lib/units.sh` restarts them all first, on a drained box. Correct that line and the same claim under "Upgrading the box".

### P19 — Make DECISIONS.md the one place for decisions, and correct the design document
- **Kind:** issue
- **Absorbs:** Update the design document's test-tool references from bats to pytest; Find out whether GitHub removes an unused JIT runner registration on its own; Record in design D4 that GitHub removes an unused JIT registration after about a day; CONTRIBUTING sends decisions to the design document and forbids the file AGENTS.md requires; Split DECISIONS.md: move the Installer area into install/; Correct two places where the design document contradicts the code
- **Shared cause:** `DECISIONS.md` took over from `docs/design.md` at the end of the build, and answers found on the way were not written back to the design.
- **Links:** none
- **Body:** Documentation only.
  1. `CONTRIBUTING.md`, "Recording decisions", sends decisions to `docs/design.md` and forbids a second copy. Point it to `DECISIONS.md`, as `AGENTS.md` requires, with `docs/design.md` for the options weighed.
  2. `docs/design.md` names `bats` in the tree in D1 and in the CI list in D18. The shell tests run through pytest and subprocess: correct both lines.
  3. `docs/design.md`, D4, "Offline registrations", still waits for an answer. The answer: GitHub removed an unused JIT registration about 29 hours after it was minted (minted 2026-12-20T20:44Z, listed at 2026-12-22T01:46Z, gone at 02:06Z). This is one observation, not a documented limit. So the controller's deletion after the idle timeout keeps the list clean, and GitHub's is the safety net. Add that the runner adds no OS or architecture label when it connects, and drop the sentence about the "parked check".
  4. `DECISIONS.md` holds 51 entries, over the soft limit of about 40 for one file. Move the Installer area to `install/DECISIONS.md` in the same format and leave `Moved: install/DECISIONS.md` under the root heading. Its line "Slots restart one by one" is wrong for upgrades and is corrected in a separate issue; keep whichever text is current.
  5. `docs/design.md` contradicts the code in two places. D1, "The seam", says a provisioner produces a box "with the outside filtering applied": it applies none and only checks it, as D12 and `DECISIONS.md` say. D15, "Heartbeat", lists the reasons for a fail ping without the slot quarantined longer than `QUARANTINE_ALERT_MINUTES`, which `controller/runnerbox/health.py` sends.

  The dated check behind item 3, already passed on its first date, so nothing is left to wait for (the `spikes/` scripts are only in the history now): 2026-12-22 and again 2027-01-04 · check: `spike.py runner` prints `GET runner 404` · pass: gone by either date (removed on its own; D4 keeps controller deletion as the safety net) · on failure: still listed on 2027-01-04 means no automatic expiry within 15 days; record that in D4 and delete it with `spike.py runner --delete`.

### P20 — Try on a real box what the v0.1.0 live verification did not cover
- **Kind:** issue
- **Absorbs:** Exercise upgrade, rollback, runner-upgrade and slot removal on a real box; Exercise the metrics page and node_exporter on a real box; Confirm on the first real deployment that a silent box raises an alert
- **Shared cause:** the live verification covered a fresh install, a reboot, jobs and three drills, which is what the release asked for; the test VM is gone.
- **Links:** relates to P2, relates to P5, relates to P7
- **Body:** Needs a live box; the first real deployment will do. First fix the two issues on the upgrade path: the slot quarantined after an upgrade waited for a job, and the installer re-run that fails on a running box. Run each once and record the output:
  1. **Upgrade path:** an installer re-run as an upgrade while a job runs (drain, slot restarts); going back to an older release; `runner-upgrade` with a real `Runner.Listener --version` as `nobody`; removing slots that have run jobs (`userdel`, quota).
  2. **Jobs:** a runner stopped by its idle timeout, one stopped by its job time limit, and a job with a `docker://` action.
  3. **Metrics:** set `METRICS_LISTEN` and `NODE_EXPORTER=yes`, and scrape both from a trusted address during a job. Check that the slot's CPU and memory match its cgroup (`system.slice/system-runnerbox\x2dslot.slice/runnerbox-slot@N.service`), that node_exporter starts under its unit's sandbox, and that an address outside `TRUSTED_SSH_CIDR` is refused.
  4. **Silence alert:** silence has never been seen to reach a person; the fail ping has. Give the check in the heartbeat service its own name and grace time, stop `runnerbox-controller` for longer than that, and confirm the alert arrives.

  Then update the "Status" paragraph in `README.md` and "What has been verified" in `docs/threat-model.md`.

### P21 — Try the OpenWrt segment script on a real router, and check the DHCP name leak
- **Kind:** issue
- **Absorbs:** Run the OpenWrt segment script with --apply on a real router; Check whether a CI-segment host can register its DHCP name in the router's DNS
- **Shared cause:** both need a live router, which no code stage could touch.
- **Links:** none
- **Body:** Each router step needs the owner's yes, a backup and the timed revert from `network/openwrt/README.md`.
  1. `network/openwrt/ci-segment.sh` was tested against a stub `uci` only. The batch behind it ran on fw3 and fw4 VMs and, by hand, on one fw3 router, but the script's set, delete, set for each section never ran on OpenWrt. Run it with `--apply` twice in a row on one router, then run `runnerbox doctor --root-probes` on a box in the segment. Record which hardware family was covered: two of the three in the README are untested.
  2. `docs/design.md`, D8 layer 1, says a public resolver keeps a job from registering a hostname in the router's DNS. That is not proven: dnsmasq normally adds the names its DHCP clients send. From the box, request a lease with a made-up hostname and look it up from a LAN host. If it resolves, make dnsmasq ignore names from the CI pool (`dhcp-ignore-names` with a tag; find how OpenWrt sets it), add that to the script and correct D8. If not, record that in D8.

### P22 — After the merge to main: require the CI check and confirm the weekly jobs run
- **Kind:** issue
- **Absorbs:** Require the CI check on main; Check that the weekly runner bump and Dependabot really run once the files are on main
- **Shared cause:** the workflows, and any rule that needs them, only take effect on the default branch, which the build reaches with its final merge.
- **Links:** none
- **Body:**
  1. **Right after the merge.** The ruleset "plan-runner-box: require CI check" covers only the build branch, and `main` has no rule (checked on 2026-12-23), so a pull request with a red `check` can be merged. Point the ruleset at the default branch, or make one like it there, requiring the status check `check` from GitHub Actions, then delete the old one.
  2. **Dated check.** `.github/workflows/runner-bump.yml` (Mondays 06:23 UTC) and `.github/dependabot.yml` (weekly, 7-day cooldown) were never seen running on their own. If they silently don't, the pinned runner ages until GitHub's cut-off. Start the bump once with its run button too, which was never tried either.

     Dated: the first Tuesday at least 7 days after the plan's final merge to `main` · check: `gh run list --workflow runner-bump.yml --event schedule --limit 1` and the repository's Insights › Dependency graph › Dependabot page · pass: one scheduled run with conclusion success, and a Dependabot check of github-actions without an error (both are weekly, so one full week is enough) · on failure: read the run's log, and check that the setting "Allow GitHub Actions to create and approve pull requests" is still on

     "The plan" is the build of v0.1.0, and its final merge is the one that brought these files to `main`.

### P23 — Choose the licence and publish the repository
- **Kind:** issue
- **Absorbs:** Choose the licence and publish the repository; Turn on private vulnerability reporting when the repository is published
- **Shared cause:** publishing waits for the owner's licence choice, which was kept out of the build on purpose.
- **Links:** relates to P1, relates to P2, relates to P3, relates to P17
- **Body:** The repository is private and has no licence. In this order:
  1. Fix the three high-severity defects first: key rotation on a compromised box, the slot quarantined by an upgrade that waited for a job, and the suspended App that looks healthy. Fix the merge-commit gap in the estate scan (`tools/check.py`) and scan the full history again.
  2. The owner chooses the licence. Add `LICENSE`, and update the licence lines in `README.md` and `CONTRIBUTING.md` and the entry in `DECISIONS.md` (Docs).
  3. Make the repository public.
  4. Turn on private vulnerability reporting, which `SECURITY.md` tells reporters to use.

     Dated: 2027-01-22 · check: `gh api repos/<owner>/<repo>/private-vulnerability-reporting` · pass: `enabled` is true once the repository is public · on failure: enable it in the repository's security settings

     If the repository is still private on that date, run the check when it is published.

### Not proposed
- Decide whether commit author identity counts as an estate detail in the history scan — already decided: the owner's account name is an accepted exception in the estate scans (amended decision D-24), and the release scan passed with it.
- Reword the estate-pattern match in the plan's run review before the release scan — superseded by the same exception; the release scan passed, and the file goes away with `.plan/`.
- Reword the estate-pattern match in S5's ledger evidence before the release scan — the same match and the same answer as the entry above.
- Decide what the history scan may ignore for the estate match in S5's ledger evidence — decided by the same exception.
- Refuse a box config with no heartbeat URL — already done: `config_check` in `install/lib/common.sh` requires `HEARTBEAT_URL`, and `runnerbox status` warns if it is removed later.
- Give a provisioner-built VM a way to run the root doctor — already done: the provisioned VM's serial console logs root in (D-34), and `README.md`, the provisioner's README and `DECISIONS.md` say so.
- Correct the hypervisor SSH note in the linux repo's CLAUDE.md — not this repository's work, and it describes a private machine. It is still open: the note still says key access works. The operator should correct it, or authorise the key, in the `linux` repository.

### For the closeout Lessons
- The Outcome asked for a fresh install on a fresh VM and had no edge for "a box that is already running", so upgrade, rollback and re-run shipped tested against stand-ins only — An upgrade that waited for a job can quarantine that job's slot; Bad config values are found only after the box has been changed; The third installer re-run within ten minutes leaves the controller stopped; The documented upgrade fails when the admin key file is gone; Exercise upgrade, rollback, runner-upgrade and slot removal on a real box.
- The full review ran after the release stage, so its defects, three of them high, were found in a tarball that could no longer change. Review before the tag — every entry from SF marked as a defect; three of them are The "treat the box as compromised" instructions put the new App key on the compromised box, An upgrade that waited for a job can quarantine that job's slot, and A suspended or uninstalled App is reported as a GitHub outage, with healthy pings for ever.
- The guides were written before the live verification, and no later stage could update them, so they shipped saying nothing had run for real — Correct the Proxmox provisioner's README: it has been tested on a real host; The documents that ship in v0.1.0 say there is no release and that nothing ran on a real machine.
- How GitHub failures are told apart was spread over the client, daemon and heartbeat stages, and no stage tested it end to end — A suspended or uninstalled App is reported as a GitHub outage, with healthy pings for ever; A truncated or non-JSON answer from GitHub crashes the controller, and five crashes stop it for good; One repository's 4xx stops hand-outs for every repository; A slow GitHub makes the watchdog kill the controller in the middle of a cycle.
- The estate scan became a release condition before anyone decided whether the owner's own account name counts, so four entries were parked for one question — Decide whether commit author identity counts as an estate detail in the history scan; Reword the estate-pattern match in the plan's run review before the release scan; Reword the estate-pattern match in S5's ledger evidence before the release scan; Decide what the history scan may ignore for the estate match in S5's ledger evidence.
- `docs/design.md` stayed the decisions document while the plan changed its decisions, and stages could edit only the parts they were given — Update the design document's test-tool references from bats to pytest; Record in design D4 that GitHub removes an unused JIT registration after about a day; CONTRIBUTING sends decisions to the design document and forbids the file AGENTS.md requires.
