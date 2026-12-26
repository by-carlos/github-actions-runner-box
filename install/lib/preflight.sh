# shellcheck shell=bash
# Preflight: can this box host the runner box? (design D10 step 1). Changes
# nothing. Every problem is printed with its fix, then the step returns 3. In
# a dry run the problems are printed and the run goes on, so the rest of the
# plan is still shown. Step contract: install/lib/common.sh.

RB_MIN_FREE_MB=2048 # packages, one runner tree and its download

_problem() {
	warn "preflight: $1"
	warn "  fix: $2"
	RB_PROBLEMS=$((RB_PROBLEMS + 1))
}

_check_system() {
	local id="" version="" line
	[[ $(id -u) == 0 ]] || _problem "not running as root" "run the installer as root"

	if [[ -r $(rb_path /etc/os-release) ]]; then
		while IFS= read -r line; do
			line=${line//\"/}
			case $line in
			ID=*) id=${line#ID=} ;;
			VERSION_ID=*) version=${line#VERSION_ID=} ;;
			esac
		done <"$(rb_path /etc/os-release)"
	fi
	[[ $id == ubuntu && $version == 24.04 ]] ||
		_problem "the OS is '${id:-unknown} ${version}', not Ubuntu 24.04" "use an Ubuntu 24.04 box"
	[[ $(uname -m) == x86_64 ]] ||
		_problem "the CPU architecture is not x86_64" "use an x86_64 box; the pinned runner is x64"
	[[ -d $(rb_path /run/systemd/system) ]] ||
		_problem "systemd is not running this box" "use a box booted with systemd"
}

_check_kernel() {
	local file limit="" kind
	file=$(rb_path /proc/sys/user/max_user_namespaces)
	[[ -r $file ]] && limit=$(<"$file")
	[[ $limit =~ ^[1-9][0-9]*$ ]] ||
		_problem "user namespaces are off" "set the sysctl user.max_user_namespaces above 0"

	if command -v nft >/dev/null; then
		nft list tables >/dev/null 2>&1 ||
			_problem "nft cannot read the firewall tables" "use a kernel with nf_tables, and run as root"
	elif ! modprobe -n -q nf_tables; then
		_problem "the kernel has no nf_tables" "use a kernel with the nf_tables module"
	fi

	if kind=$(systemd-detect-virt --container 2>/dev/null); then
		if [[ ${ACCEPT_SHARED_HOST_KERNEL:-} == yes ]]; then
			warn "preflight: running in a container ($kind), which is unsupported; accepted by ACCEPT_SHARED_HOST_KERNEL=yes"
		else
			_problem "this is a container ($kind): a kernel exploit in a job would reach the host" \
				"use a VM, or set ACCEPT_SHARED_HOST_KERNEL=yes in the environment (unsupported)"
		fi
	fi

	# Every global address has scope 00 in this table (link-local is 20).
	file=$(rb_path /proc/net/if_inet6)
	if [[ -r $file ]] && awk '$4 == "00" { found = 1 } END { exit !found }' "$file"; then
		_problem "the box has a global IPv6 address" \
			"turn IPv6 off for the box: on its network segment, or with net.ipv6.conf.all.disable_ipv6=1"
	fi
}

_check_ids() {
	local need map file
	need=$((RB_SUBID_BASE + $(config_get SLOTS_MAX) * RB_SUBID_COUNT))
	for map in uid_map gid_map; do
		file=$(rb_path "/proc/self/$map")
		if [[ ! -r $file ]] ||
			! awk -v need="$need" '$1 == 0 && $3 >= need { ok = 1 } END { exit !ok }' "$file"; then
			_problem "$map has fewer than $need ids, too few for SLOTS_MAX=$(config_get SLOTS_MAX)" \
				"widen the idmap of the box, or lower SLOTS_MAX"
		fi
	done
}

_check_disk() {
	local free filesystem
	free=$(df --output=avail -B1M -- "$(rb_path /)" | awk 'NR == 2 { print $1 }')
	((free >= RB_MIN_FREE_MB)) ||
		_problem "only ${free} MiB free on the root filesystem" "free at least ${RB_MIN_FREE_MB} MiB"

	if [[ $(config_get SLOT_DISK_SHARED) == yes ]]; then
		warn "preflight: SLOT_DISK_SHARED=yes: a job that fills its disk can break the box"
		return 0
	fi
	filesystem=$(findmnt -n -o FSTYPE,OPTIONS --mountpoint "$(rb_path "$RB_SLOTS_DIR")") || filesystem=""
	[[ $filesystem =~ ^xfs[[:space:]].*prjquota ]] ||
		_problem "$RB_SLOTS_DIR is not its own XFS filesystem mounted with prjquota" \
			"mount one there, or set SLOT_DISK_SHARED=yes to share the root filesystem"
}

# check_key: may the key be taken from GITHUB_APP_KEY_FILE? Prints
# "<problem>|<fix>" when not. The controller step calls it again just before
# it takes the key.
check_key() {
	local configured key type
	configured=$(config_get GITHUB_APP_KEY_FILE)
	key=$(rb_path "$configured")
	if [[ ! -e $key && ! -L $key ]]; then
		# A re-run: the staged copy is gone and the key is in place.
		[[ $configured != "$RB_KEY_FILE" && -f $(rb_path "$RB_KEY_FILE") ]] && return 0
		echo "no App key at $configured|put the key at $RB_KEY_FILE, or stage it on a tmpfs such as /run"
		return 0
	fi
	if [[ -L $key || ! -f $key ]]; then
		echo "the App key $configured is not a regular file|stage the key itself, not a link to it"
		return 0
	fi
	if ! grep -q -- 'PRIVATE KEY-----' "$key"; then
		echo "$configured is not a PEM private key|use the .pem file GitHub generated for the App"
		return 0
	fi
	[[ $configured == "$RB_KEY_FILE" ]] && return 0
	type=$(findmnt -n -o FSTYPE -T "$key") || type=unknown
	[[ $type == tmpfs || $type == ramfs ]] ||
		echo "the App key is staged on $type, where snapshots and backups keep it|stage the key on a tmpfs such as /run; treat this copy as exposed"
	return 0
}

# _check_admin_keys <path>: take the one copy of the admin's keys that the later
# steps install. The file may be in a home, so its owner could swap it for a link
# to a file only root can read: the copy is what is judged, and it must hold
# public keys and nothing else.
_check_admin_keys() {
	local copy=$RB_TMP/admin-keys key='(^|[[:space:]])(ssh|ecdsa|sk)-[a-z0-9@.-]+[[:space:]]+AAAA'
	if ! cat -- "$(rb_path "$1")" >"$copy" 2>/dev/null || ! grep -qE '^[[:space:]]*[^#[:space:]]' "$copy"; then
		_problem "no SSH public key in $1 (ADMIN_SSH_KEYS_FILE)" "put the admin's public keys there"
	elif grep -qvE "^[[:space:]]*(#|\$)|$key" "$copy"; then
		_problem "$1 (ADMIN_SSH_KEYS_FILE) has a line that is not an SSH public key" \
			"keep only public keys and # comments in it"
	fi
}

_check_inputs() {
	local found keys configured
	found=$(check_key)
	[[ -z $found ]] || _problem "${found%%|*}" "${found#*|}"
	configured=$(config_get ADMIN_SSH_KEYS_FILE)
	keys=$(admin_keys_file)
	[[ $keys == "$configured" ]] ||
		warn "preflight: $configured is not there; using the installed copy $keys"
	_check_admin_keys "$keys"
}

# _check_dhcp: a box that a DHCP server answers fails doctor after an upgrade and
# takes no job: refuse while the old version still runs. A new box is judged by
# doctor's root probes, and a check that could not be made refuses nothing.
_check_dhcp() {
	local found rc=0
	box_installed || return 0
	found=$(python3 -I -B -c 'import sys
sys.path.insert(0, sys.argv.pop(1))
from runnerbox.dhcp_check import main
sys.exit(main(sys.argv[1:]))' "$HERE/../controller" "$CONFIG_FILE" 2>&1) || rc=$?
	case $rc in
	0) ;;
	10)
		_problem "a DHCP server answers this box: $found" \
			"stop it answering the box, then ask again (docs/operations.md#a-dhcp-server-answered)"
		;;
	*) warn "preflight: could not check for DHCP: ${found##*$'\n'}" ;;
	esac
}

step_preflight() {
	RB_PROBLEMS=0
	_check_system
	_check_kernel
	_check_ids
	_check_disk
	_check_inputs
	_check_dhcp
	((RB_PROBLEMS == 0)) && return 0
	if dry_run; then
		warn "preflight: $RB_PROBLEMS problem(s); a real run would stop here with exit code 3"
		return 0
	fi
	warn "preflight: this box cannot host the runner box: $RB_PROBLEMS problem(s), nothing was changed"
	return 3
}
