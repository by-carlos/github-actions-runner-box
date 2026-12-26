# shellcheck shell=bash
# These names are used by install.sh and the step files that source this one.
# shellcheck disable=SC2034
# Shared by install.sh and every step: box paths, the step runner, and
# helpers that respect a dry run.
#
# Step contract (every install/lib/<step>.sh): define step_<name>; read
# DRY_RUN (1 = print what would be done and change nothing); return 0 when
# nothing changed, 10 when something changed, 20 when skipped because the
# step is not implemented, anything else on failure. A step built on the
# helpers below ends with `return "$(step_result)"`.
#
# Two failure codes carry their meaning to the installer's own exit code: 3
# (the box cannot host this; the message names the fix) and 4 (doctor failed).
# A command that fails inside a step always counts as a plain failure, even
# when its own exit code happens to be 3, 4, 10 or 20 (see run_step).

# RB_ROOT is a prefix for every box path. It is empty on a real box; tests
# point it at a staged root directory.
RB_ROOT=${RB_ROOT:-}

# Box paths (plan decision D-21).
RB_ETC=/etc/runnerbox
RB_CONFIG_FILE=$RB_ETC/box.env
RB_KEY_FILE=$RB_ETC/app-key.pem
RB_PIN_FILE=$RB_ETC/runner.pin
RB_OPT=/opt/runnerbox
RB_CONTROLLER_DIR=$RB_OPT/controller
RB_LIBEXEC_DIR=$RB_OPT/libexec
RB_RUNNER_DIR=$RB_OPT/runner
RB_COMMAND=/usr/local/bin/runnerbox
RB_VAR=/var/lib/runnerbox
# Root's own, unlike RB_VAR: the controller obeys what is in it (record.sh).
RB_UPDATE_DIR=/var/lib/runnerbox-update
RB_UPDATER=$RB_LIBEXEC_DIR/update-box
RB_RUN=/run/runnerbox
RB_SLOTS_DIR=/srv/runnerbox/slots
RB_UNIT_DIR=/etc/systemd/system
RB_SLOT_UNIT=runnerbox-slot
# One installer or runner-upgrade at a time: both set and remove the drain flag
# and replace files. controller/runnerbox/cmd_runner_upgrade.py takes it too.
RB_LOCK_FILE=/run/lock/runnerbox-upgrade.lock
RB_CONTROLLER_UNIT=runnerbox-controller.service
RB_UPDATE_SOCKET=runnerbox-update.socket
RB_ADMIN_SOCKET=runnerbox-admin.socket
# The installed copy of ADMIN_SSH_KEYS_FILE: the file it came from may be gone
# by the next run.
RB_ADMIN_KEYS_FILE=$RB_ETC/admin-keys.pub
# What sshd reads, one file per user name: root's directory, never a home, so
# the admin cannot get between root and the file.
RB_SSH_KEYS_DIR=/etc/ssh/authorized_keys.d
RB_NODE_EXPORTER_PORT=9100 # node_exporter's own default

# Users and ids (plan decision D-29).
RB_USER=runnerbox
RB_ADMIN_GROUP=runnerbox-admin
RB_SUBID_BASE=1000000
RB_SUBID_COUNT=65536

RB_CHANGED=0

# rb_path <absolute path>: the path under the staged root, if any.
rb_path() { printf '%s%s\n' "$RB_ROOT" "$1"; }

say() { printf '  %s\n' "$*"; }
warn() { printf '  %s\n' "$*" >&2; }
dry_run() { [[ ${DRY_RUN:-0} == 1 ]]; }
mark_changed() { RB_CHANGED=1; }
step_result() { echo "$((RB_CHANGED * 10))"; }

slot_user() { echo "rbslot$1"; }
subid_start() { echo "$((RB_SUBID_BASE + ($1 - 1) * RB_SUBID_COUNT))"; }

# box_installed: a box counts as installed once its controller unit is in
# place; that is the first moment slots and jobs can be running.
box_installed() { [[ -f $(rb_path "$RB_UNIT_DIR/runnerbox-controller.service") ]]; }

# lock_box: take the lock and hold it until this shell ends, so never call it
# through run_step, whose subshell would let it go.
lock_box() {
	local file fd
	file=$(rb_path "$RB_LOCK_FILE")
	# Whoever started this run may hold the lock and hand it down, as an open file
	# (controller/runnerbox/admin_service.py). Taking it again there is no wait.
	if [[ -n ${RB_LOCK_FD:-} ]]; then
		[[ $RB_LOCK_FD =~ ^[0-9]+$ && /proc/self/fd/$RB_LOCK_FD -ef $file ]] &&
			flock -n "$RB_LOCK_FD" && return 0
		warn "RB_LOCK_FD does not hold the lock $RB_LOCK_FILE; nothing was changed"
		return 1
	fi
	mkdir -p -- "$(dirname -- "$file")" || return 1
	# Root's alone: whoever can open the file can hold the lock.
	(umask 077 && : >>"$file") || return 1
	exec {fd}>>"$file" || return 1
	flock -n "$fd" && return 0
	warn "another install.sh or runner-upgrade is running on this box (lock $RB_LOCK_FILE)"
	warn "  nothing was changed; run the installer again when it has finished"
	return 1
}

# --- Running steps ------------------------------------------------------------

_step_error() {
	local rc=$1 depth=$2 base=$3 command=$4
	# At the base depth it is the step's own return code; deeper, a command
	# inside the step failed, whatever its code.
	((depth <= base)) && exit "$rc"
	warn "failed: $command (exit $rc)"
	exit 1
}

# run_step <function>: run it in a subshell that stops at the first failing
# command; leave its code in STEP_RC. Call it as a plain command: bash
# switches errexit off inside `run_step x || ...` and `if run_step x`.
run_step() {
	local saved base=${#FUNCNAME[@]}
	saved=$(trap -p ERR)
	trap - ERR
	set +e
	(
		set -eE
		trap '_step_error "$?" "${#FUNCNAME[@]}" '"$base"' "$BASH_COMMAND"' ERR
		RB_CHANGED=0
		"$1"
	)
	STEP_RC=$?
	set -e
	eval "$saved"
}

# log_step <name> <code>: the one "[step]" line; returns 1 on a failure code.
log_step() {
	case $2 in
	0) echo "[step] $1 ok" ;;
	10)
		if dry_run; then
			echo "[step] $1 planned"
		else
			echo "[step] $1 changed"
		fi
		;;
	20) echo "[step] $1 skipped (not implemented)" ;;
	*)
		echo "[step] $1 fail (exit $2)" >&2
		return 1
		;;
	esac
}

# --- Changing the box ---------------------------------------------------------
#
# ensure_dir and put_file work by name, as root. Give them only paths whose
# parent directories no other user can write in: whoever can would swap the
# name for a link, and root would write to the link's target or give it away.

# run <command...>: a change to the box; only printed in a dry run.
run() {
	RB_CHANGED=1
	if dry_run; then
		say "would run: $*"
		return 0
	fi
	"$@"
}

# mode_owner <file>: for example "640 root:runnerbox".
mode_owner() { stat -c '%a %U:%G' -- "$1"; }

# ensure_dir <path> <mode> <owner:group>
ensure_dir() {
	local dir
	dir=$(rb_path "$1")
	if [[ -L $dir ]]; then
		warn "$1 is a symbolic link; expected a directory"
		return 1
	fi
	[[ -d $dir && $(mode_owner "$dir") == "$2 $3" ]] && return 0
	RB_CHANGED=1
	if dry_run; then
		say "would create directory $1 ($3 $2)"
		return 0
	fi
	mkdir -p -- "$dir"
	# chown first: it clears a setgid bit.
	chown "$3" "$dir"
	chmod "$2" "$dir"
	say "directory $1 ($3 $2)"
}

# put_file <source> <path> <mode> <owner:group>: install the source's content
# at the path through a temporary file and a rename, only when it differs.
put_file() {
	local dest tmp
	dest=$(rb_path "$2")
	if [[ -f $dest && ! -L $dest ]] && cmp -s -- "$1" "$dest" &&
		[[ $(mode_owner "$dest") == "$3 $4" ]]; then
		return 0
	fi
	RB_CHANGED=1
	if dry_run; then
		say "would write $2 ($4 $3)"
		return 0
	fi
	mkdir -p -- "$(dirname -- "$dest")"
	tmp=$(mktemp -- "$dest.XXXXXX")
	cat -- "$1" >"$tmp"
	chown "$4" "$tmp"
	chmod "$3" "$tmp"
	mv -f -T -- "$tmp" "$dest"
	say "wrote $2 ($4 $3)"
}

# ensure_line <path> <line>: append the line to a system file when missing.
ensure_line() {
	local file attributes="644 root:root"
	file=$(rb_path "$1")
	if dry_run && [[ -e $file && ! -r $file ]]; then
		say "would check $1 for $2 (not readable without root)"
		return 0
	fi
	if [[ -f $file ]]; then
		grep -qxF -- "$2" "$file" && return 0
		attributes=$(mode_owner "$file")
	fi
	{
		if [[ -f $file ]]; then awk 1 "$file"; fi
		printf '%s\n' "$2"
	} >"$RB_TMP/line"
	put_file "$RB_TMP/line" "$1" "${attributes% *}" "${attributes#* }"
}

# --- Config values ------------------------------------------------------------

_config_bad() {
	echo "config error: $1: $2" >&2
	RB_CONFIG_BAD=1
}

is_ipv4() {
	local octet='(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])'
	[[ $1 =~ ^$octet\.$octet\.$octet\.$octet$ ]]
}

is_port() { [[ $1 =~ ^[1-9][0-9]{0,4}$ ]] && (($1 <= 65535)); }

is_ipv4_range() { # an address, with or without a prefix length
	is_ipv4 "${1%%/*}" && [[ $1 != */* || ${1#*/} =~ ^(3[0-2]|[12]?[0-9])$ ]]
}

# admin_keys_file: where this run reads the admin's public keys: the configured
# file, or the installed copy once that file is gone (the first install deletes
# a login account's own key file, and /run is empty after a reboot).
admin_keys_file() {
	local configured
	configured=$(config_get ADMIN_SSH_KEYS_FILE)
	if [[ ! -e $(rb_path "$configured") && -f $(rb_path "$RB_ADMIN_KEYS_FILE") ]]; then
		echo "$RB_ADMIN_KEYS_FILE"
	else
		echo "$configured"
	fi
}

# slot_runtime_max: the outer time limit of a slot, in seconds, from the
# configured timeouts. run-slot reads the timeouts, so it also judges them: it
# prints a config error and fails on a bad one. It is found from this file, not
# from HERE: the provisioners source this file too, from their own folders.
slot_runtime_max() {
	IDLE_TIMEOUT=$(config_get IDLE_TIMEOUT) JOB_TIMEOUT_HOURS=$(config_get JOB_TIMEOUT_HOURS) \
		bash "$(dirname "${BASH_SOURCE[0]}")/../libexec/run-slot" --print-runtime-max
}

# _check_network: the values the firewall and node_exporter are built from.
_check_network() {
	local key value item listen
	local -a items
	value=$(config_get TRUSTED_SSH_CIDR)
	if [[ -z $value ]]; then
		_config_bad TRUSTED_SSH_CIDR "is required: nothing else may reach the box"
	fi
	for key in TRUSTED_SSH_CIDR METRICS_CIDR; do
		value=$(config_get "$key")
		[[ -n $value ]] || continue
		if [[ ,$value, == *,,* ]]; then
			_config_bad "$key" "has an empty list item"
			continue
		fi
		IFS=, read -r -a items <<<"$value"
		for item in "${items[@]}"; do
			is_ipv4_range "$item" || _config_bad "$key" "$item is not an IPv4 address or CIDR"
		done
	done
	value=$(config_get ROUTER_WAN_IP)
	[[ -z $value ]] || is_ipv4 "$value" || _config_bad ROUTER_WAN_IP "is not an IPv4 address"

	listen=$(config_get METRICS_LISTEN)
	[[ -n $listen ]] || return 0
	if ! is_ipv4 "${listen%:*}" || ! is_port "${listen##*:}"; then
		_config_bad METRICS_LISTEN "must be <IPv4 address>:<port>, or empty"
	elif [[ $(config_get NODE_EXPORTER) == yes && ${listen##*:} == "$RB_NODE_EXPORTER_PORT" ]]; then
		_config_bad METRICS_LISTEN "uses port $RB_NODE_EXPORTER_PORT, which is node_exporter's; pick another"
	fi
}

# config_check: the values the installer itself relies on. Prints every
# problem and returns 2 when there is one.
config_check() {
	local key value number='^[1-9][0-9]{0,3}$'
	RB_CONFIG_BAD=0
	for key in GITHUB_APP_ID GITHUB_OWNER SLOT_MEMORY_MAX HEARTBEAT_URL; do
		[[ -n $(config_get "$key") ]] || _config_bad "$key" "is required"
	done
	for key in SLOTS SLOTS_MAX SLOT_DISK_GB; do
		[[ $(config_get "$key") =~ $number ]] ||
			_config_bad "$key" "must be a whole number from 1 to 9999"
	done
	if [[ $RB_CONFIG_BAD == 0 ]] && (($(config_get SLOTS) > $(config_get SLOTS_MAX))); then
		_config_bad SLOTS "is above SLOTS_MAX; size the box for more slots first (provisioner)"
	fi
	# systemd ignores a cap it cannot read, so it is checked here.
	[[ $(config_get SLOT_MEMORY_MAX) =~ ^([1-9][0-9]*[KMGT])?$ ]] ||
		_config_bad SLOT_MEMORY_MAX "must be a size with a unit, such as 2G or 1536M"
	slot_runtime_max >/dev/null || RB_CONFIG_BAD=1
	_check_network
	[[ $(config_get DRAIN_WAIT_MINUTES) =~ ^[0-9]{0,4}$ ]] ||
		_config_bad DRAIN_WAIT_MINUTES "must be a whole number of minutes"
	for key in SLOT_DISK_SHARED NODE_EXPORTER; do
		value=$(config_get "$key")
		[[ $value =~ ^(yes|no)?$ ]] || _config_bad "$key" "must be yes or no"
	done
	for key in GITHUB_APP_KEY_FILE ADMIN_SSH_KEYS_FILE; do
		value=$(config_get "$key")
		[[ $value == /* && $value != *..* ]] || _config_bad "$key" "must be an absolute path"
	done
	value=$(config_get PROBE_TRUSTED_TARGET)
	if [[ $value != *:* ]] || ! is_ipv4 "${value%:*}" || ! is_port "${value##*:}"; then
		_config_bad PROBE_TRUSTED_TARGET "is required, as <IPv4 address>:<port>"
	fi
	value=$(config_get ADMIN_USER)
	if [[ ! $value =~ ^[a-z_][a-z0-9_-]{0,30}$ ]]; then
		_config_bad ADMIN_USER "must be a login name (lowercase letters, digits, - and _)"
	elif [[ $value == root || $value == "$RB_USER" || $value =~ ^rbslot[0-9]+$ ]]; then
		_config_bad ADMIN_USER "cannot be $value"
	fi
	((RB_CONFIG_BAD == 0)) || return 2
}
