#!/bin/sh
# Isolation spike (design §7-S1): prototype of the slot reset (design D4,
# "Slot units and files", step 1). Run as root:  sh reset-slot.sh <N>
# Kills every process whose real, effective, saved or filesystem uid is the
# slot user or in its subordinate id range, wipes the slot's own paths,
# deletes files those ids own on every writable local mount, then verifies.
# Verified clean: writes state/N/ready, exit 0. Anything left: writes
# state/N/quarantined, lists what remains, exit 1.
set -u
[ "$(id -u)" = 0 ] || { echo "run as root"; exit 2; }
n=${1:?usage: reset-slot.sh <N>}
u=rbslot$n
uid=$(id -u "$u") || exit 2
sub=$(awk -F: -v u="$u" '$1 == u {print $2, $3; exit}' /etc/subuid)
lo=${sub% *}; hi=$((lo + ${sub#* } - 1))
home=/srv/runnerbox/slots/$n; xdg=/run/runnerbox/xdg/$n
drop=/run/runnerbox/drop/$n; st=/run/runnerbox/state/$n
install -d -m 0750 "$st"
rm -f "$st/ready" "$st/quarantined"

owned_pids() {
  for f in /proc/[0-9]*/status; do
    awk -v a="$uid" -v lo="$lo" -v hi="$hi" -v f="$f" '
      /^Uid:/ { for (i = 2; i <= 5; i++) if ($i == a || ($i >= lo && $i <= hi)) { split(f, p, "/"); print p[3]; exit } }
    ' "$f" 2>/dev/null
  done
}
# Writable local mounts: where a slot id could have left a file.
mounts() {
  findmnt -rn -o TARGET,FSTYPE,OPTIONS | awk '
    $2 ~ /^(ext4|xfs|btrfs|tmpfs|vfat)$/ && $3 ~ /^rw/ && $1 !~ /^\/(proc|sys)/ { print $1 }'
}
match="( -uid $uid -o ( -uid +$((lo - 1)) -uid -$((hi + 1)) ) )"

# 1. Kill, repeating until none is left (a dying parent can leave a child).
round=0
while pids=$(owned_pids); [ -n "$pids" ] && [ $round -lt 20 ]; do
  # shellcheck disable=SC2086
  kill -KILL $pids 2>/dev/null
  round=$((round + 1)); sleep 0.2
done
echo "kill: $round round(s)"
crontab -r -u "$u" 2>/dev/null || true
command -v atq >/dev/null && for j in $(atq -q a 2>/dev/null | awk -v u="$u" '$NF == u {print $1}'); do atrm "$j"; done

# 2. Wipe the slot's own paths (unlink only: rm never follows a symlink).
rm -rf --one-file-system "$home" "$xdg"
[ -d "$drop" ] && find "$drop" -mindepth 1 -delete

# 3. Delete stray files the slot ids own anywhere else.
for m in $(mounts); do
  # shellcheck disable=SC2086
  find "$m" -xdev $match -delete 2>/dev/null
done

# 4. Verify: no process, no file.
left_p=$(owned_pids)
left_f=$(for m in $(mounts); do
  # shellcheck disable=SC2086
  find "$m" -xdev $match -print 2>/dev/null; done)
if [ -n "$left_p" ] || [ -n "$left_f" ]; then
  : > "$st/quarantined"
  echo "QUARANTINED slot $n"
  [ -n "$left_p" ] && echo "processes left: $left_p"
  [ -n "$left_f" ] && echo "files left:" && echo "$left_f" | sed 's/^/  /'
  exit 1
fi

# 5. Recreate the slot's paths, then mark it ready.
install -d -m 0700 -o "$u" -g "$u" "$home" "$xdg"
xfs_quota -x -c "project -s -p $home $((1000 + n))" /srv/runnerbox/slots >/dev/null
: > "$st/ready"
echo "READY slot $n"
