#!/bin/sh
# shellcheck shell=dash
# CI segment on an OpenWrt router (design D8 layer 1, D13). BusyBox ash.
#
#   ci-segment.sh --config <file>           print the uci batch, change nothing
#   ci-segment.sh --config <file> --apply   run that batch, commit, reload
#
# One batch for fw3 and fw4 (spike §7-S5 compared both). It creates a VLAN
# device, an IPv4-only interface, a DHCP pool and a firewall zone that
# reaches the WAN only. Read README.md before --apply: a switch driver that
# mishandles the VLAN can drop the port, so have a timed revert running.
#
# Exit codes: 0 ok, 1 a step failed, 2 bad usage or config.

set -euf
LC_ALL=C
export LC_ALL

INITD=${RB_INITD:-/etc/init.d} # the tests point this at stubs
PACKAGES='network dhcp firewall'

REQUIRED_KEYS='CI_VLAN_PARENT CI_VLAN_ID CI_ROUTER_IP CI_NETMASK CI_DHCP_START CI_DHCP_LIMIT CI_DNS TRUSTED_SSH_CIDR'
OPTIONAL_KEYS='ROUTER_WAN_IP METRICS_PORTS METRICS_CIDR'
VALUE_CHARS='A-Za-z0-9_./:@,+=%?&~#-'

# Design D8's reject set; ROUTER_WAN_IP is added when it is known.
REJECT_SET='10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 100.64.0.0/10 169.254.0.0/16 192.0.0.0/24 198.18.0.0/15 224.0.0.0/4 255.255.255.255/32'

usage() {
	echo "usage: ci-segment.sh --config <file> [--apply]"
}

say() {
	printf 'ci-segment: %s\n' "$*" >&2
}

# --- config: the rules of install/lib/config.sh, in ash; never sourced ---

# config_error <line> <kind> <detail>
config_error() {
	printf 'config error: %s:%s: %s: %s\n' "$CONFIG" "$1" "$2" "$3" >&2
	exit 2
}

load_config() {
	local line key value number=0 seen=' '

	for key in $REQUIRED_KEYS $OPTIONAL_KEYS; do
		eval "$key="
	done
	if [ ! -f "$CONFIG" ] || [ ! -r "$CONFIG" ]; then
		config_error 0 unreadable "cannot read the file"
	fi
	# read drops NUL bytes silently, so a file holding one is refused whole.
	[ "$(wc -c <"$CONFIG")" = "$(tr -d '\000' <"$CONFIG" | wc -c)" ] ||
		config_error 0 binary "the file holds a NUL byte"

	while IFS= read -r line || [ -n "$line" ]; do
		number=$((number + 1))
		case $line in
		'' | '#'*) continue ;;
		*=*) ;;
		*) config_error "$number" syntax "expected KEY=VALUE" ;;
		esac
		key=${line%%=*}
		value=${line#*=}
		case $key in
		'' | [!A-Z]* | *[!A-Z0-9_]*) config_error "$number" syntax "expected KEY=VALUE" ;;
		esac
		case $value in
		'[placeholder:'*']') config_error "$number" placeholder "$key is not filled in" ;;
		*[!$VALUE_CHARS]*) config_error "$number" value "$key has a character outside [$VALUE_CHARS]" ;;
		esac
		case " $REQUIRED_KEYS $OPTIONAL_KEYS " in
		*" $key "*) ;;
		*) config_error "$number" unknown-key "$key is not a known key" ;;
		esac
		case $seen in
		*" $key "*) config_error "$number" duplicate "$key is set twice" ;;
		esac
		seen="$seen$key "
		# key is one of the known names above; value is never expanded here.
		eval "$key=\$value"
	done <"$CONFIG"

	for key in $REQUIRED_KEYS; do
		eval "value=\$$key"
		[ -n "$value" ] || config_error 0 missing "$key is required"
	done
}

# is_number <text> <min> <max>
is_number() {
	case $1 in
	'' | *[!0-9]* | 0?* | ??????*) return 1 ;;
	esac
	[ "$1" -ge "$2" ] && [ "$1" -le "$3" ]
}

is_ipv4() {
	local octet IFS=.
	case $1 in
	*.) return 1 ;;
	esac
	# shellcheck disable=SC2086 # split on the dots
	set -- $1
	[ $# -eq 4 ] || return 1
	for octet in "$@"; do
		is_number "$octet" 0 255 || return 1
	done
}

# is_cidr <text>: an IPv4 address, with or without a prefix length.
is_cidr() {
	case $1 in
	*/*) is_ipv4 "${1%%/*}" && is_number "${1#*/}" 0 32 ;;
	*) is_ipv4 "$1" ;;
	esac
}

# items <key> <comma list>: the items, separated by spaces.
items() {
	case $2 in
	,* | *, | *,,*) config_error 0 value "$1 has an empty list item" ;;
	esac
	printf '%s\n' "$2" | tr ',' ' '
}

check_config() {
	local item
	case $CI_VLAN_PARENT in
	*[!A-Za-z0-9_.-]*) config_error 0 value "CI_VLAN_PARENT is not a device name" ;;
	esac
	is_number "$CI_VLAN_ID" 1 4094 || config_error 0 value "CI_VLAN_ID is not 1 to 4094"
	DEVICE=$CI_VLAN_PARENT.$CI_VLAN_ID
	[ ${#DEVICE} -le 15 ] || config_error 0 value "device name $DEVICE is longer than 15 characters"
	is_ipv4 "$CI_ROUTER_IP" || config_error 0 value "CI_ROUTER_IP is not an IPv4 address"
	is_ipv4 "$CI_NETMASK" || config_error 0 value "CI_NETMASK is not a dotted netmask"
	is_number "$CI_DHCP_START" 1 65534 || config_error 0 value "CI_DHCP_START is not a number"
	is_number "$CI_DHCP_LIMIT" 1 65534 || config_error 0 value "CI_DHCP_LIMIT is not a number"

	DNS_ITEMS=$(items CI_DNS "$CI_DNS")
	for item in $DNS_ITEMS; do
		is_ipv4 "$item" || config_error 0 value "CI_DNS: $item is not an IPv4 address"
	done
	TRUSTED_ITEMS=$(items TRUSTED_SSH_CIDR "$TRUSTED_SSH_CIDR")
	for item in $TRUSTED_ITEMS; do
		is_cidr "$item" || config_error 0 value "TRUSTED_SSH_CIDR: $item is not an IPv4 CIDR"
	done
	METRICS_ITEMS=$(items METRICS_PORTS "$METRICS_PORTS")
	for item in $METRICS_ITEMS; do
		is_number "$item" 1 65535 || config_error 0 value "METRICS_PORTS: $item is not a port"
	done
	SCRAPER_ITEMS=$(items METRICS_CIDR "$METRICS_CIDR")
	for item in $SCRAPER_ITEMS; do
		is_cidr "$item" || config_error 0 value "METRICS_CIDR: $item is not an IPv4 CIDR"
	done
	# A rule without ports would admit every port, so no ports means no rule.
	[ -n "$METRICS_ITEMS" ] || SCRAPER_ITEMS=''
	[ -z "$ROUTER_WAN_IP" ] || is_ipv4 "$ROUTER_WAN_IP" ||
		config_error 0 value "ROUTER_WAN_IP is not an IPv4 address"
}

# --- the batch: the only place that says what changes ---

# section <config.name> <type>: start the section empty. `delete` fails on a
# missing section, so it is created first; a second run then replaces it and
# add_list never piles up duplicates.
section() {
	echo "set $1=$2"
	echo "delete $1"
	echo "set $1=$2"
}

print_batch() {
	local item

	# VLAN device on one parent; the LAN bridge is not touched. IPv6 off.
	section network.ci_dev device
	echo "set network.ci_dev.type='8021q'"
	echo "set network.ci_dev.ifname='$CI_VLAN_PARENT'"
	echo "set network.ci_dev.vid='$CI_VLAN_ID'"
	echo "set network.ci_dev.name='$DEVICE'"
	echo "set network.ci_dev.ipv6='0'"

	section network.ci interface
	echo "set network.ci.proto='static'"
	echo "set network.ci.device='$DEVICE'"
	echo "set network.ci.ipaddr='$CI_ROUTER_IP'"
	echo "set network.ci.netmask='$CI_NETMASK'"
	echo "set network.ci.delegate='0'"

	# DHCP option 6 hands out the public resolver, not the router.
	section dhcp.ci dhcp
	echo "set dhcp.ci.interface='ci'"
	echo "set dhcp.ci.start='$CI_DHCP_START'"
	echo "set dhcp.ci.limit='$CI_DHCP_LIMIT'"
	echo "set dhcp.ci.leasetime='12h'"
	echo "set dhcp.ci.ra='disabled'"
	echo "set dhcp.ci.dhcpv6='disabled'"
	echo "set dhcp.ci.ndp='disabled'"
	echo "add_list dhcp.ci.dhcp_option='6,$CI_DNS'"

	# Family any, so the router's link-local address is covered too.
	section firewall.ci zone
	echo "set firewall.ci.name='ci'"
	echo "set firewall.ci.network='ci'"
	echo "set firewall.ci.family='any'"
	echo "set firewall.ci.input='REJECT'"
	echo "set firewall.ci.output='ACCEPT'"
	echo "set firewall.ci.forward='REJECT'"

	section firewall.ci_dhcp rule
	echo "set firewall.ci_dhcp.name='CI-DHCP'"
	echo "set firewall.ci_dhcp.src='ci'"
	echo "set firewall.ci_dhcp.proto='udp'"
	echo "set firewall.ci_dhcp.src_port='68'"
	echo "set firewall.ci_dhcp.dest_port='67'"
	echo "set firewall.ci_dhcp.family='ipv4'"
	echo "set firewall.ci_dhcp.target='ACCEPT'"

	# Rules are evaluated before forwardings, so this wins over ci_wan.
	section firewall.ci_reject rule
	echo "set firewall.ci_reject.name='CI-reject-set'"
	echo "set firewall.ci_reject.src='ci'"
	echo "set firewall.ci_reject.dest='wan'"
	echo "set firewall.ci_reject.proto='all'"
	echo "set firewall.ci_reject.family='ipv4'"
	for item in $REJECT_SET $ROUTER_WAN_IP; do
		echo "add_list firewall.ci_reject.dest_ip='$item'"
	done
	echo "set firewall.ci_reject.target='REJECT'"

	section firewall.ci_wan forwarding
	echo "set firewall.ci_wan.src='ci'"
	echo "set firewall.ci_wan.dest='wan'"

	section firewall.ci_trusted rule
	echo "set firewall.ci_trusted.name='Trusted-to-CI'"
	echo "set firewall.ci_trusted.src='lan'"
	echo "set firewall.ci_trusted.dest='ci'"
	echo "set firewall.ci_trusted.proto='tcp'"
	echo "set firewall.ci_trusted.family='ipv4'"
	for item in $TRUSTED_ITEMS; do
		echo "add_list firewall.ci_trusted.src_ip='$item'"
	done
	# With a scraper of its own, the trusted side gets SSH only.
	if [ -n "$SCRAPER_ITEMS" ]; then
		echo "set firewall.ci_trusted.dest_port='22'"
	else
		echo "set firewall.ci_trusted.dest_port='22${METRICS_ITEMS:+ $METRICS_ITEMS}'"
	fi
	echo "set firewall.ci_trusted.target='ACCEPT'"

	if [ -z "$SCRAPER_ITEMS" ]; then
		# Take out the rule an earlier run may have made.
		echo "set firewall.ci_metrics=rule"
		echo "delete firewall.ci_metrics"
		return
	fi
	section firewall.ci_metrics rule
	echo "set firewall.ci_metrics.name='Metrics-to-CI'"
	echo "set firewall.ci_metrics.src='lan'"
	echo "set firewall.ci_metrics.dest='ci'"
	echo "set firewall.ci_metrics.proto='tcp'"
	echo "set firewall.ci_metrics.family='ipv4'"
	for item in $SCRAPER_ITEMS; do
		echo "add_list firewall.ci_metrics.src_ip='$item'"
	done
	echo "set firewall.ci_metrics.dest_port='$METRICS_ITEMS'"
	echo "set firewall.ci_metrics.target='ACCEPT'"
}

# --- apply ---

apply_batch() {
	local package pending output rc service failed=''

	command -v uci >/dev/null || {
		say "uci not found: --apply runs on the OpenWrt router"
		exit 1
	}
	# A commit would carry someone else's uncommitted changes along.
	for package in $PACKAGES; do
		pending=$(uci changes "$package") || {
			say "cannot read the pending changes of $package"
			exit 1
		}
		[ -z "$pending" ] || {
			say "$package has uncommitted changes; commit or revert them first (uci changes)"
			exit 1
		}
	done

	# uci batch can report an error on a line and still exit 0, so any
	# output counts as a failure too.
	rc=0
	output=$(print_batch | uci batch 2>&1) || rc=$?
	if [ "$rc" -ne 0 ] || [ -n "$output" ]; then
		say "uci batch failed (exit $rc), nothing committed: $output"
		for package in $PACKAGES; do
			uci revert "$package" || say "could not revert $package: run 'uci revert $package'"
		done
		exit 1
	fi

	for package in $PACKAGES; do
		uci commit "$package" || {
			say "commit of $package failed: restore the backup (README.md, Roll back)"
			exit 1
		}
	done
	# reload, never restart: a firewall restart can cut the LAN off on some
	# vendor builds. Every reload runs even when an earlier one fails.
	for service in network dnsmasq firewall; do
		"$INITD/$service" reload || failed="$failed $service"
	done
	[ -z "$failed" ] || {
		say "committed, but these reloads reported a failure:$failed"
		say "check the loaded rules (README.md, Check it); some vendor builds exit non-zero on a good reload"
		exit 1
	}
	say "applied: $DEVICE, zone ci; now check it (README.md, Check it)"
}

CONFIG=''
APPLY=0
while [ $# -gt 0 ]; do
	case $1 in
	--config)
		[ $# -ge 2 ] || {
			usage >&2
			exit 2
		}
		CONFIG=$2
		shift
		;;
	--apply) APPLY=1 ;;
	-h | --help)
		usage
		exit 0
		;;
	*)
		usage >&2
		exit 2
		;;
	esac
	shift
done
[ -n "$CONFIG" ] || {
	usage >&2
	exit 2
}

load_config
check_config
if [ "$APPLY" -eq 1 ]; then
	apply_batch
else
	print_batch
	say "dry run: nothing changed; run again with --apply to apply this batch"
fi
