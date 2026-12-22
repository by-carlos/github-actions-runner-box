# shellcheck shell=bash
# node_exporter: with NODE_EXPORTER=yes, install the pinned version under its
# own user, listening on the box address only (design D15). Any other value
# changes nothing, except that a node_exporter this step installed earlier is
# turned off. Step contract: install/lib/common.sh.
#
# The unit is written here and not kept in install/systemd/, because the units
# step enables every unit it finds there.

# The pin: a release of https://github.com/prometheus/node_exporter and the
# SHA-256 its sha256sums.txt gives for the linux-amd64 tarball. While it is
# empty the step refuses to install anything.
NODE_EXPORTER_VERSION="1.13.1"
NODE_EXPORTER_SHA256="5c00c5234f1ee45900b25539a5a0ab82146a098c15c16a4ec3bc855b597a6477"

NODE_EXPORTER_URL=https://github.com/prometheus/node_exporter/releases/download
NODE_EXPORTER_USER=node_exporter
NODE_EXPORTER_UNIT=runnerbox-node-exporter.service
NODE_EXPORTER_PORT=9100

# node_exporter_address: the metrics page's address when one is set, else the
# address the box uses toward the internet.
node_exporter_address() {
	local listen
	listen=$(config_get METRICS_LISTEN)
	if [[ -n $listen ]]; then
		echo "${listen%:*}"
	else
		# A documentation address: the route is only looked up, nothing is sent.
		ip -4 -o route get 192.0.2.1 | sed -n 's/.* src \([0-9.]*\).*/\1/p'
	fi
}

node_exporter_unit() { # <binary> <address>
	cat <<-EOF
		# Written by the runner box installer (NODE_EXPORTER=yes, design D15).
		[Unit]
		Description=Runner box node_exporter
		After=network-online.target runnerbox-nft.service
		Wants=network-online.target

		[Service]
		User=$NODE_EXPORTER_USER
		Group=$NODE_EXPORTER_USER
		ExecStart=$1 --web.listen-address=$2:$NODE_EXPORTER_PORT
		Restart=on-failure
		RestartSec=10s
		ProtectSystem=strict
		ProtectHome=yes
		PrivateTmp=yes
		PrivateDevices=yes
		NoNewPrivileges=yes
		CapabilityBoundingSet=
		ProtectKernelTunables=yes
		ProtectKernelModules=yes
		ProtectControlGroups=yes
		RestrictNamespaces=yes
		RestrictSUIDSGID=yes
		LockPersonality=yes
		RestrictAddressFamilies=AF_UNIX AF_INET AF_NETLINK
		SystemCallArchitectures=native

		[Install]
		WantedBy=multi-user.target
	EOF
}

node_exporter_off() {
	local unit
	unit=$(rb_path "$RB_UNIT_DIR/$NODE_EXPORTER_UNIT")
	[[ -e $unit ]] || return 0
	run systemctl disable --now "$NODE_EXPORTER_UNIT"
	run rm -f -- "$unit"
	run systemctl daemon-reload
	say "node_exporter is turned off"
}

fetch_node_exporter() { # <binary path>
	local name=node_exporter-$NODE_EXPORTER_VERSION.linux-amd64 url
	# put_file renames a complete file into place, so an existing one is whole.
	[[ -f $(rb_path "$1") ]] && return 0
	url=$NODE_EXPORTER_URL/v$NODE_EXPORTER_VERSION/$name.tar.gz
	if dry_run; then
		run curl "$url" "(checked against SHA-256 $NODE_EXPORTER_SHA256, installed as $1)"
		return 0
	fi
	curl -fsSL --proto '=https' --retry 3 -o "$RB_TMP/$name.tar.gz" "$url"
	if ! sha256sum --check --status <<<"$NODE_EXPORTER_SHA256  $RB_TMP/$name.tar.gz"; then
		warn "$name.tar.gz does not match the pinned SHA-256; nothing was installed"
		return 1
	fi
	tar -xzf "$RB_TMP/$name.tar.gz" -C "$RB_TMP" --no-same-owner "$name/node_exporter"
	put_file "$RB_TMP/$name/node_exporter" "$1" 755 root:root
}

step_node_exporter() {
	local address binary ipv4='^([0-9]{1,3}\.){3}[0-9]{1,3}$'
	if [[ $(config_get NODE_EXPORTER) != yes ]]; then
		node_exporter_off
		return "$(step_result)"
	fi
	if [[ ! $NODE_EXPORTER_VERSION =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ||
		! $NODE_EXPORTER_SHA256 =~ ^[0-9a-f]{64}$ ]]; then
		warn "this release pins no node_exporter version and SHA-256; set NODE_EXPORTER=no"
		return 1
	fi
	address=$(node_exporter_address)
	if [[ ! $address =~ $ipv4 || $address == 0.0.0.0 ]]; then
		warn "no single IPv4 address for node_exporter to listen on (found '$address')"
		return 1
	fi
	if [[ $(config_get METRICS_LISTEN) == *":$NODE_EXPORTER_PORT" ]]; then
		warn "METRICS_LISTEN uses port $NODE_EXPORTER_PORT, which is node_exporter's; pick another"
		return 1
	fi

	binary=$RB_OPT/node_exporter/$NODE_EXPORTER_VERSION/node_exporter
	ensure_system_user "$NODE_EXPORTER_USER" /nonexistent
	ensure_dir "$RB_OPT/node_exporter" 755 root:root
	ensure_dir "$(dirname "$binary")" 755 root:root
	fetch_node_exporter "$binary"
	node_exporter_unit "$binary" "$address" >"$RB_TMP/$NODE_EXPORTER_UNIT"
	put_file "$RB_TMP/$NODE_EXPORTER_UNIT" "$RB_UNIT_DIR/$NODE_EXPORTER_UNIT" 644 root:root
	# Enabled last, so a run that failed in between starts it the next time.
	if [[ $RB_CHANGED == 1 ]] || ! systemctl is-enabled --quiet "$NODE_EXPORTER_UNIT" 2>/dev/null; then
		run systemctl daemon-reload
		run systemctl restart "$NODE_EXPORTER_UNIT"
		run systemctl enable "$NODE_EXPORTER_UNIT"
	fi
	return "$(step_result)"
}
