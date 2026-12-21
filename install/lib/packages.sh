# shellcheck shell=bash
# Packages: Docker CE with the rootless extras, uidmap, python3-jwt, python3-cryptography, jq, git, curl (design D10 step 2).
#
# Step contract (every install/lib/<step>.sh): define step_<name>; read
# DRY_RUN (1 = print what would be done and change nothing); return 0 when
# nothing changed, 10 when something changed, 20 when skipped because the
# step is not implemented, anything else on failure. install.sh logs each
# result as "[step] <name> ok|changed|skipped (not implemented)|fail".
#
# Stub: not implemented yet. The stage that builds this step replaces the
# whole file.

step_packages() {
	# A stub changes nothing, in a dry run or not.
	local dry_run=${DRY_RUN:-0}
	: "$dry_run"
	echo "skipped: not implemented"
	return 20
}

# throwaway: seeded ShellCheck violation (SC2086)
_rb_throwaway() { echo $1; }
