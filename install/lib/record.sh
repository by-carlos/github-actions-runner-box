# shellcheck shell=bash
# What the box records about its own version and its updates, in
# /var/lib/runnerbox-update (root writes, the admin group reads):
#   version   the installed release, written last, once doctor has passed
#   marker    an upgrade began to replace files and has not ended well: while it
#             is there the controller hands out no job. On disk, so it outlives a
#             reboot, unlike the drain flag.
#   last      how the last upgrade ended
# controller/runnerbox/update_state.py reads all three. Every write is synced:
# after a power cut the marker must not be younger than what it warns about.
#
#   mark_upgrading   the last act of step_upgrade_begin
#   mark_failed      install.sh, on any way out of an upgrade that is not success
#   step_record      the last step: replaces the updater, then records the version
#
# Step contract: install/lib/common.sh.

RB_VERSION_FORM='^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$'

# read_version <file> <otherwise>
read_version() {
	local version=""
	if [[ -r $1 ]]; then read -r version <"$1" || true; fi
	if [[ $version =~ $RB_VERSION_FORM ]]; then echo "$version"; else echo "$2"; fi
}

# tools/dist.py puts the file in the tarball; a checkout has none.
release_version() { read_version "$HERE/../VERSION" unreleased; }
recorded_version() { read_version "$(rb_path "$RB_UPDATE_DIR/version")" unknown; }

# keep_record <name> <line...>
keep_record() {
	local file tmp
	file=$(rb_path "$RB_UPDATE_DIR/$1")
	rm -f -- "$file".?????? # left by a killed run
	tmp=$(mktemp -- "$file.XXXXXX")
	printf '%s\n' "${@:2}" >"$tmp"
	chmod 644 "$tmp"
	sync -- "$tmp"
	mv -f -T -- "$tmp" "$file"
	sync -- "$(dirname -- "$file")"
	mark_changed
}

# upgrade_lines: FROM, TO and STARTED of this run: its marker's, when it has got
# as far as writing one.
upgrade_lines() {
	if [[ -e $RB_TMP/marked ]]; then
		grep -E '^(FROM|TO|STARTED)=' "$(rb_path "$RB_UPDATE_DIR/marker")"
	else
		printf '%s\n' "FROM=$(recorded_version)" "TO=$(release_version)" "STARTED=$(date +%s)"
	fi
}

ensure_update_dir() { ensure_dir "$RB_UPDATE_DIR" 750 "root:$RB_ADMIN_GROUP"; }

mark_upgrading() {
	local -a lines
	ensure_update_dir
	mapfile -t lines < <(upgrade_lines)
	if dry_run; then
		say "would mark the upgrade as under way in $RB_UPDATE_DIR"
		return 0
	fi
	keep_record marker STATE=upgrading "${lines[@]}"
	: >"$RB_TMP/marked"
}

# mark_failed: RB_FAILED_AT names the step. Without a marker of this run nothing
# was replaced, so an earlier run's marker, or none, stays as it is.
mark_failed() {
	local result=not-started
	local -a lines
	ensure_update_dir
	mapfile -t lines < <(upgrade_lines)
	if [[ -e $RB_TMP/marked ]]; then
		result=failed
		keep_record marker STATE=failed "${lines[@]}" "STEP=$RB_FAILED_AT"
		warn "the upgrade failed at $RB_FAILED_AT: this box takes no job until an upgrade succeeds"
		warn "  fix: ask for the same version again (docs/operations.md#upgrade-failed)"
	fi
	keep_record last "RESULT=$result" "${lines[@]}" "ENDED=$(date +%s)" "STEP=$RB_FAILED_AT"
	return "$(step_result)"
}

step_record() {
	local marker
	local -a lines
	marker=$(rb_path "$RB_UPDATE_DIR/marker")
	ensure_update_dir
	# Last of all files, so that a failed upgrade leaves the updater that began it.
	put_file "$HERE/updater/update-box" "$RB_UPDATER" 755 root:root
	if dry_run; then
		mark_changed
		say "would record version $(release_version) in $RB_UPDATE_DIR"
		return "$(step_result)"
	fi
	mapfile -t lines < <(upgrade_lines)
	sync # everything the marker stood for
	keep_record version "$(release_version)"
	if [[ $UPGRADE == 1 ]]; then
		keep_record last RESULT=done "${lines[@]}" "ENDED=$(date +%s)"
	fi
	rm -f -- "$marker"
	sync -- "$(dirname -- "$marker")"
	say "this box now has version $(recorded_version)"
	return "$(step_result)"
}
