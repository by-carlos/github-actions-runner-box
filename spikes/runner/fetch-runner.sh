#!/bin/sh
# Runner spike (design §7-S3), once per runner version. Run as root on the
# test VM:  sudo sh fetch-runner.sh <runner.pin>
# Downloads the pinned runner, checks it against the pin and unpacks it
# root-owned and read-only for everyone else under /opt/runnerbox/runner.
set -eu
[ "$(id -u)" = 0 ] || { echo "run as root"; exit 2; }
PIN=${1:?usage: fetch-runner.sh <runner.pin>}
VERSION=$(sed -n 's/^VERSION=\([0-9][0-9.]*\)$/\1/p' "$PIN")
SHA256=$(sed -n 's/^SHA256=\([0-9a-f]\{64\}\)$/\1/p' "$PIN")
if [ -z "$VERSION" ] || [ -z "$SHA256" ]; then echo "bad pin file"; exit 2; fi
BASE=/opt/runnerbox/runner; TREE=$BASE/$VERSION
FILE=actions-runner-linux-x64-$VERSION.tar.gz
umask 022
install -d -m 0755 /opt/runnerbox $BASE
tmp=$(mktemp -d); trap 'rm -rf "$tmp" "$TREE.new"' EXIT
curl -fsSL -o "$tmp/$FILE" "https://github.com/actions/runner/releases/download/v$VERSION/$FILE"
(cd "$tmp" && echo "$SHA256  $FILE" | sha256sum -c -)
rm -rf "$TREE.new"; mkdir "$TREE.new"
tar -xzf "$tmp/$FILE" -C "$TREE.new" --no-same-owner
chmod -R a+rX,go-w "$TREE.new"
rm -rf "$TREE"; mv "$TREE.new" "$TREE"
ln -sfn "$VERSION" $BASE/current
echo "unpacked $VERSION: $(du -sm "$TREE" | cut -f1) MiB, $(find "$TREE" -type f | wc -l) files"
echo "files not owned by root or writable by others: $(find "$TREE" \( ! -uid 0 -o -perm /022 \) ! -type l | wc -l)"
