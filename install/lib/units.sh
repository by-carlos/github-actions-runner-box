# shellcheck shell=bash
# systemd units: install every file in install/systemd/, enable, start, then
# run `runnerbox doctor` (design D10 step 7). Step contract:
# install/lib/common.sh; returns 4 when doctor fails.
#
# A later stage only adds a unit file. What happens to it follows from the file:
#   runnerbox-slot@.service       one instance per configured slot
#   any other template (x@.y)     installed only
#   a unit with an [Install] section   enabled and started
#   a unit without one            installed only (a timer or a unit starts it)
#
# The slot unit also gets a drop-in with this box's memory cap and timeouts
# (plan D-31): the slot user cannot read the box config, and must not, since
# the config holds the heartbeat URL. The admin's sockets get one with their owner.

# unit_names: the non-template units to enable, one per line.
unit_names() {
	local file
	for file in "$HERE"/systemd/*; do
		[[ $file != *@.* ]] || continue
		if grep -qxF '[Install]' "$file"; then basename "$file"; fi
	done
}

install_slot_drop_in() {
	local runtime_max
	runtime_max=$(slot_runtime_max)
	cat >"$RB_TMP/slot.conf" <<-EOF
		# Written by the installer from $RB_CONFIG_FILE.
		[Service]
		MemoryMax=$(config_get SLOT_MEMORY_MAX)
		RuntimeMaxSec=$runtime_max
		Environment=IDLE_TIMEOUT=$(config_get IDLE_TIMEOUT)
		Environment=JOB_TIMEOUT_HOURS=$(config_get JOB_TIMEOUT_HOURS)
	EOF
	put_file "$RB_TMP/slot.conf" "$RB_UNIT_DIR/$RB_SLOT_UNIT@.service.d/box.conf" 644 root:root
}

# Without it the sockets are root's alone.
install_socket_drop_ins() {
	local socket
	cat >"$RB_TMP/socket.conf" <<-EOF
		# Written by the installer from $RB_CONFIG_FILE.
		[Socket]
		SocketUser=$(config_get ADMIN_USER)
	EOF
	for socket in "$RB_UPDATE_SOCKET" "$RB_ADMIN_SOCKET"; do
		put_file "$RB_TMP/socket.conf" "$RB_UNIT_DIR/$socket.d/box.conf" 644 root:root
	done
}

# start_all: a plain start of everything on a fresh box.
start_all() { # <unit...>
	run systemctl start "$@"
}

# restart_all: the box already runs. The controller and the box's other units
# are restarted here, so they run the new files; the slots belong to the
# upgrade hook, which restarts them one by one and ends the drain.
restart_all() {
	run systemctl reset-failed "$RB_CONTROLLER_UNIT" 2>/dev/null || true
	((${#units[@]} == 0)) || run systemctl restart "${units[@]}"
	run_step step_upgrade_finish
	log_step upgrade_finish "$STEP_RC" || return 1
	if [[ $STEP_RC == 20 ]]; then
		say "no upgrade hook yet: restarting the slots plainly; running jobs are cut off"
		((${#slots[@]} == 0)) || run systemctl restart "${slots[@]}"
	fi
}

run_doctor() {
	local rc=0
	if dry_run; then
		say "would run: runnerbox doctor"
		return 0
	fi
	"$(rb_path "$RB_COMMAND")" doctor || rc=$?
	case $rc in
	0) say "doctor passed" ;;
	*)
		warn "doctor failed (exit $rc): the box is installed but not proven sound"
		DOCTOR_FAILED=1
		;;
	esac
}

step_units() {
	local file slot before
	local -a units slots=()
	DOCTOR_FAILED=0

	before=$RB_CHANGED
	for file in "$HERE"/systemd/*; do
		put_file "$file" "$RB_UNIT_DIR/$(basename "$file")" 644 root:root
	done
	install_slot_drop_in
	install_socket_drop_ins
	[[ $RB_CHANGED == "$before" ]] || run systemctl daemon-reload

	mapfile -t units < <(unit_names)
	for ((slot = 1; slot <= $(config_get SLOTS); slot++)); do
		slots+=("$RB_SLOT_UNIT@$slot.service")
	done
	for file in "${units[@]}" "${slots[@]}"; do
		systemctl is-enabled --quiet "$file" 2>/dev/null || run systemctl enable "$file"
	done

	if [[ $UPGRADE == 1 ]]; then
		restart_all
	else
		start_all "${units[@]}" "${slots[@]}"
	fi
	run_doctor
	[[ $DOCTOR_FAILED == 0 ]] || return 4
	return "$(step_result)"
}
