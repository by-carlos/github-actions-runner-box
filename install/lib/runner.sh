# shellcheck shell=bash
# Runner: download the pinned actions/runner, verify its SHA-256 and unpack it
# read-only (design D5 and D10 step 4). The pins are plan decision D-9: the
# release pin ships with the installer, the box keeps its own copy, and a
# newer box pin (an emergency `runnerbox runner-upgrade`) is never undone.
# Step contract: install/lib/common.sh.

RB_RUNNER_URL=https://github.com/actions/runner/releases/download

# read_pin <file>: set PIN_VERSION and PIN_SHA256, or fail.
read_pin() {
	local line
	PIN_VERSION="" PIN_SHA256=""
	while IFS= read -r line || [[ -n $line ]]; do
		case $line in
		VERSION=*) PIN_VERSION=${line#VERSION=} ;;
		SHA256=*) PIN_SHA256=${line#SHA256=} ;;
		esac
	done <"$1"
	if [[ ! $PIN_VERSION =~ ^[0-9]+\.[0-9]+\.[0-9]+$ || ! $PIN_SHA256 =~ ^[0-9a-f]{64}$ ]]; then
		warn "$1 is not a runner pin (VERSION= and SHA256= lines)"
		return 1
	fi
}

# newer <a> <b>: is version a newer than version b?
newer() {
	[[ $1 != "$2" && $(printf '%s\n' "$1" "$2" | sort -V | tail -n 1) == "$1" ]]
}

unpack_runner() { # <version> <sha256>
	local name=actions-runner-linux-x64-$1.tar.gz trees tarball partial
	trees=$(rb_path "$RB_RUNNER_DIR")
	# A tree gets its final name only once complete, so an existing one is whole.
	[[ -d $trees/$1 ]] && return 0
	if dry_run; then
		run curl "$RB_RUNNER_URL/v$1/$name" "(checked against SHA-256 $2, unpacked to $RB_RUNNER_DIR/$1)"
		return 0
	fi
	mark_changed
	tarball=$RB_TMP/$name
	curl -fsSL --proto '=https' --retry 3 -o "$tarball" "$RB_RUNNER_URL/v$1/$name"
	if ! sha256sum --check --status <<<"$2  $tarball"; then
		warn "$name does not match the pinned SHA-256; nothing was unpacked"
		return 1
	fi
	rm -rf -- "$trees"/.partial.*
	partial=$(mktemp -d -- "$trees/.partial.XXXXXX")
	tar -xzf "$tarball" -C "$partial" --no-same-owner
	chmod -R a-w,a+rX "$partial"
	mv -T -- "$partial" "$trees/$1"
	rm -f -- "$tarball"
	say "runner $1 unpacked, SHA-256 verified"
}

step_runner() {
	local box_pin version sha256 link
	read_pin "$HERE/runner.pin"
	version=$PIN_VERSION sha256=$PIN_SHA256
	box_pin=$(rb_path "$RB_PIN_FILE")
	link=$(rb_path "$RB_RUNNER_DIR/current")

	ensure_dir "$RB_ETC" 750 "root:$RB_USER"
	ensure_dir "$RB_OPT" 755 root:root
	ensure_dir "$RB_RUNNER_DIR" 755 root:root

	if [[ -r $box_pin ]]; then
		read_pin "$box_pin"
		if newer "$PIN_VERSION" "$version"; then
			say "keeping runner $PIN_VERSION from the box pin; this release pins $version"
			version=$PIN_VERSION sha256=$PIN_SHA256
		fi
	fi
	unpack_runner "$version" "$sha256"
	if [[ $(readlink -- "$link" || true) != "$version" ]]; then
		if dry_run; then
			run ln -s "$version" "$RB_RUNNER_DIR/current"
		else
			# A rename switches the link in one move.
			ln -sfn -- "$version" "$link.new"
			run mv -f -T -- "$link.new" "$link"
			say "current runner is $version"
		fi
	fi
	printf 'VERSION=%s\nSHA256=%s\n' "$version" "$sha256" >"$RB_TMP/runner.pin"
	put_file "$RB_TMP/runner.pin" "$RB_PIN_FILE" 644 root:root
	return "$(step_result)"
}
