#!/bin/sh
# Spike S4: runs once inside an OpenWrt VM, from /etc/rc.local at the end of
# first boot. Applies candidate.uci, dumps the effective firewall, powers off.
# The VM has no reachable network; hv.sh reads /root/spike/out from the
# stopped disk. BusyBox ash.

S=/root/spike
O=$S/out
[ -f "$S/done" ] && exit 0
mkdir -p "$O"
sleep 20

cat /etc/openwrt_release > "$O/version.txt"
uci show firewall > "$O/uci-firewall-before.txt" 2>&1

{
	uci batch < "$S/candidate.uci"; echo "uci batch exit=$?"
	uci commit network; echo "commit network exit=$?"
	uci commit dhcp; echo "commit dhcp exit=$?"
	uci commit firewall; echo "commit firewall exit=$?"
	/etc/init.d/network reload; echo "network reload exit=$?"
	sleep 10
	/etc/init.d/dnsmasq reload; echo "dnsmasq reload exit=$?"
	/etc/init.d/firewall reload; echo "firewall reload exit=$?"
} > "$O/apply.log" 2>&1
sleep 5

uci show firewall > "$O/uci-firewall-after.txt" 2>&1
uci show network > "$O/uci-network-after.txt" 2>&1
if command -v fw4 >/dev/null 2>&1; then
	echo fw4 > "$O/engine.txt"
	fw4 print > "$O/fw-print.txt" 2>&1
	nft list ruleset > "$O/ruleset.txt" 2>&1
else
	echo fw3 > "$O/engine.txt"
	fw3 print > "$O/fw-print.txt" 2>&1
	iptables-save > "$O/ruleset.txt" 2>&1
	ip6tables-save > "$O/ruleset6.txt" 2>&1
fi
ip link > "$O/ip-link.txt" 2>&1
ip addr > "$O/ip-addr.txt" 2>&1
ifstatus ci > "$O/ifstatus-ci.txt" 2>&1
logread > "$O/logread.txt" 2>&1

touch "$S/done"
sync
poweroff
