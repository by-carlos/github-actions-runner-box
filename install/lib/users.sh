# shellcheck shell=bash
# Users and ids: the controller user, one system user per slot with its
# subordinate id range, slot homes and disk caps, and the admin account
# (design D10 step 3, D6 and D14). Step contract: install/lib/common.sh.
#
# The box has local accounts only, so users are looked up in /etc/passwd and
# /etc/group directly.

# Groups that amount to root; the admin user is in none of them (design D14).
RB_ROOT_GROUPS=(root sudo admin wheel docker lxd disk)

# account <passwd|group> <name>: print the entry; empty when there is none.
account() { awk -F: -v name="$2" '$1 == name' "$(rb_path "/etc/$1")"; }

in_group() { # <user> <group>
	[[ ,$(account group "$2" | cut -d: -f4), == *,"$1",* ]]
}

# check_id_ranges <subordinate id file> <passwd or group file>: every range is
# well formed, overlaps no other range and holds no real id.
check_id_ranges() {
	awk -F: '
		kind == "ranges" && /^[ \t]*(#|$)/ { next }
		kind == "ranges" {
			if ($2 !~ /^[0-9]+$/ || $3 !~ /^[1-9][0-9]*$/) {
				print "  malformed subordinate range: " $0; bad = 1; next
			}
			n++; line[n] = $0; low[n] = $2 + 0; high[n] = $2 + $3 - 1
		}
		kind == "ids" { id = $3 + 0
			for (i = 1; i <= n; i++) if (id >= low[i] && id <= high[i]) {
				print "  subordinate range " line[i] " holds the real id " $3 " of " $1; bad = 1
			}
		}
		END {
			for (i = 1; i <= n; i++) for (j = i + 1; j <= n; j++)
				if (low[i] <= high[j] && low[j] <= high[i]) {
					print "  subordinate ranges overlap: " line[i] " and " line[j]; bad = 1
				}
			exit bad
		}' kind=ranges "$1" kind=ids "$2" >&2
}

# plan_ranges <subuid|subgid> <passwd|group>: write the file as it should be to
# $RB_TMP/<subuid|subgid>, and refuse it when the check above fails.
plan_ranges() {
	local current planned=$RB_TMP/$1 slot user want have
	current=$(rb_path "/etc/$1")
	: >"$planned"
	[[ ! -f $current ]] || awk 1 "$current" >"$planned"
	for ((slot = 1; slot <= $(config_get SLOTS); slot++)); do
		user=$(slot_user "$slot")
		want=$user:$(subid_start "$slot"):$RB_SUBID_COUNT
		have=$(awk -F: -v user="$user" '$1 == user' "$planned")
		if [[ -z $have ]]; then
			echo "$want" >>"$planned"
		elif [[ $have != "$want" ]]; then
			warn "/etc/$1 already gives $user another range: ${have//$'\n'/, } (expected $want)"
			return 1
		fi
	done
	if ! check_id_ranges "$planned" "$(rb_path "/etc/$2")"; then
		warn "refused: /etc/$1 would not keep the slots apart; remove the conflicting entry"
		return 1
	fi
}

ensure_system_user() { # <name> <home>
	local entry
	entry=$(account passwd "$1")
	if [[ -z $entry ]]; then
		run useradd --system --user-group --home-dir "$2" --no-create-home \
			--shell /usr/sbin/nologin "$1"
	elif [[ ${entry##*:} != /usr/sbin/nologin ]]; then
		run usermod --shell /usr/sbin/nologin "$1"
	fi
}

ensure_member() { # <user> <group>
	in_group "$1" "$2" || run usermod --append --groups "$2" "$1"
}

# slot_disk_cap <slot>: the XFS project quota of design D6, project 1000 + N.
# The project's limit outlives the slot home; the slot's reset, which recreates
# the home, has to mark the new one with the project again.
slot_disk_cap() {
	local home=$RB_SLOTS_DIR/$1 project=$((1000 + $1)) gb target="" fstype="" options="" have
	gb=$(config_get SLOT_DISK_GB)
	if dry_run; then
		say "would check the disk cap of slot $1 (${gb} GB, XFS project $project)"
		return 0
	fi
	read -r target fstype options < <(findmnt -n -o TARGET,FSTYPE,OPTIONS -T "$(rb_path "$home")") || true
	if [[ $fstype != xfs || $options != *prjquota* ]]; then
		warn "slot $1 has no disk cap: $RB_SLOTS_DIR is not on XFS with prjquota"
		return 0
	fi
	have=$(xfs_quota -x -c 'report -p -n -N -b' "$target" | awk -v id="#$project" '$1 == id { print $4 }')
	[[ $have == "$((gb * 1024 * 1024))" ]] && return 0
	run xfs_quota -x -c "project -s -p $(rb_path "$home") $project" \
		-c "limit -p bhard=${gb}g $project" "$target"
	say "slot $1 disk cap ${gb} GB"
}

# No scheduled work and no user manager for the box's own accounts.
restrict_user() { # <user>
	ensure_line /etc/cron.deny "$1"
	ensure_line /etc/at.deny "$1"
	if [[ -e $(rb_path "/var/lib/systemd/linger/$1") ]]; then
		run rm -f -- "$(rb_path "/var/lib/systemd/linger/$1")"
	fi
}

ensure_admin() {
	local user entry home group root_group keys
	user=$(config_get ADMIN_USER)
	keys=$(rb_path "$(config_get ADMIN_SSH_KEYS_FILE)")
	if [[ -z $(account passwd "$user") ]]; then
		# '*' is "no password", unlike '!', which sshd may treat as locked.
		run useradd --create-home --user-group --shell /bin/bash --password '*' "$user"
	fi
	ensure_member "$user" "$RB_ADMIN_GROUP"
	ensure_member "$user" systemd-journal
	for root_group in "${RB_ROOT_GROUPS[@]}"; do
		if in_group "$user" "$root_group"; then
			run gpasswd --delete "$user" "$root_group"
		fi
	done

	entry=$(account passwd "$user")
	if [[ -z $entry ]]; then # only in a dry run
		say "would install the authorized keys of $user"
		return 0
	fi
	home=$(cut -d: -f6 <<<"$entry")
	group=$(awk -F: -v gid="$(cut -d: -f4 <<<"$entry")" '$3 == gid { print $1 }' "$(rb_path /etc/group)")
	ensure_dir "$home/.ssh" 700 "$user:$group"
	put_file "$keys" "$home/.ssh/authorized_keys" 600 "$user:$group"
}

step_users() {
	local slot user
	# Checked before any account is made, and again once they have their ids.
	plan_ranges subuid passwd
	plan_ranges subgid group

	if [[ -z $(account group "$RB_ADMIN_GROUP") ]]; then
		run groupadd --system "$RB_ADMIN_GROUP"
	fi
	ensure_system_user "$RB_USER" "$RB_VAR"
	# So the controller can hand its status file to the admin group (D14).
	ensure_member "$RB_USER" "$RB_ADMIN_GROUP"
	restrict_user "$RB_USER"
	for ((slot = 1; slot <= $(config_get SLOTS); slot++)); do
		ensure_system_user "$(slot_user "$slot")" "$RB_SLOTS_DIR/$slot"
		restrict_user "$(slot_user "$slot")"
	done
	ensure_admin

	plan_ranges subuid passwd
	plan_ranges subgid group
	put_file "$RB_TMP/subuid" /etc/subuid 644 root:root
	put_file "$RB_TMP/subgid" /etc/subgid 644 root:root

	ensure_dir "$RB_VAR" 750 "$RB_USER:$RB_USER"
	ensure_dir "$(dirname "$RB_SLOTS_DIR")" 755 root:root
	ensure_dir "$RB_SLOTS_DIR" 711 root:root
	for ((slot = 1; slot <= $(config_get SLOTS); slot++)); do
		user=$(slot_user "$slot")
		ensure_dir "$RB_SLOTS_DIR/$slot" 700 "$user:$user"
		slot_disk_cap "$slot"
	done
	return "$(step_result)"
}
