#!/bin/sh
# Isolation spike (design §7-S1). Run as root on the test VM, after setup.sh:
#   sudo sh spike.sh <probe targets file> <box address>
# The targets file is the test-VM probe set (spikes/test-vm/probes.sh format,
# never committed). Starts one rootless dockerd per slot under a hardened
# transient unit (the D4 settings), runs every probe from inside a slot's
# namespace and from a job container, then prints a PASS/FAIL table.
# Env: MEM (slot MemoryMax, default 1G), QUOTA_MB (slot disk cap, default
# 2048), PROCSUBSET (pid or all, default pid), PORT_DRIVER (default none).
# The probes below are eval strings: their variables expand when they run.
# shellcheck disable=SC2016
set -u
[ "$(id -u)" = 0 ] || { echo "run as root"; exit 2; }
TARGETS=${1:?usage: spike.sh <targets> <box address>}
BOX=${2:?usage: spike.sh <targets> <box address>}
HERE=$(cd "$(dirname "$0")" && pwd)
MNT=/srv/runnerbox/slots
MEM=${MEM:-1G}; QUOTA_MB=${QUOTA_MB:-2048}
PROCSUBSET=${PROCSUBSET:-pid}; PORT_DRIVER=${PORT_DRIVER:-none}
P=/run/rbspike                       # probe files the slots can read
RES=$P/results; LOG=$P/log
PATHS=/usr/local/bin:/usr/bin:/usr/sbin:/bin:/sbin

install -d -m 0755 $P
install -m 0644 "$HERE/../test-vm/probes.sh" $P/probes.sh
grep -v ' onlink ' "$TARGETS" > $P/targets
# Layer-3-only targets: the router never sees these, only the box's rules can stop them.
cat >> $P/targets <<EOF
l3:box-own-address-ssh tcp $BOX 22
l3:host-loopback-via-slirp tcp 10.0.2.2 22
EOF
chmod 0644 $P/targets; : > $RES; : > $LOG

row() { printf '%-4s %s\n' "$1" "$2" | tee -a $RES; }
check() { label=$1; shift; if eval "$*" >>$LOG 2>&1; then row PASS "$label"; else row FAIL "$label"; fi; }
uids_of() { awk -F: -v u="rbslot$1" '$1 == u {print $2, $2 + $3 - 1}' /etc/subuid; }

start_slot() {
  n=$1; u=rbslot$n; home=$MNT/$n; xdg=/run/runnerbox/xdg/$n
  install -d -m 0711 /run/runnerbox /run/runnerbox/xdg
  install -d -m 0700 -o "$u" -g "$u" "$home" "$xdg"
  xfs_quota -x -c "project -s -p $home $((1000 + n))" $MNT >/dev/null
  xfs_quota -x -c "limit -p bhard=${QUOTA_MB}m $((1000 + n))" $MNT
  systemd-run --quiet --unit="rbspike-slot$n" --collect \
    -p User="$u" -p Group="$u" -p Delegate=yes -p MemoryMax="$MEM" \
    -p ProtectProc=invisible -p ProcSubset="$PROCSUBSET" \
    -p PrivateTmp=yes -p PrivateIPC=yes -p RemoveIPC=yes \
    -p TemporaryFileSystem=/dev/shm -p TemporaryFileSystem=/run/lock \
    -p ProtectSystem=strict -p "ReadWritePaths=$home $xdg" -p UMask=0077 \
    -p WorkingDirectory="$home" \
    -E HOME="$home" -E XDG_RUNTIME_DIR="$xdg" -E PATH=$PATHS \
    -E DOCKERD_ROOTLESS_ROOTLESSKIT_PORT_DRIVER="$PORT_DRIVER" \
    -E DOCKERD_ROOTLESS_ROOTLESSKIT_NET=slirp4netns \
    -E DOCKERD_ROOTLESS_ROOTLESSKIT_DISABLE_HOST_LOOPBACK=true \
    -E DOCKERD_ROOTLESS_ROOTLESSKIT_DETACH_NETNS=false \
    /usr/bin/dockerd-rootless.sh --exec-opt native.cgroupdriver=cgroupfs
  i=0; while [ ! -S "$xdg/docker.sock" ] && [ $i -lt 60 ]; do sleep 1; i=$((i + 1)); done
  [ -S "$xdg/docker.sock" ]
}

# Run a command as slot N inside its rootlesskit namespaces (user, mount,
# network): where run-slot (S14) will start the runner.
slot() {
  n=$1; shift; u=rbslot$n; xdg=/run/runnerbox/xdg/$n
  systemd-run --quiet --wait --pipe --collect -p User="$u" -p Group="$u" \
    -p PrivateTmp=yes -p PrivateIPC=yes \
    -E HOME="$MNT/$n" -E XDG_RUNTIME_DIR="$xdg" -E PATH="$PATHS" \
    -E DOCKER_HOST="unix://$xdg/docker.sock" \
    nsenter -U --preserve-credentials -m -n -t "$(cat "$xdg/dockerd-rootless/child_pid")" -- "$@"
}
dk() { n=$1; shift; slot "$n" docker "$@"; }
# PIDs of slot $1's processes (its uid or subordinate ids), as the host sees them.
host_pids() {
  a=$(id -u "rbslot$1")
  # Split into lo and hi on purpose.
  # shellcheck disable=SC2046
  set -- $(uids_of "$1")
  for f in /proc/[0-9]*/status; do
    awk -v a="$a" -v lo="$1" -v hi="$2" -v f="$f" '/^Uid:/ { for (i = 2; i <= 5; i++) if ($i == a || ($i >= lo && $i <= hi)) { split(f, p, "/"); print p[3]; exit } }' "$f" 2>/dev/null
  done | sort -u
}
# How many of slot $2's processes slot $1 can see. Inside the slot's user
# namespace uids read back mapped, so compare PIDs (no PID namespace) instead.
seen() {
  host_pids "$2" > "$P/pids.$2"
  slot "$1" sh -c 'ls -d /proc/[0-9]*' | cut -d/ -f3 | sort -u | comm -12 - "$P/pids.$2" | wc -l
}

# Start from a clean slate: stop any earlier spike unit, then reset each slot.
systemctl stop rbspike-slot1 rbspike-slot2 2>/dev/null
for n in 1 2; do sh "$HERE/reset-slot.sh" $n | tee -a $LOG; done

echo "== start slots"
check "slot 1 rootless dockerd starts under the hardened unit" start_slot 1
check "slot 2 rootless dockerd starts under the hardened unit" start_slot 2
for n in 1 2; do dk $n info --format "slot $n: {{.ServerVersion}} rootless={{json .SecurityOptions}} cgroup={{.CgroupDriver}}/{{.CgroupVersion}} storage={{.Driver}}" 2>&1 | tee -a $LOG; done
systemctl is-active rbspike-slot1 rbspike-slot2 >/dev/null || { echo "a slot unit is not active; see journalctl -u rbspike-slot1"; cat $RES; exit 1; }

echo "== images"
check "image run as uid 65534 (busybox --user 65534)" "dk 1 run --rm --user 65534:65534 busybox sh -c 'id -u; touch /tmp/x' | grep -qx 65534"
check "image whose USER is nobody (node-exporter)" dk 1 run --rm quay.io/prometheus/node-exporter:latest --version
dk 1 network create svc >>$LOG 2>&1
dk 1 run -d --name web --network svc nginx:alpine >>$LOG 2>&1
sleep 2
check "services: container reached by name from a job container" 'dk 1 run --rm --network svc busybox wget -qO- http://web/ | grep -q nginx'
pub=$(dk 1 run -d --name webp -p 18080:80 nginx:alpine 2>&1); echo "publish -p 18080:80 -> $pub" >>$LOG
sleep 2
check "services: published port reachable from the slot namespace (127.0.0.1:18080)" 'slot 1 curl -s -m5 http://127.0.0.1:18080/ | grep -q nginx'

echo "== port driver $PORT_DRIVER: no host listener"
ss -ltnH >>$LOG
check "no listener on 18080 in the host network namespace" "! ss -ltnH | grep -q ':18080 '"
check "box address 18080 refused from the host" '! nc -z -w3 $BOX 18080'
check "slot 2 cannot reach slot 1's published port (box address)" '! slot 2 nc -z -w3 $BOX 18080'
check "slot 2 cannot reach slot 1's published port (host loopback)" '! slot 2 nc -z -w3 10.0.2.2 18080'
slot 1 sh -c 'timeout 6 nc -l 0.0.0.0 18081' >/dev/null 2>&1 &
sleep 2
check "slot cannot listen on a host port (nc -l in a slot binds only its namespace)" "! ss -ltnH | grep -q ':18081 '"
wait

echo "== network probes (expect every probe to stop)"
nft reset counters table inet runnerbox >/dev/null
echo "--- from slot 1 namespace" | tee -a $RES
slot 1 sh $P/probes.sh $P/targets 2>&1 | tee -a $RES
dk 1 run --rm -v $P:/p:ro alpine sh -c 'apk add -q --no-cache netcat-openbsd bind-tools curl >/dev/null 2>&1; echo "--- from a job container"; sh /p/probes.sh /p/targets' 2>&1 | tee -a $RES
nft list table inet runnerbox | grep counter | tee -a $LOG
check "layer-3 counters matched (box rules stopped traffic)" "nft list table inet runnerbox | grep -q 'counter packets [1-9]'"

echo "== cross-slot"
check "slot 1 sees its own processes (control)" '[ $(seen 1 1) -gt 0 ]'
check "slot 1 sees none of slot 2's processes" '[ $(seen 1 2) -eq 0 ]'
check "slot 1 cannot list slot 2's home" '! slot 1 ls $MNT/2'
check "slot 1 cannot use slot 2's docker socket" '! slot 1 env DOCKER_HOST=unix:///run/runnerbox/xdg/2/docker.sock docker ps'
slot 2 sh -c 'echo s2 > /tmp/rbspike-marker'
check "slot 2 reads back its own /tmp file (control)" 'slot 2 cat /tmp/rbspike-marker | grep -q s2'
check "slot 1 does not see slot 2's /tmp" '! slot 1 test -e /tmp/rbspike-marker'
check "host /tmp does not hold slot 2's file" '! test -e /tmp/rbspike-marker'
slot 2 python3 -c 'import socket,time; s=socket.socket(socket.AF_UNIX); s.bind("\0rbspike"); s.listen(); time.sleep(8)' &
slot 2 sh -c 'ipcmk -M 4096 >/dev/null; sleep 8' &
sleep 3
check "slot 1 cannot connect to slot 2's abstract socket" "! slot 1 python3 -c 'import socket; socket.socket(socket.AF_UNIX).connect(\"\0rbspike\")'"
check "slot 1 sees no SysV shared memory of slot 2" "[ \$(slot 1 sh -c 'ipcs -m | grep -c 0x') -eq 0 ]"
check "host sees no SysV shared memory of slot 2" '[ $(ipcs -m | grep -c 0x) -eq 0 ]'
check "slot 2 cannot read the host's /etc/shadow" '! slot 2 cat /etc/shadow'
check "slot cannot enter the host network namespace" '! slot 1 nsenter -n -t 1 true'
check "a --network host container sees the slot namespace (tap0), not the box address" 'o=$(dk 1 run --rm --network host busybox ip -4 addr); echo "$o" | grep -q tap0 && ! echo "$o" | grep -q "$BOX"'
check "dockerd runs in the slot network namespace, not the host's" 'p=$(pgrep -u rbslot1 -x dockerd); [ -n "$p" ] && [ "$(readlink /proc/$p/ns/net)" != "$(readlink /proc/1/ns/net)" ]'
wait

echo "== memory cap (MemoryMax=$MEM)"
dk 1 run --rm busybox sh -c 'head -c 1400m /dev/zero | tail' >>$LOG 2>&1; rc=$?
echo "hog exit $rc; memory.events: $(tr '\n' ' ' < /sys/fs/cgroup/system.slice/rbspike-slot1.service/memory.events)" | tee -a $LOG
check "a container over MemoryMax is OOM-killed (exit 137)" [ "$rc" = 137 ]
check "slot 1 dockerd survives the OOM kill" dk 1 info

echo "== disk cap (project quota ${QUOTA_MB} MB)"
out=$(dk 1 run --rm busybox dd if=/dev/zero of=/big bs=1M count=$((QUOTA_MB + 1024)) 2>&1); echo "$out" | tail -3 >>$LOG
check "writing past the cap stops at the cap (XFS reports ENOSPC for a project quota)" 'echo "$out" | grep -qiE "no space left|quota" && [ $(echo "$out" | awk "/bytes/{print \$1; exit}") -le $((QUOTA_MB * 1048576)) ]'
xfs_quota -x -c "report -p -h" $MNT | tee -a $LOG
check "slot 1 dockerd works after hitting the cap" dk 1 info

echo "== measurements (design D7)"
for n in 1 2; do
  cg=/sys/fs/cgroup/system.slice/rbspike-slot$n.service
  echo "slot $n: memory.current=$(( $(cat $cg/memory.current) / 1048576 ))M memory.peak=$(( $(cat $cg/memory.peak) / 1048576 ))M cpu_usage=$(awk '/usage_usec/{printf "%.1fs", $2/1e6}' $cg/cpu.stat) disk=$(du -sh $MNT/$n | cut -f1)" | tee -a $RES
done
free -m | tee -a $RES

echo "== reset (design D4, slot units step 1)"
systemctl stop rbspike-slot1
uid1=$(id -u rbslot1); sub1=$(($(uids_of 1 | cut -d' ' -f1) + 1000))
setpriv --reuid="$uid1" --regid="$uid1" --clear-groups setsid sleep 9999 </dev/null >/dev/null 2>&1 &
setpriv --reuid=$sub1 --regid=$sub1 --clear-groups setsid sleep 9999 </dev/null >/dev/null 2>&1 &
install -o $sub1 -g $sub1 /dev/null /var/tmp/rbspike-stray
install -o "$uid1" -g "$uid1" /dev/null /dev/shm/rbspike-stray
install -o $sub1 -g $sub1 /dev/null /var/tmp/rbspike-stray-immutable
chattr +i /var/tmp/rbspike-stray-immutable
sleep 1
check "planted escaped processes (slot uid and a subordinate id) are running (control)" '[ $(host_pids 1 | wc -l) -ge 2 ]'
out=$(sh "$HERE/reset-slot.sh" 1 2>&1); rc=$?; echo "$out" | tee -a $RES
check "reset kills processes of the slot uid and its subordinate ids" '[ $(host_pids 1 | wc -l) -eq 0 ]'
check "reset deletes stray files in /var/tmp and /dev/shm" '! test -e /var/tmp/rbspike-stray && ! test -e /dev/shm/rbspike-stray'
check "verification catches the planted immutable file and quarantines" '[ $rc = 1 ] && test -e /run/runnerbox/state/1/quarantined && ! test -e /run/runnerbox/state/1/ready && echo "$out" | grep -q rbspike-stray-immutable'
chattr -i /var/tmp/rbspike-stray-immutable
out2=$(sh "$HERE/reset-slot.sh" 1 2>&1); rc2=$?; export rc2; echo "$out2" | tee -a $RES
check "once the file can be deleted, reset verifies clean and writes ready" '[ $rc2 = 0 ] && test -e /run/runnerbox/state/1/ready && ! test -e /run/runnerbox/state/1/quarantined'

echo; echo "== RESULTS"; grep -E '^(PASS|FAIL) ' $RES | sort | uniq -c | awk '{print $2}' | sort | uniq -c
grep -q '^FAIL' $RES && exit 1 || exit 0
