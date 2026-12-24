# Proxmox VM provisioner

`provision.sh` builds the runner box on a Proxmox VE host. In one run it:

1. downloads the Ubuntu 24.04 cloud image and checks its SHA-256;
2. creates a VM with a cloud-init drive, a system disk and a second disk for
   the job slots;
3. waits for the first boot, turns IPv6 off in the VM and prepares the slot
   disk;
4. copies the release, the box config, the administrator's public keys and the
   GitHub App key to the VM over SSH;
5. runs the installer, then `runnerbox doctor`, and exits with their result.

Before v0.1.0 it ran three times on a real Proxmox host, with the VM behind a
router segment, and the last two runs ended with a clean `doctor`. A VM on a flat
LAN with your own firewall was not tried, nor was any change made since v0.1.0;
those were tested only against stand-ins for the Proxmox commands.

It never changes the host's bridges, VLANs, sysctls or firewall. The layer that
keeps a rooted box off your LAN is the router's CI segment
(`network/openwrt/`) or your own firewall. `doctor` tries to break out as root,
and the run fails if a probe gets through.

## Before you start

- **The outside layer is in place.** Set up the CI segment first, or your own
  firewall on a flat LAN.
- **Strict reverse-path filtering**, when the VM's network card has a VLAN tag.
  See the section below. The script refuses to build without it.
- **This host can reach the VM on port 22.** Add the host's own address to
  `TRUSTED_SSH_CIDR` in two places: the box config, and the router's or
  firewall's rule. The script checks the box config. If the router's rule is
  missing, the run stops at the first SSH connection.
- **The box config** (`install/box.env.example`) is filled in. Here
  `GITHUB_APP_KEY_FILE` must be `/etc/runnerbox/app-key.pem`, and
  `SLOT_DISK_SHARED` must be `no`.
- **The release tarball** `runnerbox-<version>.tar.gz` is on the host, and you
  run the script from an unpacked copy of the same release.

## Run it

Fill in the config, and keep it out of this repository:

```sh
cp provisioner.env.example provisioner.env
```

Look at the plan first. This prints every command and changes nothing:

```sh
bash provision.sh --config provisioner.env --box-config box.env \
    --release /root/runnerbox-<version>.tar.gz --dry-run
```

Then run it from the machine that holds the App key, so that the key is piped
in and never lands on the host's disk:

```sh
ssh root@<host> 'cd <release>/provisioners/proxmox-vm &&
    bash provision.sh --config provisioner.env --box-config box.env \
    --release /root/runnerbox-<version>.tar.gz --key -' < app-key.pem
```

`--key` also takes a file, but only on a tmpfs such as `/run`. The script
shreds that file once the VM has the key. Shredding is only a second
precaution: on a disk, snapshots and backups may already hold a copy, so treat
a key that touched one as exposed.

| Exit code | Meaning |
|---|---|
| 0 | the box is installed and every `doctor` check passed |
| 1 | a step failed; the message says which |
| 2 | bad usage, config or input file; nothing was built |
| 3 | this host cannot build the box safely; the message names the fix |
| 4 | `doctor` failed |
| 5 | the installer failed; its own exit code is printed |

After a failure the VM is left for you to look at. The script does not change
an existing VM, so remove it before you run again:

```sh
qm stop <VMID>; qm destroy <VMID> --purge
```

## When doctor fails

Do not use the box until it passes. A failed root probe means that a job which
breaks out of its slot could reach your network. Fix the router segment or your
firewall, then run `runnerbox doctor` as root on the VM's console
(`qm terminal <VMID>`).

## Access after the install

**The provisioning account loses root access at the end of the install.** The
VM starts with an account named `provision`, which has sudo and a throwaway SSH
key. The key exists only on the host's tmpfs during the run. The installer's
hardening step takes away the account's sudo and its SSH access.

After that, only `ADMIN_USER` can log in over SSH, without sudo. Root work goes
through the Proxmox console: `qm terminal <VMID>` is already logged in as root,
without a password (leave it with Ctrl+O). So anyone who may open this VM's
console in Proxmox (`VM.Console`) is root on the box: grant that to nobody else.
The release stays in `/root` on the VM.

Before the script sends anything, it reads the VM's SSH host key from the
serial console, not from the network. Another machine on the segment therefore
cannot pose as the new VM and receive the App key.

## Sizes

- **Slot disk:** `SLOTS` × `SLOT_DISK_GB` from the box config. To add slots
  later, grow it first with `qm disk resize <VMID> scsi1 +<n>G`, then run
  `xfs_growfs /srv/runnerbox/slots` on the VM.
- **Memory:** `SLOTS` × `SLOT_MEMORY_MAX`, plus 1024 MiB for the box. The
  script warns when `VM_MEMORY_MB` is lower.

## Backups

Both disks are created with `backup=0`, so Proxmox backup jobs skip their
content, which includes the App key. Snapshots and storage replication do not
follow that setting: do not use them on this VM once it holds the key. There is
nothing to restore. To replace the box, build a new one and install the key
again.

## Reverse-path filtering

A VLAN tag on the VM's network card makes Proxmox create a small bridge for
that VLAN, which gives the host an interface on it. With the default loose
filtering, a rooted VM could send packets straight to the host with no router in
between. Set this once, as root, before the first run:

```sh
cat > /etc/sysctl.d/zz-runnerbox-rp-filter.conf <<'EOF'
net.ipv4.conf.all.rp_filter = 1
net.ipv4.conf.default.rp_filter = 1
net.ipv4.conf.*.rp_filter = 1
EOF
sysctl -p /etc/sysctl.d/zz-runnerbox-rp-filter.conf
sysctl -a 2>/dev/null | grep '\.rp_filter'   # every line reads 1
```

The file name must sort after `pve-firewall.conf`, which sets the loose value.
Setting `all` alone is not enough: the kernel uses the higher of `all` and the
interface's own value. Afterwards, check that the web interface and your other
guests still answer. A host that receives traffic on one interface and answers
on another can lose it under strict filtering.

**Roll back** (stop the box first; it is not safe without this setting):

```sh
rm /etc/sysctl.d/zz-runnerbox-rp-filter.conf
systemctl restart systemd-sysctl
```

The script checks `all` and `default` before it builds. Once the VM is up it
checks the VLAN's own interfaces, and stops the VM if one is loose.

## VLAN-aware bridges

You rarely need this. A tag on the VM's network card works on an ordinary
bridge, and the script never edits a bridge. If your host needs a VLAN-aware
bridge for its own reasons, treat the change as a separate job: a mistake cuts
off every guest and the host itself. Have console access that does not depend
on the network.

```sh
cp /etc/network/interfaces /root/interfaces.before
# in /etc/network/interfaces, under the bridge:
#     bridge-vlan-aware yes
#     bridge-vids 2-4094
ifreload -a
```

**Roll back**, from the console if the network is gone:

```sh
cp /root/interfaces.before /etc/network/interfaces
ifreload -a
```
