#!/bin/sh
# Spike S4: hypervisor side, run as root on the Proxmox host, one subcommand
# per operator-approved step:
#   ssh root@<hypervisor> 'sh -s' -- <subcommand> [args] < hv.sh
#
#   inventory                         read-only: VM ids, bridges, storage
#   prepare                           download and SHA256-check both images,
#                                     set a random root password and install
#                                     run.sh + candidate.uci offline (the VMs
#                                     never boot with a password unset)
#   create <vmid-fw3> <vmid-fw4>      internal bridge with no port, two VMs on
#                                     it only (two NICs each: lan, wan), start
#   collect <vmid>                    once stopped: tar of /root/spike/out
#                                     from its disk, read-only, to stdout
#   netlist <vmid-fw3> <vmid-fw4>     NIC names per VM and bridge members
#   teardown <vmid-fw3> <vmid-fw4>    destroy both VMs, delete the bridge and
#                                     the work folder
#
# prepare expects candidate.uci and run.sh already copied to $D.
set -eu

D=/var/tmp/runnerbox-s4
BR=vmbrs4
STORE=local-zfs
V3=21.02.7
V4=25.12.7
SUM3=39f8e1f629cfe1db985809639c2cd1de88db119544144740d968d0b6784a9d6f
SUM4=968ef1e1c9aaa312048a13f175c9fe98de758b304fffa08cb9e61e182fca4821

img() { echo "openwrt-$1-x86-64-generic-ext4-combined.img"; }

inventory() {
	qm list
	echo "--- bridges"
	ip -br link show type bridge
	echo "--- storage"
	pvesm status --storage "$STORE"
	echo "--- $BR exists?"
	ip link show "$BR" >/dev/null 2>&1 && echo yes || echo no
	echo "--- $D exists?"
	[ -e "$D" ] && echo yes || echo no
}

prep_one() { # version sha256
	f=$(img "$1")
	wget -q -O "$f.gz" "https://downloads.openwrt.org/releases/$1/targets/x86/64/$f.gz"
	echo "$2  $f.gz" | sha256sum -c -
	# OpenWrt images carry trailing padding: gunzip warns and exits 2.
	gunzip -c "$f.gz" > "$f" || [ $? -eq 2 ]
	loop=$(losetup -fP --show "$f")
	mkdir -p mnt
	mount "${loop}p2" mnt
	pw=$(head -c 24 /dev/urandom | base64)
	hash=$(openssl passwd -6 "$pw")
	unset pw
	sed -i "s|^root:[^:]*:|root:$hash:|" mnt/etc/shadow
	# shellcheck disable=SC2016 # a literal $6$ prefix
	grep -q '^root:\$6\$' mnt/etc/shadow
	mkdir -p mnt/root/spike
	cp candidate.uci run.sh mnt/root/spike/
	sed -i 's|^exit 0$|sh /root/spike/run.sh \&\nexit 0|' mnt/etc/rc.local
	grep -q 'spike/run.sh' mnt/etc/rc.local
	umount mnt
	losetup -d "$loop"
	echo "prepared $f (root password set, random, not kept)"
}

prepare() {
	cd "$D"
	[ -f candidate.uci ] && [ -f run.sh ]
	prep_one "$V3" "$SUM3"
	prep_one "$V4" "$SUM4"
}

mkvm() { # vmid name image
	qm create "$1" --name "$2" --memory 256 --cores 1 --ostype l26 \
		--serial0 socket --vga serial0 --scsihw virtio-scsi-pci \
		--scsi0 "$STORE:0,import-from=$D/$3,backup=0" --boot order=scsi0 \
		--net0 "virtio,bridge=$BR,firewall=0" \
		--net1 "virtio,bridge=$BR,firewall=0" --onboot 0
}

create() {
	if ! ip link show "$BR" >/dev/null 2>&1; then
		ip link add name "$BR" type bridge
		sysctl -qw "net.ipv6.conf.$BR.disable_ipv6=1" || true
		ip link set "$BR" up
	fi
	mkvm "$1" s4-openwrt-fw3 "$(img "$V3")"
	mkvm "$2" s4-openwrt-fw4 "$(img "$V4")"
	qm start "$1"
	qm start "$2"
	for i in $(seq 1 60); do
		s3=$(qm status "$1" | awk '{print $2}')
		s4=$(qm status "$2" | awk '{print $2}')
		[ "$s3" = stopped ] && [ "$s4" = stopped ] && { echo "both stopped after ~$((i * 5))s"; return 0; }
		sleep 5
	done
	echo "timeout: fw3=$s3 fw4=$s4" >&2
	return 1
}

collect() {
	[ "$(qm status "$1" | awk '{print $2}')" = stopped ]
	dev=$(pvesm path "$STORE:vm-$1-disk-0")
	m=$(mktemp -d)
	mount -o ro,noload "$dev-part2" "$m"
	tar -C "$m/root/spike" -cf - out
	umount "$m"
	rmdir "$m"
}

netlist() {
	for id in "$@"; do
		echo "VM $id:"
		qm config "$id" | grep '^net' | sed 's/=[0-9A-Fa-f:]\{17\}/=<mac>/'
	done
	echo "bridge $BR members:"
	ip -br link show master "$BR" | awk '{print $1}'
}

teardown() {
	for id in "$@"; do
		qm status "$id" >/dev/null 2>&1 && qm destroy "$id" --purge
	done
	ip link show "$BR" >/dev/null 2>&1 && ip link del "$BR"
	rm -rf "$D"
	echo "--- after"
	qm list
	ip -br link show type bridge
}

cmd=$1
shift
case "$cmd" in
inventory | prepare | create | collect | netlist | teardown) "$cmd" "$@" ;;
*) echo "unknown subcommand: $cmd" >&2; exit 2 ;;
esac
