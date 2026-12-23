# shellcheck shell=bash
# Strict reader for env-style config files (design D4 and D11).
#
# A config file is a list of KEY=VALUE lines. It is never sourced: each line
# is matched against a strict pattern, and anything else is a config error
# naming the file and the line. controller/runnerbox/config.py applies the
# same rules, and tests/config_cases.txt holds the shared table both readers
# are tested against. The rules and their order are documented in that
# Python module; keep the two in step.
#
# Use:
#   source install/lib/config.sh
#   config_load /etc/runnerbox/box.env || exit $?   # returns 2 on a bad file
#   slots=$(config_get SLOTS)
#   mapfile -t repos < <(config_list REPO_ALLOWLIST)

# Design D11's box config keys, then the extra keys of plan decision D-22.
RB_CONFIG_KNOWN_KEYS=(
	GITHUB_APP_ID
	GITHUB_APP_KEY_FILE
	GITHUB_OWNER
	REPO_ALLOWLIST
	RUNNER_LABELS
	SLOTS
	SLOTS_MAX
	MAX_SLOTS_PER_REPO
	SLOT_MEMORY_MAX
	SLOT_DISK_GB
	SLOT_DISK_SHARED
	JOB_TIMEOUT_HOURS
	IDLE_TIMEOUT
	POLL_INTERVAL
	DNS_RESOLVER
	ROUTER_WAN_IP
	TRUSTED_SSH_CIDR
	PROBE_TRUSTED_TARGET
	ADMIN_USER
	ADMIN_SSH_KEYS_FILE
	HEARTBEAT_URL
	METRICS_LISTEN
	METRICS_CIDR
	NODE_EXPORTER
	QUEUE_ALERT_MINUTES
	SLOT_FS_MIN_FREE_PERCENT
	SLOT_FS_MIN_FREE_INODES_PERCENT
	DRAIN_WAIT_MINUTES
	QUARANTINE_ALERT_MINUTES
)

# Keys removed in this release: ignored with a warning for one release.
RB_CONFIG_RETIRED_KEYS=()

RB_CONFIG_VALUE_CHARS='A-Za-z0-9_./:@,+=%?&~#-'

declare -gA RB_CONFIG=()

# _config_error <path> <line> <kind> <detail>
_config_error() {
	printf 'config error: %s:%s: %s: %s\n' "$1" "$2" "$3" "$4" >&2
}

# _config_in <word> <list...>: 0 when word is one of the list.
_config_in() {
	local word=$1 item
	shift
	for item in "$@"; do
		[[ $item == "$word" ]] && return 0
	done
	return 1
}

# config_load <path>: fill RB_CONFIG from the file; return 2 on any error.
config_load() {
	local LC_ALL=C
	local path=$1 line key value number=0
	local re_ignored='^(#.*)?$'
	local re_line='^([A-Z][A-Z0-9_]*)=(.*)$'
	local re_placeholder='^\[placeholder:.*\]$'
	local re_value="^[${RB_CONFIG_VALUE_CHARS}]*\$"

	RB_CONFIG=()
	if [[ ! -r $path ]]; then
		_config_error "$path" 0 unreadable "cannot read the file"
		return 2
	fi
	# read drops NUL bytes silently, so a file holding one is refused whole.
	if [[ $(wc -c <"$path") != "$(tr -d '\000' <"$path" | wc -c)" ]]; then
		_config_error "$path" 0 binary "the file holds a NUL byte"
		return 2
	fi
	# The loop's only writes go to stderr, never to the file it reads.
	# shellcheck disable=SC2094
	while IFS= read -r line || [[ -n $line ]]; do
		number=$((number + 1))
		[[ $line =~ $re_ignored ]] && continue
		if [[ ! $line =~ $re_line ]]; then
			_config_error "$path" "$number" syntax "expected KEY=VALUE"
			return 2
		fi
		key=${BASH_REMATCH[1]}
		value=${BASH_REMATCH[2]}
		if [[ $value =~ $re_placeholder ]]; then
			_config_error "$path" "$number" placeholder "$key is not filled in"
			return 2
		fi
		if [[ ! $value =~ $re_value ]]; then
			_config_error "$path" "$number" value \
				"$key has a character outside [${RB_CONFIG_VALUE_CHARS}]"
			return 2
		fi
		if _config_in "$key" "${RB_CONFIG_RETIRED_KEYS[@]}"; then
			printf 'config warning: %s:%s: %s is retired and ignored\n' \
				"$path" "$number" "$key" >&2
			continue
		fi
		if ! _config_in "$key" "${RB_CONFIG_KNOWN_KEYS[@]}"; then
			_config_error "$path" "$number" unknown-key "$key is not a known key"
			return 2
		fi
		if [[ -n ${RB_CONFIG[$key]+set} ]]; then
			_config_error "$path" "$number" duplicate "$key is set twice"
			return 2
		fi
		RB_CONFIG[$key]=$value
	done <"$path"
	return 0
}

# config_get <key>: print the value (empty when unset).
config_get() {
	printf '%s\n' "${RB_CONFIG[$1]-}"
}

# config_list <key>: print one item per line; return 2 on an empty item.
config_list() {
	local raw=${RB_CONFIG[$1]-} item
	local -a items
	[[ -z $raw ]] && return 0
	IFS=, read -r -a items <<<"$raw,"
	# The appended comma keeps a trailing empty item visible to the check.
	if [[ $raw == ,* || $raw == *, || $raw == *,,* ]]; then
		_config_error "<config>" 0 value "$1 has an empty list item"
		return 2
	fi
	for item in "${items[@]}"; do
		printf '%s\n' "$item"
	done
}

# config_dump: print every loaded KEY=VALUE, in known-key order.
config_dump() {
	local key
	for key in "${RB_CONFIG_KNOWN_KEYS[@]}"; do
		[[ -n ${RB_CONFIG[$key]+set} ]] && printf '%s=%s\n' "$key" "${RB_CONFIG[$key]}"
	done
	return 0
}
