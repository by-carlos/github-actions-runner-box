<!-- decisions-format: 1 -->
# Decisions

Decisions in force. Read the area that covers a path before changing it; add
or edit an entry in the same pull request when a change settles something
future work must respect. The options rejected for the design's decisions
(D1 to D18) are in `docs/design.md`.

## Installer

Paths: `install/`

- **Core plus platform add-ons: `install/` and `controller/` hold the box; `provisioners/` and `network/` sit beside them.** — the box stays portable, and a provisioner only prepares a machine and runs the installer with the box config. Revisit: if a platform cannot be served through that seam. Source: design D1
- **Bash installer, idempotent (re-run is upgrade or repair), non-interactive, with a dry run; exit codes 0 ok, 1 failed step, 2 bad config, 3 the box cannot host it, 4 `doctor` failed.** — runs on a bare box with no extra runtime. Revisit: if the installer outgrows shell. Source: design D10
- **Step files keep one contract: `install/lib/<step>.sh` defines `step_<name>`, honours `DRY_RUN=1` and returns 0 unchanged, 10 changed or 20 skipped; any other code is a failure. `upgrade.sh` adds `step_upgrade_begin`, `_finish` and `_abort`, and abort is safe to repeat.** — steps change without touching the entry point. Revisit: never. Source: plan D-8, D-29
- **Config files are `KEY=VALUE`, parsed strictly by the same rule in Bash and Python, never sourced; lists are comma-separated; a key is only added, and a removed one is ignored for a release first.** — root reads them, and no parser exists before install. Revisit: never. Source: design D10, D11
- **Ubuntu 24.04 LTS is the supported box OS; Debian 13 comes later, so avoid Ubuntu-only constructs.** — one OS halves the test matrix. Revisit: when Debian support is built and tested. Source: design D9
- **The runner is the official tarball, pinned by version and SHA-256, unpacked read-only and run natively as the slot user; `run-slot` overlays it per job.** — no image pull per job and no third-party image. Revisit: if native runs stop supporting container jobs. Source: design D5
- **Two runner pins: `install/runner.pin` is the release pin; the box keeps its own copy and keeps it when newer. `runner-upgrade` writes only the box pin.** — an installer re-run never undoes an emergency upgrade. Revisit: never. Source: plan D-9
- **Runner changes: `runner-upgrade` verifies the download before draining and proves the runner starts; going back is `runner-upgrade <old version> <sha256>`. A rollback uses a config without newer keys.** — an older config reader refuses keys it does not know. Revisit: if registration has to be proven before switching. Source: plan D-32
- **Drain never cuts a job off: on `DRAIN_WAIT_MINUTES` the upgrade fails with nothing replaced, and the drain flag is removed on every way out. A slot is idle only with no `jit` and a `ready` or `quarantined` marker; one with neither for 10 minutes is unusable and no longer waited for. Slots restart one by one, and surplus slots are removed only after all come back.** — a failed upgrade must leave the box as it was, a reset quarantines its slot when anything touches it, and a broken slot must not block its own repair. Revisit: never. Source: plan D-32, issue #40
- **Whatever replaces box files or owns the drain flag holds `flock` on `/run/lock/runnerbox-upgrade.lock` (mode 0600) until it exits; a second one refuses at once, never waits. The installer's abort ignores HUP, INT and TERM.** — the flag records no owner, so the first to finish would end the other's drain, and a second signal would leave it set. Revisit: never. Source: issue #49
- **Box paths are fixed: config and App key in `/etc/runnerbox/`, code and runner trees in `/opt/runnerbox/` (active tree `runner/current`), ledger in `/var/lib/runnerbox/`, runtime files in `/run/runnerbox/`, slot homes in `/srv/runnerbox/slots/N/`.** — installer, controller, slot scripts and docs all read them. Revisit: with a migration for installed boxes. Source: plan D-21
- **Slot N gets 65,536 subordinate ids from 1,000,000 + (N−1)×65,536 in both `subuid` and `subgid`; later code reads the range from those files.** — ranges must never overlap. Revisit: never on an installed box. Source: plan D-29
- **Runtime directories come from `tmpfiles.d`: `/run/runnerbox` `root:runnerbox` 1775, `state/N` `root:runnerbox` 0750, `drop/N` `runnerbox:rbslotN` 2750, `xdg/N` `rbslotN` 0700; the reset empties `drop/N` and never recreates it.** — without setgid the slot cannot read the `jit` file. Revisit: if the hand-off changes. Source: plan D-29
- **Installer inputs: the App key is taken from the fixed path or a tmpfs staged copy, `ACCEPT_SHARED_HOST_KERNEL=yes` is an environment variable, and a box counts as installed when the controller unit exists.** — a key is never staged on disk. Revisit: never for the key rule. Source: plan D-29
- **Slot homes sit on their own XFS filesystem with a project quota per slot (project 1000+N); the installer sets only the limit, and the reset alone makes the home and marks it; a shared disk only with `SLOT_DISK_SHARED=yes`.** — a job filling its disk must not break the controller or the reset. Revisit: if ext4 project quota works on the stock image. Source: design D6, plan D-29, issue #40
- **Box firewall: the `runnerbox` nftables table is rendered with every slot uid and id range; bad config values stop the installer before any change; metrics ports are the `METRICS_LISTEN` port and 9100 with node_exporter.** — jobs are blocked by uid, leftover slots included. Revisit: if slots stop being separate users. Source: plan D-30
- **A re-run succeeds or stops before changing anything: `config_check` judges network and node_exporter values, the release's `Settings.from_config` judges what the controller reads (both exit 2), and each scripted controller restart is preceded by `systemctl reset-failed`.** — the upgrade path is the repair path, so it must not leave a working box out of service. Revisit: if the controller's start limit goes. Source: issue #43
- **The installer keeps the admin's public keys in `/etc/runnerbox/admin-keys.pub`, writes that path into the installed `box.env`, and uses the copy when the configured file is missing.** — the first install deletes a login account's own key file, and `/run` is empty after a reboot. Revisit: if keys are managed outside the installer. Source: issue #43
- **sshd reads the admin's keys from `/etc/ssh/authorized_keys.d/<user>`, owned by root, never from a home; `put_file` and `ensure_dir` only get paths whose parent directories no other user can write in; the key file is copied once, and refused when it holds anything but public keys.** — in a directory of the admin's, a link would make root write to, or give away, any file. Revisit: never for the write rule. Source: issue #42
- **After hardening only `ADMIN_USER` can open SSH, by key; a provisioner must not need a second SSH session.** — every other key and cloud-init's sudo rule are removed. Revisit: never. Source: plan D-30

## Controller

Paths: `controller/`, `install/libexec/`, `install/systemd/`

- **The controller is an unprivileged user; each slot is its own user with its own rootless Docker daemon and network namespace, started by systemd.** — root in a job is only that slot user, which cannot read the key, reach the LAN or see another job. Revisit: never weaker than this. Source: design D2
- **Poll the GitHub API (conditional requests, rate limits honoured); no webhooks.** — nothing may need an inbound path from the internet. Revisit: if polling proves unreliable. Source: design D4
- **The repository, run, job and runner listings read by polling are conditional, and the ETag cache keeps a job list only while its run is listed.** — a 304 costs no quota, and a cache that only grows eats the memory set aside for the box. Revisit: if GitHub stops answering 304 for unchanged lists. Source: issue #52
- **Re-check that a repository is private and not a fork before every mint; delete only runners carrying the box's own prefix.** — a public repository would let strangers run code on the box. Revisit: never. Source: design D4
- **The credential is a GitHub App with Administration: write and Actions: read only, installed on selected private repositories; tokens are opaque strings, never logged.** — short-lived tokens, revocable in one place. Revisit: if GitHub offers a narrower permission for runner registration. Source: design D3
- **The slot is reset as root before every use, verified, and quarantined if anything survives; there is no stop-time wipe.** — a job must leave nothing for the next one, and a reset at every start also runs after a crash, a kill or a power cut, which would skip a wipe at the end. Revisit: never. Source: design D4
- **Nothing survives a job: no image, tool or layer cache; a registry mirror is added only past about 50 Docker Hub pulls per 6 hours.** — a wiped daemon cannot be poisoned. Revisit: when real jobs are measured against that threshold. Source: design D6
- **Default slot is 2 GB RAM, 1 vCPU and 15 GB disk (plus 1 GB and 10 GB for the box), `SLOTS=2`, with `MemoryMax=` mandatory.** — the sample jobs fit. Revisit: with real consumer jobs. Source: design D7
- **Quarantine stays until root removes `state/N/quarantined` or the box reboots; the marker is never rewritten, and a missing firewall table is not a quarantine.** — the marker's age drives the alert. Revisit: never. Source: plan D-31
- **The slot user never reads `box.env`: the installer passes limits through a unit drop-in; a slot with no job for 24 hours exits and is reset.** — the config stays out of a job's reach. Revisit: never for the config rule. Source: plan D-31
- **Job log tails go to the journal marked `[untrusted job=… repo=… log=…]`, at most 64 KiB of each of four files.** — job output is never taken as instructions and cannot flood the journal. Revisit: if failures cannot be diagnosed from the tails. Source: plan D-31
- **Healthy, failing and silent are told by a required heartbeat; fail pings cover a rejected credential, rate limit, no usable slot, stuck queue, runner cut-off, low disk, an open outside layer and a slot quarantined longer than `QUARANTINE_ALERT_MINUTES`; a GitHub outage is `degraded`, never a fail.** — someone must learn the box is down. Revisit: if an alert proves noisy or one is missed. Source: design D15, plan D-26
- **Queued jobs are listed on every cycle that reaches GitHub, also when a drain or outside-layer flag stops the hand-out; only the hand-out is skipped.** — a box that takes no job must still say that jobs wait. Revisit: never. Source: issue #44
- **Each GitHub failure has one state: a 401, or a 403 or 404 on the installation lookup or token mint, is `credential-rejected`, and so is a 403 from every repository; a network failure or broken answer is `degraded`; a refusal for one repository is logged and skips only that one; a damaged key is a config error. None ends the controller.** — a lasting fault must alert, and a passing one must not cost the box. Revisit: if GitHub's answers differ from these. Source: issue #41
- **The controller pings the systemd watchdog before every attempt of a GitHub request, besides after each cycle and while it waits; a cycle has no time limit.** — a slow GitHub must not get the controller killed, and a slow cycle still hands out jobs; the price is a late heartbeat. Revisit: if slow cycles leave the heartbeat silent; then give the cycle a time budget below `WatchdogSec` that ends it as `degraded`. Source: issue #47
- **Metrics are pull only, admitted from the trusted range, and only allowlisted repository names and trimmed job names become labels.** — nothing opens a path toward the trusted side, and pushers write those names. Revisit: if traces are wanted. Source: design D15
- **Alert and drain thresholds are config keys with defaults: queue 15 min, free space and inodes 10 %, drain wait 30 min, quarantine alert 60 min.** — both parsers know them. Revisit: after measuring on real load. Source: plan D-22
- **`IDLE_TIMEOUT` is seconds or `s`, `sec`, `m`, `min`, `h`, `hr` (empty 300); `POLL_INTERVAL` seconds (empty 30); runner names use `daemon.box_name`.** — controller, slot script, `doctor` and `status` must agree. Revisit: never. Source: plan D-28
- **`doctor` runs root and slot probes, `--passive` as any user and `--root-probes` on a timer; it exits 0 sound, 1 failed or unprovable, 2 usage; it holds a slot by marker and resets it afterwards; a marker whose process is gone is taken first and its slot reset at once, before anything uses it, so the marker holds that process id, readable by the controller; status files belong to group `runnerbox-admin`.** — an inconclusive run must never clear the outside-layer flag. Revisit: if probes need a dedicated slot. Source: plan D-33, issue #50
- **Every boot starts with the outside-layer flag set, by a boot-only `tmpfiles.d` line, and only a clean root probe run clears it; a failed run is repeated every 5 minutes, and root probe runs never overlap. The heartbeat reports `outside-layer-open` until that run.** — a flag kept on disk would let a box whose last probe was clean hand out jobs before it is checked again. Revisit: if the alert after a reboot proves noisy. Source: issue #46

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
- **IPv6 is off in the box and in the outside layer.** — the private-range rules do not cover a LAN's IPv6 prefix. Revisit: when IPv6 rules are designed. Source: design D8
- **One UCI script serves fw3 and fw4, dry run by default, BusyBox ash, with the VLAN device as an input; it never turns on VLAN filtering for the LAN bridge.** — switch hardware differs, and that change touches every client. Revisit: when fw3 routers no longer matter. Source: design D13
- **Access is key-only SSH from the trusted side to an admin without sudo, with no agent forwarding and no tunnel on the box.** — each of those would hand a job or a stolen key more reach. Revisit: never for tunnels and forwarding. Source: design D14

## Docs

Paths: `docs/`, `README.md`, `AGENTS.md`, `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md`

- **Operations anchors are fixed: `box-silent`, `jobs-queue-nothing-starts`, `slot-quarantined`, `disk-low`, `credential-rejected`, `runner-cutoff-soon`, `rate-limited`, `github-outage`, `reboot-mid-job`, `required-checks-blocked`, `outside-layer-open`.** — heartbeat, `doctor`, `status` and the guides link to them through one reason table. Revisit: only with code and tests together. Source: plan D-10
- **A new App key never goes on a box that may be compromised: new key, delete the old one on GitHub, destroy the VM, then give the new key to the new box. The routine rotation, which deletes the old key last, is only for a trusted box.** — whoever has root on the box reads any key put there. Revisit: never. Source: issue #39
- **Consumers switch with the repository variable `CI_RUNNER`, keep Dependabot on hosted runners, and fail back with `runnerbox failover`.** — one command per repository when the box is down. Revisit: if labels stop working as a single string. Source: design D16
- **One agent file, `AGENTS.md`, with no `CLAUDE.md`; README, threat model, operations and one install guide are the docs set.** — one runbook for agents and people. Revisit: when a topic outgrows the guide. Source: design D18
- **The licence is PolyForm Noncommercial 1.0.0, its text unaltered; commercial use needs a licence from the owner, and outside contributions need a written agreement first.** — companies should not use the project for free, and the owner must be able to sell licences that cover all of it. Revisit: when the owner decides. Source: design Q2
- **Making the repository public is the owner's call.** — it cannot be undone for anyone who already has a copy. Revisit: when the owner decides. Source: plan D-18

## Workflows

Paths: `.github/`, `tools/`, `tests/`, `pyproject.toml`

- **No estate details in any tracked file or commit message; the pre-push hook and a full-history scan check local patterns, with the repository owner's account name as the one exception.** — pushed history is never rewritten. Revisit: never. Source: plan D-24
- **`python3 tools/check.py` is the one check entry point, for people and CI.** — one definition of passing. Revisit: never. Source: plan D-7
- **CI runs on GitHub-hosted runners, actions are pinned by commit and updated by Dependabot, and a scheduled workflow proposes runner bumps.** — the project's checks must not depend on the box. Revisit: if an install test needs its own runner. Source: design D5, D18
- **Shell is tested through pytest, not bats.** — bats was not available where the tests run. Revisit: if shell tests become unwieldy. Source: plan D-6
- **Release tarballs are built deterministically.** — a checksum can be compared with a rebuild. Revisit: never. Source: plan D-11
- **A tarball is `runnerbox-<version>.tar.gz` with one top directory `runnerbox-<version>/`.** — the provisioner and guides depend on the layout. Revisit: never without changing both. Source: plan D-23
- **Releases are semver tags with a tarball and its SHA-256, and consumers pin a tag.** — a box is upgraded on purpose. Revisit: when artifact attestation is added. Source: design D17
