#!/bin/sh
# Runner spike (design §7-S3). Run as root on the test VM, with one encoded JIT
# configuration on stdin (mint.py sends it):
#   sudo sh run-job.sh <N> <ro|overlay|copy>
# Resets the slot, drops the configuration in the slot's drop directory, runs
# run-slot.sh under the hardened unit of the isolation spike, and samples
# memory, disk and the process list while the job runs.
# Env: MEM (slot MemoryMax, default 2G), QUOTA_GB (slot disk cap, default 15),
# DOCKER_SOCK_LINK (default 1).
set -u
[ "$(id -u)" = 0 ] || { echo "run as root"; exit 2; }
n=${1:?usage: run-job.sh <N> <mode>}; mode=${2:?usage: run-job.sh <N> <mode>}
HERE=$(cd "$(dirname "$0")" && pwd)
MNT=/srv/runnerbox/slots; u=rbslot$n; home=$MNT/$n; xdg=/run/runnerbox/xdg/$n
drop=/run/runnerbox/drop/$n; P=/run/rbspike-runner; unit=rbrun-slot$n
MEM=${MEM:-2G}; QUOTA_GB=${QUOTA_GB:-15}

# Docker Hub's own count for this address (HEAD requests are not counted). The
# response also names the address: print only the remaining number.
hub() {
  t=$(curl -fsS -m 15 'https://auth.docker.io/token?service=registry.docker.io&scope=repository:ratelimitpreview/test:pull' | jq -r .token)
  printf 'header = "Authorization: Bearer %s"\n' "$t" | curl -fsS -m 15 -I -K - \
    https://registry-1.docker.io/v2/ratelimitpreview/test/manifests/latest |
    tr -d '\r' | awk -F'[ ;]+' 'tolower($1) == "ratelimit-remaining:" {print $2}'
}

nft list table inet runnerbox >/dev/null 2>&1 || { echo "layer-3 rules are not loaded: refusing to run a job"; exit 3; }
sh "$HERE/../isolation/reset-slot.sh" "$n" || exit 1
xfs_quota -x -c "limit -p bhard=${QUOTA_GB}g $((1000 + n))" $MNT
install -d -m 0755 $P; install -m 0644 "$HERE/run-slot.sh" $P/run-slot.sh
install -m 0600 "$HERE/scan.py" $P/scan.py
install -d -m 0711 /run/runnerbox/drop
install -d -m 0750 -g "$u" "$drop"
(umask 077; cat > "$P/needle.$n")
install -m 0640 -g "$u" "$P/needle.$n" "$drop/jit.tmp" && mv "$drop/jit.tmp" "$drop/jit"
trap 'rm -f "$P/needle.$n" "$drop/jit"' EXIT

before=$(hub)
systemd-run --quiet --wait --pipe --collect --unit="$unit" \
  -p User="$u" -p Group="$u" -p Delegate=yes -p MemoryMax="$MEM" \
  -p ProtectProc=invisible -p PrivateTmp=yes -p PrivateIPC=yes -p RemoveIPC=yes \
  -p TemporaryFileSystem=/dev/shm -p TemporaryFileSystem=/run/lock \
  -p ProtectSystem=strict -p "ReadWritePaths=$home $xdg" -p UMask=0077 \
  -p WorkingDirectory="$home" \
  -E HOME="$home" -E XDG_RUNTIME_DIR="$xdg" -E PATH=/usr/local/bin:/usr/bin:/usr/sbin:/bin:/sbin \
  -E DOCKERD_ROOTLESS_ROOTLESSKIT_PORT_DRIVER=none \
  -E DOCKERD_ROOTLESS_ROOTLESSKIT_NET=slirp4netns \
  -E DOCKERD_ROOTLESS_ROOTLESSKIT_DISABLE_HOST_LOOPBACK=true \
  -E DOCKERD_ROOTLESS_ROOTLESSKIT_DETACH_NETNS=false \
  -E DOCKER_SOCK_LINK="${DOCKER_SOCK_LINK:-1}" \
  /bin/sh $P/run-slot.sh "$n" "$mode" </dev/null &
job=$!

cg=/sys/fs/cgroup/system.slice/$unit.service; anon=0; disk=0; scanned=0
while kill -0 $job 2>/dev/null; do
  a=$(awk '$1 == "anon" {print int($2 / 1048576)}' "$cg/memory.stat" 2>/dev/null)
  [ "${a:-0}" -gt "$anon" ] && anon=$a
  d=$(xfs_quota -x -c 'report -p -n -N -b' $MNT | awk -v p="#$((1000 + n))" '$1 == p {print int($2 / 1024)}')
  [ "${d:-0}" -gt "$disk" ] && disk=$d
  # Runner.Worker exists only while a job runs.
  if [ $scanned = 0 ] && pgrep -u "$u" -f 'Runner.Worker' >/dev/null; then
    sleep 1; python3 -I $P/scan.py "$P/needle.$n"; scanned=1
  fi
  sleep 1
done
wait $job; rc=$?
after=$(hub)
echo "== measurements: mode=$mode unit_exit=$rc MemoryMax=$MEM"
cat "$home/stats"
echo "anon_peak_mib=$anon"
echo "disk_peak_mib=$disk"
echo "hub_remaining=$before->$after"
exit $rc
