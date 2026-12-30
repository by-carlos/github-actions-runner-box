<!-- decisions-format: 1 -->
# Decisions

Decisions in force. Read the area that covers a path before changing it; add
or edit an entry in the same pull request when a change settles something
future work must respect. The options rejected for the design's decisions
(D1 to D18) are in `docs/design.md`.

## Installer

Moved: install/DECISIONS.md

## Controller

Paths: `controller/`, `install/libexec/`, `install/systemd/`

- **The controller is an unprivileged user; each slot is its own user with its own rootless Docker daemon and network namespace, started by systemd.** — root in a job is only that slot user, which cannot read the key, reach the LAN or see another job. Revisit: never weaker than this. Source: design D2
- **Poll the GitHub API (conditional requests, rate limits honoured); no webhooks.** — nothing may need an inbound path from the internet. Revisit: if polling proves unreliable. Source: design D4
- **The repository, run, job and runner listings read by polling are conditional, and the ETag cache keeps a job list only while its run is listed.** — a 304 costs no quota, and a cache that only grows eats the memory set aside for the box. Revisit: if GitHub stops answering 304 for unchanged lists. Source: issue #52
- **A check asks up to four repositories at once, each thread reading over its own kept connection; a mint or a delete gets a new connection and they are made one at a time.** — one repository after another grew the check with the list; GitHub limits bursts, so the number stays small; a stale connection must never send a mint twice. Revisit: if GitHub answers with secondary rate limits. Source: queue waits seen on a live box
- **Re-check that a repository is private and not a fork before every mint; delete only runners carrying the box's own prefix.** — a public repository would let strangers run code on the box. Revisit: never. Source: design D4
- **The credential is a GitHub App with Administration: write and Actions: read only, installed on selected private repositories; tokens are opaque strings, never logged.** — short-lived tokens, revocable in one place. Revisit: if GitHub offers a narrower permission for runner registration. Source: design D3
- **The slot is reset as root before every use, verified, and quarantined if anything survives; there is no stop-time wipe.** — a job must leave nothing for the next one, and a reset at every start also runs after a crash, a kill or a power cut, which would skip a wipe at the end. Revisit: never. Source: design D4
- **A folder that vanishes under the stray search does not count against a reset; any other search error, or a mount point that vanished, does.** — other slots' jobs delete folders while the search walks them, and three tries could not outlast that. A folder that is moved instead of deleted can be missed, as a moved file already was. Revisit: if a stray file outlives a reset. Source: slot quarantined on a live box
- **Nothing survives a job: no image, tool or layer cache; a registry mirror is added only past about 50 Docker Hub pulls per 6 hours.** — a wiped daemon cannot be poisoned. Revisit: when real jobs are measured against that threshold. Source: design D6
- **A slot's `/tmp`, `/var/tmp` and runtime directory (`/run/runnerbox/xdg/N`) are directories in its home, made by the reset and bound by the unit, never `PrivateTmp=`; `run-slot` refuses to start without them.** — `PrivateTmp=` puts them on the root filesystem with no cap, `/run` is a tmpfs the box needs, a tmpfs per slot takes the slot's memory, and systemd leaves the host's own directory writable when a bound directory is missing. Revisit: if systemd can put a quota on private temporary directories. Source: issue #45
- **A slot sees neither the system bus nor the journal's directory; the unit hides both directories, and the reset removes the slot user's lingering flag.** — on the bus a job could start a user manager outside its unit, and on the journal's sockets write lines without the `[untrusted …]` mark. Revisit: if a job needs the system bus; never for the journal. Source: issue #45
- **Default slot is 2 GB RAM, 1 vCPU and 15 GB disk (plus 1 GB and 10 GB for the box), `SLOTS=2`, with `MemoryMax=` mandatory.** — the sample jobs fit. Revisit: with real consumer jobs. Source: design D7
- **Quarantine stays until root removes `state/N/quarantined` or the box reboots; the marker is never rewritten, and a missing firewall table is not a quarantine.** — the marker's age drives the alert. Revisit: never. Source: plan D-31
- **The slot user never reads `box.env`: the installer passes limits through a unit drop-in; a slot with no job for 24 hours exits and is reset.** — the config stays out of a job's reach. Revisit: never for the config rule. Source: plan D-31
- **Job log tails go to the journal marked `[untrusted job=… repo=… log=…]`, at most 64 KiB of each of four files.** — job output is never taken as instructions and cannot flood the journal. Revisit: if failures cannot be diagnosed from the tails. Source: plan D-31
- **The `runnerbox_jobs_queued` metric is the queued jobs less the runners that have taken no job, per repository; the health check, `runnerbox status` and the journal keep the whole list.** — GitHub keeps a job queued until a runner takes it, so the whole list showed a queue that was not there; a job stuck behind a runner must still age. Revisit: if the metric shows none waiting while jobs sit. Source: issue #108
- **Healthy, failing and silent are told by a required heartbeat; fail pings cover a rejected credential, rate limit, no usable slot, stuck queue, runner cut-off, low disk, an open outside layer, a slot quarantined longer than `QUARANTINE_ALERT_MINUTES` and a failed upgrade; a GitHub outage is `degraded`, never a fail.** — someone must learn the box is down. Revisit: if an alert proves noisy or one is missed. Source: design D15, plan D-26, issue #97
- **Queued jobs are listed on every cycle that reaches GitHub, also when a drain or outside-layer flag stops the hand-out; only the hand-out is skipped.** — a box that takes no job must still say that jobs wait. Revisit: never. Source: issue #44
- **Each GitHub failure has one state: a 401, or a 403 or 404 on the installation lookup or token mint, is `credential-rejected`, and so is a 403 from every repository; a network failure or broken answer is `degraded`; a refusal for one repository is logged and skips only that one; a damaged key is a config error. None ends the controller.** — a lasting fault must alert, and a passing one must not cost the box. Revisit: if GitHub's answers differ from these. Source: issue #41
- **The controller pings the systemd watchdog before every attempt of a GitHub request, besides after each cycle and while it waits; a cycle has no time limit.** — a slow GitHub must not get the controller killed, and a slow cycle still hands out jobs; the price is a late heartbeat. Revisit: if slow cycles leave the heartbeat silent; then give the cycle a time budget below `WatchdogSec` that ends it as `degraded`. Source: issue #47
- **Metrics are pull only, admitted from the trusted range, and only allowlisted repository names and trimmed job names become labels.** — nothing opens a path toward the trusted side, and pushers write those names. Revisit: if traces are wanted. Source: design D15
- **Alert and drain thresholds are config keys with defaults: queue 15 min, free space and inodes 10 %, drain wait 30 min, quarantine alert 60 min.** — both parsers know them. Revisit: after measuring on real load. Source: plan D-22
- **`IDLE_TIMEOUT` is seconds or `s`, `sec`, `m`, `min`, `h`, `hr` (empty 300); `POLL_INTERVAL` seconds (empty 30); runner names use `daemon.box_name`.** — controller, slot script, `doctor` and `status` must agree. Revisit: never. Source: plan D-28
- **`doctor` runs root and slot probes, `--passive` as any user and `--root-probes` on a timer; it exits 0 sound, 1 failed or unprovable, 2 usage; it holds a slot by marker and resets it afterwards; a marker whose process is gone is taken first and its slot reset at once, before anything uses it, so the marker holds that process id, readable by the controller; status files belong to group `runnerbox-admin`.** — an inconclusive run must never clear the outside-layer flag. Revisit: if probes need a dedicated slot. Source: plan D-33, issue #50
- **Every boot starts with the outside-layer flag set, by a boot-only `tmpfiles.d` line, and only a clean root probe run clears it; a failed run is repeated every 5 minutes, and root probe runs never overlap. The heartbeat reports `outside-layer-open` until that run.** — a flag kept on disk would let a box whose last probe was clean hand out jobs before it is checked again. Revisit: if the alert after a reboot proves noisy. Source: issue #46
- **While `/var/lib/runnerbox-update/marker` exists the controller hands out no job, whatever it says; one that says `failed`, is older than 30 minutes or cannot be read is `upgrade-failed`, and a fresh `upgrading` one is no failure. The controller only reads that folder.** — a box of two versions must not run jobs, also after a reboot, and the installer's own `doctor` runs while the marker is there. Revisit: if an upgrade takes longer than 30 minutes once files are being replaced. Source: issue #97
- **`status` shows every setting but the heartbeat address, from an explicit list (`box_settings.SHOWN`); a new config key is shown only once someone adds it there, and a test asks for the choice.** — the admin has to see how the box is set up, and that address silences the alert. Revisit: if a config key holds another secret. Source: issue #100
- **The memory peak of a job comes from the fields systemd itself logs for each run of the slot's unit (`MEMORY_PEAK`), never from a log's text; `runnerbox memory` asks `journalctl` for named fields only and prints numbers.** — a limited key may run it, and job-written text must not reach whoever reads the output. Revisit: if systemd stops logging the field. Source: issue #100

## Provisioners

Paths: `provisioners/`

- **A VM is the supported way to run the box; no LXC provisioner, and the installer refuses a container without `ACCEPT_SHARED_HOST_KERNEL=yes`.** — a VM contains a kernel exploit that would otherwise reach the hypervisor. Revisit: never for LXC. Source: design D2
- **The Proxmox provisioner is Bash with `qm` and `pvesh` as root on the host, excludes the VM from backups and shreds its staged key.** — no API token or state file, and restore is re-provision. Revisit: if a declarative provisioner is added. Source: design D12
- **A provisioner writes no firewall file and never changes the host's bridges; it refuses a tagged card without strict reverse-path filtering, and fails when a root probe gets through.** — the outside layer belongs to the operator or the router. Revisit: if maintaining a hypervisor firewall is taken on. Source: design D8, D12
- **The provisioned VM's serial console logs root in without a password; the installer sets no console login.** — root work goes through the hypervisor, so Proxmox `VM.Console` is root on the box. Revisit: if console rights are shared with people who must not have root. Source: plan D-34

## Network

Paths: `network/`, `install/nftables/`, `install/sysctl/`, `controller/runnerbox/probes.py`

- **The box's own nftables rules plus one outside layer: a router CI segment (built here) or, on a flat LAN, the operator's own firewall (documented only).** — one layer holds when the other fails or a job gets root. Revisit: never below two layers. Source: design D8
- **Root probes are the gate, including one to a listening trusted target; a probe that gets through stops hand-outs, and each set has a control that must reach GitHub.** — a blocked probe proves nothing on a dead network. Revisit: never. Source: design D8, plan D-33
- **The router segment serves no DHCP and takes no input; the box has a fixed address and its own public resolver. `dhcp.ci` stays, with `ignore` set.** — a router's DNS answers with the names DHCP clients send, ignoring names by pool is bypassed by a request that claims to be relayed from the LAN, and without `ignore` dnsmasq answers that one from the LAN's pool. A root probe asks for an address, as a new client and as a relayed request, and any offer stops hand-outs, on a segment and on a flat LAN; the installer refuses an upgrade on the same offer. Rejected: warn only, since a probe that gets through stops hand-outs; stop on a segment only, since the box does not record which setup it is on. Revisit: if a root probe can prove a narrower rule. Source: design D8, issue #59
- **IPv6 is off in the box and in the outside layer.** — the private-range rules do not cover a LAN's IPv6 prefix. Revisit: when IPv6 rules are designed. Source: design D8
- **One UCI script serves fw3 and fw4, dry run by default, BusyBox ash, with the VLAN device as an input; it never turns on VLAN filtering for the LAN bridge.** — switch hardware differs, and that change touches every client. Revisit: when fw3 routers no longer matter. Source: design D13
- **Access is key-only SSH from the trusted side to an admin without sudo, with no agent forwarding and no tunnel on the box.** — each of those would hand a job or a stolen key more reach. Revisit: never for tunnels and forwarding. Source: design D14

## Docs

Paths: `docs/`, `README.md`, `AGENTS.md`, `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md`

- **Operations anchors are fixed: `box-silent`, `jobs-queue-nothing-starts`, `slot-quarantined`, `disk-low`, `credential-rejected`, `runner-cutoff-soon`, `rate-limited`, `github-outage`, `reboot-mid-job`, `required-checks-blocked`, `outside-layer-open`, `upgrade-failed`.** — heartbeat, `doctor`, `status` and the guides link to them through one reason table. Revisit: only with code and tests together. Source: plan D-10
- **A new App key never goes on a box that may be compromised: new key, delete the old one on GitHub, destroy the VM, then give the new key to the new box. The routine rotation, which deletes the old key last, is only for a trusted box.** — whoever has root on the box reads any key put there. Revisit: never. Source: issue #39
- **Consumers switch with the repository variable `CI_RUNNER`, keep Dependabot on hosted runners, and fail back with `runnerbox failover`.** — one command per repository when the box is down. Revisit: if labels stop working as a single string. Source: design D16
- **One agent file, `AGENTS.md`, with no `CLAUDE.md`; README, threat model, operations and one install guide are the docs set.** — one runbook for agents and people. Revisit: when a topic outgrows the guide. Source: design D18
- **The licence is PolyForm Noncommercial 1.0.0, its text unaltered; commercial use needs a licence from the owner, and outside contributions need a written agreement first.** — companies should not use the project for free, and the owner must be able to sell licences that cover all of it. Revisit: when the owner decides. Source: design Q2
- **Making the repository public is the owner's call.** — it cannot be undone for anyone who already has a copy. Revisit: when the owner decides. Source: plan D-18

## Workflows

Paths: `.github/`, `tools/`, `tests/`, `pyproject.toml`

- **No estate details in any tracked file or commit message; the pre-push hook and a full-history scan check local patterns. The one exception is the repository owner's account name where it is already public: this repository's own name, GitHub noreply addresses in commit authors and messages, the account in a GitHub merge subject, and profile links in `NOTICE` and `README.md`.** — pushed history is never rewritten. Revisit: never. Source: plan D-24
- **`python3 tools/check.py` is the one check entry point, for people and CI.** — one definition of passing. Revisit: never. Source: plan D-7
- **CI runs on GitHub-hosted runners, actions are pinned by commit and updated by Dependabot, and a scheduled workflow proposes runner bumps.** — the project's checks must not depend on the box. Revisit: if an install test needs its own runner. Source: design D5, D18
- **Shell is tested through pytest, not bats.** — bats was not available where the tests run. Revisit: if shell tests become unwieldy. Source: plan D-6
- **Release tarballs are built deterministically.** — a checksum can be compared with a rebuild. Revisit: never. Source: plan D-11
- **A tarball is `runnerbox-<version>.tar.gz` with one top directory `runnerbox-<version>/`, which holds a `VERSION` file that the build writes.** — the provisioner, the updater and the guides depend on the layout. Revisit: never without changing all three. Source: plan D-23, issue #97
- **Releases are semver tags with a tarball and its SHA-256, and consumers pin a tag; `vX.Y.Z-rc.N` tags are pre-releases with the `[Unreleased]` notes.** — a box is upgraded on purpose, and a change can be tried on one before its release. Revisit: when artifact attestation is added. Source: design D17, issue #97
