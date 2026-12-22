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

# unit_names: the non-template units to enable, one per line.
unit_names() {
	local file
	for file in "$HERE"/systemd/*; do
		[[ $file != *@.* ]] || continue
		if grep -qxF '[Install]' "$file"; then basename "$file"; fi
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
	20) say "doctor skipped (not implemented)" ;;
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
	[[ $RB_CHANGED == "$before" ]] || run systemctl daemon-reload

	mapfile -t units < <(unit_names)
	if [[ -f $HERE/systemd/$RB_SLOT_UNIT@.service ]]; then
		for ((slot = 1; slot <= $(config_get SLOTS); slot++)); do
			slots+=("$RB_SLOT_UNIT@$slot.service")
		done
	else
		say "no slot unit in this release yet: no slot is started"
	fi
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
