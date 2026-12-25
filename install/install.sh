#!/usr/bin/env bash
# Runner box installer (design D10).
#
#   install.sh --config <file> [--dry-run]
#
# Exit codes: 0 ok, 1 failed step, 2 bad config or usage, 3 preflight failed
# (the box cannot host it; the message names the fix), 4 doctor failed after
# install.
#
# The steps run in order under the step contract (install/lib/common.sh), each
# idempotent and logged as "[step] <name> ok|changed|fail". On a box that is
# already installed this is an upgrade: step_upgrade_begin runs before any
# step replaces files, step_upgrade_finish replaces the plain start of the
# slots in the units step, and step_upgrade_abort runs on every exit in
# between, signals included. Any end but success also marks the upgrade as failed
# (record.sh), and the box then takes no job. A dry run prints the plan and
# changes nothing.
set -euo pipefail
umask 022 # files that hold secrets start as mktemp's 0600

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
STEPS=(preflight packages users runner controller hardening node_exporter units record)

usage() {
	echo "usage: install.sh --config <file> [--dry-run]" >&2
}

CONFIG_FILE=""
DRY_RUN=0
while [[ $# -gt 0 ]]; do
	case $1 in
	--config)
		[[ $# -ge 2 ]] || { usage; exit 2; }
		CONFIG_FILE=$2
		shift 2
		;;
	--dry-run)
		DRY_RUN=1
		shift
		;;
	-h | --help)
		usage
		exit 0
		;;
	*)
		echo "install.sh: unknown argument: $1" >&2
		usage
		exit 2
		;;
	esac
done
[[ -n $CONFIG_FILE ]] || { usage; exit 2; }
export DRY_RUN

# shellcheck source=SCRIPTDIR/lib/config.sh
source "$HERE/lib/config.sh"
# shellcheck source=SCRIPTDIR/lib/common.sh
source "$HERE/lib/common.sh"
for step in "${STEPS[@]}" upgrade; do
	# shellcheck source=/dev/null
	source "$HERE/lib/$step.sh"
done
config_load "$CONFIG_FILE" || exit 2
config_check || exit 2
check_controller_config || exit 2

# UPGRADE: this box was installed before. UPGRADE_OPEN: begin was called and
# finish has not succeeded yet, so leaving now must call abort. RB_FAILED_AT: the
# step to name when the upgrade fails here.
UPGRADE=0
UPGRADE_OPEN=0
RB_FAILED_AT=""
export UPGRADE RB_FAILED_AT
RB_TMP=$(mktemp -d)

on_exit() {
	local rc=$?
	# A closing terminal can signal twice: the second one must not end the
	# abort before it has removed the drain flag. The subshell inherits this.
	trap '' HUP INT TERM
	trap - EXIT
	# Before the drain ends: no moment in between when the box takes a job.
	if [[ $rc != 0 && $UPGRADE == 1 && $DRY_RUN != 1 ]]; then
		[[ $rc != 4 ]] || RB_FAILED_AT=doctor
		run_step mark_failed
		[[ $STEP_RC == 10 ]] || echo "install.sh: could not record the failure in $RB_UPDATE_DIR" >&2
	fi
	if [[ $UPGRADE_OPEN == 1 ]]; then
		run_step step_upgrade_abort
		log_step upgrade_abort "$STEP_RC" || true
	fi
	rm -rf -- "$RB_TMP"
	exit "$rc"
}
trap on_exit EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

# finish_with <code>: leave after a failed step, mapped to the exit codes above.
finish_with() {
	case $1 in
	3) exit 3 ;;
	4)
		# Doctor runs after the upgrade has finished: nothing left to abort.
		UPGRADE_OPEN=0
		exit 4
		;;
	*) exit 1 ;;
	esac
}

for step in "${STEPS[@]}"; do
	if [[ $step == packages ]]; then
		# Preflight has passed, so this is root. A dry run changes nothing.
		[[ $DRY_RUN == 1 ]] || lock_box || finish_with 1
		if box_installed; then
			echo "install.sh: this box is already installed: upgrading it"
			UPGRADE=1
			UPGRADE_OPEN=1
			RB_FAILED_AT=upgrade_begin
			run_step step_upgrade_begin
			log_step upgrade_begin "$STEP_RC" || finish_with 1
		fi
	fi
	RB_FAILED_AT=$step
	run_step "step_$step"
	log_step "$step" "$STEP_RC" || finish_with "$STEP_RC"
done
UPGRADE_OPEN=0

if [[ $DRY_RUN == 1 ]]; then
	echo "install.sh: done (dry run, nothing changed)"
else
	echo "install.sh: done"
fi
