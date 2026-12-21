#!/bin/sh
# Spike S4: print the CI-zone rules of an fw3 and an fw4 dump side by side,
# for reading the behaviour (what is accepted, what is rejected) by hand.
#   compare.sh <fw3 out dir> <fw4 out dir>
# Each dir is a /root/spike/out collected by `hv.sh collect`.
set -eu
a=$1
b=$2

echo "== $(grep DISTRIB_DESCRIPTION "$a/version.txt") ($(cat "$a/engine.txt"))"
echo "-- base chains (policy, conntrack, zone dispatch, final verdict)"
grep -E '^:(INPUT|FORWARD|OUTPUT) |^-A (INPUT|FORWARD|OUTPUT) ' "$a/ruleset.txt"
echo "-- CI zone, IPv4"
grep -E '^-A [a-z_]*ci[a-z_]* |Trusted-to-CI|^-A zone_wan_dest_|^-A reject ' "$a/ruleset.txt"
echo "-- CI zone, IPv6"
grep -E '^-A [a-z_]*ci[a-z_]* ' "$a/ruleset6.txt"
echo "-- NAT"
grep -E 'MASQUERADE' "$a/ruleset.txt"

echo
echo "== $(grep DISTRIB_DESCRIPTION "$b/version.txt") ($(cat "$b/engine.txt"))"
awk '
	/^\tchain (input|forward|output|handle_reject|reject_to_wan|accept_to_wan|forward_lan|srcnat_wan) \{/ ||
	/^\tchain [a-z_]*_ci \{/ { p = 1 }
	p { print }
	p && /^\t\}/ { p = 0 }
' "$b/ruleset.txt"

echo
echo "== IPv6 address on the CI device (expect none)"
for d in "$a" "$b"; do
	printf '%s: ' "$(cat "$d/engine.txt")"
	awk '/eth0.20@/{f=1;next} /^[0-9]+: /{f=0} f&&/inet6/{n++} END{print n+0}' "$d/ip-addr.txt"
done
