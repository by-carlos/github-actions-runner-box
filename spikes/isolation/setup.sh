#!/bin/sh
# Isolation spike (design §7-S1), one-time box setup. Run as root on the test
# VM:  sudo sh setup.sh <slot disk device>
# Installs rootless Docker from Docker's apt repository, an AppArmor profile
# for rootlesskit (Ubuntu 24.04 restricts unprivileged user namespaces), two
# slot users with disjoint subordinate id ranges, the slot filesystem with
# project quotas, and the layer-3 nftables table (design D8, meta skuid).
# Throwaway: the slot units and the hardening step (S13, S14) build the real
# thing. Addresses never appear here; the reject set is the design's.
set -eu
[ "$(id -u)" = 0 ] || { echo "run as root"; exit 2; }
DEV=${1:?usage: setup.sh <slot disk device>}
SLOTS="1 2"
SUB_BASE=200000          # slot N gets SUB_BASE + (N-1)*SUB_STEP, 65536 ids
SUB_STEP=100000
MNT=/srv/runnerbox/slots

echo "== packages"
if ! [ -f /etc/apt/sources.list.d/docker.sources ]; then
  install -d -m 0755 /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  . /etc/os-release
  cat > /etc/apt/sources.list.d/docker.sources <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: $VERSION_CODENAME
Components: stable
Signed-By: /etc/apt/keyrings/docker.asc
EOF
fi
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq docker-ce docker-ce-cli \
  containerd.io docker-ce-rootless-extras uidmap slirp4netns quota >/dev/null
# The rootful daemon is never used on the box.
systemctl disable --now docker.service docker.socket containerd.service >/dev/null 2>&1 || true
dpkg -l docker-ce docker-ce-rootless-extras uidmap slirp4netns | awk '/^ii/{print $2, $3}'

echo "== apparmor profile for rootlesskit"
cat > /etc/apparmor.d/usr.bin.rootlesskit <<'EOF'
abi <abi/4.0>,
include <tunables/global>

/usr/bin/rootlesskit flags=(unconfined) {
  userns,
  include if exists <local/usr.bin.rootlesskit>
}
EOF
apparmor_parser -r /etc/apparmor.d/usr.bin.rootlesskit

echo "== slot filesystem (XFS project quotas)"
# XFS: its project quota is built into xfs.ko (base linux-modules). ext4's
# needs quota_v2 from linux-modules-extra, which the cloud image leaves out.
if ! findmnt -n "$MNT" >/dev/null; then
  if blkid "$DEV" >/dev/null 2>&1 && [ "$(blkid -s LABEL -o value "$DEV")" != rbslots ]; then
    echo "refusing: $DEV already holds a filesystem that is not rbslots"; exit 3
  fi
  [ "$(blkid -s TYPE -o value "$DEV" 2>/dev/null)" = xfs ] || mkfs.xfs -q -f -L rbslots "$DEV"
  install -d -m 0711 "$MNT"
  sed -i '/LABEL=rbslots /d' /etc/fstab
  echo "LABEL=rbslots $MNT xfs defaults,prjquota,nodev,nosuid 0 2" >> /etc/fstab
  systemctl daemon-reload
  mount "$MNT"
fi
chmod 0711 /srv/runnerbox "$MNT"
findmnt -n -o SOURCE,FSTYPE,OPTIONS "$MNT"

echo "== slot users"
for n in $SLOTS; do
  u=rbslot$n
  id "$u" >/dev/null 2>&1 || useradd --system --no-create-home \
    --home-dir "$MNT/$n" --shell /usr/sbin/nologin "$u"
  s=$((SUB_BASE + (n - 1) * SUB_STEP))
  grep -q "^$u:" /etc/subuid || usermod --add-subuids "$s-$((s + 65535))" \
    --add-subgids "$s-$((s + 65535))" "$u"
  echo "$u uid=$(id -u "$u") $(grep "^$u:" /etc/subuid)"
done

echo "== layer-3 nftables (table inet runnerbox)"
UIDS=""
for n in $SLOTS; do
  u=rbslot$n; s=$((SUB_BASE + (n - 1) * SUB_STEP))
  UIDS="$UIDS$(id -u "$u"), $s-$((s + 65535)), "
done
UIDS=${UIDS%, }
cat > /etc/runnerbox-spike.nft <<EOF
table inet runnerbox
delete table inet runnerbox
table inet runnerbox {
  set slot_uids { type uid; flags interval; elements = { $UIDS } }
  set reject4 { type ipv4_addr; flags interval; elements = {
    10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, 100.64.0.0/10,
    169.254.0.0/16, 192.0.0.0/24, 198.18.0.0/15, 224.0.0.0/4,
    255.255.255.255/32 } }
  chain output {
    type filter hook output priority 0; policy accept;
    meta skuid != @slot_uids accept
    ip daddr 127.0.0.53 meta l4proto { tcp, udp } th dport 53 accept
    meta nfproto ipv6 counter reject
    ip daddr 127.0.0.0/8 counter reject
    fib daddr type local counter reject
    ip daddr @reject4 counter reject
  }
}
EOF
nft -f /etc/runnerbox-spike.nft
nft list table inet runnerbox | grep -c reject | sed 's/^/reject rules: /'
echo "setup done"
