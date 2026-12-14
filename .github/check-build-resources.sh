#!/bin/bash
set -euo pipefail

uptime
if [[ $(uname -s) == Darwin ]]; then
  stats=$(/usr/bin/memory_pressure)
  printf '%s\n' "$stats"
  percent=$(awk '/System-wide memory free percentage/ {gsub(/%/, "", $NF); print $NF}' <<< "$stats")
  bytes=$(/usr/sbin/sysctl -n hw.memsize)
  available=$((bytes / 1024 / 1024 * percent / 100))
  cores=$(/usr/sbin/sysctl -n hw.logicalcpu)
  load=$(/usr/sbin/sysctl -n vm.loadavg | awk '{print $2}')
else
  free -h
  available=$(free -m | awk '/^Mem:/ {print $7}')
  cores=$(nproc)
  load=$(awk '{print $1}' /proc/loadavg)
fi
printf 'Available memory: %s MiB. One-minute load: %s. Logical cores: %s.\n' "$available" "$load" "$cores"
if (( available < 8192 )) || ! awk -v load="$load" -v cores="$cores" 'BEGIN {exit !(load <= cores * 2)}'; then
  echo 'Build postponed: the runner does not meet the memory or CPU threshold.' >&2
  exit 1
fi
