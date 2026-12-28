# Threat model

## The attacker

Assume every job is hostile. Whoever can push a branch to a served repository,
an AI agent using your login included, chooses what runs on the box. So does
every action, package and container image that a job pulls in.

What the box protects: the GitHub App key, your network (router and hypervisor
included), other jobs running at the same time and later, the box's ability to
keep serving, and the machine that hosts it.

Four boundaries do that work:

1. **Unix users.** The controller, which holds the key, is one user. Each job
   slot is another, with its own rootless Docker daemon and network namespace.
2. **The box's firewall**, matched on the slot users' ids.
3. **One layer outside the box**: a CI network segment, or your own firewall.
4. **The VM**, between the box and the hypervisor.

## Why a VM is the supported guest

Rootless Docker needs unprivileged user namespaces, which expose a large part
of the kernel to any user. A job that finds a kernel bug can become root on the
kernel it runs on. In a VM that is the box's own kernel: the worst it gets is
the box, and with it the App key, which you can revoke. An LXC container shares
the hypervisor's kernel, so the same bug reaches the hypervisor and every guest
on it. User-namespace privilege escalations of this kind have been found and
exploited before (CVE-2024-1086, for one). The extra memory a VM costs buys
containment of the one thing the box cannot stop by itself.

The installer refuses to run in a container. `ACCEPT_SHARED_HOST_KERNEL=yes`
overrides that, and the result is unsupported.

## Threats and controls

### The GitHub credential and GitHub

| Threat | Control | Where | Residual risk |
|---|---|---|---|
| A job reads the App key from disk | The key is mode 0400, owned by the controller's user, in a 0750 directory. Jobs run as slot users, which are not in that group | [controller.sh](../install/lib/controller.sh), [users.sh](../install/lib/users.sh) | A kernel or setuid exploit (`newuidmap` is setuid) |
| The key is left behind by the install | The installer takes it from its final path or from a tmpfs only, and shreds a staged copy. The provisioner pipes it to the VM | [preflight.sh](../install/lib/preflight.sh), [provision.sh](../provisioners/proxmox-vm/provision.sh) | A copy that ever touched a disk, and the machine you keep the key on |
| Someone takes the key from a backup | The provisioner creates both disks with `backup=0` | [provision.sh](../provisioners/proxmox-vm/provision.sh) | Snapshots, storage replication, backups you make yourself, and any VM you did not build with the provisioner |
| A stolen key is abused | The App has two permissions and is installed only on the repositories you pick | [app-manifest.json](guide/app-manifest.json) | Whoever holds the key administers every repository the App is installed on, until you revoke it. `REPO_ALLOWLIST` is enforced by the box, so it does not limit a stolen key |
| A runner is registered for a public repository or a fork | Before every registration the controller reads the repository again and refuses it unless it is private, not a fork and owned by `GITHUB_OWNER` | [github.py](../controller/runnerbox/github.py) | The repository list is cached for five minutes, so an idle runner can outlive a repository going public by that long. The check is on the repository, not on who started the run: if a private repository runs workflows for pull requests from forks, those jobs reach the box |
| A job registers a runner to take another repository's work | A job cannot mint registrations without the key. Its own configuration is single-use and already spent | [github.py](../controller/runnerbox/github.py), [run-slot](../install/libexec/run-slot) | A job can read its own spent configuration |

### The network

| Threat | Control | Where | Residual risk |
|---|---|---|---|
| A job reaches the LAN, the router or the hypervisor | The box's firewall refuses private and special-use ranges, and the box itself apart from its local DNS stub, for every slot user and its subordinate ids. No slot starts without the table. The outside layer refuses the same ranges again. IPv6 is off | [runnerbox.nft.in](../install/nftables/runnerbox.nft.in), [reset-slot](../install/libexec/reset-slot), [ci-segment.sh](../network/openwrt/ci-segment.sh), [zz-runnerbox.conf](../install/sysctl/zz-runnerbox.conf) | A job that becomes root on the box removes the box's rules; then only the outside layer holds, and if that is missing or wrong, nothing does. On a flat LAN the outside layer is a firewall you write: the project documents it and builds none |
| The outside layer stops working (router reset, firmware upgrade, debugging rule) | `doctor` tries to break out as root two to three minutes after boot and every six hours, and again five minutes after a run that failed. A probe that gets through stops new hand-outs and sends the `outside-layer-open` alert. Every boot starts with hand-outs stopped until a clean run | [cmd_doctor.py](../controller/runnerbox/cmd_doctor.py), [probes.py](../controller/runnerbox/probes.py), [runnerbox-probe.timer](../install/systemd/runnerbox-probe.timer) | Without a reboot, up to about six hours go by first, and running jobs continue. A probe target that is not listening looks blocked and proves nothing. The probes run on the box, so they say nothing once a job is root there |
| A rooted box talks to the hypervisor over the VM's VLAN interface | When the VM's card has a VLAN tag, the provisioner refuses to build unless reverse-path filtering is strict, and the on-link root probe tries it | [provision.sh](../provisioners/proxmox-vm/provision.sh), [cmd_doctor.py](../controller/runnerbox/cmd_doctor.py) | A later change on the hypervisor is caught only if `PROBE_TRUSTED_TARGET` is a port of the hypervisor |
| A job looks up the names of your LAN's hosts | The provisioner sets the VM's resolver from `DNS_RESOLVER`, a public one, and the router segment refuses DNS and serves no DHCP | [ci-segment.sh](../network/openwrt/ci-segment.sh), [provision.sh](../provisioners/proxmox-vm/provision.sh) | Jobs resolve through whatever resolver the box uses. On a box you set up yourself, with your LAN's resolver, they can query it |
| A job takes a name on your LAN, such as a server's, in the router's DNS | The box's firewall keeps a job from reaching the router, and the router segment serves no DHCP, also to a job that is root | [ci-segment.sh](../network/openwrt/ci-segment.sh) | A root probe fails when a DHCP server offers the box an address, asked as a new client or as a relayed request for the trusted side's subnet. A server that answers only known devices, or has addresses for neither subnet, goes unnoticed. On a flat LAN your own firewall has to keep the box's DHCP requests from the router |
| Someone on the network logs in to the box | Inbound traffic is dropped except SSH from `TRUSTED_SSH_CIDR` and metrics from `METRICS_CIDR`, or from `TRUSTED_SSH_CIDR` while that is empty. SSH is by key, for `ADMIN_USER` only, who has no sudo. The keys are in a file of root's, and the installer writes nothing in that user's home | [users.sh](../install/lib/users.sh), [hardening.sh](../install/lib/hardening.sh), [runnerbox.nft.in](../install/nftables/runnerbox.nft.in) | Whoever holds the admin key can read the journal and the status, which lists the repositories and the network addresses in the config. The heartbeat address is in neither |
| A rooted box uses your SSH agent | The box refuses agent forwarding | [hardening.sh](../install/lib/hardening.sh) | A job that is root on the box can turn it back on. Set `ForwardAgent no` for the box in your own SSH client |

### Other jobs and later jobs

| Threat | Control | Where | Residual risk |
|---|---|---|---|
| A job leaves a process, file or scheduled task for the next one | Before every job, root kills every process of the slot's ids, wipes its files, keyrings and lingering flag and verifies the result; a slot that fails is quarantined. Slot users are denied cron and at, and the system bus, where a job could ask for a user manager outside its slot, is hidden from jobs | [reset-slot](../install/libexec/reset-slot), [users.sh](../install/lib/users.sh), [runnerbox-slot@.service](../install/systemd/runnerbox-slot@.service) | A kernel exploit |
| A job reads or changes a job running beside it | Each slot has its own user, network namespace, process view, IPC, temporary files and 0700 home. Published container ports stay inside the namespace | [runnerbox-slot@.service](../install/systemd/runnerbox-slot@.service), [run-slot](../install/libexec/run-slot) | A kernel exploit; the slots share one kernel |
| A job poisons an image or the runner that a later job uses | Docker's data is wiped before every job and no cache is shared. The runner is installed read-only; each job writes to its own overlay | [reset-slot](../install/libexec/reset-slot), [runner.sh](../install/lib/runner.sh), [run-slot](../install/libexec/run-slot) | A registry, action or package that is compromised upstream |

### Keeping the box serving

| Threat | Control | Where | Residual risk |
|---|---|---|---|
| Many queued jobs starve the other repositories | `MAX_SLOTS_PER_REPO`, free slots handed out in turns, and a time limit per job | [demand.py](../controller/runnerbox/demand.py), [run-slot](../install/libexec/run-slot) | One repository can hold up to its cap for up to `JOB_TIMEOUT_HOURS` per job. A one-slot box has no protection |
| A job fills the disk | Slot homes are on their own XFS filesystem with a quota per slot, and a job's `/tmp`, `/var/tmp` and runtime directory are directories in its slot home, so they count toward it. A slot is not handed out when space or inodes are low | [users.sh](../install/lib/users.sh), [runnerbox-slot@.service](../install/systemd/runnerbox-slot@.service), [daemon.py](../controller/runnerbox/daemon.py) | With `SLOT_DISK_SHARED=yes` on a filesystem without project quotas there is no per-slot cap at all, and a job can fill the disk the box needs. |
| A job takes all memory or CPU | A memory limit on each slot, which the config must set | [runnerbox-slot@.service](../install/systemd/runnerbox-slot@.service), [units.sh](../install/lib/units.sh) | There is no CPU limit: one job can slow the others and the controller |
| A job forges lines in the box's log | Log tails copied from a slot are capped, stripped of control characters and marked `[untrusted …]`. The journal's sockets are hidden from jobs, so a job cannot log by itself | [run-slot](../install/libexec/run-slot), [runnerbox-slot@.service](../install/systemd/runnerbox-slot@.service) | The journal holds text a job chose, including anything sensitive the job wrote to those logs. Lines of the box, systemd and the kernel can quote short names a job chose, such as a job's or a process's |
| Branch or job names poison or flood the metrics | Only served repository names and trimmed job names become labels, with a limit per repository | [metrics.py](../controller/runnerbox/metrics.py) | Misleading job names on dashboards. The page is plain HTTP with no login, open to `METRICS_CIDR`, or to `TRUSTED_SSH_CIDR` while that is empty |

### The host and what gets installed

| Threat | Control | Where | Residual risk |
|---|---|---|---|
| A job escapes to the hypervisor | The VM is the supported setup, and the installer refuses a container | [preflight.sh](../install/lib/preflight.sh) | A VM escape, rare and far harder. An LXC install forced past the check likely reaches the host and every guest |
| Someone else with a login on the hypervisor opens the box's console | The console is logged in as root on a VM the provisioner built, so the right to open it (`VM.Console`) is root on the box | [provision.sh](../provisioners/proxmox-vm/provision.sh) | Anyone granted that right, or root on the hypervisor, can read the App key |
| A download is tampered with | The runner and node_exporter are pinned by SHA-256, Docker's apt key by fingerprint and the CI's actions by commit | [runner.pin](../install/runner.pin), [node_exporter.sh](../install/lib/node_exporter.sh), [packages.sh](../install/lib/packages.sh), [ci.yml](../.github/workflows/ci.yml) | The provisioner takes the cloud image's checksum from Ubuntu over HTTPS and does not check its signature. apt packages are whatever the repositories ship |
| Someone who can log in to the box as the admin gets a program of their own run as root | The admin can only name a published version. The updater, as root, reads one line of a fixed form from a socket that only the admin can open, and refuses unless the tag's commit is on `main`, the download has the SHA-256 in the request and the release accepts the box's config. The repository is fixed in the updater. No sudo or polkit rule exists | [update-box](../install/updater/update-box), [runnerbox-update.socket](../install/systemd/runnerbox-update.socket) | Whoever holds the admin key can install any published version that can update itself, an old one with known defects included, and can keep the box busy with updates |
| Someone who can log in to the box as the admin loosens its protection through a setting | A root service takes one line of a fixed form from a socket that only the admin can open, and changes only five settings, each within limits: slot count, slots per repository, memory per slot, poll interval and minimum free disk. It applies them with the installer already on the box. Repositories, network rules, keys and the heartbeat address stay on the console, and so do ending a drain and clearing a quarantined slot | [admin_service.py](../controller/runnerbox/admin_service.py), [box_settings.py](../controller/runnerbox/box_settings.py), [runnerbox-admin.socket](../install/systemd/runnerbox-admin.socket) | Whoever holds the admin key, or a key you limited to `runnerbox set`, can lower the box's capacity, give the slots together more memory than the box has, and keep it draining with one change after another |
| A stolen login that can publish releases puts its own code on the box | Nothing is installed until the admin asks for it by version and SHA-256; the box follows no "latest" | [update-box](../install/updater/update-box) | Accepted: whoever can push to `main` and publish, and gets the admin to install that version, has root on the box. Releases are not signed |
| A failed or interrupted upgrade leaves a box of two versions that goes on taking jobs | A marker on disk stops hand-outs from the first replaced file until `doctor` has passed, also across a reboot, and sends the `upgrade-failed` alert | [record.sh](../install/lib/record.sh), [update_state.py](../controller/runnerbox/update_state.py) | Accepted: a release that breaks the network or the updater needs the root console to repair |

## What the box does not stop

These are accepted, with no control:

- **A job can use the internet.** Jobs need GitHub, registries and package
  mirrors, and there is no list of allowed destinations. A job can send out
  anything it can read, its own repository's code and secrets included.
- **Services that trust your public address trust jobs too**, because jobs
  leave through it.
- **A job has whatever its own repository gives it**: the checkout, its
  secrets and its token.
- **Anyone who controls the GitHub account** controls what the box runs.

## What has been verified

On a test VM behind a router segment, by hand, in December 2026:

- rootless Docker per slot, the network namespace, process hiding, the memory
  and disk caps, the reset, and 95 of 95 isolation checks;
- the pinned runner running plain, `container:`, `services:` and
  `docker build` jobs;
- 30 of 30 root probes against the segment on a real fw3 router, set up with a
  hand-applied batch.

The OpenWrt batch was also loaded on fw3 and fw4 and the rulesets compared,
without sending packets. The scripts of these experiments are in the
repository's history.

On a real Proxmox host, behind a router segment, before v0.1.0 was released:

- three runs of the provisioner, which also runs the installer with its
  hardening step; the last two ended with a clean `doctor`;
- a reboot, after which `doctor` passed again;
- jobs from a private repository, and a public repository that got no runner;
- three drills: a killed runner, a forced quarantine and a silent controller.

Since v0.1.0, on a box: upgrades with the installer, `runner-upgrade`, a scrape
of the metrics ports, and the slot sandbox changes of v0.2.1 with real jobs and
a reboot. With v0.3.0-rc.1: `runnerbox set` for `POLL_INTERVAL` and `SLOTS`, which
removed a slot and made it again, one refused value, `runnerbox doctor --full`,
`runnerbox memory`, and real jobs. Before v0.4.0: `ci-segment.sh` on a real fw3
router, with `runnerbox doctor --full` passing on a box behind it, and the DHCP
root probe on a test box, during an upgrade and from its service, with nothing
answering. With v0.4.0: `runnerbox upgrade` from v0.3.0, with its socket and
updater, and the DHCP root probe during it, with nothing answering.

Also with v0.4.0, on a test VM behind the router segment:

- `runnerbox upgrade` back to v0.3.0, then the v0.4.0 installer over it while a
  job ran, which it let finish;
- `runner-upgrade` to the runner before the pinned one and back;
- `runnerbox set SLOTS` removing a slot that had run a job;
- a runner stopped by its idle timeout, a job stopped by its time limit and a
  job with a `docker://` action;
- the metrics page and node_exporter read during two jobs, each slot's CPU and
  memory matching its cgroup, and refused to an address the box does not allow;
- an upgrade cut off by a reboot: the box took no job, reported
  `upgrade-failed` and sent the fail ping, and asking for the same version again
  repaired it. Alerts were off there, so nothing reached a person.

`doctor` passed afterwards and no slot was quarantined. The alert for a stopped
controller reached its owner earlier, on a box in service with v0.1.1.
Separately, `runnerbox set` has changed the three settings not tried before on a
test box.

Tested against stand-ins only: the DHCP probe finding a server and the way back
from a setting that fails. The firewall for a flat LAN is documented and not
tested at all. Other changes made after v0.1.0 have not been checked one by one
on a real box.

On your own box, `runnerbox doctor` as root is the check that the network layers
hold.
