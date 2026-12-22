# shellcheck shell=bash
# Packages: Docker CE from Docker's apt repository with the rootless extras,
# and the distro packages the controller and slots need (design D10 step 2).
# Step contract: install/lib/common.sh.

RB_DOCKER_REPO=https://download.docker.com/linux/ubuntu
RB_DOCKER_KEYRING=/etc/apt/keyrings/docker.asc
# Docker's published apt signing key (docs.docker.com, "Install on Ubuntu").
RB_DOCKER_FINGERPRINT=9DC858229FC7DD38854AE2D88D81803C0EBFCD88

RB_BASE_PACKAGES=(ca-certificates curl gnupg)
RB_PACKAGES=(
	docker-ce docker-ce-cli containerd.io docker-ce-rootless-extras
	uidmap slirp4netns xfsprogs nftables
	python3-jwt python3-cryptography
	jq git libicu74
	keyutils # the slot reset clears the slot user's keyrings
)

# missing_packages <name...>: print the ones dpkg does not have installed.
missing_packages() {
	local name status
	for name in "$@"; do
		status=$(dpkg-query -W -f='${db:Status-Status}' "$name" 2>/dev/null) || status=""
		[[ $status == installed ]] || echo "$name"
	done
}

_apt() {
	run env DEBIAN_FRONTEND=noninteractive NEEDRESTART_SUSPEND=1 \
		apt-get -q -y -o DPkg::Lock::Timeout=300 -o Dpkg::Options::=--force-confold "$@"
}

_docker_repository() {
	local key=$RB_TMP/docker.asc found
	if [[ ! -f $(rb_path "$RB_DOCKER_KEYRING") ]]; then
		if dry_run; then
			run curl "$RB_DOCKER_REPO/gpg" "(checked against fingerprint $RB_DOCKER_FINGERPRINT)"
		else
			curl -fsSL --proto '=https' --retry 3 -o "$key" "$RB_DOCKER_REPO/gpg"
			found=$(gpg --homedir "$RB_TMP" --batch --show-keys --with-colons "$key" 2>/dev/null |
				awk -F: '$1 == "fpr" && !seen { print $10; seen = 1 }')
			if [[ $found != "$RB_DOCKER_FINGERPRINT" ]]; then
				warn "Docker's apt key has fingerprint '$found', expected $RB_DOCKER_FINGERPRINT"
				return 1
			fi
			put_file "$key" "$RB_DOCKER_KEYRING" 644 root:root
		fi
	fi
	# noble is Ubuntu 24.04, the only OS preflight accepts.
	echo "deb [arch=amd64 signed-by=$RB_DOCKER_KEYRING] $RB_DOCKER_REPO noble stable" >"$RB_TMP/docker.list"
	put_file "$RB_TMP/docker.list" /etc/apt/sources.list.d/docker.list 644 root:root
}

step_packages() {
	local unit
	local -a missing
	mapfile -t missing < <(missing_packages "${RB_BASE_PACKAGES[@]}")
	if ((${#missing[@]})); then
		_apt update
		_apt install "${missing[@]}"
	fi

	_docker_repository
	mapfile -t missing < <(missing_packages "${RB_PACKAGES[@]}")
	if ((${#missing[@]})); then
		_apt update
		_apt install "${missing[@]}"
	fi

	# Each slot runs its own rootless daemon; the box never needs a rootful one.
	for unit in docker.socket docker.service containerd.service; do
		if dry_run; then
			say "would disable $unit if it is enabled"
		elif systemctl is-enabled --quiet "$unit" 2>/dev/null; then
			run systemctl disable --now "$unit"
		fi
	done
	return "$(step_result)"
}
