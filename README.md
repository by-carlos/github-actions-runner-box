# Runner box

Turn a fresh Ubuntu 24.04 VM into a hardened box that runs ephemeral GitHub
Actions self-hosted runners for many private repositories of one account.

Whoever can push a branch to a served repository, an AI agent using your login
included, can run any code on the box. The box is built so that this reaches
nothing else: not your network, not the GitHub credential, not the next job and
not the job running beside it.

**Status: v0.1.0, the first release.** Before the release, the Proxmox
provisioner built a fresh VM behind a router segment, and on that VM `doctor`
passed as root before and after a reboot, a job from a private repository ran,
and a job from a public repository got no runner. A killed runner, a forced
quarantine and a silent controller were tried too. Upgrades, rollback,
`runner-upgrade`, slot removal, the metrics page, node_exporter and the OpenWrt
script have only been tested against stand-ins.

**Known problems in v0.1.0**, found by a review after the release:

- **If you think the box is compromised, do not follow the key rotation steps
  in the operations guide.** They put the new App key on that same box.
  Generate a new key and keep it off the old box, delete the old key on GitHub,
  destroy the VM, and give the new key only to the new box. GitHub does not
  delete an App's only key, so the new one comes first.
- A suspended or uninstalled GitHub App shows as a GitHub outage, and the
  heartbeat keeps reporting a healthy box that serves nothing.
- An upgrade that waited for a running job can leave that job's slot
  quarantined. `runnerbox status` shows it, and
  [the operations guide](docs/operations.md#slot-quarantined) says how to clear
  it.

```mermaid
flowchart LR
  subgraph GH[GitHub]
    API[REST API]
  end
  subgraph SEG["outside layer (CI VLAN or your own firewall): internet only"]
    subgraph BOX["runner box: an Ubuntu 24.04 VM"]
      CTL["controller<br/>user runnerbox<br/>holds the App key"]
      subgraph S1["slot 1: own user, own network namespace"]
        R1["runner, one job"] --> D1["rootless dockerd"] --> J1["job containers"]
      end
      subgraph S2["slot 2: own user, own network namespace"]
        R2["runner, one job"] --> D2["rootless dockerd"]
      end
      RST["slot reset, as root:<br/>wipe and verify before each job"]
      NFT["box firewall: slot users cannot reach<br/>private networks or the box"]
    end
  end
  CTL -- "polls for queued jobs, mints one-job configs" --> API
  CTL -- "hands a config to a ready slot" --> S1
  CTL --> S2
  R1 -- "job traffic" --> API
  RST -.-> S1
  RST -.-> S2
  NFT -.- S1
  NFT -.- S2
```

## Why

- **Cost.** GitHub rounds every private-repository job up to a whole minute, so
  many short jobs use up the included minutes. Jobs on your own runner do not
  use them (check GitHub's current pricing).
- **The gap.** Runner managers that scale (GARM, actions-runner-controller)
  need Kubernetes, LXD/Incus or a cloud provider. Homelab scripts install one
  persistent runner with no Docker and no isolation.

## How it works

1. A small controller on the box polls GitHub for queued jobs. Nothing has to
   reach the box from the internet.
2. For each job it asks GitHub for a single-use runner configuration and hands
   it to a free slot.
3. The slot starts its own rootless Docker daemon and a pinned runner inside
   its own network namespace, runs one job and exits.
4. Before the slot takes another job, a reset running as root kills what is
   left, wipes the slot and checks the result. A slot that does not come out
   clean is quarantined.

## Is it for me?

| Your situation | Fit |
|---|---|
| Private repositories on one account, and Actions minutes running out | Yes. This is what it is for |
| Public repositories, or forks | No. The controller refuses them |
| An organisation at scale, several machines, Windows or macOS jobs | No. Look at actions-runner-controller or GARM |
| You can give it a **VM** | Yes. A VM is the supported setup. A Proxmox provisioner is included; on another hypervisor, run the installer yourself |
| You want it in an **LXC** or another container | No. A container shares the host's kernel, so one kernel exploit in a job reaches the host and everything on it. The installer refuses a container unless you override it, and that setup is unsupported |
| Bare metal or a cloud server | The installer accepts it (not tested). A kernel exploit then owns the whole machine, so put nothing else on it |
| You cannot put a VLAN or a firewall between the box and your network | No. One layer outside the box is required |
| Jobs that need `sudo`, or the tool set of GitHub-hosted images | Partly. Jobs get Docker, git, python3, jq and curl; anything else comes from a `container:` image or a setup action |
| IPv6, Debian or ARM | Not in this version. Ubuntu 24.04 on x86_64, IPv4 only |

Plan for 2 GB of memory, 1 vCPU and 15 GB of disk per slot, plus 1 GB and
10 GB for the box. Those numbers come from sample jobs, so measure your own.

## Threat model in short

| A hostile job tries to | What stops it |
|---|---|
| Read the GitHub App key | The key belongs to another user, and the job runs as its slot's user |
| Reach your network | The box's firewall on every slot user, and one layer outside the box, probed on a timer |
| Leave something for the next job | The slot is reset and verified before every job |
| Touch a job running beside it | Separate users, network namespaces, process views, IPC and temporary files |
| Escape to the hypervisor | The VM boundary |

It does not stop a job from using the internet, and it cannot cap everything a
job consumes. Read [the threat model](docs/threat-model.md), with what is left
over for each threat, before you rely on the box.

## Quick start

1. **Create a GitHub App** on your account (Settings, Developer settings,
   GitHub Apps): private, webhook off, repository permissions
   **Administration: read and write** and **Actions: read-only**, nothing else.
   [`docs/guide/app-manifest.json`](docs/guide/app-manifest.json) lists the
   same settings. Generate a private key, and install the App on the private
   repositories the box should serve, not on all of them.
2. **Set up the outside layer**: a CI segment on your router (an OpenWrt
   script is in [`network/openwrt/`](network/openwrt/README.md)), or your own
   firewall on a flat LAN. The rules such a firewall needs are in
   [the design, D8](docs/design.md#d8-network-hardening).
3. **Fill in the box config** from
   [`install/box.env.example`](install/box.env.example). It includes a
   heartbeat URL (required: a dead-man's-switch service that alerts you when
   the pings stop). Keep the config, and the key, out of any copy of this
   repository.
4. **Build the box.** On Proxmox, follow
   [the provisioner](provisioners/proxmox-vm/README.md). On an Ubuntu 24.04 VM
   of your own, look at the plan first, then run the installer:

   ```sh
   bash install/install.sh --config box.env --dry-run
   sudo bash install/install.sh --config box.env
   ```

   The installer needs the slot directory `/srv/runnerbox/slots` on its own XFS
   filesystem mounted with `prjquota`, or `SLOT_DISK_SHARED=yes`. **It takes
   SSH access away from every account but `ADMIN_USER`** and removes
   cloud-init's sudo rule, so have console access.
5. **Check it**, on the box. The installer already ran `doctor`. As root it
   also tries to break out; the admin user, who has no `sudo`, gets the passive
   checks and the status:

   ```sh
   runnerbox doctor             # as root, at the console
   runnerbox doctor --passive   # as the admin user
   runnerbox status             # as the admin user
   ```

   On a VM the provisioner built, `qm terminal <VMID>` on the hypervisor opens
   the console, already logged in as root.

6. **Point a repository at it.** In the workflow:

   ```yaml
   runs-on: ${{ (github.actor != 'dependabot[bot]' && vars.CI_RUNNER) || 'ubuntu-latest' }}
   timeout-minutes: 30
   ```

   Then set the repository variable `CI_RUNNER` to one of your
   `RUNNER_LABELS`. Unset it to go back to GitHub-hosted runners.

The step-by-step install guide is [`docs/guide/install.md`](docs/guide/install.md) and the operations
guide is [`docs/operations.md`](docs/operations.md).

## Run the checks

```sh
python3 tools/check.py
```

It runs ShellCheck, ruff (lint and format), pytest and an installer dry run.
[CONTRIBUTING](CONTRIBUTING.md) lists what you need installed.

The hosted CI job `check` runs the same command, then actionlint and gitleaks.
The tests need no root and no box: they run the shell scripts through pytest
against stand-in commands in `tests/mocks/` and a fake GitHub in `tests/fakes/`.
To run one part: `python3 -m pytest tests/test_daemon.py`.

## Where things live

| Path | What it holds |
|---|---|
| `install/` | The installer: `install.sh`, one file per step in `lib/`, the config example and the runner pin (`runner.pin`) |
| `install/libexec/` | `reset-slot` (wipes and verifies a slot, as root) and `run-slot` (starts Docker and the runner, as the slot user) |
| `install/systemd/`, `install/nftables/` | The units and timers, and the box's own firewall table |
| `controller/runnerbox/` | The controller (`daemon.py`), its GitHub client, health and heartbeat, metrics, and the `runnerbox` commands (`cmd_*.py`) |
| `provisioners/proxmox-vm/` | Builds the VM on a Proxmox host and runs the installer in it |
| `network/openwrt/` | The router's CI segment |
| `tools/` | `check.py` (every check) and `dist.py` (the release tarball) |

## Cut a release

1. Merge a `## [<x.y.z>]` section into `CHANGELOG.md` on `main`; it becomes the
   release notes, and the release fails without it. The commit you release is
   that one or a later one on `main`. Run `python3 tools/check.py` on it: the
   release workflow does not run the checks.
2. Build the tarball from that commit, and install that file on a fresh VM with
   the [install guide](docs/guide/install.md):

   ```sh
   python3 tools/dist.py --version <x.y.z> --ref <commit> --out <folder>
   ```

   It passes when `runnerbox doctor` as root exits 0 and a job from a private
   repository runs. If the installer changed, also
   [upgrade a box](docs/operations.md#upgrading-the-box) from the last release.
3. Tag that same commit `v<x.y.z>` (`git tag v<x.y.z> <commit>`) and push the
   tag. The release workflow builds the tarball and publishes it with its
   SHA-256.
4. Compare the published SHA-256 with your own file's. The same commit and
   version always give the same bytes; another commit gives other bytes, even
   with the same files. If they differ, the published file is not the one you
   tried: delete the release and find out why before anyone installs it.

## Documents

- [Install guide](docs/guide/install.md) and
  [operations guide](docs/operations.md)
- [Decisions in force](DECISIONS.md): read the area that covers a file before
  you change it
- [Threat model](docs/threat-model.md)
- [Design](docs/design.md): the options weighed for each decision
- [Proxmox provisioner](provisioners/proxmox-vm/README.md)
- [OpenWrt CI segment](network/openwrt/README.md)
- [AGENTS.md](AGENTS.md): the runbook for agents, and for people
- [Changelog](CHANGELOG.md)
- [Contributing](CONTRIBUTING.md)
- [Security: how to report a problem](SECURITY.md)

## Licence

The licence is not chosen yet. It will be decided before this repository is
published, and there is no LICENSE file until then.
