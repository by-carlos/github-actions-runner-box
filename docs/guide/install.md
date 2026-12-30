# GARField install guide

From nothing to a private repository's job running on your box. Replace every
`<placeholder>`. The addresses shown are documentation addresses.

The supported setup is an Ubuntu 24.04 **VM**. A container shares the host's
kernel, so a kernel exploit in a job would reach the host.

You need:

- a Proxmox VE host (or your own fresh Ubuntu 24.04 VM);
- an OpenWrt router that can carry a VLAN, or your own firewall;
- a heartbeat service that alerts when pings stop, and its ping URL;
- root on the hypervisor and on the router, and your GitHub account.

Keep your filled config files and the App key out of this repository.

**SSH without agent forwarding.** Connect to the hypervisor and the box with
`ssh -o ForwardAgent=no`, and check your editor's remote-SSH setting: some
forward the agent by default. A job that gets root in the VM could use a
forwarded agent to act as you. No network layer can stop that.

Order: the [GitHub App](#1-the-github-app), the
[outside layer](#2-the-outside-layer), the [configs](#3-the-configs), the
[provisioner](#4-provision), the [checks](#5-check),
[metrics](#6-metrics), then your [repositories](#7-your-repositories).

## 1. The GitHub App

In your account's developer settings, create a GitHub App with the settings in
[`app-manifest.json`](app-manifest.json):

- repository permissions **Administration: read and write** and
  **Actions: read-only**, nothing else;
- no webhook (turn "Active" off);
- installable only on your own account.

Then:

1. Note the **App ID**.
2. Generate a private key. It downloads a `.pem` file: this is the box's one
   long-lived secret.
3. Install the App on **selected repositories** only, all of them private.

Administration write can change a repository's settings, so whoever holds the
key can too.

## 2. The outside layer

The box filters its own job traffic. That is not enough on its own: a job that
gets root in the VM through a kernel exploit can remove those rules. So you
need **one layer outside the VM**. `runnerbox doctor` tests it by trying to
break out as root, and a box behind a missing or wrong layer takes no job.

### Router segment (recommended)

A CI VLAN and firewall zone on the router. Follow
[`network/openwrt/README.md`](../../network/openwrt/README.md). It enforces:

- forwarding to the WAN only, with a reject for the
  [reject set](#the-reject-set) in front of it;
- no input to the router and no DHCP, so the VM has a fixed address and a
  public DNS resolver of its own;
- IPv6 off on the CI device, the zone covering both families;
- from the trusted side: TCP 22 and, when enabled, the metrics ports, which
  `METRICS_CIDR` can give to your scraper alone.

Tag the VLAN **only on the hypervisor's switch port**. Never turn on VLAN
filtering for the whole LAN bridge to get it: that touches every wired and
Wi-Fi client.

In the router's `TRUSTED_SSH_CIDR`, include your workstation **and the
hypervisor's own address**: the provisioner installs the box over SSH from the
hypervisor.

### Your own firewall (flat LAN only)

Without a segment, a firewall of yours must sit between the box and the LAN, on
the hypervisor (the VM's network card) or on a separate device. It must:

1. drop all IPv6;
2. drop outbound IPv4 to the [reject set](#the-reject-set);
3. block address and MAC spoofing;
4. allow inbound only SSH from your trusted addresses (including the
   hypervisor's), and the metrics ports, when enabled, from your scraper;
5. let no DHCP server answer the box. The rules above do that when the DHCP
   server is beyond the firewall; `doctor` asks for an address and checks.

This project documents these rules; it neither builds nor tests them.

**Proxmox example, untested.** Two warnings first:

- The guest's rules do nothing until the **datacenter firewall** is on. Turning
  it on drops every host service except management, unless the host's own rules
  are turned off first (`enable: 0` under `[OPTIONS]` in the node's
  `host.fw`).
- It also turns on bridge filtering for **every guest that already has
  `firewall=1`** on a network card.

`/etc/pve/firewall/<VMID>.fw`, with `192.0.2.10` as the VM and `192.0.2.0/24`
as the trusted addresses:

```
[OPTIONS]
enable: 1
macfilter: 1
ipfilter: 1
dhcp: 0
ndp: 0
radv: 0
policy_in: DROP
policy_out: ACCEPT

[IPSET ipfilter-net0]
192.0.2.10

[RULES]
IN ACCEPT -source 192.0.2.0/24 -p tcp -dport 22
# only with metrics on:
# IN ACCEPT -source 192.0.2.0/24 -p tcp -dport 9100,9101
OUT DROP -dest ::/0
OUT DROP -dest 10.0.0.0/8
OUT DROP -dest 172.16.0.0/12
OUT DROP -dest 192.168.0.0/16
OUT DROP -dest 100.64.0.0/10
OUT DROP -dest 169.254.0.0/16
OUT DROP -dest 192.0.0.0/24
OUT DROP -dest 198.18.0.0/15
OUT DROP -dest 224.0.0.0/4
OUT DROP -dest 255.255.255.255/32
# your router's public address:
OUT DROP -dest 203.0.113.7
```

The provisioner creates the network card without `firewall=1`. So with this
variant its `doctor` run fails (exit code 4) the first time. That is expected.
Then, on the hypervisor:

```sh
qm config <VMID> | grep ^net0
qm set <VMID> --net0 '<that value, unchanged, with ,firewall=1 added>'
```

and run `runnerbox doctor` as root on the VM's console. Point no repository at
the box before it passes.

### The reject set

`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `100.64.0.0/10`,
`169.254.0.0/16`, `192.0.0.0/24`, `198.18.0.0/15`, `224.0.0.0/4`,
`255.255.255.255/32`, and the router's public address where you know it.

### Reverse-path filtering on the hypervisor

A VLAN tag on the VM's network card gives the hypervisor an interface on the CI
VLAN. With Proxmox's default loose `rp_filter`, a rooted VM could reach the
host with no router in between. Set strict filtering before provisioning, as in
[the provisioner's README](../../provisioners/proxmox-vm/README.md#reverse-path-filtering),
which also has the rollback.

## 3. The configs

Copy each example, keep the copies private, and replace every placeholder. The
files are `KEY=VALUE` lines without quotes or spaces.

**`box.env`** from [`install/box.env.example`](../../install/box.env.example).
The ones that are easy to get wrong:

| Key | Value |
|---|---|
| `GITHUB_APP_KEY_FILE` | `/etc/runnerbox/app-key.pem` with the provisioner |
| `RUNNER_LABELS` | the label your jobs will use, for example `runnerbox` |
| `SLOT_DISK_SHARED` | `no` with the provisioner |
| `DNS_RESOLVER` | a public resolver, never your router or another host on the LAN. Only the provisioner applies it; [without Proxmox](#without-proxmox) you set the VM's resolver yourself |
| `ROUTER_WAN_IP` | the router's fixed public address, or empty |
| `TRUSTED_SSH_CIDR` | your workstation and the hypervisor |
| `PROBE_TRUSTED_TARGET` | a port that **is listening** on the hypervisor, for example its web interface, `192.0.2.20:8006` |
| `HEARTBEAT_URL` | your heartbeat service's ping URL |

`doctor` must fail to reach `PROBE_TRUSTED_TARGET`. A target that is down makes
that probe pass without proving anything, and `doctor` cannot tell.

Start with `SLOTS=2`. The tested size is 1 vCPU, 2 GB of memory
(`SLOT_MEMORY_MAX=2G`) and 15 GB of disk (`SLOT_DISK_GB=15`) per slot, plus
1 GB of memory and 10 GB of disk for the box.

**`provisioner.env`** from
[`provisioner.env.example`](../../provisioners/proxmox-vm/provisioner.env.example).
`VLAN_TAG` is the CI VLAN's id, or empty on a flat LAN. `VM_ADDRESS` is fixed:
with a segment, an address in its subnet, and `VM_GATEWAY` the router's address
on it; on a flat LAN, outside the DHCP pool.

**Administrator's public keys:** one file with the SSH public keys that may log
in to the box. The installer keeps its own copy in
`/etc/runnerbox/admin-keys.pub`, so the file you name may be gone by the next
run ([upgrade](../operations.md#from-the-console)).

## 4. Provision

Download the release and its SHA-256, check it, copy it with your configs and
public keys to the hypervisor, and unpack it there:

```sh
sha256sum runnerbox-<version>.tar.gz
scp -o ForwardAgent=no runnerbox-<version>.tar.gz box.env provisioner.env admin-keys.pub root@<host>:/root/
ssh -o ForwardAgent=no root@<host> 'tar -xzf /root/runnerbox-<version>.tar.gz -C /root --no-same-owner'
```

In `provisioner.env`, `ADMIN_KEYS_SOURCE` is then `/root/admin-keys.pub`.

Look at the plan. This changes nothing:

```sh
ssh -o ForwardAgent=no root@<host> 'bash /root/runnerbox-<version>/provisioners/proxmox-vm/provision.sh \
    --config /root/provisioner.env --box-config /root/box.env \
    --release /root/runnerbox-<version>.tar.gz --dry-run'
```

Then run it from the machine that holds the App key, so the key is piped in and
never written to the host's disk:

```sh
ssh -o ForwardAgent=no root@<host> 'bash /root/runnerbox-<version>/provisioners/proxmox-vm/provision.sh \
    --config /root/provisioner.env --box-config /root/box.env \
    --release /root/runnerbox-<version>.tar.gz --key -' < app-key.pem
```

Exit code 0 means installed and `doctor` passed. The
[provisioner's README](../../provisioners/proxmox-vm/README.md) lists the other
codes. It also explains why you must not snapshot or replicate this VM.

### Without Proxmox

On your own fresh Ubuntu 24.04 VM: turn IPv6 off, give the VM a fixed address,
set its DNS resolver to a public one, mount a separate XFS filesystem with
`prjquota` on `/srv/runnerbox/slots`, put the release, `box.env`, the public
keys and the App key (on a tmpfs such as `/run`) on it.

Do not leave the address or the resolver to DHCP: the router segment serves
none. Do not count on `DNS_RESOLVER` either, which the installer does not apply.
A resolver on your LAN is blocked by a correct outside layer, so jobs resolve
nothing. Without that layer, it tells jobs the names of
your LAN's hosts.

Then as root:

```sh
bash runnerbox-<version>/install/install.sh --config box.env --dry-run
bash runnerbox-<version>/install/install.sh --config box.env
```

The installer ends SSH access for every account but `ADMIN_USER`, and that one
has no sudo. **Have console access before you run it.**

## 5. Check

On the box's console, as root. On a VM the provisioner built, run
`qm terminal <VMID>` on the hypervisor: it is already logged in as root.

```sh
runnerbox doctor
```

It must end with `doctor: passed`. If the installer had ended with exit code 4,
run it again now that `doctor` passes: only then does the box record its version,
which later [updates](../operations.md#upgrading-the-box) need. As root, with the
release the provisioner left in `/root`:

```sh
bash /root/runnerbox-<version>/install/install.sh --config /etc/runnerbox/box.env
```

Over SSH as the admin:

```sh
runnerbox status
runnerbox doctor --passive
```

Check that the heartbeat service received a ping. The root probes repeat every
six hours. What each finding means: [operations](../operations.md).

## 6. Metrics

Optional. Nothing on the box connects towards your network; your scraper
connects to the box.

- `METRICS_LISTEN=<box address>:9101` turns on the controller's page at
  `/metrics`.
- `NODE_EXPORTER=yes` adds node_exporter on port 9100.
- `METRICS_CIDR=<scraper address>` admits the scraper to those ports and to
  nothing else. The addresses in `TRUSTED_SSH_CIDR` then keep SSH and lose the
  metrics. While it is empty, `TRUSTED_SSH_CIDR` may read them, so a scraper
  listed there can also reach SSH.
- Admit the scraper in the outside layer too (`METRICS_PORTS` and
  `METRICS_CIDR` for the router script).

Job names come from whoever can push, so limit what the scraper accepts. The
page has at most 204 job series per served repository, and at most 3 labels of
its own per sample. For Prometheus and up to ten repositories:

```yaml
scrape_configs:
  - job_name: runnerbox
    sample_limit: 3000
    label_limit: 10
    static_configs:
      - targets: ["192.0.2.10:9101"]
```

Add about 250 to `sample_limit` for each further repository. Give
node_exporter its own scrape job without these limits.

## 7. Your repositories

In each private repository the App is installed on, change each job:

```yaml
jobs:
  test:
    runs-on: ${{ (github.actor != 'dependabot[bot]' && vars.CI_RUNNER) || 'ubuntu-latest' }}
    timeout-minutes: 30
```

Then point it at the box, with the label from `RUNNER_LABELS`:

```sh
gh variable set CI_RUNNER --body runnerbox --repo <owner>/<repo>
```

With the variable unset, jobs run on GitHub-hosted runners. The box reads the
App's list of repositories every five minutes, so a repository you just added
to the App can wait that long for its first job.

- **Timeouts.** `timeout-minutes` bounds a running job only. A job queued on a
  dead box waits until you see the heartbeat alert and
  [fail over](../operations.md#failover-for-consumers).
- **Pin** actions by commit SHA and job images by digest, and prefer `ghcr.io`
  images: Docker Hub limits anonymous pulls per public address, and nothing is
  cached between jobs.
- **Keep job names.** Required checks match by name.
- **Dependabot** pull requests stay on hosted runners. If a person re-runs such
  a job, the actor changes and it runs on the box, with the same trust as any
  branch.
- **What a job gets:** Docker, git, python3, jq and curl, and no sudo. Anything
  else comes from a `container:` image or a setup action.

Whoever can push a branch to a served repository can run code on the box. What
that code can and cannot reach is in the [threat model](../threat-model.md).
