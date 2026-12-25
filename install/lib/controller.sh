# shellcheck shell=bash
# Controller: the Python package and its command, the slot scripts, the box
# config, the App key and the runtime directories (design D10 step 5, D3, D4).
# Step contract: install/lib/common.sh.

# check_controller_config: load the config the way the new controller will, so
# that a value only it reads stops the installer before anything is replaced.
# Returns 2 on a bad one. Skipped when there is no Python 3.11 to ask; the
# preflight refuses any box but one that has it.
check_controller_config() {
	python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null || return 0
	python3 -I -B - "$HERE/../controller" "$CONFIG_FILE" <<-'EOF' || return 2
		import sys

		sys.path.insert(0, sys.argv[1])
		from runnerbox import config
		from runnerbox.daemon import Settings

		try:
		    values = config.load(sys.argv[2])
		    Settings.from_config(values)
		    config.get_list(values, "REPO_ALLOWLIST")
		except config.ConfigError as err:
		    sys.exit(f"config error: {err.detail}")
	EOF
}

install_package() {
	local source=$HERE/../controller/runnerbox dest new old
	dest=$(rb_path "$RB_CONTROLLER_DIR")
	if [[ -d $dest/runnerbox ]] &&
		diff -r -q -x __pycache__ -- "$source" "$dest/runnerbox" >/dev/null; then
		return 0
	fi
	RB_CHANGED=1
	if dry_run; then
		say "would install the controller package in $RB_CONTROLLER_DIR"
		return 0
	fi
	new=$dest.new old=$dest.old
	rm -rf -- "$new" "$old"
	mkdir -p -- "$new/runnerbox"
	tar -C "$source" --exclude=__pycache__ -cf - . | tar -C "$new/runnerbox" --no-same-owner -xf -
	chmod -R u=rwX,go=rX "$new"
	[[ ! -d $dest ]] || mv -T -- "$dest" "$old"
	mv -T -- "$new" "$dest"
	rm -rf -- "$old"
	say "installed the controller package in $RB_CONTROLLER_DIR"
}

# The command finds its package relative to itself and runs isolated (-I), so
# neither the caller's directory nor PYTHONPATH can put other code in front.
install_command() {
	cat >"$RB_TMP/runnerbox" <<-'EOF'
		#!/usr/bin/python3 -IB
		"""The runner box command; the package is in /opt/runnerbox/controller."""
		import sys
		from pathlib import Path

		sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "opt/runnerbox/controller"))
		from runnerbox.cli import main

		sys.exit(main())
	EOF
	put_file "$RB_TMP/runnerbox" "$RB_COMMAND" 755 root:root
}

# The installed config names the installed key and admin keys: the files they
# were taken from may be gone by the next run.
install_config() {
	awk -v key="$RB_KEY_FILE" -v admin="$RB_ADMIN_KEYS_FILE" '
		/^GITHUB_APP_KEY_FILE=/ { print "GITHUB_APP_KEY_FILE=" key; next }
		/^ADMIN_SSH_KEYS_FILE=/ { print "ADMIN_SSH_KEYS_FILE=" admin; next }
		{ print }' \
		"$CONFIG_FILE" >"$RB_TMP/box.env"
	put_file "$RB_TMP/box.env" "$RB_CONFIG_FILE" 640 "root:$RB_USER"
}

# Nothing here prints the key or passes it as an argument.
install_key() {
	local configured staged installed found
	configured=$(config_get GITHUB_APP_KEY_FILE)
	staged=$(rb_path "$configured")
	installed=$(rb_path "$RB_KEY_FILE")
	found=$(check_key)
	if [[ -n $found ]]; then
		dry_run && return 0 # preflight already printed it
		warn "${found%%|*}"
		warn "  fix: ${found#*|}"
		return 1
	fi
	if [[ $configured == "$RB_KEY_FILE" || ! -e $staged ]]; then
		if [[ $(mode_owner "$installed") != "400 $RB_USER:$RB_USER" ]]; then
			run chown "$RB_USER:$RB_USER" "$installed"
			run chmod 400 "$installed"
		fi
		return 0
	fi
	put_file "$staged" "$RB_KEY_FILE" 400 "$RB_USER:$RB_USER"
	# Belt and braces: the control is that the copy was never on a disk.
	run shred -u -- "$staged"
}

# Runtime directories, made again at every boot (design D4, plan D-29).
install_runtime_dirs() {
	local slots slot user before=$RB_CHANGED
	slots=$(config_get SLOTS)
	{
		echo "# Runner box runtime directories, written by the installer."
		echo "d $RB_RUN 1775 root $RB_USER"
		echo "d $RB_RUN/state 0755 root root"
		echo "d $RB_RUN/drop 0755 root root"
		echo "d $RB_RUN/xdg 0711 root root"
		for ((slot = 1; slot <= slots; slot++)); do
			user=$(slot_user "$slot")
			echo "d $RB_RUN/state/$slot 0750 root $RB_USER"
			# setgid: the jit file the controller writes gets the slot's group.
			echo "d $RB_RUN/drop/$slot 2750 $RB_USER $user"
			echo "d $RB_RUN/xdg/$slot 0700 $user $user"
		done
		# Every boot starts with the outside-layer flag set, before the controller
		# starts; only a clean root probe run removes it. The "!" keeps the
		# --create below, on a running box, from setting it.
		echo "f! $RB_RUN/outside-layer-open 0644 root root - set at boot: no clean root probe run yet"
	} >"$RB_TMP/tmpfiles.conf"
	RB_CHANGED=0
	put_file "$RB_TMP/tmpfiles.conf" /etc/tmpfiles.d/runnerbox.conf 644 root:root
	if [[ $RB_CHANGED == 1 || ! -d $(rb_path "$RB_RUN/drop/$slots") ]]; then
		run systemd-tmpfiles --create /etc/tmpfiles.d/runnerbox.conf
	fi
	((before == 0)) || RB_CHANGED=1
}

step_controller() {
	local script
	ensure_dir "$RB_ETC" 750 "root:$RB_USER"
	ensure_dir "$RB_OPT" 755 root:root
	ensure_dir "$RB_LIBEXEC_DIR" 755 root:root
	ensure_update_dir
	install_package
	install_command
	for script in "$HERE"/libexec/*; do
		put_file "$script" "$RB_LIBEXEC_DIR/$(basename "$script")" 755 root:root
	done
	put_file "$RB_TMP/admin-keys" "$RB_ADMIN_KEYS_FILE" 644 root:root # preflight's copy
	install_config
	install_key
	install_runtime_dirs
	return "$(step_result)"
}
