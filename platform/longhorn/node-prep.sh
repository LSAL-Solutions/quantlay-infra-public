#!/bin/sh
# Prepare a Spark for Longhorn (v1 data engine). Run once on each node, as root, before the HelmRelease lands:
#   sudo sh platform/longhorn/node-prep.sh
# Safe to run again. What Longhorn needs from the host (its "Installation Requirements"):
#   - open-iscsi with iscsid running: each volume's engine exposes it to the node as an iSCSI device;
#   - nfs-common: only for ReadWriteMany volumes, installed now so they work when wanted;
#   - multipathd must not claim the iSCSI disks Longhorn creates (they appear as /dev/sdX): mounts then fail
#     with "already mounted or mount point busy". The root NVMe is /dev/nvme*, so ignoring sd* is safe here;
#   - the data path, /var/lib/longhorn, on the NVMe root filesystem.
set -eu

[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)" >&2; exit 1; }

apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq open-iscsi nfs-common
systemctl enable --now iscsid
modprobe iscsi_tcp
echo iscsi_tcp > /etc/modules-load.d/longhorn.conf

if systemctl is-active --quiet multipathd; then
  if [ ! -e /etc/multipath.conf ] || ! grep -q '^[[:space:]]*blacklist[[:space:]]*{' /etc/multipath.conf; then
    printf '\n# Longhorn: its iSCSI volumes are /dev/sdX; the root disk is NVMe.\nblacklist {\n    devnode "^sd[a-z0-9]+"\n}\n' \
      >> /etc/multipath.conf
    systemctl restart multipathd
    echo "multipathd: sd* devices blacklisted"
  elif ! grep -q 'devnode "\^sd\[a-z0-9\]+"' /etc/multipath.conf; then
    echo "multipathd: /etc/multipath.conf already has a blacklist section; add this line inside it, then" >&2
    echo '  systemctl restart multipathd:      devnode "^sd[a-z0-9]+"' >&2
    exit 1
  fi
fi

mkdir -p /var/lib/longhorn
echo "--- $(hostname): ready for Longhorn"
systemctl is-active iscsid
df -h /var/lib/longhorn
