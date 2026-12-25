# shellcheck shell=bash
# Upgrade hooks (design D10 "Upgrade", D4 "Drain"). On a box that already runs,
# install.sh calls
#   step_upgrade_begin    before any file is replaced: set the drain flag, so
#                         the controller hands out no more jobs, and wait until
#                         every slot is idle (at most DRAIN_WAIT_MINUTES); then
#                         write the upgrade marker (record.sh)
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
# From when on a slot with no job and no marker counts as unusable, in seconds:
# STUCK_AFTER in controller/runnerbox/slots.py. A reset is killed after 5 min
# (TimeoutStartSec= in the slot unit), so no single one takes this long.
RB_UNUSABLE_AFTER=600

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

# slot_state <slot>: "job" while it holds a JIT file, "reset" while it has neither
# that nor a marker of a finished reset, else "idle". A reset removes `ready`
# first and the JIT file later, and goes on for seconds after that; so the JIT
# file is looked at first, and a marker seen after it belongs to a reset that is
# over. Until then nothing may touch the slot: the reset would take what it
# finds for something that survived, and quarantine the slot.
slot_state() {
	local state
	state=$(rb_path "$RB_RUN/state/$1")
	if [[ -e $(rb_path "$RB_RUN/drop/$1/jit") ]]; then
		echo job
	elif [[ -e $state/ready || -e $state/quarantined ]]; then
		echo idle
	else
		echo reset
	fi
}

# wait_until_idle <minutes>: for every slot on the box, those above SLOTS
# included. A slot that holds no job and does not get ready is not waited for
# beyond RB_UNUSABLE_AFTER: this upgrade may be what repairs it.
wait_until_idle() {
	local start=$SECONDS told="" busy unusable drop slot
	local -A reset_since=()
	if dry_run; then
		say "would wait up to $1 min for running jobs"
		return 0
	fi
	while :; do
		busy="" unusable=""
		for drop in "$(rb_path "$RB_RUN/drop")"/*/; do
			[[ -d $drop ]] || continue
			slot=$(basename "$drop")
			case $(slot_state "$slot") in
			idle)
				unset "reset_since[$slot]"
				continue
				;;
			job) unset "reset_since[$slot]" ;;
			reset)
				reset_since[$slot]=${reset_since[$slot]:-$SECONDS}
				if ((SECONDS - reset_since[$slot] >= RB_UNUSABLE_AFTER)); then
					unusable+=${unusable:+, }$slot
					continue
				fi
				;;
			esac
			busy+=${busy:+, }$slot
		done
		[[ -n $busy ]] || break
		if ((SECONDS - start >= $1 * 60)); then
			warn "still busy after $1 min: slot $busy; nothing was replaced"
			warn "  fix: run the installer again later, or raise DRAIN_WAIT_MINUTES"
			return 1
		fi
		[[ $busy == "$told" ]] || say "waiting for slot $busy"
		told=$busy
		sleep "$RB_DRAIN_POLL"
	done
	if [[ -n $unusable ]]; then
		warn "slot $unusable holds no job but is not ready after $((RB_UNUSABLE_AFTER / 60)) min; going on"
	else
		say "every slot is idle"
	fi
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
	# Starts by hand count against the unit's start limit too: clear the count, so
	# that a few installer runs in a row do not leave the controller stopped.
	run systemctl reset-failed "$RB_CONTROLLER_UNIT" 2>/dev/null || true
	# The controller may be in the middle of a poll that began before the flag.
	# A restart waits for that poll to end, so any JIT file it handed out is
	# there to be seen, and every later poll sees the flag.
	run systemctl try-restart "$RB_CONTROLLER_UNIT" ||
		warn "the controller did not restart; it hands out nothing while it is down"
	wait_until_idle "$((10#$minutes))"
	mark_upgrading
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
