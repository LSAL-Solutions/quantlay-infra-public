#!/bin/sh
# Run on Spark2. This registers only TensorLens exports; it never reloads
# unrelated entries from /etc/exports or restarts the existing NFS server.
set -eu
test "$(hostname -s)" = spark2
source_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
target=/etc/exports.d/tensorlens-ml.exports
test -d /home/leoc619/quantmodel-data/tensorlens-ml
mount_unit=srv-nfs-tensorlens-artifacts.mount
unit_target=/etc/systemd/system/$mount_unit
if test -e "$unit_target" && ! cmp -s "$source_dir/$mount_unit" "$unit_target"; then
    echo "Existing TensorLens artifact mount configuration differs; review it first." >&2
    exit 1
fi
if test -e "$target" && ! cmp -s "$source_dir/nfs-exports.conf" "$target"; then
    echo "Existing TensorLens export configuration differs; review it first." >&2
    exit 1
fi
sudo -n install -d -m 0755 /srv/nfs/tensorlens/artifacts
sudo -n install -m 0644 "$source_dir/$mount_unit" "$unit_target"
sudo -n systemctl daemon-reload
sudo -n systemctl enable --now "$mount_unit"
mountpoint -q /srv/nfs/tensorlens/artifacts
sudo -n install -m 0644 "$source_dir/nfs-exports.conf" "$target"
for client in 10.10.12.1/32 10.10.12.2/32; do
    sudo -n exportfs -i -o ro,sync,no_subtree_check,root_squash,sec=sys,fsid=7101 "$client:/home/leoc619/quantmodel-data"
    sudo -n exportfs -i -o rw,sync,no_subtree_check,root_squash,sec=sys,fsid=7102 "$client:/srv/nfs/tensorlens/artifacts"
done
