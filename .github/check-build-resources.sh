#!/bin/bash
set -euo pipefail

for attempt in {1..9}; do
  uptime
  if [[ $(uname -s) == Darwin ]]; then
    stats=$(/usr/bin/memory_pressure)
    printf '%s\n' "$stats"
    percent=$(awk '/System-wide memory free percentage/ {gsub(/%/, "", $NF); print $NF}' <<< "$stats")
    bytes=$(/usr/sbin/sysctl -n hw.memsize)
    available=$((bytes / 1024 / 1024 * percent / 100))
    cores=$(/usr/sbin/sysctl -n hw.logicalcpu)
    cpu_load=$(/usr/sbin/sysctl -n vm.loadavg | awk '{print $2}')
  else
    free -h
    available=$(free -m | awk '/^Mem:/ {print $7}')
    cores=$(nproc)
    cpu_load=$(awk '{print $1}' /proc/loadavg)
  fi
  printf 'Available memory: %s MiB. One-minute load: %s. Logical cores: %s.\n' "$available" "$cpu_load" "$cores"
  if (( available >= 8192 )) &&
     awk -v cpu_load="$cpu_load" -v core_count="$cores" 'BEGIN {exit (cpu_load + 0 > core_count * 2)}'; then
    exit 0
  fi
  if (( attempt < 9 )); then
    echo 'Waiting 30 seconds for an available runner.'
    sleep 30
  fi
done
echo 'Build postponed: the runner does not meet the memory or CPU threshold.' >&2
exit 1
