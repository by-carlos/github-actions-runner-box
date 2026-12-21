# Spike S4 (design §7-S5): one `uci batch` on fw3 and fw4

Run 2026-12-22 on the test hypervisor. Two x86-64 OpenWrt VMs, each with two
NICs (`eth0` = LAN bridge member, `eth1` = WAN), both only on an internal
bridge with no physical port and no host address:

- **fw3:** OpenWrt 21.02.7 r16847-f8282da11e (iptables), the same release
  line as the first deployment's router.
- **fw4:** OpenWrt 25.12.7 r33553-be3d18fc70 (nftables), the current stable.

Image SHA256s checked against downloads.openwrt.org. Each image got a random
root password (not kept) and `run.sh` offline, before first boot. `run.sh`
applied [`candidate.uci`](candidate.uci) (the batch stage S2 applied to the
real router, placeholders filled with documentation addresses, `<PORT>` =
`eth0`), dumped the firewall and powered off; `hv.sh collect` read the dumps
from the stopped disk. The dumps are in [`results/`](results/), and
[`results/compare.txt`](results/compare.txt) is `compare.sh` over them.

## Finding

**The same batch gives the same behaviour on both. One code path.** Every
command exited 0 on both (`results/*/apply.log`). The 8021q device section's
`ifname` option is still accepted on 25.12, and `eth0.20` came up with the
static address and no IPv6 address on both.

| Traffic | fw3 (21.02) | fw4 (25.12) | Same? |
|---|---|---|---|
| CI → router, DHCP (UDP 68 → 67, IPv4) | accept (`CI-DHCP`) | accept (`CI-DHCP`, `nfproto ipv4`) | yes |
| CI → router, anything else, IPv4 and IPv6 | reject (`zone_ci_src_REJECT`, v4 and v6 tables) | reject (`reject_from_ci`, `inet` table) | yes |
| CI → WAN, destination in the reject set | reject (one rule per CIDR → `zone_wan_dest_REJECT`) | reject (one set of nine CIDRs → `reject_to_wan`) | yes |
| CI → reject-set address routed out a non-WAN port (e.g. the LAN) | falls through: the reject rule matches `-o eth1` only; then `FORWARD … -j reject` | falls through: `reject_to_wan` matches `oifname eth1` only; then `forward … jump handle_reject` | yes |
| CI → WAN, any other destination | accept, masqueraded | accept, masqueraded | yes |
| CI → LAN | reject (final `FORWARD` reject) | reject (final `handle_reject`) | yes |
| CI → CI (hairpin) | reject (`zone_ci_dest_REJECT`) | reject (`reject_to_ci`) | yes |
| CI → WAN, IPv6 | zone policy accepts; no IPv6 on the CI device, so nothing to forward | same | yes |
| Trusted hosts → CI, TCP 22 and 9100 | accept (`Trusted-to-CI`, one rule per host and port) | accept (`Trusted-to-CI`, one rule with two sets) | yes |
| Other LAN hosts or ports → CI | reject (final `FORWARD` reject) | reject (final `handle_reject`) | yes |
| WAN → CI | reject | reject | yes |
| Router → CI (output) | accept | accept | yes |
| Established and related | accept first, all chains | accept first, all chains | yes |
| How a reject answers | TCP reset, else ICMP port unreachable | TCP reset, else ICMP port unreachable | yes |

Differences in the rule text only, none in behaviour: fw4 folds the reject
set and the trusted hosts into sets and covers IPv4 and IPv6 in one `inet`
table; fw3 writes one rule per address and port and has separate IPv4 and
IPv6 tables. fw3 logs `Unable to locate ipset utility, disabling ipset
support` on reload; the batch uses no ipsets, so it is harmless.

## What was not tested

- **No packets were sent.** This is a comparison of the loaded rulesets,
  read rule by rule, not a probe run. The fw3 behaviour was probed live on
  the real router in stage S2 (30 of 30 root probes).
- **The VLAN device.** In the VMs `eth0` is a virtio NIC in a software
  bridge, not a DSA port or a `swconfig` switch, so this says nothing about
  how any switch driver passes tagged frames (design D13 keeps that a
  per-family input).
- **Only these two releases.** 22.03 to 24.10 (fw4) were not run; the
  syntax they accept sits between the two that were.
