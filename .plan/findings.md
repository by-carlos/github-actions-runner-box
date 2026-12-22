# Review findings: the final review of plan-runner-box

The whole diff of the run, `git diff origin/main...HEAD`, reviewed on 2026-12-23 in three areas (installer, controller, everything else), duplicates merged.

## Finding: The "treat the box as compromised" instructions put the new App key on the compromised box
- Kind: defect
- Severity: high
- Paths: `docs/operations.md`, `AGENTS.md`
- Introduced: run
- Where to look: docs/operations.md:145-147 (slot-quarantined, Escalate), :294-295 (outside-layer-open, Escalate), :299-320 (Key rotation), :329-330 (Restore step 2); AGENTS.md:128-129
- Failure: a hostile job got root on the box. The operator follows "rotate the App key and rebuild the box" in that order. Key rotation steps 2-5 copy the new key to `/dev/shm` on that box, install it as `/etc/runnerbox/app-key.pem` and have the box use it; only then is the old key deleted. The attacker now holds the new key, and the rebuilt box uses the same one. Restore step 2 links to the same procedure. AGENTS.md makes it firmer for an agent: "Before deleting an App key, confirm the box polls GitHub with the new one."
- Verified: re-read by the final review
- Fix: add a "box may be compromised" order to Key rotation and link the two Escalate lines and Restore step 2 to it: delete the old key on GitHub, destroy the VM, generate a new key, give it only to the new box. Limit the AGENTS.md sentence to a routine rotation.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: An upgrade that waited for a job can quarantine that job's slot
- Kind: defect
- Severity: high
- Paths: `install/lib/upgrade.sh`, `install/lib/users.sh`, `install/libexec/reset-slot`
- Introduced: run
- Where to look: upgrade.sh:50 `busy_slots` and :59 `wait_until_idle`; users.sh:168-172 (`ensure_dir "$RB_SLOTS_DIR/$slot"` in `step_users`); reset-slot:190-199 `wipe`, :219 and :226-235 in `verify`
- Failure: "Idle" means only that no `jit` file exists. The reset deletes the home, then the `jit` file, and then still searches every writable mount twice, which takes seconds. The installer goes on as soon as `jit` is gone, and `step_users` finds the home missing and creates it again, owned by the slot user. The running reset sees that directory as something that survived and writes the `quarantined` marker. The slot stays out until root removes the marker or the box reboots; `restart_slot` treats a quarantine as acceptable, and `doctor` then reports it. This is the normal upgrade path when a job was running, and only that path: slots that were already waiting are not affected. The same window exists for `xdg/N` when `install_runtime_dirs` runs `systemd-tmpfiles --create` (only when SLOTS changes).
- Verified: reproduced on a staged root with a slowed disk search (9 of 16 rounds); not run on a real box
- Fix: do not create the slot home in `step_users`. The reset already creates it and joins it to the disk quota project, so `slot_disk_cap` only has to set the limit, looking the mount up from `$RB_SLOTS_DIR`. For `xdg/N` too, count a slot as idle only once it is `ready` or `quarantined` as well as without a `jit`.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: A suspended or uninstalled App is reported as a GitHub outage, with healthy pings for ever
- Kind: defect
- Severity: high
- Paths: `controller/runnerbox/daemon.py`, `controller/runnerbox/github.py`, `docs/operations.md`
- Introduced: run
- Where to look: daemon.py:403 (`cycle`, `except (Degraded, ApiError)`); github.py:305 (`installation_token`) and :381 (`_send`, only 401 is `CredentialRejected`); health.py:134 and :148; docs/operations.md:183
- Failure: the installation is suspended or removed, so the cached token gets a 401 and `POST /app/installations/<id>/access_tokens` then answers 403 or 404. That is an `ApiError`, which `cycle` turns into `degraded`. `degraded` is a success ping, and `queue-stuck` cannot fire because `report.jobs` stays None. The box serves nothing and the heartbeat stays green indefinitely. `docs/operations.md` lists "App suspended or uninstalled" under `credential-rejected`, and design D3 names "suspended App" as that state. The same happens for any other lasting 4xx, such as a missing App permission.
- Verified: reproduced against the repository's own fakes; re-run by the final review; the exact status GitHub sends is assumed
- Fix: raise `CredentialRejected` for 403 (not a rate limit) and 404 on the two App-JWT calls, the installation lookup and the token mint.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: A truncated or non-JSON answer from GitHub crashes the controller, and five crashes stop it for good
- Kind: defect
- Severity: medium
- Paths: `controller/runnerbox/github.py`, `controller/runnerbox/daemon.py`, `install/systemd/runnerbox-controller.service`
- Introduced: run
- Where to look: github.py:410 (`_once`: `e.read()` runs inside an `except` clause, so its sibling clauses do not cover it); :348 (`_request`, `resp.json()`); daemon.py:724 (`run`, `cycle()` has no guard)
- Failure: a 502 whose body is cut off or stalls raises `IncompleteRead` or `TimeoutError`; a 200 with an HTML body raises `JSONDecodeError`. `cycle` catches neither, so the process dies. A TLS error while reading an answer (`ssl.SSLError`, a plain `OSError`) is not in `_once`'s list either. If GitHub keeps answering that way, `RestartSec=10s` with `StartLimitBurst=5` in 10 minutes puts the unit in `failed`, and the box stays down after GitHub recovers. The daemon's docstring says "GitHub trouble never crashes the loop".
- Verified: reproduced against the repository's own fakes; re-run by the final review
- Fix: read the error body inside a guarded block, catch `OSError` there, and turn an undecodable 2xx body into `Degraded`.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: One repository's 4xx stops hand-outs for every repository
- Kind: defect
- Severity: medium
- Paths: `controller/runnerbox/daemon.py`
- Introduced: run
- Where to look: daemon.py:498 and :511 (`_github`, per-repository calls with no guard); :530-545 (`_hand_off`, no `except ApiError`)
- Failure: two repositories have queued jobs, and GitHub refuses the JIT mint (or the runner list) of one with a 403, 404 or 422. The `ApiError` ends the whole cycle. `_last_repo` does not change, so the same repository goes first in every cycle and the healthy one never gets a slot. The state is `degraded`, so the ping stays green. A repository deleted or taken out of the installation does the same to all others for up to `REPO_CACHE_SECONDS` (5 minutes).
- Verified: reproduced against the repository's own fakes; re-run by the final review
- Fix: catch `ApiError` per repository in the listing and in `_hand_off`, log it and go on with the others.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: A reload with a damaged key reports success, then the controller crash-loops and stays down
- Kind: defect
- Severity: medium
- Paths: `controller/runnerbox/daemon.py`, `controller/runnerbox/github.py`
- Introduced: run
- Where to look: daemon.py:367-384 (`reload`) and :767 (`load`); github.py:270 (`from_config` only reads the text) and :289 (`app_jwt`)
- Failure: during key rotation a truncated or wrong PEM is installed and the unit reloaded. `reload` logs "reloaded the config and the App key" and drops the working client. The next request raises `jwt.exceptions.InvalidKeyError`, which `cycle` does not catch. Each restart hits the same error, with exit code 1 instead of 2, until the start limit stops the unit. The code promises "reload failed, keeping the running config", and the unit's comment promises exit 2 for an unreadable key. A key file with non-ASCII bytes (DER) fails earlier, with an uncaught `UnicodeDecodeError` in `reload` itself.
- Verified: reproduced against the repository's own fakes; re-run by the final review
- Fix: parse the key in `GitHubClient.from_config` and raise `ConfigError` when that fails; `reload` and `main` already handle that error.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: With the drain flag set, stuck jobs never raise an alert
- Kind: defect
- Severity: medium
- Paths: `controller/runnerbox/daemon.py`, `controller/runnerbox/health.py`, `docs/operations.md`
- Introduced: run
- Where to look: daemon.py:509 (`_github` returns before it lists the queued jobs); :609 (`report_health` gets `jobs=None`); docs/operations.md:77-84
- Failure: an installer killed with `kill -9` leaves `/run/runnerbox/drain`. From then on the box hands out nothing, but each cycle has `jobs=None`, so `oldest_queued` is None and the ping is "healthy", however long jobs wait. `drain-stale` is only a warning in `status` and `doctor`, which nobody is prompted to run. Design D15 defines healthy as "the oldest queued matching job is younger than `QUEUE_ALERT_MINUTES`", and the operations page gives the drain flag as the first cause to check for a `queue-stuck` alert. `runnerbox status` also says `queued jobs: 0` meanwhile.
- Verified: reproduced against the repository's own fakes; re-run by the final review
- Fix: list the queued jobs before the `if not report.minting: return`, and skip only the hand-out.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: Bad config values are found only after the box has been changed
- Kind: defect
- Severity: medium
- Paths: `install/lib/common.sh`, `install/lib/hardening.sh`, `install/lib/node_exporter.sh`, `DECISIONS.md`
- Introduced: run
- Where to look: common.sh:214 `config_check`; hardening.sh:26 `read_network_config`, called at :229; node_exporter.sh:107-115
- Failure: `TRUSTED_SSH_CIDR`, `ROUTER_WAN_IP` and `METRICS_LISTEN` are checked in the sixth step. By then the new package, slot scripts and `box.env` are in place. An upgrade with a typo exits 1 (not 2, "bad config") and leaves the bad file installed. The old controller keeps running until its next restart, and with a bad `METRICS_LISTEN` it then refuses the file and stays down. The clash between `METRICS_LISTEN` port 9100 and `NODE_EXPORTER=yes` is found one step later still. Values only the controller reads, such as `POLL_INTERVAL=30s`, are never checked: the units step stops the working controller and the new one exits 2, so the box goes silent. DECISIONS.md, Installer: "bad network config values stop the installer before any change".
- Verified: reproduced with the real installer on a staged root
- Fix: call `read_network_config` and the node_exporter checks from `config_check`, so they exit 2 before `step_upgrade_begin`. For the controller's own keys, load the new config with the release's `Settings.from_config` before anything is replaced, or add those keys to `config_check`.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: The holder of the admin key can become root during an installer run
- Kind: defect
- Severity: medium
- Paths: `install/lib/users.sh`, `install/lib/common.sh`
- Introduced: run
- Where to look: users.sh:137-138 `ensure_admin`; common.sh:161-166 `put_file` and :142 `ensure_dir`
- Failure: root writes `authorized_keys` through a temporary file inside `~/.ssh`, which the admin user owns. Between `mktemp` and the following `cat >`, `chown` and `chmod`, a process of the admin user can replace the temporary file with a link. Root then writes through the link and gives the target to the admin user, for example `/etc/sudoers` or `/usr/local/bin/runnerbox`. The kernel's protected-symlinks rule does not apply, since the directory is not sticky. The admin only has to change `authorized_keys` first, so that the installer writes it, and leave a loop running until the next upgrade. DECISIONS.md (Access) and the threat model say this account has no way to root and that a stolen key only reads the journal and status.
- Verified: the overwrite reproduced as one user; the change of owner read only
- Fix: write the keys as the admin user (`setpriv --reuid --regid --clear-groups`), or keep them in a root-owned file such as `/etc/ssh/authorized_keys.d/<admin>` and point `AuthorizedKeysFile` there. The second also needs a change in `harden_ssh` and in the clean-up of old keys.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: The third installer re-run within ten minutes leaves the controller stopped
- Kind: defect
- Severity: medium
- Paths: `install/systemd/runnerbox-controller.service`, `install/lib/upgrade.sh`, `install/lib/units.sh`, `controller/runnerbox/cmd_runner_upgrade.py`
- Introduced: run
- Where to look: runnerbox-controller.service:8-9; upgrade.sh:91; units.sh:48 `restart_all`; cmd_runner_upgrade.py:140
- Failure: the unit allows five starts in ten minutes, and systemd counts manual ones. Each re-run starts the controller twice, `runner-upgrade` once. A fresh install and two re-runs use all five, for example while fixing what `doctor` reports. The third re-run's first restart stops the controller and is refused the start; the installer prints only a warning and goes on, and `restart_all` then fails with exit 1. The controller stays failed, a further re-run fails the same way, and the box hands out nothing until the ten minutes pass or someone runs `systemctl reset-failed`, which no guide mentions.
- Verified: systemd's limit reproduced with a throwaway user unit; starts per run counted from the code
- Fix: run `systemctl reset-failed runnerbox-controller.service` (ignoring its result) just before each of the three restarts. It clears the counter.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: The documented upgrade fails when the admin key file is gone
- Kind: defect
- Severity: medium
- Paths: `install/lib/preflight.sh`, `install/lib/controller.sh`, `install/lib/hardening.sh`, `docs/operations.md`, `docs/guide/install.md`
- Introduced: run
- Where to look: preflight.sh:128-130 `_check_inputs`; controller.sh:47-52 `install_config` (rewrites only the App key's path); hardening.sh:207-214 `end_provisioning_access`
- Failure: `ADMIN_SSH_KEYS_FILE` must exist on every run, but nothing keeps it. (a) If it names a login account's file, such as `/home/ubuntu/.ssh/authorized_keys` or `/root/.ssh/authorized_keys`, the first install deletes that file itself. (b) If it was staged on `/run` beside the App key, it is gone after a reboot. The upgrade in operations.md (`--config /etc/runnerbox/box.env`) then stops with exit 3, "no SSH public key". So does a re-run after a first install that failed late.
- Verified: reproduced on a staged root
- Fix: treat it like the App key: copy it to `/etc/runnerbox/admin-keys.pub`, have `install_config` write that path, and accept the installed copy in preflight when the configured file is missing.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: Key rotation loses the new key: systemd deletes it from /dev/shm about ten seconds after the copy
- Kind: defect
- Severity: medium
- Paths: `docs/operations.md`
- Introduced: run
- Where to look: docs/operations.md:303-314 (Key rotation, steps 2 and 3)
- Failure: step 2 runs `scp` as the admin user to `/dev/shm/new-key.pem`; step 3 is done as root on the console. When the `scp` session ends and the admin has no other session, systemd-logind's `RemoveIPC=yes` (the default) removes every file that user owns in `/dev/shm`, after `UserStopDelaySec` (10 s). Step 3's `install` then fails with "cannot stat", and it fails again on every retry. The likely workaround is to put the key on a disk, which the project forbids.
- Verified: from systemd's manual and source; not tried on a box
- Fix: tell the operator to open an SSH session to the box first and keep it open until step 3 is done, and say why.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: A job can start a user manager outside its slot's sandbox and memory cap
- Kind: design
- Severity: medium
- Paths: `install/systemd/runnerbox-slot@.service`, `install/libexec/reset-slot`, `install/lib/users.sh`
- Introduced: run
- Where to look: runnerbox-slot@.service:47-55 (nothing hides `/run/dbus`); users.sh:106-112 `restrict_user` (removes the linger file only when the installer runs); reset-slot:190 `wipe` (does not touch it)
- Failure: a job calls `SetUserLinger` for its own uid on the system bus. logind's shipped policy allows that for any user. logind then writes `/var/lib/systemd/linger/rbslotN` and starts `user@<uid>.service`, where the job can run programs outside the slot unit: no `MemoryMax=`, no process hiding, no private `/tmp`. The firewall still holds, since it matches the uid. The reset kills those processes, but `/run/user/<uid>` is a mounted directory owned by the slot user, so the search should report it as a stray and quarantine the slot. The linger file belongs to root, so the reset never sees it, and logind starts the manager again at boot: the documented "a reboot clears the marker" would not help. Design D10 says "no lingering, no `user@` manager".
- Verified: checked in parts, not end to end
- Fix: needs a decision: `InaccessiblePaths=-/run/dbus` in the slot unit is the likely one (rootless Docker here uses cgroupfs and should not need the bus), to be proven with a real job. Also remove `/var/lib/systemd/linger/$user` in the reset.
- Outcome: raised: design; the fix needs a choice; parked

## Finding: A job can write straight to the journal, without the untrusted mark
- Kind: design
- Severity: medium
- Paths: `install/systemd/runnerbox-slot@.service`, `AGENTS.md`, `docs/threat-model.md`
- Introduced: run
- Where to look: runnerbox-slot@.service:47-55; run-slot:103-112 `copy_tail` (the only place that adds the mark)
- Failure: `/run/systemd/journal/socket` and `/dev/log` are open to every user and stay reachable from the slot. A job can log `reset-slot: slot 1: ready`, or an instruction aimed at an agent, and `journalctl -u runnerbox-slot@1` shows it among the box's own lines with no `[untrusted ...]` mark. It also gets around the 64 KiB cap on each log file. AGENTS.md tells agents to recognise job text by that mark, and the threat model lists the mark as the control against forged lines.
- Verified: the sockets are reachable under the unit's main sandbox settings; not tried from a real slot
- Fix: needs a decision: hide the sockets from the slot (`InaccessiblePaths=` on `socket`, `dev-log`, `stdout` and `syslog` in `/run/systemd/journal`; the unit's own output is connected before that applies), or say in AGENTS.md and the threat model that only lines from another `_UID` are the box's own.
- Outcome: raised: design; the fix needs a choice; parked

## Finding: A reboot clears the outside-layer flag, and jobs can run for 2 to 17 minutes before the next probe
- Kind: design
- Severity: medium
- Paths: `controller/runnerbox/daemon.py`, `controller/runnerbox/cmd_doctor.py`, `install/systemd/runnerbox-probe.timer`, `docs/operations.md`, `docs/threat-model.md`
- Introduced: run
- Where to look: daemon.py:209 (the flag lives in `/run`) and :451 (`_stop_flags`: no flag means minting); cmd_doctor.py:543; runnerbox-probe.timer (`OnBootSec=2min`, `RandomizedDelaySec=15min`)
- Failure: a probe got through and hand-outs stopped. The box reboots, `/run` is empty, and the controller mints from its first cycle although the layer is still open. The random delay applies to `OnBootSec=` too, so the first probe comes 2 to 17 minutes after boot; the threat model says two. The operations page says "The box hands out no job until a clean probe run", which a reboot breaks. The box's own nftables rules still hold in that window.
- Verified: the loss of the flag reproduced; the delay from systemd's manual
- Fix: needs a decision: keep the flag on disk (for instance in `/var/lib/runnerbox`), or have boot start with the flag set so the first clean probe run opens the box. Either way, take the random delay off the boot trigger.
- Outcome: raised: design; the fix needs a choice; parked

## Finding: A slow GitHub makes the watchdog kill the controller in the middle of a cycle
- Kind: design
- Severity: medium
- Paths: `controller/runnerbox/daemon.py`, `controller/runnerbox/github.py`, `install/systemd/runnerbox-controller.service`
- Introduced: run
- Where to look: daemon.py:724-730 (`run` pings only after the whole cycle and while it waits); github.py:373-403 (`_send` may take 4 x 15 s plus backoff, or 3 x 60 s of `Retry-After`, per request); `WatchdogSec=5min`
- Failure: during a brownout each request succeeds on its fourth try, or each gets one `Retry-After: 60`. Every request stays inside the client's own limits, but about six of the first kind or five of the second pass 300 s without a `WATCHDOG=1`. systemd aborts the controller, the next run meets the same GitHub, and no cycle finishes: no heartbeat, no status file, and hand-outs only if the kill comes late enough. An outage that should read `degraded` looks like a dead box.
- Verified: 454 simulated seconds without a ping reproduced; the kill read only
- Fix: needs a decision: ping the watchdog between requests and during the client's sleeps (simple, but then only a hung request is caught), or give the cycle a time budget below `WatchdogSec` and end it as `degraded`.
- Outcome: raised: design; the fix needs a choice; parked

## Finding: Restarting runnerbox-nft restarts every slot at once
- Kind: defect
- Severity: low
- Paths: `docs/operations.md`, `DECISIONS.md`, `install/lib/units.sh`, `install/systemd/runnerbox-slot@.service`
- Introduced: run
- Where to look: docs/operations.md:142 and :361-362; DECISIONS.md, Installer, "Slots restart one by one"; units.sh:47 `restart_all`; runnerbox-slot@.service:8 (`Requires=runnerbox-nft.service`)
- Failure: systemd passes a restart on to units that `Requires=` the restarted one. (1) The operations page tells the operator to run `systemctl restart runnerbox-nft` for one unusable slot, and does not say that it cuts off every running job. (2) In an upgrade, `restart_all` restarts that unit, so all slots restart together before the slot-by-slot pass, and "one by one" does not hold. The box is drained then, so no job is lost.
- Verified: from systemd's manual and plan decision D-30
- Fix: warn in the operations page (or use `nft -f /etc/runnerbox/runnerbox.nft`, which cuts nothing off), and correct the DECISIONS.md line.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: The per-slot free-space guard measures the slot's own quota, not the disk
- Kind: defect
- Severity: low
- Paths: `controller/runnerbox/daemon.py`, `controller/runnerbox/slots.py`
- Introduced: run
- Where to look: daemon.py:466 (`_disk_low`, `statvfs` on the slot home); :674 (`_slot_filesystem_low`, the right path, used for health only); install/lib/users.sh:100-101 and reset-slot:263 set the project quota on that home
- Failure: on XFS with an enforced project quota, `statvfs` on the slot home returns the quota's numbers. On Linux 6.8, Ubuntu 24.04's release kernel, free space is the quota minus what the slot uses, even when the disk has less. A free slot has just been wiped, so it always looks nearly 100 % free. With the slot disk at 5 % the health check fails with `disk-low`, but the slot is still handed out and the job runs out of space. Plan D-22 and the operations page say no slot is handed out below the threshold.
- Verified: read in the Linux 6.8 source; not measured on a box
- Fix: treat every free slot as low when `_slot_filesystem_low()` is true, besides the per-home check.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: A killed doctor takes a slot out of service unseen, and the next doctor can return it without a reset
- Kind: defect
- Severity: low
- Paths: `controller/runnerbox/cmd_doctor.py`, `controller/runnerbox/slots.py`
- Introduced: run
- Where to look: cmd_doctor.py:554 (`_take_hold` takes over a dead process's marker) and :602-615 (`held_slot` resets only when `used`); slots.py:49 (`usable` includes `HELD`)
- Failure: `doctor` is killed with SIGKILL during the slot probes. Its `hold` marker stays, the slot is never handed out, and no health reason names it. The next root `doctor` takes the marker over. If the controller then finishes no cycle in time (it may be waiting out a rate limit), `_confirmed` is False, so the marker is removed without a reset. The slot is `free` again with what the first run left, possibly its Docker daemon, which may live up to 600 s in the same runtime directory. "The slot is reset as root before every use" no longer holds; the leftovers are doctor's, not a job's.
- Verified: reproduced against the repository's own fakes; re-run by the final review
- Fix: have `_take_hold` report a take-over, and in that case run `_give_back` before the marker is removed.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: The reset does not see a process whose main thread has ended
- Kind: defect
- Severity: low
- Paths: `install/libexec/reset-slot`
- Introduced: run
- Where to look: reset-slot:115-141 `slot_pids`, the test at :131
- Failure: a process whose first thread has exited while others still run shows `State: Z` in `/proc/<pid>/status`. `slot_pids` skips every `Z`, so the reset neither kills it nor counts it, and can mark the slot ready beside it. systemd normally kills everything in the slot's control group first, so this needs a process outside that group (see the user manager finding). It does break the rule that the reset verifies and quarantines whatever survives.
- Verified: reproduced
- Fix: also read the `Threads:` line and skip a `Z` only when it is 1 or less. `Threads:` comes after `Uid:`, so the loop must not stop at `Uid:`.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: A second signal can cut the abort short and leave the drain flag set
- Kind: defect
- Severity: low
- Paths: `install/install.sh`
- Introduced: run
- Where to look: install.sh:71-84 `on_exit` and the traps
- Failure: `on_exit` leaves HUP, INT and TERM active. A second signal to the process group within a few milliseconds, as a closing terminal can send, kills the subshell that is about to remove the drain flag, and the installer exits without retrying. The box then takes no job until root removes the flag; `status` shows it. `cmd_runner_upgrade.py:237` guards against exactly this.
- Verified: reproduced, rare (2 of 63 rounds)
- Fix: `trap '' HUP INT TERM` as the first line of `on_exit` after `rc=$?`; the subshell inherits it.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: Failover misses jobs that wait inside a run already in progress
- Kind: defect
- Severity: low
- Paths: `controller/runnerbox/cmd_failover.py`
- Introduced: run
- Where to look: cmd_failover.py:66 (`queued_run_commands`, `--status queued` only)
- Failure: the box dies while a run has one finished job and a second one queued for the box. GitHub lists that run as `in_progress`, so `failover --off` prints "no queued runs" and the job waits up to 24 hours. The controller knows this case: `github.py:505` reads both states because "a multi-job run's later jobs queue while the run is in progress".
- Verified: read in the code; not run
- Fix: list `in_progress` runs too and name those that have a queued job.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: The printed "cancel && rerun" line re-runs before the cancel has finished
- Kind: defect
- Severity: low
- Paths: `controller/runnerbox/cmd_failover.py`
- Introduced: run
- Where to look: cmd_failover.py:78 (`queued_run_commands`)
- Failure: `gh run cancel` returns once GitHub accepts the request, not once the run has ended, and GitHub refuses to re-run a run that has not completed. The second half of the line can then fail, which leaves the run cancelled and not re-run.
- Verified: read in the code; GitHub's timing is assumed
- Fix: print `gh run cancel <id> ...; gh run watch <id> ...; gh run rerun <id> ...`, so the re-run waits for the end.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: Failover prints workflow names raw inside lines the operator is told to run
- Kind: defect
- Severity: low
- Paths: `controller/runnerbox/cmd_failover.py`
- Introduced: run
- Where to look: cmd_failover.py:77 (`queued_run_commands`) and :141
- Failure: anyone with write access to a repository chooses the workflow's name, and a quoted YAML name can hold a newline. A name such as `"ci\ncurl ... | sh"` ends the `#` comment and puts its own command among the lines under "To move queued runs, run these". Terminal control characters pass too. `status` and `doctor` clean such text with `cmd_status.clean`; this command does not.
- Verified: reproduced against the repository's own fakes; re-run by the final review; whether GitHub keeps a newline in a name is not known
- Fix: pass both names through `cmd_status.clean`.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: doctor writes the outside-layer flag through a symbolic link, as root
- Kind: defect
- Severity: low
- Paths: `controller/runnerbox/cmd_doctor.py`
- Introduced: run
- Where to look: cmd_doctor.py:543-544 (`run_root_probes`)
- Failure: `/run/runnerbox` is writable by the controller's group. A compromised controller plants `outside-layer-open` as a dangling link; when a probe gets through, an interactive root `doctor` creates the link's target, with fixed text, anywhere on the box. The timer's sandbox confines its own runs. `install/lib/upgrade.sh:19` guards the drain flag against exactly this ("a link planted under the flag's name is replaced, never followed").
- Verified: reproduced against the repository's own fakes; re-run by the final review
- Fix: write a temporary file and rename it over the flag, as `drain_on` does.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: The conditional-request cache is never emptied
- Kind: defect
- Severity: low
- Paths: `controller/runnerbox/github.py`
- Introduced: run
- Where to look: github.py:349-350 (`_request`, `self._etags`)
- Failure: every workflow run ever seen queued or in progress leaves its decoded job list in memory until the next reload or restart. That is about 33 MiB per 1000 runs of four 12-step jobs. All runs of the served repositories count, those on hosted runners too, and the controller's unit has no memory limit. A busy account can use up the 1 GB meant for the box itself.
- Verified: reproduced against the repository's own fakes; re-run by the final review
- Fix: after each `queued_jobs`, drop that repository's `/runs/<id>/jobs` entries whose run is no longer listed.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: On a busy one-slot box the metrics page gets no job durations until the queue is empty
- Kind: defect
- Severity: low
- Paths: `controller/runnerbox/demand.py`, `controller/runnerbox/metrics.py`
- Introduced: run
- Where to look: demand.py:160 (`next_name` counts from the names in use now); metrics.py:219 (`observe`: a job is looked up again once its runner's name is no longer held)
- Failure: when the previous runner is gone, the sequence starts again at 1, so each runner is `runnerbox-<box>-1-1`. The metrics code sees that name still held and never looks up the finished job. While one job follows another, `runnerbox_job_duration_seconds` stays still; past 500 jobs waiting for a lookup, new ones are dropped. With two or more slots a name can come back too, whenever no other runner is held at that moment.
- Verified: reproduced against the repository's own fakes; re-run by the final review
- Fix: in `Daemon`, keep the highest sequence number used and pass it to `next_name`, so a name is not reused while the controller runs.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: DNS_RESOLVER does nothing on a box the provisioner did not build
- Kind: defect
- Severity: low
- Paths: `install/box.env.example`, `docs/guide/install.md`
- Introduced: run
- Where to look: box.env.example:37 ("the DNS resolver jobs may use"); docs/guide/install.md:170 and :226-236
- Failure: on the "Without Proxmox" path the operator sets a public resolver in `box.env`. The installer never applies or checks it, and the steps do not say to set the VM's resolver. The VM keeps its DHCP resolver, normally the router. Behind a correct outside layer that address is refused, so name resolution fails even though the config looks right; without one, jobs can query the LAN's names through the box's DNS stub. The threat model mentions the second case; the key and the guide suggest the opposite.
- Verified: read in the code; not run
- Fix: say in the example that only the provisioner applies it, and add "set the VM's DNS resolver to a public one" to the guide's own-VM steps.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: The documents that ship in v0.1.0 say there is no release and that nothing ran on a real machine
- Kind: defect
- Severity: low
- Paths: `README.md`, `SECURITY.md`, `docs/threat-model.md`
- Introduced: run
- Where to look: README.md:11-15; SECURITY.md:19; docs/threat-model.md:113-114
- Failure: README says "Status: before the first release" and that the tests never ran on a real machine; SECURITY says "There is no release yet"; the threat model says the installer, controller, hardening step and `doctor` "have been tested against stand-ins only". v0.1.0 is tagged and passed a live run on a VM. A reader cannot tell what was proven, or which parts still were not (upgrades, runner-upgrade, node_exporter, the metrics page, the OpenWrt script on a router).
- Verified: re-read by the final review
- Fix: update the three passages with what the live run covered and what it did not.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked; the README part is written by this stage's README step

## Finding: CONTRIBUTING sends decisions to the design document and forbids the file AGENTS.md requires
- Kind: defect
- Severity: low
- Paths: `CONTRIBUTING.md`, `AGENTS.md`, `DECISIONS.md`
- Introduced: run
- Where to look: CONTRIBUTING.md, "Recording decisions"
- Failure: it says to edit the entry in `docs/design.md` and "Do not add a second copy elsewhere", and never names `DECISIONS.md`. AGENTS.md:11 and the head of DECISIONS.md require an entry there in the same pull request. A contributor who follows CONTRIBUTING leaves the rules in force out of date.
- Verified: re-read by the final review
- Fix: point the section to `DECISIONS.md`, with `docs/design.md` for the options weighed.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: The estate scan of commits does not see what a merge commit changes
- Kind: defect
- Severity: low
- Paths: `tools/check.py`, `tools/hooks/pre-push`
- Introduced: run
- Where to look: check.py:92 `scan_commits` (`git log -p` without `-m`, `-c` or `--cc`)
- Failure: a private host name typed while resolving a merge conflict exists only in the merge commit. `git log -p` prints no patch for merges, so both the pre-push hook and the full-history scan pass, and pushed history is never rewritten. The scan of tracked files would find it, but the hook does not run that one.
- Verified: checked on a merge commit of this repository
- Fix: add `--cc` (or `-m`) to the `git log` call.
- Outcome: raised: needs rework (27 fixable findings, limit 5); parked

## Finding: Two decision cards in the run review mislead a reader
- Kind: defect
- Severity: low
- Paths: `.plan/defaults/S15.md`, `.plan/defaults/S16.md`
- Introduced: run
- Where to look: S16.md, "the VM after a failed run"; S15.md, "how the status file gets its admin group"
- Failure: the first says "only a loose VLAN interface stops it" without saying what loose means or what stops; the second still says the installer has to make `/run/runnerbox` setgid, which decision D-33 replaced with the unit's own group
- Verified: cold read by a fresh reader; the second found by the final review
- Fix: reword the first card; replace the second with what D-33 settled
- Outcome: raised: needs rework (27 fixable findings, limit 5); accepted, won't fix: `.plan/` is deleted at closeout
