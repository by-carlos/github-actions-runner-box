# CI segment on an OpenWrt router

`ci-segment.sh` puts the runner box on its own VLAN and firewall zone. Jobs on
the box can reach the internet and nothing else: not the LAN, not the router,
not private addresses beyond the WAN. This is the outside layer the design
recommends (`docs/design.md` D8 layer 1, D13).

It creates:

- a VLAN device with IPv6 off, on one parent device. It never touches the LAN
  bridge;
- an IPv4-only interface `ci` with DHCP switched off, so that the router's DNS
  never learns a name from the box;
- a zone `ci`: all input rejected, forwarding to `wan` only, and a reject rule
  for private and special-use addresses in front of it;
- a rule that lets the trusted LAN hosts reach the box on SSH and, when set,
  the metrics ports. With `METRICS_CIDR` set, a second rule gives the metrics
  ports to those addresses only, without SSH, and the trusted hosts keep SSH.

There is one batch for fw3 (OpenWrt 21.02) and fw4 (22.03 and later). The
script was run twice in a row on a real fw3 router (DSA, no `bridge-vlan`), and
the root probes passed on a box behind it. On fw4 the zone and its rules were
compared with fw3's on virtual routers (21.02.7 and 25.12.7), with an earlier
batch that still served DHCP; the script has not run on real fw4 hardware. It
expects OpenWrt's default zone names, `lan` and `wan`.

## 1. Find the VLAN parent

The script never guesses the device. Find your router's family, then set
`CI_VLAN_PARENT` and `CI_VLAN_ID`. The new device is named
`<parent>.<id>`.

| Family | How to tell | `CI_VLAN_PARENT` | One step first |
|---|---|---|---|
| DSA, LAN bridge without VLAN filtering (the usual case) | `ls -d /sys/class/net/*/dsa` lists a device, and `uci show network` has no `bridge-vlan` | the port the hypervisor is plugged into, for example `lan4` | none |
| DSA, LAN bridge already using `bridge-vlan` | `uci show network` lists `bridge-vlan` sections | the bridge, for example `br-lan` | add a `bridge-vlan` for the id with the hypervisor's port tagged (below) |
| `swconfig` | `swconfig list` prints a switch | the CPU device, for example `eth0` | add a `switch_vlan` with the CPU port and the hypervisor's port tagged (below) |
| x86 or a plain network card | neither of the above | the card, for example `eth0` | none |

Only the first row was tried on real hardware, and the last on virtual
machines. The other two follow OpenWrt's documentation and are untested here.

**Do not turn VLAN filtering on for the LAN bridge to get this segment.** It
touches every wired and Wi-Fi client. Use the `bridge-vlan` row only if the
bridge already works that way.

DSA with `bridge-vlan` (replace the id and the port):

```sh
uci set network.ci_vlan=bridge-vlan
uci set network.ci_vlan.device='br-lan'
uci set network.ci_vlan.vlan='<id>'
uci add_list network.ci_vlan.ports='<port>:t'
uci commit network
```

`swconfig` (port numbers come from `swconfig dev switch0 show`; the CPU port
is the one your existing `switch_vlan` sections mark with `t`):

```sh
uci set network.ci_vlan=switch_vlan
uci set network.ci_vlan.device='switch0'
uci set network.ci_vlan.vlan='<id>'
uci set network.ci_vlan.ports='<cpu port>t <hypervisor port>t'
uci commit network
```

These commands only save the step; the network reload during apply loads it.
Copy the three config files first (the `mkdir` and `cp` lines of section 4),
so that the revert undoes this step too.

On the hypervisor, give the box's network card the same VLAN tag.

## 2. Fill in the config

```sh
cp network.env.example network.env
```

Replace every placeholder. The script reads the file with a strict parser and
never runs it as shell; a mistake stops it with exit code 2 and the line.
Keep the filled file out of this repository.

- `ROUTER_WAN_IP` may be empty. Fill it in when the router has a fixed public
  address, and run the script again if it changes.
- The router hands the box nothing: no address and no DNS. Give the box a fixed
  address in the segment's subnet, `CI_ROUTER_IP` as its gateway and a public
  DNS resolver. The provisioner does this from `VM_ADDRESS`, `VM_GATEWAY` and
  `DNS_RESOLVER`.

**Coming from 0.3.0 or earlier:** those versions served DHCP on the segment.
Do this before you update the box: a newer release refuses the update while
anything offers the box an address. Check first that the box has a fixed address, or it loses the network when its
lease runs out. Then delete `CI_DHCP_START`, `CI_DHCP_LIMIT` and `CI_DNS` from
`network.env`; the script now refuses them. `runnerbox upgrade` does not change
the router, so run the script again yourself.

## 3. Look at the change

Copy `ci-segment.sh` and `network.env` to the router's `/tmp`, then on the
router:

```sh
sh /tmp/ci-segment.sh --config /tmp/network.env
```

Without `--apply` it prints the exact `uci batch` and changes nothing.

## 4. Apply it, with a timed revert

A switch driver that mishandles the VLAN can drop the hypervisor's port and
every guest on it. Pick a quiet moment, have a second way to the router (Wi-Fi,
or another port), and start a revert timer first:

```sh
B=/tmp/ci-segment-backup; mkdir -p $B; rm -f /tmp/ci-segment-keep
cp /etc/config/network /etc/config/dhcp /etc/config/firewall $B/
( trap '' HUP; sleep 240; [ -f /tmp/ci-segment-keep ] || {
    cp $B/network $B/dhcp $B/firewall /etc/config/
    /etc/init.d/network reload; /etc/init.d/dnsmasq reload
    /etc/init.d/firewall reload; } ) </dev/null >/dev/null 2>&1 &
sh /tmp/ci-segment.sh --config /tmp/network.env --apply
```

If you already took the copies before the `ci_vlan` step, skip the `cp` line.

`--apply` stops without changing anything when `network`, `dhcp` or `firewall`
already has uncommitted changes. If the batch fails, it is reverted and not
committed. Then it commits and reloads the network, dnsmasq and the firewall.

| Exit code | Meaning |
|---|---|
| 0 | done |
| 1 | a step failed; the message says which |
| 2 | bad usage or config; nothing was changed |

Some vendor builds return an error from a firewall reload that worked. The
script then exits 1 and names the reload: check the rules below before you
decide. Never use `firewall restart` on such a build.

## 5. Check it

Within the four minutes:

- the hypervisor, its guests and the LAN's internet still answer;
- `cat /proc/sys/net/ipv6/conf/<parent>.<id>/disable_ipv6` prints `1`;
- `grep -h no-dhcp-interface /var/etc/dnsmasq.conf*` names `<parent>.<id>`;
- the reject rule comes before the WAN forwarding: `iptables -S
  zone_ci_forward` on fw3, `nft list chain inet fw4 forward_ci` on fw4.

Then keep the change:

```sh
touch /tmp/ci-segment-keep
```

This shows the rules are loaded, not that they hold. `runnerbox doctor`, run
as root on the box, tries to break out and is the real test.

## Change or roll back

To change a value, edit `network.env` and run the script again. It replaces
its own sections, so nothing is left over or doubled.

To remove the segment:

```sh
for s in network.ci_dev network.ci dhcp.ci firewall.ci firewall.ci_dhcp \
    firewall.ci_reject firewall.ci_wan firewall.ci_trusted firewall.ci_metrics; do
    uci delete $s
done
uci commit network; uci commit dhcp; uci commit firewall
/etc/init.d/network reload; /etc/init.d/dnsmasq reload; /etc/init.d/firewall reload
```

`uci: Entry not found` is fine for `firewall.ci_dhcp`, which only 0.3.0 and
earlier made, and for `firewall.ci_metrics`, which exists only with
`METRICS_CIDR` set. Also delete `network.ci_vlan` if you added it.
