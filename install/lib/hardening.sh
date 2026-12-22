# shellcheck shell=bash
# Box hardening: the nftables table, IPv6 off, the AppArmor profile rootless
# Docker needs, journald limits, SSH for the admin user only, and the end of
# the provisioning account's access (design D8 layer 3, D10 step 6, D14). Step
# contract: install/lib/common.sh.
#
# Nothing here hides /proc: the units do that one by one (ProtectProc=), as
# the isolation spike chose, not a box-wide hidepid.

RB_NFT_FILE=$RB_ETC/runnerbox.nft
RB_NODE_EXPORTER_PORT=9100 # node_exporter's own default
RB_JOURNAL_MAX=1G

# --- Config values this step puts into the firewall file ----------------------

is_ipv4() {
	local octet='(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])'
	[[ $1 =~ ^$octet\.$octet\.$octet\.$octet$ ]]
}

is_ipv4_range() { # an address, with or without a prefix length
	is_ipv4 "${1%%/*}" && [[ $1 != */* || ${1#*/} =~ ^(3[0-2]|[12]?[0-9])$ ]]
}

is_port() { [[ $1 =~ ^[1-9][0-9]{0,4}$ ]] && (($1 <= 65535)); }

bad_value() { # <key> <problem>
	warn "config error: $1: $2"
	return 1
}

# read_network_config: set TRUSTED, ROUTER and PORTS from the box config.
read_network_config() {
	local listen item
	local -a items
	TRUSTED=$(config_get TRUSTED_SSH_CIDR)
	ROUTER=$(config_get ROUTER_WAN_IP)
	PORTS=""

	[[ -n $TRUSTED ]] || bad_value TRUSTED_SSH_CIDR "is required: nothing else may reach the box"
	[[ ,$TRUSTED, != *,,* ]] || bad_value TRUSTED_SSH_CIDR "has an empty list item"
	mapfile -t items < <(config_list TRUSTED_SSH_CIDR)
	for item in "${items[@]}"; do
		is_ipv4_range "$item" || bad_value TRUSTED_SSH_CIDR "$item is not an IPv4 address or CIDR"
	done
	[[ -z $ROUTER ]] || is_ipv4 "$ROUTER" || bad_value ROUTER_WAN_IP "is not an IPv4 address"

	listen=$(config_get METRICS_LISTEN)
	if [[ -n $listen ]]; then
		if ! is_ipv4 "${listen%:*}" || ! is_port "${listen##*:}"; then
			bad_value METRICS_LISTEN "must be <IPv4 address>:<port>, or empty"
		fi
		PORTS=${listen##*:}
	fi
	if [[ $(config_get NODE_EXPORTER) == yes && $PORTS != "$RB_NODE_EXPORTER_PORT" ]]; then
		PORTS=${PORTS:+$PORTS, }$RB_NODE_EXPORTER_PORT
	fi
}

# --- Installing a file and making the box use it ------------------------------

# put_and_apply <source> <path> <command...>: install the file and, when it
# changed, run the command that makes the box use it. When that command fails
# the file is taken out again, so that a re-run does not take it for applied.
put_and_apply() {
	local before=$RB_CHANGED
	RB_CHANGED=0
	put_file "$1" "$2" 644 root:root
	if [[ $RB_CHANGED == 1 ]] && ! run "${@:3}"; then
		rm -f -- "$(rb_path "$2")"
		warn "$2 could not be applied and was removed: ${*:3}"
		return 1
	fi
	((before == 0)) || RB_CHANGED=1
}

# --- Firewall -----------------------------------------------------------------

# slot_ids: the uid and the subordinate id range of every slot user on the box,
# those a larger SLOTS left behind included, as nftables set elements.
slot_ids() {
	awk -F: '
		$1 !~ /^rbslot[0-9]+$/ { next }
		kind == "user" { ids = ids ", " $3 }
		kind == "range" { ids = ids ", " $2 "-" $2 + $3 - 1 }
		END { print substr(ids, 3) }
	' kind=user "$(rb_path /etc/passwd)" kind=range "$(rb_path /etc/subuid)"
}

# slots_have_ids: every configured slot has both, so none escapes the rules.
slots_have_ids() {
	local slot user
	for ((slot = 1; slot <= $(config_get SLOTS); slot++)); do
		user=$(slot_user "$slot")
		[[ -n $(account passwd "$user") ]] || return 1
		grep -q "^$user:" "$(rb_path /etc/subuid)" 2>/dev/null || return 1
	done
}

# render_table: the template with the box's values. A rule whose optional value
# is empty is left out.
render_table() {
	local -a edits=(-e "s|@SLOT_IDS@|$(slot_ids)|" -e "s|@TRUSTED@|${TRUSTED//,/, }|")
	if [[ -n $ROUTER ]]; then
		edits+=(-e "s|@ROUTER_WAN_IP@|$ROUTER|")
	else
		edits+=(-e '/@ROUTER_WAN_IP@/d')
	fi
	if [[ -n $PORTS ]]; then
		edits+=(-e "s|@METRICS_PORTS@|$PORTS|")
	else
		edits+=(-e '/@METRICS_PORTS@/d')
	fi
	sed "${edits[@]}" "$HERE/nftables/runnerbox.nft.in"
}

harden_network() {
	local table=$RB_TMP/runnerbox.nft
	if ! slots_have_ids; then
		if dry_run; then
			say "would write $RB_NFT_FILE and load it, once the slot users exist"
			RB_CHANGED=1
			return 0
		fi
		warn "a slot user or its subordinate id range is missing: the firewall would not cover it"
		return 1
	fi
	render_table >"$table"
	dry_run || nft -c -f "$table"
	put_and_apply "$table" "$RB_NFT_FILE" nft -f "$(rb_path "$RB_NFT_FILE")"
	# The file is unchanged, but the table is gone from the kernel.
	if ! dry_run && ! nft list table inet runnerbox >/dev/null 2>&1; then
		run nft -f "$(rb_path "$RB_NFT_FILE")"
	fi
}

# --- Kernel, AppArmor and the journal -----------------------------------------

harden_system() {
	local sysctl=/etc/sysctl.d/zz-runnerbox.conf profile=/etc/apparmor.d/usr.bin.rootlesskit
	# -e: a kernel started without IPv6 does not know these keys.
	put_and_apply "$HERE/sysctl/zz-runnerbox.conf" "$sysctl" sysctl -q -e -p "$(rb_path "$sysctl")"

	# Ubuntu 24.04 refuses user namespaces to programs without a profile.
	cat >"$RB_TMP/rootlesskit" <<-'EOF'
		abi <abi/4.0>,
		include <tunables/global>

		/usr/bin/rootlesskit flags=(unconfined) {
		  userns,
		  include if exists <local/usr.bin.rootlesskit>
		}
	EOF
	put_and_apply "$RB_TMP/rootlesskit" "$profile" apparmor_parser -r "$(rb_path "$profile")"

	cat >"$RB_TMP/journald.conf" <<-EOF
		# Runner box: keep the journal across reboots, with a cap (design D10).
		[Journal]
		Storage=persistent
		SystemMaxUse=$RB_JOURNAL_MAX
	EOF
	put_and_apply "$RB_TMP/journald.conf" /etc/systemd/journald.conf.d/runnerbox.conf \
		systemctl restart systemd-journald.service
}

# --- Access -------------------------------------------------------------------

# check_sshd <admin>: what sshd really uses, all its files taken together.
check_sshd() {
	local effective line
	# sshd wants this directory even to print its settings; with socket
	# activation it is missing until the first connection.
	[[ -d $(rb_path /run/sshd) ]] || mkdir -m 755 -- "$(rb_path /run/sshd)"
	effective=$(sshd -T)
	for line in "allowusers $1" "authenticationmethods publickey" "passwordauthentication no" \
		"kbdinteractiveauthentication no" "permitrootlogin no"; do
		if [[ $(awk -v key="${line%% *}" '$1 == key' <<<"$effective") != "$line" ]]; then
			warn "sshd does not use exactly '$line': another setting in /etc/ssh wins or adds to it"
			return 1
		fi
	done
}

harden_ssh() { # <admin>
	# sshd takes the first value it reads, so this file sorts before
	# cloud-init's. AllowUsers adds up instead; check_sshd catches that.
	cat >"$RB_TMP/sshd.conf" <<-EOF
		# Runner box: key-only SSH for the admin user (design D14).
		AllowUsers $1
		AuthenticationMethods publickey
		PubkeyAuthentication yes
		PasswordAuthentication no
		KbdInteractiveAuthentication no
		PermitRootLogin no
		AuthorizedKeysFile .ssh/authorized_keys
		AllowAgentForwarding no
	EOF
	# Does nothing when sshd is not running: the next connection starts it.
	put_and_apply "$RB_TMP/sshd.conf" /etc/ssh/sshd_config.d/00-runnerbox.conf \
		systemctl try-reload-or-restart ssh.service
	dry_run || check_sshd "$1"
}

remove_file() { # <path under the root>
	if [[ -e $1 || -L $1 ]]; then run rm -f -- "$1"; fi
}

# end_provisioning_access <admin>: from here on nobody gets root over SSH. An
# open session of the provisioning account goes on, but no new one starts.
end_provisioning_access() {
	local home file kept found
	remove_file "$(rb_path /etc/sudoers.d/90-cloud-init-users)"

	kept=$(rb_path "$(account passwd "$1" | cut -d: -f6)/.ssh/authorized_keys")
	while IFS=: read -r _ _ _ _ _ home _; do
		for file in "$home/.ssh/authorized_keys" "$home/.ssh/authorized_keys2"; do
			file=$(rb_path "$file")
			[[ $file == "$kept" || $file -ef $kept ]] || remove_file "$file"
		done
	done <"$(rb_path /etc/passwd)"

	if dry_run || ! command -v sudo >/dev/null; then return 0; fi
	# sudo's own answer covers aliases, groups and included files. Anything
	# but a clear no is a failure.
	found=$(LC_ALL=C sudo -n -l -U "$1" 2>&1) || true
	if [[ $found != *"is not allowed to run sudo"* ]]; then
		warn "the admin user $1 may use sudo; remove that rule and run the installer again:"
		warn "$found"
		return 1
	fi
}

step_hardening() {
	local admin TRUSTED ROUTER PORTS
	admin=$(config_get ADMIN_USER)
	read_network_config
	harden_system
	harden_network
	harden_ssh "$admin"
	end_provisioning_access "$admin"
	return "$(step_result)"
}
