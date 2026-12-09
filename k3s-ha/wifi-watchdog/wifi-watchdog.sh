#!/bin/sh
# Reconnect the WiFi when NetworkManager has given up on it. The mt7925e firmware drops ("Message 00130035
# timeout") and NetworkManager then marks the connection failed (no-secrets) and never retries: 2026-10-04 (all
# sites down for hours), -05, -07 and -08 (cluster DNS lost the internet, CI queued). WiFi is each node's only way
# to the internet; the cluster's own traffic rides the CX7 fabric and never depends on it.
set -eu
DEV=${WIFI_DEV:-wlP9s9}
CON=${WIFI_CON:-SpectrumSetup-44}
state=$(nmcli -t -f DEVICE,STATE dev | awk -F: -v d="$DEV" '$1 == d {print $2}')
[ "$state" = connected ] && exit 0
logger -t wifi-watchdog "$DEV is ${state:-missing}; bringing $CON up"
if nmcli --wait 60 con up "$CON" ifname "$DEV" >/dev/null; then
  logger -t wifi-watchdog "$DEV reconnected"
else
  logger -t wifi-watchdog "$DEV did not reconnect; trying again next minute"
  exit 1
fi
