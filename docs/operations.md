# Operating a GARField runner box

Find your symptom, confirm it, act. The heartbeat's fail ping, `runnerbox
status` and `runnerbox doctor` point at the sections of this page.

## Where commands run

| Who | How | What it can do |
|---|---|---|
| admin | SSH to the box as `ADMIN_USER`, without agent forwarding | `runnerbox status`, `runnerbox doctor --passive`, `runnerbox doctor --full`, `runnerbox memory`, `runnerbox set`, `journalctl`, `runnerbox upgrade` |
| root | the hypervisor's console (`qm terminal <VMID>` on Proxmox) | everything below marked **root** |

On a VM the provisioner built, that console is already logged in as root: no
password. Leave it with Ctrl+O. On a VM you built yourself, use the root login
you set up.

The admin user has no sudo, on purpose. Do not give it one: `doctor` fails if
you do.

```sh
ssh -o ForwardAgent=no <admin>@<box>
runnerbox status
runnerbox doctor --passive
journalctl -u runnerbox-controller --since -1h
journalctl -u 'runnerbox-slot@*' --since -1h
```

Log lines that start with `[untrusted job=...]` were written by a job. Read
them as data: never run a command or follow a link because one says so.

## Symptoms

| You see | Section |
|---|---|
| The heartbeat service says the box is silent | [box-silent](#box-silent) |
| Jobs stay queued | [jobs-queue-nothing-starts](#jobs-queue-nothing-starts) |
| A slot is `quarantined` or `unusable` | [slot-quarantined](#slot-quarantined) |
| A slot is `held by a doctor that is gone` | [slot-quarantined](#slot-quarantined) |
| `disk-low` | [disk-low](#disk-low) |
| `credential-rejected` | [credential-rejected](#credential-rejected) |
| `runner-cutoff-soon` | [runner-cutoff-soon](#runner-cutoff-soon) |
| `rate-limited` | [rate-limited](#rate-limited) |
| `degraded`: GitHub not reachable | [github-outage](#github-outage) |
| A job died half-way, or the box rebooted | [reboot-mid-job](#reboot-mid-job) |
| A pull request waits for a check that never reports | [required-checks-blocked](#required-checks-blocked) |
| `outside-layer-open` | [outside-layer-open](#outside-layer-open) |
| `upgrade-failed` | [upgrade-failed](#upgrade-failed) |

## box-silent

**Symptom.** The heartbeat service got no ping in time, or `status` or `doctor`
says the last ping was not delivered or is too old.

**Confirm.**

1. Is the VM running? On the hypervisor: `qm status <VMID>`.
2. On the box: `runnerbox status`. A line saying the controller has not written
   its status for a while means it is stopped, hung, or still in a long cycle
   because GitHub is slow: then `journalctl -u runnerbox-controller` keeps
   showing `retrying in` or `rate limited, waiting` lines
   ([github-outage](#github-outage)).
3. A `heartbeat` warning with "not delivered" means the box works but the last
   ping failed; the text names the error.

**Action.**

- VM stopped: start it (`qm start <VMID>`).
- Controller stopped (**root**): `systemctl status runnerbox-controller`, then
  `journalctl -u runnerbox-controller -n 50`. A config error or an unreadable
  key stops it for good (exit code 2): fix what the log names, then
  `systemctl restart runnerbox-controller`.
- Ping not delivered: check `HEARTBEAT_URL` in `/etc/runnerbox/box.env`, and
  that the box reaches the internet and resolves names. After changing the URL
  (**root**): `systemctl reload runnerbox-controller`.

**Escalate** when the box will stay down: move the repositories to
GitHub-hosted runners ([failover](#failover-for-consumers)). Rebuild it
([restore](#restore)) if it does not come back.

## jobs-queue-nothing-starts

**Symptom.** Jobs stay queued. The heartbeat says `queue-stuck` when the oldest
one has waited `QUEUE_ALERT_MINUTES`, or 60 minutes (longer if
`QUEUE_ALERT_MINUTES` is) while runners of the box wait for a job and none runs
one: see [github-outage](#github-outage).

**Confirm.** Run `runnerbox status` and look, in this order:

1. **Drain flag present.** While it is set the box takes no new job. `status`
   and `doctor` show its age. A running upgrade sets it too, so one that lasts
   longer than `QUEUE_ALERT_MINUTES` can raise this alert.
2. An `outside-layer-open` finding: see [that section](#outside-layer-open).
3. A `last update` that is under way or failed: the box takes no job until it
   ends well. See [upgrade-failed](#upgrade-failed) for a failed one.
4. Slots that are `quarantined`, `unusable` or held by a doctor that is gone:
   see [slot-quarantined](#slot-quarantined).
5. `disk-low`, `credential-rejected`, `rate-limited` or a `degraded` GitHub:
   see their sections.
6. None of these: the box does not count the job as its own.
   - Every label in the job's `runs-on` must be `self-hosted` or one of
     `RUNNER_LABELS`.
   - The repository must be private, not a fork, owned by `GITHUB_OWNER`,
     selected in the App's installation and, when `REPO_ALLOWLIST` is set,
     listed there. The controller's journal says when it refuses one.
   - One repository holds at most `MAX_SLOTS_PER_REPO` slots, so some of its
     jobs wait while others run.

**Action for a drain flag** (**root**). First make sure no upgrade is running:

```sh
pgrep -af 'install.sh|runner-upgrade'
```

Only when that prints nothing:

```sh
rm /run/runnerbox/drain
```

**Escalate** with the controller's journal if jobs still wait after all of the
above, and use [failover](#failover-for-consumers) meanwhile.

## slot-quarantined

**Symptom.** `status` shows a slot as `quarantined` (its reset could not wipe or
verify it), `unusable` (neither ready nor busy for more than 10 minutes) or
`held by a doctor that is gone`. A
fail ping follows when a slot stays quarantined longer than
`QUARANTINE_ALERT_MINUTES`, or when no slot is usable.

**Confirm** (admin):

```sh
journalctl -b -u runnerbox-slot@<N> -g 'QUARANTINED|nftables'
```

The last line with `QUARANTINED:` names what survived the reset. A line saying the
nftables table is not loaded means the slot is held back because the box's
firewall is missing.

**Action** (**root**).

- Held by a doctor that is gone: a `runnerbox doctor` run was killed, and the
  slot takes no job. Run `runnerbox doctor`: it takes that slot first and
  resets it, one such slot per run. Do not remove the `hold` marker by hand,
  which skips the reset.
- Quarantined: find the cause first. A process that survives or a file that
  cannot be deleted can be what a hostile job left. Look at which job ran last
  in that slot. When the cause is understood and gone:

  ```sh
  rm /run/runnerbox/state/<N>/quarantined
  ```

  The unit's next restart, within 20 seconds, resets the slot again. A reboot
  also clears the marker.
- Firewall not loaded: `nft -f /etc/runnerbox/runnerbox.nft`, then check
  `nft list table inet runnerbox`. If `systemctl status runnerbox-nft` shows that
  the unit failed, run `systemctl start runnerbox-nft` too, then
  `systemctl start runnerbox-slot@<N>` for each slot: one that failed with the
  unit does not come back by itself. **Do not restart that unit while jobs run**:
  every slot depends on it, so a restart stops them all and cuts off every
  running job.

**Escalate** if the slot is quarantined again. If you cannot explain what
survived, treat the box as compromised: replace the App key and the box in
[this order](#compromised-box).

## disk-low

**Symptom.** The slot filesystem has less free space than
`SLOT_FS_MIN_FREE_PERCENT`, or fewer free inodes than
`SLOT_FS_MIN_FREE_INODES_PERCENT`. The box hands out no slot there.

**Confirm** (admin):

```sh
df -h /srv/runnerbox/slots
df -i /srv/runnerbox/slots
```

**Action.** Running jobs free their space when their slot resets, so wait for
them first. If it stays low, grow the disk: on the hypervisor
`qm disk resize <VMID> scsi1 +<n>G`, then on the box (**root**)
`xfs_growfs /srv/runnerbox/slots`. Or lower `SLOT_DISK_GB` or `SLOTS` and run
the installer again ([upgrade](#upgrading-the-box)).

**Escalate** if the space is not held by slot homes: something else is writing
to that filesystem.

## credential-rejected

**Symptom.** GitHub rejects the App key, refuses the App's installation, or
answers 403 for every repository. No new job starts.

**Confirm.** `runnerbox doctor --passive`: check the `clock` line and the
`health` lines. `runnerbox status` shows the key's fingerprint; compare it with
the keys listed in the App's settings on GitHub.

**Action.**

- Clock more than 60 seconds off: fix time sync (**root**,
  `timedatectl status`).
- App suspended or uninstalled: restore it on GitHub.
- `every repository refused` in the controller's log: the App lacks a
  permission. Give it the two in the
  [install guide](guide/install.md#1-the-github-app), and accept the change on the installation.
- Key deleted or replaced: [rotate the key](#key-rotation).

The controller retries every poll, so it recovers by itself once GitHub accepts
it.

**Escalate** if you did not revoke the key and do not know who did: check the
App's security log, and replace the key.

## runner-cutoff-soon

**Symptom.** GitHub will stop accepting the pinned runner version. The box
warns 14 days before the date and fails its heartbeat 3 days before.
`runnerbox status` shows the date.

**Action**, the first that works:

1. [Upgrade to a release](#upgrading-the-box) of this project that pins a
   newer runner.
2. Without a new release, [upgrade the runner alone](#upgrading-the-runner).

If a new runner misbehaves, [go back to the kept one](#going-back-to-the-kept-runner).

**Escalate** when no newer runner works on the box and the date is near: move
the repositories to GitHub-hosted runners ([failover](#failover-for-consumers)).

## rate-limited

**Symptom.** The App used up its hourly API quota. No new job starts until the
quota resets.

**Confirm.** `runnerbox status` shows the quota and the time to its reset.

**Action.** Wait: the controller resumes by itself. If it happens again, raise
`POLL_INTERVAL` or serve fewer repositories (`REPO_ALLOWLIST`), then
(**root**) `systemctl reload runnerbox-controller`.

**Escalate** if the quota runs out with few repositories and no queue:
something else may hold the key. If it may have leaked from the box, follow
[the order for a compromised box](#compromised-box); if not,
[rotate it](#key-rotation).

## github-outage

**Symptom.** `status` says GitHub was not reachable at the last poll
(`degraded`). The box sends no fail ping for this.

GitHub can also answer every request and give its queued jobs to no runner.
`status` then says `GitHub is not giving queued jobs to the waiting runners`
and shows the slots as `busy, waiting for a job`, and the ping says
`github-not-assigning`. The box says so when a job is overdue, runners of the
box have waited online for 5 minutes or more and none runs a job. It sends a
fail ping (`queue-stuck`) only once the oldest job has waited 60 minutes. Idle
runners are still replaced after `IDLE_TIMEOUT`; that does not speed GitHub up.
If jobs stay queued after GitHub has recovered, cancel and re-run them.

**Confirm.** Look at GitHub's status page. From the box (admin):
`curl -sS -o /dev/null -w '%{http_code}\n' https://api.github.com/`.

**Action.** Wait. The controller retries every poll. If GitHub is fine and only
this box cannot reach it, check the router segment or firewall, and DNS.

**Escalate** by moving the repositories to hosted runners only when GitHub
itself works and the box stays cut off.

## reboot-mid-job

**Symptom.** A job fails with a lost runner, after a reboot, a power cut, an
out-of-memory kill or a killed runner process.

**Confirm** (admin): `journalctl --list-boots`, and
`journalctl -u runnerbox-slot@<N>` around the time the job ended.

**Action.** The box cleans up by itself: every slot is reset before its next
job, the controller rebuilds its list of runners, and it deletes registrations
that no slot holds. After a reboot it takes no job until the root probes have
passed, normally within a few minutes ([outside-layer-open](#outside-layer-open)).
Re-run the job from GitHub, or:

```sh
gh run rerun <run-id> --failed --repo <owner>/<repo>
```

**Escalate** if a slot does not come back ([slot-quarantined](#slot-quarantined)),
or if jobs keep being killed: check `SLOT_MEMORY_MAX` and
`JOB_TIMEOUT_HOURS`.

## required-checks-blocked

**Symptom.** A pull request waits for a required check that never reports.

**Confirm.** On the pull request, is the check's job queued, or missing
altogether?

- Queued: the box is not taking it, see
  [jobs-queue-nothing-starts](#jobs-queue-nothing-starts).
- Missing: branch rules match checks by job name. A renamed job no longer
  matches the rule.

**Action.** To unblock now, move that repository to hosted runners
([failover](#failover-for-consumers)) and cancel and re-run the queued run. For
a renamed job, restore the name or update the branch rule.

**Escalate** to whoever owns the repository's branch rules.

## outside-layer-open

**Symptom.** A root probe got through: something on your network that the box
must not reach is reachable. The box hands out no job until a clean probe run.

The box also starts every boot in this state, because nothing has proven the
layer since. The probes run two to three minutes after boot and a clean run ends
it, so one alert after a reboot that clears by itself is normal. A run that
fails, for example because the router is still starting, is repeated every five
minutes.

**Confirm** (**root**):

```sh
runnerbox doctor --root-probes
```

Each `FAIL root probe ...` line names what was reached. `FAIL root probe DHCP
server` means a DHCP server answered the box:
[DHCP answered](#a-dhcp-server-answered) says what to do.

**Action.** Fix the router segment or your own firewall
([install guide](guide/install.md#2-the-outside-layer)). A router reset, a
firmware upgrade or a debugging rule are the usual causes. Then run the command
again: when every probe and the GitHub control go as expected, it removes the
flag and the box takes jobs again. Do not remove the flag by hand, and do not
reboot to clear it: a reboot sets it again.

**Escalate** if a job ran while the layer was open: treat the box as
compromised, and replace the App key and the box in
[this order](#compromised-box).

### A DHCP server answered

The `FAIL` line, or the upgrade that was refused, names the server's address.
`to a relayed request` means it has no addresses for the box's own network but
still gives out those of another one.

First check that the box has a fixed address (`ip -4 addr show` says
`valid_lft forever`): with a leased one it loses the network when DHCP stops.
Then stop that server answering the box:

- **The router of a segment:** run the current
  [`ci-segment.sh`](../network/openwrt/README.md) again. Do not only delete the
  segment's address pool: the router then still answers a relayed request.
- **A flat LAN:** block the box at your own firewall (drop what it sends to
  `255.255.255.255`, and keep the router's address in the
  [reject set](guide/install.md#the-reject-set)). Leave DHCP on for the LAN.
- **Another address:** find what serves DHCP where the box is, such as a second
  router, a port in the wrong VLAN or a firewall that serves it itself.

**Then look for names it left behind.** A name registered while DHCP answered
stays until its lease ends. On OpenWrt, look through `/tmp/dhcp.leases`, remove
the lines you do not know and run `/etc/init.d/dnsmasq restart`.

## upgrade-failed

**Symptom.** An upgrade began to replace files and did not end well: a step or
`doctor` failed, it was interrupted, or it is not over after 30 minutes. The box
may hold files of two versions, so it takes no job, also after a reboot, until
an upgrade succeeds.

**First, send the repositories back to hosted runners**
([failover](#failover-for-consumers)). Jobs wait for this box otherwise.

**Confirm** (admin). `runnerbox status` shows the two versions and the step that
failed. The reason is in the journal, or on the console for an upgrade that was
started there:

```sh
runnerbox status
journalctl -u 'runnerbox-update@*' -n 200
```

**Action.** Fix what the log names, if it is on your side: a full disk, no
network, a changed firewall. Then, in this order:

1. Ask for the same version again ([how](#upgrading-the-box)). The version it
   replaces is still the one `runnerbox status` shows as `version`. That repairs
   an interrupted upgrade.
2. If it fails at the same step, ask for the version the box had before, the one
   `status` shows, with that release's SHA-256:
   `runnerbox upgrade <old version> <sha256> <old version>`.
3. If `runnerbox upgrade` gives no answer or does not start, use
   [the console](#from-the-console).

An upgrade that succeeds ends this state by itself. Then turn the repositories
back on. Do not remove `/var/lib/runnerbox-update/marker` by hand: nothing has
checked the box since.

**Escalate** when neither version installs: build a new box
([restore](#restore)).

## Compromised box

Use this order when a job may have got root on the box, or when the App key
leaked and you cannot rule out the box as the source. Whoever holds the box
reads every key you put on it, so the new key must never reach it.

1. In the App's settings on GitHub, generate a **new** private key. GitHub does
   not delete an App's only key, so the new one comes first. Keep the file on
   the machine that downloaded it: do not copy it to the old box.
2. Delete the **old** key in the App's settings. The old box now reports
   `credential-rejected`. Leave it so: do not give it the new key.
3. On the hypervisor, destroy the old VM:
   `qm stop <VMID>; qm destroy <VMID> --purge`.
4. Build a new box with the [install guide](guide/install.md) from step 3, and
   give the new key only to that one. Use the configs and public keys you kept
   outside the old box, and copy nothing from it.
5. On the new box, run `runnerbox status`: the fingerprint is the new key's and
   the last poll says GitHub `ok`.
6. Delete the downloaded file on your machine, or move it to your secret store.

Jobs queue until the new box is up. To run them meanwhile, use
[failover](#failover-for-consumers).

## Key rotation

This is the routine rotation, for a box you trust. If a job may have got root
on the box, or the key leaked and you cannot rule out the box as the source, do
not use these steps: they put the new key on that box. Follow
[the order for a compromised box](#compromised-box).

The App key is the box's only long-lived secret. Before you start, open an SSH
session to the box as the admin, and keep it open until step 3 is done. When
the admin's last session ends, systemd removes that user's files from
`/dev/shm` about 10 seconds later. Without an open session the key you copy in
step 2 is gone before step 3 can install it.

1. In the App's settings on GitHub, generate a **new** private key. Keep the
   old one for now.
2. Copy it to the box's memory filesystem, from the machine that downloaded it:

   ```sh
   scp -o ForwardAgent=no <new-key>.pem <admin>@<box>:/dev/shm/new-key.pem
   ```

3. Replace the file (**root**):

   ```sh
   install -o runnerbox -g runnerbox -m 0400 /dev/shm/new-key.pem /etc/runnerbox/app-key.pem
   shred -u /dev/shm/new-key.pem
   ```

   If `install` says `cannot stat`, the copy was removed: open the session, then
   repeat step 2. Do not copy the key to a disk instead.

4. Reload (**root**): `systemctl reload runnerbox-controller`.
5. Check (**root**): `runnerbox doctor`. Then `runnerbox status`: the
   fingerprint is the new key's and the last poll says GitHub `ok`.
6. Delete the **old** key in the App's settings.
7. Delete the downloaded file on your machine, or move it to your secret store.

## Restore

The box holds nothing worth backing up, and a backup would carry the key. To
restore, build a new box and install the key again:

1. Keep your `box.env`, `provisioner.env` and administrator's public keys
   outside the box, in your own private place.
2. If the old box may be compromised, stop here and follow
   [the order for a compromised box](#compromised-box) instead.
3. Remove the old VM: `qm stop <VMID>; qm destroy <VMID> --purge`.
4. Follow the [install guide](guide/install.md) from step 3.

## Failover for consumers

A dead box leaves jobs queued for up to 24 hours. `runnerbox failover` moves
repositories to GitHub-hosted runners and back, by deleting or setting their
`CI_RUNNER` variable. It needs only a signed-in `gh`, so run it from your own
machine, in a checkout or unpacked release, with Python 3.11 or newer:

```sh
PYTHONPATH=controller python3 -m runnerbox failover --off --dry-run <owner>/<repo>
PYTHONPATH=controller python3 -m runnerbox failover --off <owner>/<repo> <owner>/<other-repo>
```

`--repos-file <file>` reads one repository per line. Jobs already queued do not
move: for each run that has one, the command prints a line that cancels the run,
waits for the cancel to finish and re-runs it, and runs none. A pending or
in-progress run carries a warning: cancelling stops its running jobs, and the
re-run repeats finished ones. `gh run watch` does not work with a fine-grained
personal access token; with one, wait until the run shows as cancelled, then run
the `gh run rerun` part yourself. Once the box is back and `doctor` passes:

```sh
PYTHONPATH=controller python3 -m runnerbox failover --on --label <label> <owner>/<repo>
```

`<label>` is the label in your `RUNNER_LABELS` that consumers use; without
`--label` it is `runnerbox`. Hosted runners cost minutes, so turn the box back
on when you can.

## Upgrading the box

The admin asks for a published version; the box fetches, checks and installs it.
No root login is needed. The steps are for a box that already runs a version
with this command: a box with 0.2.1 or older is upgraded
[from the console](#from-the-console) once.

1. See which version the box has (admin):

   ```sh
   runnerbox status
   ```

2. Take the new version's SHA-256 from its release page, and ask for it (admin),
   without the `v`:

   ```sh
   runnerbox upgrade <version> <sha256> <version it replaces>
   ```

   It prints `accepted`, or why the box refused. A refusal changes nothing.
   The new release's installer can still refuse after `accepted`: `last update`
   then says `did not start, nothing was replaced (step preflight)`, and the
   journal says why, such as
   [a DHCP server that answers the box](#a-dhcp-server-answered). The box goes
   on with the version it has.
3. The update goes on when you log out. Look again until `version` is the new one
   and `last update` says `done` (admin). While it still waits for running jobs,
   `last update` shows the update before this one, and the drain flag is set:

   ```sh
   runnerbox status
   journalctl -f -u 'runnerbox-update@*'
   ```

   `failed` means the box takes no job: go to [upgrade-failed](#upgrade-failed).
   `did not start` means nothing was replaced, for instance because a job
   outlasted the wait: ask again later.

The box refuses unless the version it replaces is the installed one, the tag
exists and its commit is on `main`, the download has that SHA-256, the release
can update itself, and the release's installer accepts the box's `box.env`; it
names a setting the release does not know. One update runs at a time.

**Going back** is the same command with the older version. It works for every
version that has this command. A setting added since then stops it: the older
release refuses a key it does not know, so take that key out of `box.env` first,
from the console.

Asking for the version already installed runs its installer again, which repairs
a box. The last two releases stay in `/var/lib/runnerbox-update/releases/`.

An upgrade runs the installer of the other release. It stops new jobs, waits up to
`DRAIN_WAIT_MINUTES` for running ones and for the slot resets after them,
replaces the files and restarts the slots. Restarting the box's firewall unit
restarts them all at once, which is safe because no job is running by then.
A running job is never cut off: if the wait runs out, nothing is replaced. A
slot that is `unusable` (no job, and not ready for 10 minutes) does not hold the
upgrade up: the installer warns and goes on. That needs a `DRAIN_WAIT_MINUTES`
of at least 10; with less, the wait runs out first.

From the moment files are replaced until `doctor` has passed, a marker in
`/var/lib/runnerbox-update/` keeps the box from taking jobs, also after a reboot.

### From the console

The emergency route, for when `runnerbox upgrade` cannot do it: the first upgrade
of a box with 0.2.1 or older, a release that broke the network or the updater, a
version that was not published, or a change to `box.env` that
[`runnerbox set`](#changing-a-setting) does not make. A box in a container
(`ACCEPT_SHARED_HOST_KERNEL=yes`) is always upgraded this way.

1. Copy the release to the box and note the SHA-256 the release page gives:

   ```sh
   scp -o ForwardAgent=no runnerbox-<version>.tar.gz <admin>@<box>:/tmp/
   ```

2. Copy it to `/root`, check it there, and unpack (**root**):

   ```sh
   cp /tmp/runnerbox-<version>.tar.gz /root/
   sha256sum /root/runnerbox-<version>.tar.gz
   tar -xzf /root/runnerbox-<version>.tar.gz -C /root --no-same-owner
   ```

3. Look at the plan, then run it (**root**):

   ```sh
   bash /root/runnerbox-<version>/install/install.sh --config /etc/runnerbox/box.env --dry-run
   bash /root/runnerbox-<version>/install/install.sh --config /etc/runnerbox/box.env
   ```

   To change `box.env`, edit `/etc/runnerbox/box.env` before this step.

4. Check (admin): `runnerbox status` shows the version, and `last update` says
   `done`.

**Without a network**, use a release that is already on the box. The updater keeps
the last two and the installer a copy of the one it installed, and what the
provisioner or you unpacked is still in `/root` (**root**):

```sh
ls -d /var/lib/runnerbox-update/releases/* /root/runnerbox-*
bash <folder>/install/install.sh --config /etc/runnerbox/box.env
```

This works offline as long as that release needs no package and no runner version
that the box does not have.

A bad value in the config stops the installer with exit code 2 before it
changes anything.

The administrator's public keys are read from the file `ADMIN_SSH_KEYS_FILE`
names. The installer keeps a copy in `/etc/runnerbox/admin-keys.pub`, names that
copy in the installed `box.env`, and uses it when the named file is missing. To
change who may log in, edit the copy and run the installer with the installed
config. The file may hold only public keys and `#` comments. sshd reads only
`/etc/ssh/authorized_keys.d/<admin>`, which the installer writes from it: a key
added to `~/.ssh/authorized_keys` on the box does nothing. A box installed by
0.1.0 has no copy yet: if the file its `box.env` names is gone, put the public
keys back there before the upgrade.

The installer ends with `doctor`, and records the version only when that passes.
After exit code 4, run the installer again once the cause is gone: `runnerbox
doctor` alone does not end an [upgrade-failed](#upgrade-failed).

Ctrl-C ends an upgrade at once and removes the drain flag. If files were already
being replaced, the upgrade counts as failed. After a `kill -9` the flag stays
too. In both cases, run the installer again.

**Rollback** from the console is the older release's installer, with the config
that release was installed with: an older release refuses keys added after it. It
keeps a newer runner; see below to go back. Version 0.2.1 and older know nothing
of the two sockets and the recorded version, so remove them after going back to
one of them (**root**):

```sh
systemctl disable --now runnerbox-update.socket runnerbox-admin.socket
rm -r /var/lib/runnerbox-update
```

## Changing a setting

`runnerbox status` lists the box's settings, as the controller reads them, under
`settings:`. It never shows `HEARTBEAT_URL`: whoever has that address can keep
the alert quiet.

The admin can change five of them, one at a time, without root:

```sh
runnerbox set SLOTS=3
runnerbox status
```

| Setting | Limits |
|---|---|
| `SLOTS` | 1 to `SLOTS_MAX`, and no more than the slot disk holds at `SLOT_DISK_GB` each |
| `MAX_SLOTS_PER_REPO` | 1 to `SLOTS_MAX` |
| `SLOT_MEMORY_MAX` | a size such as `1536M` or `2G`, from `512M` to the box's memory |
| `POLL_INTERVAL` | 10 to 300 seconds |
| `SLOT_FS_MIN_FREE_PERCENT` | 1 to 50, and no more than the slot disk has free now |

It prints `accepted`, or why the box refused, after a check that can take a few
minutes. A refusal changes nothing. Besides a value outside the limits, the box
refuses:

- while `doctor` already fails for a reason the change does not put right. Every
  change ends with `doctor`, so that failure would leave the box taking no job.
  `runnerbox doctor --full` says what is wrong;
- fewer slots when a slot that would go is quarantined: removing it would clear
  the quarantine, which is done [on the console](#slot-quarantined);
- while the drain flag is set, since the change would end the drain;
- while an upgrade or another change runs, or after an upgrade that failed.

That check runs the root probes, so an outside layer that is open stops new jobs,
as after [any other run of them](#outside-layer-open).

Once it has accepted, the box runs the installer of the version it has, with the
new value: it stops new jobs, waits up to `DRAIN_WAIT_MINUTES` for running ones,
applies the value, restarts the slots and runs `doctor`. So even a small change
waits for the running jobs, and none is cut off. `last change` in `runnerbox
status` says how it ended:

- `done`: the new value is in use. `last update` shows the same installer run,
  from the version the box has to itself.
- `did not start`: nothing was changed, for instance because a job outlasted the
  wait. Ask again later.
- `failed, the settings are back as they were`: the box runs with the old value
  and takes jobs. The reason is in `journalctl -u 'runnerbox-admin@*'`. Putting
  the old value back waits for a slot that does not get ready, which takes 10
  minutes and needs a `DRAIN_WAIT_MINUTES` of at least 10.
- `failed`: the old value could not be put back either, and the box takes no job:
  go to [upgrade-failed](#upgrade-failed). The check before the change makes this
  rare, but cannot rule it out: the network can fail during the change, and the
  probes inside a slot are not part of that check. `runnerbox set` is refused in
  this state. The console's `/etc/runnerbox/box.env` says which value is there now.
- `not over yet or interrupted`: the box is still waiting or working, or it was
  restarted in the middle. After a restart, ask again; when that is refused
  because an upgrade has failed, go to [upgrade-failed](#upgrade-failed).

**How many slots?** `runnerbox memory` lists the most memory each recent job used:
when it ended, the slot, how long the slot ran, and the peak. It shows numbers
only, and none of the text jobs write to the journal. The peak includes file
cache, which the kernel takes back when memory is short, so a job can do with
less. The box does not refuse a `SLOTS` whose slots could together use more than
its memory. Leave 1 GB for the box itself. More slots can need a bigger slot disk
too, which is grown on the hypervisor.

`runnerbox doctor --full` runs the same full check as `runnerbox doctor` does as
root, and ends with the same exit code. It borrows an idle slot for a few minutes.
While an upgrade or a change runs, it is refused.

Everything else in `box.env` stays with root, on the console. For a value that
only the controller reads (repositories, alerts, heartbeat), edit
`/etc/runnerbox/box.env` and run `systemctl reload runnerbox-controller`. For
sizes, labels or network values, [run the installer again](#from-the-console).

### A key limited to some commands

To let a person or an agent do less than the admin, give their SSH key a fixed
list of commands, with `command=` in front of the key and a script of yours that
compares `SSH_ORIGINAL_COMMAND` with the list. The list is not part of this
project. Compare the whole line, and refuse anything that is not exactly one of
these forms:

| Command, in full | What it does | What it gives away |
|---|---|---|
| `runnerbox status` | reads | the settings, with the repositories and network addresses in them |
| `runnerbox doctor --passive` | reads | the box's state, kernel and accounts |
| `runnerbox memory` | reads the journal | times and sizes only |
| `runnerbox doctor --full` | runs the root probes, borrows a slot | the same as `--passive`, and what the probes reached |
| `runnerbox set KEY=VALUE` | changes the setting | nothing |

For `runnerbox set`, `KEY` is one of the five settings above and `VALUE` is only
digits, with one `M` or `G` after them for `SLOT_MEMORY_MAX`:
`^runnerbox set (SLOTS|MAX_SLOTS_PER_REPO|POLL_INTERVAL|SLOT_FS_MIN_FREE_PERCENT)=[0-9]{1,4}$`
and `^runnerbox set SLOT_MEMORY_MAX=[0-9]{1,6}[MG]$`. The box checks the limits
itself. Whoever may run it can lower the box's capacity, or keep it busy with
changes, but reaches no secret and no network rule.

Do not put `journalctl`, `runnerbox upgrade` or a shell on such a list. The
journal carries text that jobs wrote, and `upgrade` can install an old version.

## Upgrading the runner

Take the version and the SHA-256 of `actions-runner-linux-x64-<version>.tar.gz`
from the `actions/runner` release page. Then (**root**):

```sh
runnerbox runner-upgrade <version> <sha256>
```

It checks the download, drains, switches, starts the new runner once and pins
it. If the first start fails it switches back by itself.

After a switch, by `runner-upgrade` or by an installer run, two runner trees
stay in `/opt/runnerbox/runner/`: the new one and the one in use just before.
Older ones are deleted. If that is interrupted, the new runner stays in use and
the next change of version deletes the rest.

The installer and `runner-upgrade` cannot run together. While one runs, the
other refuses at once, changes nothing and names the lock,
`/run/lock/runnerbox-upgrade.lock`: run it again when the first has finished.
Do not remove that file. The lock goes with the process that holds it, and a
file left behind blocks nothing. A `runner-upgrade` from 0.1.1 or earlier does
not take the lock, so do not run it beside a newer installer.

## Going back to the kept runner

The previous runner tree stays in `/opt/runnerbox/runner/`. The normal way back
keeps the pin and the link together (**root**):

```sh
runnerbox runner-upgrade <old version> <sha256>
```

When that cannot run, for instance with no internet access, switch the
`current` link by hand (**root**). Set the drain flag first and wait until
`runnerbox status` shows no busy slot:

```sh
touch /run/runnerbox/drain
ls /opt/runnerbox/runner
ln -sfn <old version> /opt/runnerbox/runner/current.new
mv -T /opt/runnerbox/runner/current.new /opt/runnerbox/runner/current
rm /run/runnerbox/drain
```

This leaves the pin in `/etc/runnerbox/runner.pin` naming the newer version, so
the next installer run switches forward again. Run `runner-upgrade` with the
old version once you can.
