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
- **Went to:**

### Find out whether GitHub removes an unused JIT runner registration on its own
- **From:** S1 · 2026-12-20
- **What:** The GitHub spike kept one unused JIT registration on the private test repository (minted 2026-12-20T20:44Z, name prefix `runnerbox-spike-`, labels `self-hosted` and `runnerbox-spike`). Whether GitHub deletes it on its own decides whether the controller's deletion of offline registrations (design D4, "Offline registrations") is the mechanism or only a safety net. Run `python3 spikes/github/spike.py runner` with the state directory the local handoff file names: a 404 means GitHub removed it. Record the answer and the age in design D4, then delete the registration with `spike.py runner --delete` if it is still there.
- **Why parked:** the answer needs a wait of a day or more, longer than the stage session.
- **Dated:** 2026-12-22 and again 2027-01-04 · check: `spike.py runner` prints `GET runner 404` · pass: gone by either date (removed on its own; D4 keeps controller deletion as the safety net) · on failure: still listed on 2027-01-04 means no automatic expiry within 15 days; record that in D4 and delete it with `spike.py runner --delete`.

### Decide whether commit author identity counts as an estate detail in the history scan
- **From:** S1 · 2026-12-20
- **What:** `python3 tools/check.py --estate-patterns <file> --commits -- <revs>` scans each commit's author and committer lines on purpose, and pattern line 4 of the local estate-pattern file matches the author identity on every commit in this repository (S0's merged commit 932b9d6 included; content of every commit is clean). Consequences: the tracked pre-push hook (`tools/hooks/pre-push`, opt-in) would refuse every push once enabled, and the full-history scan in the release stage (S24, frozen decision D-24) cannot pass. The operator decides whether the author identity is meant to be an estate detail; then either the pattern is narrowed, or the scan leaves out identity lines and the identity is checked another way.
- **Why parked:** it changes S0's merged check entry point and a frozen decision's check (D-24), both outside the GitHub spike stage.

### Make the check entry point name missing controller runtime modules
- **From:** S6 · 2026-12-21
- **What:** `tools/check.py` checks that pytest, ruff and shellcheck are present, but not the controller's runtime modules `jwt` (`python3-jwt`) and `cryptography` (`python3-cryptography`) from design D4. When one is missing, the run shows a test import error instead of a named missing tool with its apt hint. S6 hit this: `python3-jwt` was not on the workstation and the operator had to install it with sudo mid-stage. Add both modules to the tool check, with the hint `apt install python3-jwt python3-cryptography`.
- **Why parked:** `tools/check.py` belongs to S0, outside S6's declared artifacts.

### Correct the hypervisor SSH note in the linux repo's CLAUDE.md
- **From:** S2 · 2026-12-21
- **What:** The sibling `linux` repo's CLAUDE.md says root and user SSH to the Proxmox hypervisor work from the operator's workstation by key. Both are refused (publickey); only the root password works, so every agent session needs the operator to type it into a shared SSH connection. Either authorise the workstation key on the hypervisor or correct the note, so agents stop assuming key access.
- **Why parked:** It belongs to the `linux` repo and its owner's access policy, not to this plan.
- **Went to:**

### Make the controller's runner-registration listing a conditional request
- **From:** S12 · 2026-12-22
- **What:** The controller's GitHub client `runners()` call sends no conditional request (no ETag / If-None-Match), so the daemon's per-cycle registration listing costs one API quota call per served repository on every poll. Make it conditional (ETag, where a 304 does not count against the quota) or list registrations less often, once the live poll cost has been measured on the test VM.
- **Why parked:** The controller daemon stage (S12) kept to its scope; the poll cost is only measurable once the daemon runs live.
- **Went to:**

### Reword the estate-pattern match in the plan's run review before the release scan
- **From:** S5 · 2026-12-22
- **What:** `python3 tools/check.py --estate-patterns .git/info/estate-patterns` matches `.plan/RUN-REVIEW.md` line 17 (pattern line 4 of the local pattern file), committed in e5ca902 on `plan-runner-box`. `.plan/` is deleted at closeout, but the commit stays in history, so the full-history scan before release (`--commits -- --all`, S24) will flag it. Reword that line now, or plan the history finding into S24.
- **Why parked:** outside S5's files (`ci.yml`, `.gitleaks.toml`); the plan-review file belongs to the run review, not this stage.

### Record in design D4 that GitHub removes an unused JIT registration after about a day
- **From:** S8 · 2026-12-22
- **What:** The unused JIT registration kept by the GitHub spike (minted 2026-12-20T20:44Z) was still listed at 2026-12-22T01:46Z and gone at 02:06Z, about 29 hours after minting; `spike.py runner` printed `GET runner 404`. Nothing in this plan deleted it. Design D4, "Offline registrations", should say that GitHub removes them after about a day, so the controller's deletion after the idle timeout is what keeps the list clean in the short term and GitHub's is the safety net. D4 can also say that the runner adds no OS or architecture label when it connects.
- **Why parked:** the runner spike may only change D5, D6 and D7 of the design. One observation, not a documented limit.
- **Duplicates:** Find out whether GitHub removes an unused JIT runner registration on its own
- **Went to:**

### Check whether a CI-segment host can register its DHCP name in the router's DNS
- **From:** S10 · 2026-12-22
- **What:** Design D8 layer 1 says handing out a public resolver prevents this, but the resolver a client uses and the name it sends in its DHCP request are separate: dnsmasq normally adds its DHCP clients' names to its own DNS, so a rooted box might give itself a name that LAN clients resolve. Not tested. On a router with the segment, request a lease from the box with a made-up hostname and look it up from a LAN host. If it resolves, make dnsmasq ignore names from the CI pool (`dhcp-ignore-names` with a tag; find how OpenWrt sets it), add that to `network/openwrt/ci-segment.sh` and correct D8; if not, record that in D8.
- **Why parked:** needs a live router, which S10 may not touch.

### Reword the estate-pattern match in S5's ledger evidence before the release scan
- **From:** S10 · 2026-12-22
- **What:** `.plan/LEDGER.md` line 674 matches line 4 of the local estate-pattern file and is already on `plan-runner-box`, so the full-history scan before release (S24) will flag it. Reword the line now, or plan the history finding into S24.
- **Why parked:** the line belongs to S5, not S10.
- **Duplicates:** Reword the estate-pattern match in the plan's run review before the release scan

### Refuse a box config with no heartbeat URL
- **From:** S15 · 2026-12-22
- **What:** Nothing refuses a box config with no `HEARTBEAT_URL` line or an empty value, though design D11 calls it required: the controller only logs an error and runs with no heartbeat. Decide whether the installer or the controller should refuse it.
- **Why parked:** changes config validation outside the heartbeat stage's scope.

### Decide what the history scan may ignore for the estate match in S5's ledger evidence
- **From:** S15 · 2026-12-22
- **What:** One line of the S5 evidence in `.plan/LEDGER.md` matches line 4 of the local estate-pattern file (commit 7715e17, already pushed). The tracked-file scan exits 1 on `plan-runner-box` because of it, and the full-history scan before release (S24) will find it; history cannot be rewritten. Decide what that scan may ignore.
- **Why parked:** the line belongs to S5.
- **Duplicates:** Reword the estate-pattern match in S5's ledger evidence before the release scan

### Remove runner trees older than the previous one
- **From:** S19 · 2026-12-22
- **What:** `runner-upgrade` and the installer unpack each GitHub Actions runner version into its own tree on the box, and nothing ever deletes one. Only the current tree and the previous one (the way back) are needed, so older trees use up disk with every upgrade. Delete trees older than the previous one after a successful upgrade, never the tree the box pin names or the one before it.
- **Why parked:** the upgrade stage (S19) kept to its scope; the box works without it and disk use grows only with each runner version.
- **Went to:**

### Cap or move each slot's temporary directories
- **From:** S20 · 2026-12-23
- **What:** The slot unit (`install/systemd/runnerbox-slot@.service`) uses `PrivateTmp=yes`, so a job's `/tmp` and `/var/tmp` are on the root filesystem with no quota. A job can fill the root filesystem, which stops the controller's records and the journal from being written. Read from the unit file, not tried on a box. Put them on the slot's quota filesystem or a size-capped tmpfs, then update the disk row in `docs/threat-model.md`. Trying it on the live test VM (S23) would confirm it.
- **Why parked:** a documentation stage changes no unit files.

### Give a provisioner-built VM a way to run the root doctor
- **From:** S20 · 2026-12-23
- **What:** Neither `install/install.sh` nor `provisioners/proxmox-vm/provision.sh` sets a console password, and the admin user has no sudo, so on a VM the provisioner built there is no ready way to log in as root and run `runnerbox doctor` with its break-out probes (the timer still runs them) or `runner-upgrade`. Decide the supported way, implement or document it, and update the note in `README.md`.
- **Why parked:** a documentation stage changes no provisioner behaviour.

### Turn on private vulnerability reporting when the repository is published
- **From:** S20 · 2026-12-23
- **What:** `SECURITY.md` tells reporters to use GitHub's private vulnerability reporting (Security tab). It is a repository setting and has to be on when the repository is made public, together with the licence decision.
- **Why parked:** publishing is out of this plan's scope.
- **Dated:** 2027-01-22 · check: `gh api repos/<owner>/<repo>/private-vulnerability-reporting` · pass: `enabled` is true once the repository is public · on failure: enable it in the repository's security settings

### Check that the weekly runner bump and Dependabot really run once the files are on main
- **From:** S22 · 2026-12-23
- **What:** `.github/workflows/runner-bump.yml` (Mondays 06:23 UTC) and `.github/dependabot.yml` (weekly, 7-day cooldown) only take effect on the default branch. The bump workflow was proven once from a throwaway branch through a temporary push trigger; its schedule and its run button, and Dependabot reading its file, were never seen working. If they silently don't run, the pinned runner ages until GitHub's cut-off.
- **Why parked:** the files reach `main` only with the plan's final merge.
- **Dated:** the first Tuesday at least 7 days after the plan's final merge to `main` · check: `gh run list --workflow runner-bump.yml --event schedule --limit 1` and the repository's Insights › Dependency graph › Dependabot page · pass: one scheduled run with conclusion success, and a Dependabot check of github-actions without an error (both are weekly, so one full week is enough) · on failure: read the run's log, and check that the setting "Allow GitHub Actions to create and approve pull requests" is still on
- **Went to:**

### Correct the Proxmox provisioner's README: it has been tested on a real host
- **From:** S23 · 2026-12-23
- **What:** `provisioners/proxmox-vm/README.md` still says that the provisioner was never tested on a real host. The live verification ran it there three times, the last two with a clean `doctor`. Say so, and name what was not covered: the flat-LAN firewall layer.
- **Why parked:** changing a file in the tarball changes its checksum, and v0.1.0 has to be the tarball that was verified.
- **Went to:**

### Report every matching commit in the estate-pattern history scan
- **From:** S24 · 2026-12-23
- **What:** `python3 tools/check.py --estate-patterns <file> --commits -- <revs>` prints `commit ?` and one match per pattern, however many commits match. `scan_commits` marks each commit with `\x1e`, and `str.splitlines()` splits on that character, so the commit id is never read. The exit code is still right. Split on `\n` instead, and add a test with two matching commits that expects both ids.
- **Why parked:** the fix changes the verified tarball, so it waits for the next release.
- **Went to:**

### Split DECISIONS.md: move the Installer area into install/
- **From:** S25 · 2026-12-23
- **What:** The root `DECISIONS.md` holds 51 entries; its format says an area that sits in one folder moves to its own file past roughly 40. Move the Installer area to `install/DECISIONS.md` in the same format and leave `Moved: install/DECISIONS.md` under the root heading.
- **Why parked:** The approved decision map named one target file, and 40 is a soft limit.
- **Went to:**

## Proposed issue set

<!-- Written by SF on its clean pass and rewritten from scratch each time; empty
until then. A plan whose SF left this section empty is walked flat at
closeout, one issue per entry. -->
