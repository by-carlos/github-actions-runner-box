#!/usr/bin/env bash
# Proxmox VM provisioner (design D12). Run as root on the hypervisor, from an
# unpacked release:
#
#   provision.sh --config <provisioner.env> --box-config <box.env> \
#       --release <runnerbox-VERSION.tar.gz> --key -  < app-key.pem
#   provision.sh ... --dry-run     print every command, change nothing
#
# It builds a fresh Ubuntu 24.04 VM, installs the box over SSH and runs
# `runnerbox doctor`. It never touches the host's bridges, sysctls or
# firewall. README.md says what the host and the network must provide.
#
# The App key comes on stdin (--key -) or from a file on a tmpfs. It goes over
# SSH straight into its place on the VM and is never written to a host disk.
#
# Exit codes: 0 ok, 1 a step failed, 2 bad usage, config or input file,
# 3 this host cannot build the box safely (the message names the fix),
# 4 doctor failed: a probe got through or the box is not sound,
# 5 the installer failed (its own exit code is printed).
set -euo pipefail
umask 022

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
INSTALL=$HERE/../../install
[[ -r $INSTALL/lib/config.sh ]] || {
	echo "provision: $INSTALL is missing: run this from an unpacked release" >&2
	exit 2
}
# The installer's own reader, checks and paths, so the two cannot disagree.
# shellcheck source=SCRIPTDIR/../../install/lib/config.sh
source "$INSTALL/lib/config.sh"
# shellcheck source=SCRIPTDIR/../../install/lib/common.sh
source "$INSTALL/lib/common.sh"

IMAGE_URL=https://cloud-images.ubuntu.com/noble/current
IMAGE=noble-server-cloudimg-amd64.img
CACHE=/var/cache/runnerbox
CI_USER=provision
STAGED=/run/runnerbox-staged # on the VM, a tmpfs
WAIT_TRIES=${RB_WAIT_TRIES:-450}
WAIT_SECONDS=${RB_WAIT_SECONDS:-2}

PROVISIONER_KEYS=(
	VMID VM_NAME VM_CORES VM_MEMORY_MB SYSTEM_DISK_GB STORAGE
	BRIDGE VLAN_TAG VM_ADDRESS VM_GATEWAY ADMIN_KEYS_SOURCE
)

usage() {
	echo "usage: provision.sh --config <file> --box-config <file> --release <tarball> --key <-|tmpfs file> [--dry-run]" >&2
	exit 2
}

log() { printf 'provision: %s\n' "$*"; }
die() { # <exit code> <message...>
	local code=$1
	shift
	printf 'provision: %s\n' "$*" >&2
	exit "$code"
}

# host <command...>: a command on the hypervisor; only printed in a dry run.
host() {
	if dry_run; then
		log "would run: $*"
		return 0
	fi
	log "run: $*"
	"$@"
}

# --- Config -------------------------------------------------------------------

# load_provisioner_config: read with the box config's reader and rules, under
# this script's own key list, into PV.
declare -A PV=()
load_provisioner_config() {
	local -a RB_CONFIG_KNOWN_KEYS=("${PROVISIONER_KEYS[@]}")
	local key
	config_load "$CONFIG_FILE" || exit 2
	for key in "${PROVISIONER_KEYS[@]}"; do
		PV[$key]=$(config_get "$key")
		[[ -n ${PV[$key]} || $key == VLAN_TAG ]] || die 2 "config error: $key is required"
	done
}

is_ipv4() {
	local octet='(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])'
	[[ $1 =~ ^$octet\.$octet\.$octet\.$octet$ ]]
}

ip_number() {
	local a b c d
	IFS=. read -r a b c d <<<"$1"
	echo "$(((a << 24) | (b << 16) | (c << 8) | d))"
}

# in_cidr <address> <address or CIDR>
in_cidr() {
	local base=${2%/*} bits=32 mask
	[[ $2 != */* ]] || bits=${2#*/}
	is_ipv4 "$base" && [[ $bits =~ ^([0-9]|[12][0-9]|3[0-2])$ ]] || return 1
	mask=$((bits == 0 ? 0 : (0xffffffff << (32 - bits)) & 0xffffffff))
	((($(ip_number "$1") & mask) == ($(ip_number "$base") & mask)))
}

check_provisioner_config() {
	local key number='^[1-9][0-9]{0,8}$' prefix=${PV[VM_ADDRESS]#*/}
	for key in VMID VM_CORES VM_MEMORY_MB SYSTEM_DISK_GB; do
		[[ ${PV[$key]} =~ $number ]] || die 2 "config error: $key must be a whole number above 0"
	done
	((PV[VMID] >= 100)) || die 2 "config error: VMID must be 100 or more"
	((PV[SYSTEM_DISK_GB] >= 10)) || die 2 "config error: SYSTEM_DISK_GB must be 10 or more"
	[[ ${PV[VM_NAME]} =~ ^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?$ ]] ||
		die 2 "config error: VM_NAME is not a host name"
	[[ ${PV[STORAGE]} =~ ^[A-Za-z][A-Za-z0-9_.-]*$ ]] || die 2 "config error: STORAGE is not a storage name"
	[[ ${PV[BRIDGE]} =~ ^[A-Za-z][A-Za-z0-9_]{0,9}$ ]] || die 2 "config error: BRIDGE is not a bridge name"
	if [[ -n ${PV[VLAN_TAG]} ]] && { [[ ! ${PV[VLAN_TAG]} =~ $number ]] || ((PV[VLAN_TAG] > 4094)); }; then
		die 2 "config error: VLAN_TAG must be 1 to 4094, or empty"
	fi
	VM_IP=${PV[VM_ADDRESS]%/*}
	if [[ ${PV[VM_ADDRESS]} != */* || ! $prefix =~ ^([1-9]|[12][0-9]|3[0-2])$ ]] || ! is_ipv4 "$VM_IP"; then
		die 2 "config error: VM_ADDRESS must be an IPv4 address with a prefix length"
	fi
	is_ipv4 "${PV[VM_GATEWAY]}" || die 2 "config error: VM_GATEWAY is not an IPv4 address"
}

check_box_config() {
	local memory unit=1
	config_check || exit 2
	[[ $(config_get GITHUB_APP_KEY_FILE) == "$RB_KEY_FILE" ]] ||
		die 2 "config error: GITHUB_APP_KEY_FILE must be $RB_KEY_FILE: the key is delivered straight there"
	[[ $(config_get SLOT_DISK_SHARED) != yes ]] ||
		die 2 "config error: SLOT_DISK_SHARED must be no: this provisioner always builds a slot disk"
	[[ $(config_get ADMIN_USER) != "$CI_USER" ]] ||
		die 2 "config error: ADMIN_USER cannot be $CI_USER, the provisioning account"
	is_ipv4 "$(config_get DNS_RESOLVER)" || die 2 "config error: DNS_RESOLVER is not an IPv4 address"
	# Design D6: the slot filesystem holds SLOTS x SLOT_DISK_GB.
	SLOT_DISK_TOTAL=$(($(config_get SLOTS) * $(config_get SLOT_DISK_GB)))
	memory=$(config_get SLOT_MEMORY_MAX)
	if [[ $memory =~ ^([1-9][0-9]*)([MG])$ ]]; then
		[[ ${BASH_REMATCH[2]} != G ]] || unit=1024
		memory=$((BASH_REMATCH[1] * unit * $(config_get SLOTS) + 1024))
		((PV[VM_MEMORY_MB] >= memory)) ||
			log "warning: VM_MEMORY_MB is below $memory (SLOTS x SLOT_MEMORY_MAX plus 1024 for the box, design D7)"
	fi
}

# --- Input files --------------------------------------------------------------

check_inputs() {
	local name listing
	name=$(basename -- "$RELEASE")
	[[ $name =~ ^(runnerbox-[A-Za-z0-9][A-Za-z0-9._-]*)\.tar\.gz$ ]] ||
		die 2 "--release must be named runnerbox-<version>.tar.gz"
	TOP=${BASH_REMATCH[1]}
	listing=$(tar -tzf "$RELEASE") || die 2 "cannot read the release $RELEASE"
	grep -qxF -- "$TOP/install/install.sh" <<<"$listing" ||
		die 2 "$name does not hold $TOP/install/install.sh"
	grep -qE '^[^#[:space:]]' "${PV[ADMIN_KEYS_SOURCE]}" 2>/dev/null ||
		die 2 "no SSH public key in ${PV[ADMIN_KEYS_SOURCE]} (ADMIN_KEYS_SOURCE)"
	! grep -q 'PRIVATE KEY' "${PV[ADMIN_KEYS_SOURCE]}" ||
		die 2 "ADMIN_KEYS_SOURCE holds a private key; it must hold public keys only"
}

# read_key: the App key into memory, before anything is built. Tracing goes
# off for good first, so `bash -x` cannot print it.
APP_KEY=""
read_key() {
	{ set +x; } 2>/dev/null
	if [[ $KEY_SOURCE == - ]]; then
		[[ ! -t 0 ]] || die 2 "--key - reads the App key from stdin: pipe it in"
		APP_KEY=$(cat)
	else
		[[ -f $KEY_SOURCE && ! -L $KEY_SOURCE ]] || die 2 "the App key $KEY_SOURCE is not a regular file"
		on_tmpfs "$KEY_SOURCE" ||
			die 2 "the App key is on a disk, where snapshots and backups keep it: use --key - or a file on a tmpfs such as /run, and treat this copy as exposed"
		APP_KEY=$(<"$KEY_SOURCE")
	fi
	[[ $APP_KEY == *'PRIVATE KEY-----'* ]] || die 2 "the App key is not a PEM private key"
}

on_tmpfs() { [[ $(findmnt -n -o FSTYPE -T "$1") == @(tmpfs|ramfs) ]]; }

# --- Host preflight: reads only -----------------------------------------------

problem() { # <what> <fix>
	printf 'provision: preflight: %s\n  fix: %s\n' "$1" "$2" >&2
	PROBLEMS=$((PROBLEMS + 1))
}

rp_filter() { cat "$(rb_path "/proc/sys/net/ipv4/conf/$1/rp_filter")" 2>/dev/null || echo unreadable; }

RP_FIX="set net.ipv4.conf.all, default and * .rp_filter to 1 (README.md, Reverse-path filtering)"

preflight() {
	local command name value source="" item trusted=0 routes
	PROBLEMS=0
	[[ $(id -u) == 0 ]] || problem "not running as root" "run this as root on the hypervisor"
	for command in qm pvesh wget socat ssh ssh-keygen findmnt ip shred; do
		command -v "$command" >/dev/null || problem "$command is not installed" "run this on a Proxmox VE host"
	done
	on_tmpfs "$(rb_path /run)" || problem "/run is not a tmpfs" "use a host where it is"
	[[ -d $(rb_path "/sys/class/net/${PV[BRIDGE]}/bridge") ]] ||
		problem "${PV[BRIDGE]} is not a bridge on this host" "set BRIDGE to an existing bridge"

	# A tagged NIC gives this host an interface on the CI VLAN (design D8).
	if [[ -n ${PV[VLAN_TAG]} ]]; then
		for name in all default; do
			value=$(rp_filter "$name")
			[[ $value == 1 ]] ||
				problem "reverse-path filtering is not strict: $name reads $value" "$RP_FIX"
		done
	fi

	# The box's own firewall admits SSH from TRUSTED_SSH_CIDR only, so an
	# install from outside it would be cut off half-way.
	routes=$(ip -4 route get "$VM_IP" 2>/dev/null) || routes=""
	[[ ! $routes =~ src\ ([0-9.]+) ]] || source=${BASH_REMATCH[1]}
	while IFS= read -r item; do
		if [[ -n $source ]] && in_cidr "$source" "$item"; then trusted=1; fi
	done < <(config_list TRUSTED_SSH_CIDR)
	[[ $trusted == 1 ]] ||
		problem "this host's address towards the VM (${source:-unknown}) is not in TRUSTED_SSH_CIDR" \
			"add it to TRUSTED_SSH_CIDR in the box config, and to the router's or firewall's SSH rule"

	((PROBLEMS == 0)) && return 0
	if dry_run; then
		log "preflight: $PROBLEMS problem(s); a real run would stop here with exit code 3"
		return 0
	fi
	die 3 "$PROBLEMS problem(s), nothing was changed"
}

# --- Building the VM ----------------------------------------------------------

fetch_image() {
	local image=$CACHE/$IMAGE want
	if dry_run; then
		host wget -q -O "$WORK/SHA256SUMS" "$IMAGE_URL/SHA256SUMS"
		host wget -q -O "$image" "$IMAGE_URL/$IMAGE"
		log "would check the SHA-256 of $image"
		return 0
	fi
	host wget -q -O "$WORK/SHA256SUMS" "$IMAGE_URL/SHA256SUMS"
	want=$(awk -v name="$IMAGE" '$2 == name || $2 == "*" name { print $1 }' "$WORK/SHA256SUMS")
	[[ $want =~ ^[0-9a-f]{64}$ ]] || die 1 "no SHA-256 for $IMAGE in Ubuntu's SHA256SUMS"
	if [[ ! -f $(rb_path "$image") ]] || ! image_matches "$(rb_path "$image")" "$want"; then
		mkdir -p -- "$(rb_path "$CACHE")"
		host wget -q -O "$(rb_path "$image").part" "$IMAGE_URL/$IMAGE"
		image_matches "$(rb_path "$image").part" "$want" || {
			rm -f -- "$(rb_path "$image").part"
			die 1 "the SHA-256 of $IMAGE does not match; nothing was built"
		}
		mv -f -- "$(rb_path "$image").part" "$(rb_path "$image")"
	fi
	log "image $IMAGE: SHA-256 ok"
}

image_matches() { [[ $(sha256sum <"$1") == "$2 "* ]]; }

create_vm() {
	local id=${PV[VMID]} net="virtio,bridge=${PV[BRIDGE]}"
	[[ -z ${PV[VLAN_TAG]} ]] || net+=",tag=${PV[VLAN_TAG]}"
	# Fails when the id is taken anywhere in the cluster.
	host pvesh get /cluster/nextid --vmid "$id" ||
		die 3 "VM id $id is not free; nothing was changed. Set VMID to a free id"
	fetch_image
	CREATED=1
	# backup=0 on both disks: no backup job copies their content (design D3).
	host qm create "$id" --name "${PV[VM_NAME]}" --ostype l26 --onboot 1 \
		--cpu host --cores "${PV[VM_CORES]}" --memory "${PV[VM_MEMORY_MB]}" \
		--scsihw virtio-scsi-single \
		--scsi0 "${PV[STORAGE]}:0,import-from=$(rb_path "$CACHE/$IMAGE"),backup=0,discard=on" \
		--scsi1 "${PV[STORAGE]}:$SLOT_DISK_TOTAL,backup=0,discard=on" \
		--ide2 "${PV[STORAGE]}:cloudinit" --boot order=scsi0 \
		--serial0 socket --vga serial0 \
		--net0 "$net" \
		--ciuser "$CI_USER" --sshkeys "$WORK/id.pub" \
		--ipconfig0 "ip=${PV[VM_ADDRESS]},gw=${PV[VM_GATEWAY]}" \
		--nameserver "$(config_get DNS_RESOLVER)"
	host qm disk resize "$id" scsi0 "${PV[SYSTEM_DISK_GB]}G"
	host qm start "$id"
	STARTED=1
	watch_console
}

# check_vlan_interfaces: the interfaces the tag made must be strict too: systemd
# applies the sysctl files to each new interface, a moment after it appears
# (design D8), so this runs once the VM is up and before anything is copied to
# it. Stops the VM when one is not strict.
check_vlan_interfaces() {
	local net own path name value bad=""
	[[ -n ${PV[VLAN_TAG]} ]] || return 0
	if dry_run; then
		log "would check that the interfaces of VLAN ${PV[VLAN_TAG]} read rp_filter = 1, else stop the VM"
		return 0
	fi
	net=$(rb_path /sys/class/net)
	own=${PV[BRIDGE]}v${PV[VLAN_TAG]}
	if [[ ! -d $net/$own ]] && [[ $(cat "$net/${PV[BRIDGE]}/bridge/vlan_filtering") != 1 ]]; then
		bad=" $own is missing"
	fi
	for path in "$net/$own" "$net/$own"/brif/* "$net/${PV[BRIDGE]}.${PV[VLAN_TAG]}"; do
		[[ -e $path ]] || continue
		name=${path##*/}
		value=$(rp_filter "$name")
		[[ $value == 1 ]] || bad+=" $name=$value"
	done
	[[ -n $bad ]] || {
		log "the VLAN's interfaces on this host are strict (rp_filter = 1)"
		return 0
	}
	host qm stop "${PV[VMID]}"
	die 3 "reverse-path filtering is not strict on the VLAN's interfaces:$bad; the VM is stopped. Fix: $RP_FIX"
}

# --- Talking to the VM --------------------------------------------------------

# The VM prints its SSH host keys on the serial console at the end of its first
# boot. Taking them from there, not from the network, means nothing else on the
# segment can pose as the VM and be handed the App key.
watch_console() {
	local socket
	socket=$(rb_path "/var/run/qemu-server/${PV[VMID]}.serial0")
	if dry_run; then
		log "would read the VM's SSH host key from its serial console ($socket)"
		return 0
	fi
	socat -u "UNIX-CONNECT:$socket" "CREATE:$WORK/console" </dev/null &
	CONSOLE_PID=$!
}

wait_for_vm() {
	local try key=""
	dry_run && return 0
	log "waiting for the VM's first boot"
	for ((try = 0; try < WAIT_TRIES; try++)); do
		key=$(host_key)
		[[ -z $key ]] || break
		sleep "$WAIT_SECONDS"
	done
	[[ -n $key ]] || die 1 "the VM printed no SSH host key on its console; look at it with: qm terminal ${PV[VMID]}"
	kill "$CONSOLE_PID" 2>/dev/null || true
	printf '%s %s\n' "$VM_IP" "$key" >"$WORK/known_hosts"
	for ((try = 0; try < 15; try++)); do
		vm true </dev/null 2>/dev/null && return 0
		sleep "$WAIT_SECONDS"
	done
	vm true </dev/null || die 1 "no SSH to $VM_IP; let this host reach the VM's port 22 (router or firewall rule), then start again"
}

# host_key: the ed25519 key, once the whole block is on the console.
host_key() {
	[[ -f $WORK/console ]] || return 0
	tr -d '\r\000' <"$WORK/console" | awk '
		/-----BEGIN SSH HOST KEY KEYS-----/ { inside = 1; next }
		/-----END SSH HOST KEY KEYS-----/ { if (inside && key != "") print key; exit }
		inside && $1 == "ssh-ed25519" && $2 ~ /^AAAA[A-Za-z0-9+\/=]+$/ { key = $1 " " $2 }'
}

# vm <script>: run it as root on the VM; stdin goes through to it.
vm() {
	ssh -F /dev/null -i "$WORK/id" -o IdentitiesOnly=yes -o BatchMode=yes \
		-o StrictHostKeyChecking=yes -o "UserKnownHostsFile=$WORK/known_hosts" \
		-o ForwardAgent=no -o ConnectTimeout=5 -o ServerAliveInterval=15 -o LogLevel=ERROR \
		"$CI_USER@$VM_IP" "sudo -n bash -c $(printf '%q' "$1")"
}

# on_vm <what> <script>: a named step on the VM; stdin goes through to it.
on_vm() {
	if dry_run; then
		log "would, on the VM, $1:"
		printf '    %s\n' "${2//$'\n'/$'\n'    }"
		return 0
	fi
	log "on the VM: $1"
	vm "$2" || die 1 "failed on the VM: $1"
}

# store <path> <mode>: the script that writes stdin to a file.
store() {
	printf 'set -e; mkdir -p %q; umask 077; cat >%q; test -s %q; chmod %s %q' \
		"$(dirname -- "$1")" "$1" "$1" "$2" "$1"
}

# What the installer's preflight expects: no IPv6, and the slot disk as XFS
# with project quotas. The slot disk is the VM's one blank disk.
# shellcheck disable=SC2016 # expanded on the VM
PREPARE='set -eu
cloud-init status --wait >/dev/null || [ $? -eq 2 ]
printf "net.ipv6.conf.%s.disable_ipv6 = 1\n" all default lo >/etc/sysctl.d/90-runnerbox-no-ipv6.conf
sysctl -q -p /etc/sysctl.d/90-runnerbox-no-ipv6.conf
blank=""
for disk in $(lsblk -dnpo NAME,TYPE | awk "\$2 == \"disk\" { print \$1 }"); do
  [ "$(lsblk -nro NAME "$disk" | wc -l)" -eq 1 ] || continue
  if blkid -p "$disk" >/dev/null; then continue; fi
  blank="$blank $disk"
done
set -- $blank
[ $# -eq 1 ] || { echo "expected one blank disk, found $#:$blank" >&2; exit 1; }
command -v mkfs.xfs >/dev/null || apt-get install -y -q xfsprogs
mkfs.xfs -q -L rbslots "$1"
mkdir -p /srv/runnerbox/slots
echo "LABEL=rbslots /srv/runnerbox/slots xfs defaults,prjquota,nodev,nosuid 0 2" >>/etc/fstab
mount /srv/runnerbox/slots'

# The sysctl alone does not survive a reboot: systemd-networkd turns IPv6 back on
# for a card it gives a link-local address. eth0 is cloud-init's name for it.
KEEP_IPV6_OFF='set -eu
mkdir -p /etc/netplan
printf "%s\n" "network:" "  version: 2" "  ethernets:" "    eth0:" \
  "      link-local: []" "      accept-ra: false" >/etc/netplan/90-runnerbox-no-ipv6.yaml
chmod 600 /etc/netplan/90-runnerbox-no-ipv6.yaml
netplan generate'

# Root logs in on the serial console without a password: no other way in is
# left once the installer has run. So the right to open this VM's console on
# the host is root on the VM.
# shellcheck disable=SC2016 # $TERM is for systemd on the VM
CONSOLE='set -eu
dir=/etc/systemd/system/serial-getty@ttyS0.service.d
mkdir -p "$dir"
printf "%s\n" "[Service]" "ExecStart=" \
  "ExecStart=-/sbin/agetty --autologin root --keep-baud 115200,57600,38400,9600 - \$TERM" \
  >"$dir/runnerbox-autologin.conf"
systemctl daemon-reload
systemctl restart serial-getty@ttyS0.service'

copy_files() {
	local key_script
	on_vm "unpack the release in /root/$TOP" "tar -xzf - -C /root --no-same-owner" <"$RELEASE"
	on_vm "store the box config on a tmpfs" "$(store "$STAGED/box.env" 600)" <"$BOX_CONFIG"
	on_vm "store the administrator's public keys" \
		"$(store "$(config_get ADMIN_SSH_KEYS_FILE)" 644)" <"${PV[ADMIN_KEYS_SOURCE]}"

	# Through a pipe from a shell builtin: a here-string could reach a disk,
	# and an argument would show in the process list.
	key_script=$(store "$RB_KEY_FILE" 600)
	if dry_run; then
		on_vm "store the App key from the pipe" "$key_script"
		return 0
	fi
	printf '%s\n' "$APP_KEY" | on_vm "store the App key from the pipe" "$key_script"
	APP_KEY=""
	# Belt and braces: the control is that this copy was never on a disk.
	[[ $KEY_SOURCE == - ]] || shred -u -- "$KEY_SOURCE"
}

# The install and doctor share one root session: the installer takes sudo and
# SSH away from the provisioning account, so there is no second one.
install_box() {
	local script rc=0
	script="/root/$TOP/install/install.sh --config $STAGED/box.env; rc=\$?
rm -f $STAGED/box.env
echo \"provision: installer exit code \$rc\"
case \$rc in 0 | 4) ;; *) exit 5 ;; esac
$RB_COMMAND doctor; doctor=\$?
echo \"provision: doctor exit code \$doctor\"
[ \$rc -eq 0 ] && [ \$doctor -eq 0 ] || exit 4"
	if dry_run; then
		on_vm "install the box and run doctor" "$script"
		return 0
	fi
	log "on the VM: install the box and run doctor"
	vm "$script" </dev/null || rc=$?
	case $rc in
	0) ;;
	4) die 4 "doctor failed: do not use this box until the outside layer holds (README.md, When doctor fails)" ;;
	5) die 5 "the installer failed; its exit code and message are above" ;;
	*) die 1 "the SSH session to the VM ended early (exit $rc); the state of the install is unknown" ;;
	esac
}

# --- Main ---------------------------------------------------------------------

CONFIG_FILE="" BOX_CONFIG="" RELEASE="" KEY_SOURCE="" DRY_RUN=0
CREATED=0 STARTED=0 CONSOLE_PID="" WORK=""
while [[ $# -gt 0 ]]; do
	case $1 in
	--config | --box-config | --release | --key)
		[[ $# -ge 2 && -n $2 ]] || usage
		case $1 in
		--config) CONFIG_FILE=$2 ;;
		--box-config) BOX_CONFIG=$2 ;;
		--release) RELEASE=$2 ;;
		--key) KEY_SOURCE=$2 ;;
		esac
		shift
		;;
	--dry-run) DRY_RUN=1 ;;
	*) usage ;;
	esac
	shift
done
[[ -n $CONFIG_FILE && -n $BOX_CONFIG && -n $RELEASE ]] || usage
[[ -n $KEY_SOURCE || $DRY_RUN == 1 ]] || usage

on_exit() {
	local rc=$?
	trap - EXIT
	[[ -z $CONSOLE_PID ]] || kill "$CONSOLE_PID" 2>/dev/null || true
	if ! dry_run && [[ -n $WORK ]]; then
		rm -rf -- "$WORK"
	fi
	if [[ $rc != 0 && $CREATED == 1 ]] && ! dry_run; then
		log "VM ${PV[VMID]} was left as it is$([[ $STARTED == 1 ]] || echo " (never started)"). To start over: qm stop ${PV[VMID]}; qm destroy ${PV[VMID]} --purge" >&2
	fi
	exit "$rc"
}
trap on_exit EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

load_provisioner_config
config_load "$BOX_CONFIG" || exit 2
check_provisioner_config
check_box_config
check_inputs
if dry_run; then
	WORK=$(rb_path /run/runnerbox-provision)
	preflight
else
	preflight
	read_key
	# A private directory on a tmpfs, for the throwaway SSH key pair.
	WORK=$(umask 077 && mktemp -d "$(rb_path /run/runnerbox-provision.XXXXXX)")
fi

host ssh-keygen -q -t ed25519 -N "" -C "$CI_USER" -f "$WORK/id"
create_vm
wait_for_vm
check_vlan_interfaces
on_vm "turn IPv6 off and prepare the slot disk" "$PREPARE" </dev/null
on_vm "keep IPv6 off after a reboot" "$KEEP_IPV6_OFF" </dev/null
on_vm "log root in on the serial console" "$CONSOLE" </dev/null
copy_files
install_box

if dry_run; then
	log "done (dry run, nothing changed)"
else
	log "done: VM ${PV[VMID]} runs the box, and every doctor check passed"
fi
