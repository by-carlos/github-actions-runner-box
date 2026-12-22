#!/bin/sh
# Runner spike (design §7-S3): prototype of run-slot (design D4, step 2). Runs
# as rbslotN inside the hardened unit started by run-job.sh:
#   run-slot.sh <N> <mode>
# mode, how the runner gets a writable directory:
#   ro       none: run straight from the read-only tree
#   overlay  the read-only tree is the lower layer of an overlay; writes land in
#            the slot home
#   copy     the whole tree is copied into the slot home
# Both appear at /run/runner, mounted only in the slot's own namespaces: the
# runner refuses a directory whose parents it cannot list, and the parent of
# the slot homes is 0711 on purpose.
# Env: DOCKER_SOCK_LINK=1 links /run/docker.sock (in the slot's namespace only)
# to the slot's rootless socket, which container jobs bind-mount.
set -u
n=${1:?}; mode=${2:?}
tree=$(readlink -f /opt/runnerbox/runner/current)
jit=/run/runnerbox/drop/$n/jit
sock=$XDG_RUNTIME_DIR/docker.sock
stats=$HOME/stats; : > "$stats"
now() { date +%s.%N; }
since() { echo "$1 $(now)" | awk '{printf "%.2f", $2 - $1}'; }

t=$(now)
dockerd-rootless.sh --exec-opt native.cgroupdriver=cgroupfs > "$HOME/dockerd.log" 2>&1 &
i=0; while ! DOCKER_HOST=unix://$sock docker info >/dev/null 2>&1; do
  i=$((i + 1)); [ $i -gt 120 ] && { echo "dockerd did not start"; tail -5 "$HOME/dockerd.log"; exit 1; }
  sleep 0.5
done
echo "dockerd_start_s=$(since "$t")" >> "$stats"
export DOCKER_HOST="unix://$sock"
pid=$(cat "$XDG_RUNTIME_DIR/dockerd-rootless/child_pid")
ns() { nsenter -U --preserve-credentials -m -n -t "$pid" -- "$@"; }
docker events --filter type=image --filter event=pull --format '{{.Actor.ID}}' > "$HOME/pulls" 2>/dev/null &
[ "${DOCKER_SOCK_LINK:-0}" = 1 ] && ns ln -sfn "$sock" /run/docker.sock

# The unit's umask is 0077; a job container with a non-root user must still be
# able to read the workspace. The slot home itself stays 0700.
umask 022
dir=/run/runner; t=$(now)
[ "$mode" = ro ] || ns mkdir -m 0755 $dir || exit 1
case $mode in
  ro) dir=$tree ;;
  overlay)
    mkdir -p "$HOME/runner-upper" "$HOME/runner-work"
    ns mount -t overlay overlay -o "lowerdir=$tree,upperdir=$HOME/runner-upper,workdir=$HOME/runner-work,userxattr" "$dir" || exit 1 ;;
  copy) cp -r "$tree" "$HOME/runner" && ns mount --bind "$HOME/runner" "$dir" || exit 1 ;;
  *) echo "unknown mode $mode"; exit 2 ;;
esac
echo "runner_dir_s=$(since "$t")" >> "$stats"

# In the environment, never on a command line: /proc/<pid>/cmdline is public.
ACTIONS_RUNNER_INPUT_JITCONFIG=$(cat "$jit"); export ACTIONS_RUNNER_INPUT_JITCONFIG
export RUNNER_ALLOW_RUNASROOT=1   # the slot user is uid 0 in its own user namespace
if [ "$mode" = ro ]; then
  echo "--- run.sh from the read-only tree"; ns timeout 60 "$dir/run.sh" 2>&1 | tail -4
  echo "--- Runner.Listener from the read-only tree"
  ns timeout 60 "$dir/bin/Runner.Listener" run 2>&1 | grep -v '^ *at ' | tail -6
  exit 0
fi
# Its own PID namespace: before a container or services job the runner reads
# /proc/1/cgroup, which ProtectProc=invisible hides. Here process 1 is run.sh,
# and everything the job left running dies with it.
ns timeout --kill-after=30 1200 unshare --pid --fork --kill-child --mount-proc \
  "$dir/run.sh" 2>&1 | tee "$HOME/runner.log"
unset ACTIONS_RUNNER_INPUT_JITCONFIG

cg=/sys/fs/cgroup$(cut -d: -f3 /proc/self/cgroup)
{
  echo "memory_peak_mib=$(($(cat "$cg/memory.peak") / 1048576))"
  awk '/^usage_usec/ {printf "cpu_s=%.1f\n", $2 / 1e6}' "$cg/cpu.stat"
  awk '/^oom_kill / {print "oom_kill=" $2}' "$cg/memory.events"
  echo "pull_events=$(wc -l < "$HOME/pulls")"
} >> "$stats"
echo "--- images left in the slot's store"
docker image ls --format '{{.Repository}}:{{.Tag}} {{.Size}}'
