# Changelog

All notable changes to this project are documented here. The format is
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- While the box's runners wait for a job and GitHub gives them none, a stuck
  queue no longer fails the heartbeat after `QUEUE_ALERT_MINUTES`: the box is
  `degraded`, says `github-not-assigning`, and fails only after 60 minutes.
- `runnerbox status` shows a busy slot as `running a job` or `waiting for a
  job`.

- The project is called GARField, and the descriptions of the box's services say
  so in `systemctl` and the journal. The services keep their `runnerbox` names.

## [0.4.1]

### Fixed

- A slot is no longer quarantined because another slot's job deleted a folder
  while the reset searched for leftover files. When the search does fail, the
  quarantine line now names the errors.
- The `runnerbox_jobs_queued` metric no longer counts a queued job that a slot
  already has a runner for, so a job about to start does not show as waiting.

## [0.4.0]

The OpenWrt CI segment serves no DHCP any more, and the box checks that no DHCP
server answers it. Do the router step under Changed before you upgrade a box on
a router segment.

### Added

- A root probe that asks the network for an address, as a new client and as a
  relayed request. **Make sure no DHCP server answers the box before you upgrade
  it**: on a router segment run `ci-segment.sh` first; on a flat LAN block the
  box at your own firewall and leave the LAN's DHCP on. While one answers, the
  upgrade is refused and nothing is replaced, and `doctor` on an installed box
  fails, so it takes no job.
  [What to do](docs/operations.md#a-dhcp-server-answered).

### Changed

- **The OpenWrt CI segment serves no DHCP, and the router takes no input from
  it.**
  Before you run the new `ci-segment.sh`, check that the box has a fixed address
  and a public DNS resolver; the provisioner sets both. Delete `CI_DHCP_START`,
  `CI_DHCP_LIMIT` and `CI_DNS` from `network.env`, which the script now refuses.
  `runnerbox upgrade` does not change the router.

### Security

- A job that became root on the box could register a name in the router's DNS
  through DHCP, also with an address from the LAN's range. Run `ci-segment.sh`
  again to close it.

## [0.3.0]

A box can update itself to a published version when its admin asks, and a failed
upgrade no longer leaves it taking jobs. The admin can also read the box's
settings and change the safe ones without the root console. The upgrade to this
version is still done from the console.

### Added

- `runnerbox upgrade <version> <sha256> <version it replaces>`, run by the admin
  without root, installs a published version. The same command goes back to any
  older version that has it. The box refuses, changing nothing, when the version
  it replaces, the tag, the SHA-256 or the box's settings do not fit.
- `runnerbox status` shows the installed version and the last update: from, to,
  when, the result and the step that failed.
- The `upgrade-failed` alert. When an upgrade fails or is interrupted after it
  began to replace files, the box takes no job, also after a reboot, until an
  upgrade succeeds. This includes one whose final `doctor` fails, also from the
  console: run the installer again once the cause is gone.
- Tags `vX.Y.Z-rc.N` publish a pre-release.
- `runnerbox status` lists the box's settings, all but the heartbeat address.
- `runnerbox set KEY=VALUE`, run by the admin without root, changes `SLOTS`,
  `MAX_SLOTS_PER_REPO`, `SLOT_MEMORY_MAX`, `POLL_INTERVAL` or
  `SLOT_FS_MIN_FREE_PERCENT`. The box refuses a value outside its limits or a slot
  count the slot disk cannot hold, and any change while `doctor` already fails for
  another reason. It waits for running jobs, and puts the old value back when the
  new one does not work.
- `runnerbox doctor --full` lets the admin run the full check without root.
- `runnerbox memory` lists the most memory each recent job used, for choosing the
  slot count.

### Changed

- The controller asks GitHub about four repositories at once and keeps its
  connections open between reads, so a check takes less time when the box
  serves many repositories. It now connects to `api.github.com` directly: a
  proxy set in the controller's environment is no longer used.

### Fixed

- `runnerbox doctor` waits long enough for the controller when `POLL_INTERVAL` is
  above about two minutes. It could fail on a sound box.

## [0.2.1]

The ways a job could reach outside its slot's sandbox are closed, and a number
of smaller defects are fixed. Job steps that run outside a container lose the
system bus and the box's journal: check your workflows for this before you
upgrade.

### Changed

- Job steps that run outside a container can no longer use the system bus
  (`hostnamectl`, `timedatectl`) or log to the box's journal (`logger`, Docker's
  `journald` log driver), and what they write to `/tmp` and `/var/tmp` counts
  toward `SLOT_DISK_GB`.
- After a runner change, by `runner-upgrade` or by an installer run, runner
  versions other than the current one and the one in use just before it are
  deleted from `/opt/runnerbox/runner/`. Each one used to stay for good.
- The guides say what ran on a real box before v0.1.0 and what did not, that only
  the Proxmox provisioner applies `DNS_RESOLVER`, and that restarting
  `runnerbox-nft` cuts off every running job.

### Fixed

- `runnerbox doctor`, run as root, no longer fails its `SSH users` check on a
  box nobody has connected to since it booted. sshd does not print its settings
  while `/run/sshd` is missing, so `doctor` now creates it, as the installer
  does. When sshd still refuses, the finding shows sshd's own error.
- A job can no longer start a user manager that runs outside its slot's limits and
  comes back at every boot, write journal lines without the `[untrusted …]` mark,
  fill the root filesystem through `/tmp` and `/var/tmp`, or fill the box's `/run`
  through the slot's runtime directory. The reset also finds a process whose first
  thread has ended (#45).
- The estate-pattern scan now sees what a merge commit changed, so a private
  detail typed while resolving a conflict no longer passes the pre-push hook or
  the history scan. It also names every matching commit, and `tools/check.py`
  names a missing `jwt` or `cryptography` module with the command that installs
  it.
- The controller no longer keeps the job list of every run it has seen: once a
  run is no longer listed, its cached list is dropped, so the memory it takes
  stays with the runs that are active.
- Checking which runners are registered no longer costs API quota when nothing
  has changed: the request is now conditional.
- A slot left on hold by a `doctor` that was killed is now reset before it can
  take a job again: the next `doctor` borrows it first and resets it, even when
  it cannot finish its own probes. `runnerbox status` says when a hold's doctor
  is gone.
- `runnerbox failover` also lists a pending or in-progress run that has a queued
  job, with a warning that cancelling stops its running jobs.
- The lines `failover` prints wait for a cancel to finish before the re-run.
- A workflow or branch name can no longer add a line or a terminal control
  character to what `failover` prints.
- The metrics page records how long each job took on a busy box too. Runner
  names were reused as soon as a slot was free, so on a one-slot box a finished
  job looked as if it was still running. A name is now used once while the
  controller runs.

## [0.2.0]

The metrics ports get an address list of their own, the project has a licence,
and six defects are fixed. The first installer run of this version moves the
administrator's SSH keys: keep the box's console open until an SSH login works.

### Added

- Licence: PolyForm Noncommercial 1.0.0. Commercial use needs a licence from
  the owner, and outside contributions need a written agreement first.
- `METRICS_CIDR`, for the box and the router script: the addresses that may
  read the metrics ports. They get no SSH, and `TRUSTED_SSH_CIDR` then gives SSH
  only. While it is empty nothing changes. Earlier versions refuse a config
  that holds the key, so remove it before going back to one.

### Fixed

- A queued job whose workflow run has status `pending` is now picked up. The
  controller listed only `queued` and `in_progress` runs, so such a job could
  stay queued on a healthy, idle box.
- A drain or outside-layer flag no longer hides waiting jobs: the controller
  still lists them, so `queue-stuck` fires and `runnerbox status` counts them.
  A drain that lasts longer than `QUEUE_ALERT_MINUTES` with jobs waiting,
  such as a slow upgrade, now sends that alert.
- No slot is handed out while the slot filesystem is low. A home under an XFS
  project quota reports the quota's free space, so a freshly wiped slot used
  to pass the per-home check with the disk nearly full.
- The administrator's account can no longer become root during an installer run.
  Its keys are now in `/etc/ssh/authorized_keys.d/<admin>`, owned by root, and
  the installer no longer writes in that account's home. The next run moves the
  keys and removes `~/.ssh/authorized_keys`, which sshd no longer reads.
- The installer stops with exit code 3 when the file `ADMIN_SSH_KEYS_FILE`
  names holds anything but public keys and comments, so a link planted there
  cannot copy out a file that only root can read.
- A slow GitHub no longer gets the controller killed by the systemd watchdog in
  the middle of a cycle: it pings before every attempt of a request. The
  heartbeat still waits for the end of the cycle, so it can be late. A runner's
  idle time now counts from its hand-out, not from the start of that cycle.
- The installer and `runner-upgrade` can no longer run together: the second one
  refuses, so neither ends the other's drain.
- A second signal during the installer's abort, as a closing terminal can send,
  no longer leaves the drain flag set.

## [0.1.1]

Five fixes for defects that a review found after 0.1.0: the App key rotation
steps, an upgrade that quarantined a slot, the installer re-run, GitHub and key
failures, and the outside-layer flag across a reboot.

### Fixed

- A bad network, node_exporter or controller value in `box.env` stops the
  installer with exit code 2 before anything on the box changes.
- Several installer runs or runner upgrades in a short time no longer reach the
  controller's start limit and leave it stopped.
- The installer keeps a copy of the administrator's public keys in
  `/etc/runnerbox/admin-keys.pub` and names it in the installed `box.env`, so a
  re-run no longer fails when the original key file is gone.
- Operations guide: a box that may be compromised has its own order for
  replacing the App key, which never puts the new key on that box. The routine
  rotation says to keep an SSH session open, so the copied key is not removed
  before it is installed.
- An upgrade that waited for a running job no longer quarantines that job's
  slot: it also waits for the reset that follows the job, and leaves the slot
  homes to that reset. A slot that holds no job but is not ready for 10 minutes
  is not waited for any longer.
- A suspended or uninstalled GitHub App, or one that lacks a permission for
  every repository, is reported as `credential-rejected` and fails the
  heartbeat, instead of passing as a GitHub outage.
- A cut-off, stalled or non-JSON answer from GitHub no longer stops the
  controller; it counts as a GitHub outage and the next poll tries again.
- A repository that GitHub refuses is logged and skipped, and the others are
  still served.
- A damaged App key is a config error: a reload keeps the working key, and a
  start exits with code 2.
- After a reboot the box hands out no job until a clean run of the root probes.
  Before, a reboot forgot that a probe had got through. Jobs wait a few minutes
  after each reboot, and the heartbeat reports `outside-layer-open` meanwhile.
- The root probes run two to three minutes after boot, without a random delay.
  A failed run is repeated after five minutes, and two runs never overlap.
- `doctor` replaces a link planted under the outside-layer flag's name instead
  of writing through it.

## [0.1.0]

The first release.

### Added

- Installer for Ubuntu 24.04: idempotent, with a dry run; an upgrade or a
  rollback is another release's installer, which drains the box first.
- Controller: polls the private repositories of one account through a GitHub
  App and hands each queued job a single-use, ephemeral runner; refuses public
  repositories and forks.
- Job slots, each with its own user, rootless Docker daemon and network
  namespace, wiped and verified before every job; a slot that cannot be wiped
  is quarantined.
- Box firewall that keeps jobs away from private addresses and the box itself.
- `runnerbox doctor` with negative probes, repeated on a timer, and
  `runnerbox status`.
- Heartbeat, a status file, a metrics page and an optional node_exporter.
- `runnerbox runner-upgrade` with automatic switch back, and
  `runnerbox failover` to move repositories to GitHub-hosted runners and back.
- Proxmox VM provisioner.
- OpenWrt CI-segment script.
- Install guide, operations guide and agent runbook.
