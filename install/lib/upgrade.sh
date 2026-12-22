# shellcheck shell=bash
# Upgrade hooks (design D10 "Upgrade", D4 "Drain"). On a box that already runs,
# install.sh calls
#   step_upgrade_begin    before any file is replaced: set the drain flag, so
#                         the controller hands out no more jobs, and wait until
#                         no slot holds a JIT file (at most DRAIN_WAIT_MINUTES)
#   step_upgrade_finish   once the new files are in place and the other units
#                         restarted: restart slot by slot, remove the slots
#                         above SLOTS, then end the drain
#   step_upgrade_abort    on any other way out after begin: end the drain
# A rollback is the older release's installer taking the same path.
#
# A running job is never cut off: when the wait runs out, the upgrade fails
# with nothing replaced. Step contract: install/lib/common.sh.

RB_DRAIN_FLAG=$RB_RUN/drain
RB_DRAIN_POLL=2 # seconds

# drain_on: through a rename, because the controller's user can write in the
# directory: a link planted under the flag's name is replaced, never followed.
drain_on() {
	local flag tmp
	flag=$(rb_path "$RB_DRAIN_FLAG")
	mark_changed
	if dry_run; then
		say "would set the drain flag $RB_DRAIN_FLAG"
		return 0
	fi
	[[ ! -e $flag ]] || say "the box was already draining; the drain ends with this upgrade"
	tmp=$(mktemp -- "$flag.XXXXXX")
	chmod 644 "$tmp"
	mv -f -T -- "$tmp" "$flag"
	say "drain on: no new jobs"
}

drain_off() {
	local flag
	flag=$(rb_path "$RB_DRAIN_FLAG")
	if dry_run; then
		say "would remove the drain flag $RB_DRAIN_FLAG"
		return 0
	fi
	[[ -e $flag || -L $flag ]] || return 0
	mark_changed
	rm -f -- "$flag"
	say "drain off"
}

# busy_slots: every slot that holds a JIT file, those above SLOTS included.
busy_slots() {
	local jit
	for jit in "$(rb_path "$RB_RUN/drop")"/*/jit; do
		[[ -e $jit ]] || continue
		jit=${jit%/jit}
		echo "${jit##*/}"
	done
}

wait_until_idle() { # <minutes>
	local start=$SECONDS told="" busy
	if dry_run; then
		say "would wait up to $1 min for running jobs"
		return 0
	fi
	while busy=$(busy_slots) && [[ -n $busy ]]; do
		busy=${busy//$'\n'/, }
		if ((SECONDS - start >= $1 * 60)); then
			warn "still busy after $1 min: slot $busy; nothing was replaced"
			warn "  fix: run the installer again later, or raise DRAIN_WAIT_MINUTES"
			return 1
		fi
		[[ $busy == "$told" ]] || say "waiting for slot $busy"
		told=$busy
		sleep "$RB_DRAIN_POLL"
	done
	say "every slot is idle"
}

step_upgrade_begin() {
	local minutes
	minutes=$(config_get DRAIN_WAIT_MINUTES)
	minutes=${minutes:-30}
	if [[ ! $minutes =~ ^[0-9]{1,4}$ ]]; then
		warn "DRAIN_WAIT_MINUTES must be a whole number of minutes"
		return 1
	fi
	drain_on
	# The controller may be in the middle of a poll that began before the flag.
	# A restart waits for that poll to end, so any JIT file it handed out is
	# there to be seen, and every later poll sees the flag.
	run systemctl try-restart runnerbox-controller.service ||
		warn "the controller did not restart; it hands out nothing while it is down"
	wait_until_idle "$((10#$minutes))"
	return "$(step_result)"
}

restart_slot() { # <slot>
	local unit=$RB_SLOT_UNIT@$1.service
	# Returns once the slot's reset has passed or failed.
	if run systemctl restart "$unit"; then return 0; fi
	if [[ -e $(rb_path "$RB_RUN/state/$1/quarantined") ]]; then
		warn "slot $1 is quarantined and stays out of service; see: journalctl -u $unit"
		return 0
	fi
	warn "slot $1 did not come back; see: journalctl -u $unit"
	return 1
}

# surplus_slots: slots that have a user on this box but are above SLOTS.
surplus_slots() {
	awk -F: -v slots="$(config_get SLOTS)" '
		$1 ~ /^rbslot[1-9][0-9]*$/ && substr($1, 7) + 0 > slots + 0 { print substr($1, 7) }
	' "$(rb_path /etc/passwd)" | sort -n
}

remove_slot() { # <slot>
	local user ids dir
	user=$(slot_user "$1")
	run systemctl disable --now "$RB_SLOT_UNIT@$1.service"
	for ids in subuid subgid; do
		awk -F: -v user="$user" '$1 != user' "$(rb_path "/etc/$ids")" >"$RB_TMP/$ids.kept"
		put_file "$RB_TMP/$ids.kept" "/etc/$ids" 644 root:root
	done
	run userdel "$user"
	# userdel takes the group along unless login.defs says otherwise.
	if ! dry_run && [[ -n $(account group "$user") ]]; then run groupdel "$user"; fi
	for dir in "$RB_SLOTS_DIR" "$RB_RUN/state" "$RB_RUN/drop" "$RB_RUN/xdg"; do
		run rm -rf --one-file-system -- "$(rb_path "$dir/$1")"
	done
	say "slot $1 is above SLOTS: removed"
}

step_upgrade_finish() {
	local slot surplus
	for ((slot = 1; slot <= $(config_get SLOTS); slot++)); do
		restart_slot "$slot"
	done
	surplus=$(surplus_slots)
	for slot in $surplus; do
		remove_slot "$slot"
	done
	drain_off
	return "$(step_result)"
}

# Safe at any point after begin was called, and safe to repeat.
step_upgrade_abort() {
	drain_off
	return "$(step_result)"
}
