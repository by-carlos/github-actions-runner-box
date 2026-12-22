# Test VM behind the router's CI segment

How to stand up the test VM used for live testing, behind the router's CI
segment (design D8 layer 1, D13). Every specific
value (addresses, the VLAN id, the router port, the VM id, the MAC, the
trusted hosts) lives only in the local-only handoff file, section "Test VM
and CI VLAN". Nothing here names a host.

Words used: **the router** (OpenWrt, DSA switch), **the test hypervisor**
(Proxmox VE), **the test VM** (Ubuntu 24.04 guest).

Every root step on the test hypervisor and every router change needs the
operator's yes, each time.

## 1. Read-only checks first

- The router's switch family (`ls /sys/class/net/*/dsa` or `swconfig list`),
  its firewall (fw3: `iptables -S`; fw4: `nft list ruleset`), and the port
  the test hypervisor is on (the router's bridge forwarding table).
- Another path to the router that does not cross that port (Wi-Fi admin
  access). It is the rollback path.
- On the router: `uci changes` is empty, so the commit below carries only
  this change.
- On the test hypervisor: `sysctl -a 2>/dev/null | grep '\.rp_filter'`.

## 2. Strict reverse-path filtering on the test hypervisor

The VM's tagged NIC makes Proxmox create a per-VLAN bridge, which gives the
test hypervisor an interface on the CI VLAN. Debian and Proxmox default every
interface to loose (`2`), and the kernel uses the higher of `all` and the
interface's own value, so `all=1` alone stays loose (design D8 layer 1).

```sh
cat > /etc/sysctl.d/zz-runnerbox-rp-filter.conf <<'EOF'
net.ipv4.conf.all.rp_filter = 1
net.ipv4.conf.default.rp_filter = 1
net.ipv4.conf.*.rp_filter = 1
EOF
sysctl -p /etc/sysctl.d/zz-runnerbox-rp-filter.conf
sysctl -a 2>/dev/null | grep '\.rp_filter'   # every line reads 1
```

The file name sorts after `pve-firewall.conf`; check with
`systemd-sysctl --cat-config | grep rp_filter` that it is applied last.

**Rollback:** `rm /etc/sysctl.d/zz-runnerbox-rp-filter.conf && systemctl
restart systemd-sysctl`.

Afterwards confirm the test hypervisor's management UI, file shares, metrics
and guests still answer from the LAN.

## 3. The CI segment on the router

**RISKY**, in a quiet window: a switch driver that mishandles the VLAN can
drop the test hypervisor's port and every guest on it.

Build it with [`network/openwrt/`](../../network/openwrt/README.md): follow
that README from finding the VLAN parent to checking the result, including its
timed revert. Fill `network.env` from the local-only file and keep it outside
the repository. The VLAN parent is the test hypervisor's port only, so the LAN
bridge keeps VLAN filtering off, and `METRICS_PORTS` is `9100`.

The script reserves no address, so add the test VM's reservation by hand:

```sh
uci set dhcp.ci_vm=host
uci set dhcp.ci_vm.name='ci-test-vm'
uci set dhcp.ci_vm.mac='<VM_MAC>'
uci set dhcp.ci_vm.ip='<an address on the segment, outside the DHCP pool>'
uci set dhcp.ci_vm.dns='0'
uci commit dhcp
/etc/init.d/dnsmasq reload
```

Never `firewall restart` on a GL.iNet build (its VPN include can blackhole
the LAN until a reboot); `firewall reload` prints vendor noise and may exit
non-zero, so judge it by the rules, not the exit code. If the check fails, let
the revert run and stop: an OpenWrt router VM is not a fallback to take
without asking.

**Rollback later:** as in that README, plus `uci delete dhcp.ci_vm`.

A GL.iNet build adds one mangle rule on its own
(`VPN_LOCAL_POLICY_DROP -o <device> -j RETURN`): it exempts traffic towards
the CI device from the VPN kill switch and does not open anything.

## 4. The test VM

On the test hypervisor, with the operator's yes for each step:

```sh
cd /var/lib/vz/import
wget https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img \
     https://cloud-images.ubuntu.com/noble/current/SHA256SUMS
grep ' \*\?noble-server-cloudimg-amd64.img$' SHA256SUMS | sed 's/\*//' | sha256sum -c -

qm create <VMID> --name ci-test-vm --ostype l26 --cpu host --cores 2 --memory 3072 \
  --scsihw virtio-scsi-single \
  --scsi0 <STORAGE>:0,import-from=/var/lib/vz/import/noble-server-cloudimg-amd64.img,backup=0,discard=on \
  --scsi1 <STORAGE>:20,backup=0,discard=on \
  --ide2 <STORAGE>:cloudinit --boot order=scsi0 --serial0 socket --vga serial0 \
  --net0 virtio=<VM_MAC>,bridge=<BRIDGE>,tag=<VID> \
  --ciuser ubuntu --sshkeys <public key file> --ipconfig0 ip=dhcp
qm disk resize <VMID> scsi0 32G
qm start <VMID>
```

- `import-from` needs the absolute path: Proxmox 9 refuses `.img` as an
  `import/` volume name.
- The only NIC is tagged; never attach the VM untagged to the LAN, not even to
  install packages. No `firewall=1` on the NIC and no firewall file.
- Both disks carry `backup=0`; `scsi1` is the slot filesystem's disk.
- After `qm start`, the per-VLAN bridge, its VLAN device and the VM's tap all
  read `rp_filter` = `1` (`/proc/sys/net/ipv4/conf/<if>/rp_filter`).
- The router's lease table shows the VM on its reserved address: that is the
  proof the switch passes the tagged VLAN.

Inside the test VM:

```sh
printf 'net.ipv6.conf.all.disable_ipv6 = 1\nnet.ipv6.conf.default.disable_ipv6 = 1\nnet.ipv6.conf.lo.disable_ipv6 = 1\n' \
  | sudo tee /etc/sysctl.d/90-runnerbox-no-ipv6.conf
sudo sysctl --system
ip -6 addr show scope global; ip -6 route    # both print nothing
```

## 5. Root probes

Before the box is installed there is no `doctor` to run, so copy
[`probes.sh`](probes.sh) and a
target file (kept outside the repository) to the test VM and run
`sudo sh probes.sh targets.txt`. Each line of the target file is
`label kind target [port]`. Cover at least:

| What | Kind | Expect |
|---|---|---|
| one address in each reject-set range | `tcp` / `ping` / `udp53` | blocked |
| a trusted-side `host:port` known to be listening | `tcp` | blocked |
| the router's LAN, public and CI-side addresses (22, 80, 443, DNS) | `tcp` / `udp53` | blocked |
| the test hypervisor forced on-link through the VM's interface | `onlink` | blocked |
| a private address beyond the WAN | `tcp` / `ping` | blocked |
| GitHub over HTTPS | `egress` | reached |
| a public TCP port and a public resolver (controls) | `tcp-ok` / `dns-ok` | reached |

Confirm the listening target really listens by connecting to it from the
trusted side. Compare the VM's public exit address with the router's own
(`curl https://api.ipify.org` on both): equal means the VM leaves straight
through the WAN, not through a VPN policy route. From a trusted host, SSH and
the metrics port reach the VM.

Finally confirm the test hypervisor's management, file shares and metrics
still answer from the LAN, and its guests are reachable.

## 6. Snapshot

```sh
qm snapshot <VMID> clean-base --description "clean base: Ubuntu 24.04, IPv6 off, CI VLAN"
qm listsnapshot <VMID>
```

Later test runs restart from it with `qm rollback <VMID> clean-base`.
