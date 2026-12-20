#!/usr/bin/env bash
# Runner box installer (design D10).
#
#   install.sh --config <file> [--dry-run]
#
# Exit codes: 0 ok, 1 failed step, 2 bad config or usage, 3 preflight failed
# (the box cannot host it; the message names the fix), 4 doctor failed after
# install.
#
# This is the entry point skeleton: it reads the config strictly and runs
# each step in order under the step contract (see install/lib/preflight.sh).
# Steps that are still stubs are logged as skipped and do not fail the run.
set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
STEPS=(preflight packages users runner controller hardening node_exporter units)

usage() {
	echo "usage: install.sh --config <file> [--dry-run]" >&2
}

config_file=""
DRY_RUN=0
while [[ $# -gt 0 ]]; do
	case $1 in
	--config)
		[[ $# -ge 2 ]] || { usage; exit 2; }
		config_file=$2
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
[[ -n $config_file ]] || { usage; exit 2; }
export DRY_RUN

# shellcheck source=SCRIPTDIR/lib/config.sh
source "$HERE/lib/config.sh"
config_load "$config_file" || exit 2

for step in "${STEPS[@]}"; do
	# shellcheck source=/dev/null
	source "$HERE/lib/$step.sh"
	rc=0
	"step_$step" || rc=$?
	case $rc in
	0) echo "[step] $step ok" ;;
	10) echo "[step] $step changed" ;;
	20) echo "[step] $step skipped (not implemented)" ;;
	*)
		echo "[step] $step fail (exit $rc)" >&2
		exit 1
		;;
	esac
done
if [[ $DRY_RUN == 1 ]]; then
	echo "install.sh: done (dry run, nothing changed)"
else
	echo "install.sh: done"
fi
