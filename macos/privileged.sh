#!/bin/bash
# SPDX-FileCopyrightText: 2026 erastmorgan
# SPDX-License-Identifier: MIT
set -euo pipefail
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
umask 077

action=${1:-}
profile=${2:-}
base='/Library/Application Support/Erast VPN'
label='io.github.erastmorgan.vpntray.tunnel'
service="system/$label"
plist="/Library/LaunchDaemons/$label.plist"
active='/var/run/erast-vpn-active'
ready='/var/run/erast-vpn-dns-ready'

[[ "$EUID" == 0 && "$profile" =~ ^xray-macos:[0-9a-f-]{36}$ ]] || exit 1
exec 9>/var/run/erast-vpn.lock
/usr/bin/lockf -t 25 9

running() {
  local job
  job=$(/bin/launchctl print "$1" 2>/dev/null) || return 1
  [[ "$job" =~ state[[:space:]]=[[:space:]]running ]]
}

stop_tunnel() {
  if running "$service"; then
    /bin/launchctl kill SIGTERM "$service"
    for ((attempt=0; attempt<50; attempt++)); do
      if ! running "$service"; then
        break
      fi
      sleep .2
    done
    if running "$service"; then
      printf 'ERAST_ERROR:stop-failed\n' >&2
      return 1
    fi
  fi
  /bin/rm -f "$active" "$ready"
}

case "$action" in
  disconnect)
    if [[ -f "$active" && "$(< "$active")" == "$profile" ]]; then
      stop_tunnel
    fi
    ;;
  connect)
    if running system/net.backendgroup.xray-vpn; then
      printf 'ERAST_ERROR:legacy-running\n' >&2
      exit 1
    fi
    if running "$service"; then
      printf 'ERAST_ERROR:already-running\n' >&2
      exit 1
    fi
    stage=$(/usr/bin/mktemp -d "$base/.validate.XXXXXX")
    trap '/bin/rm -f "$stage/client.json"; /bin/rmdir "$stage"' EXIT
    if ! "$base/tunnel-support" validate "$3" > "$stage/client.json" ||
       ! "$base/xray" run -test -config "$stage/client.json" >/dev/null 2>&1; then
      printf 'ERAST_ERROR:invalid-profile\n' >&2
      exit 1
    fi
    /bin/mv -f "$stage/client.json" "$base/client.json"
    if ! /bin/launchctl print "$service" >/dev/null 2>&1; then
      /bin/launchctl bootstrap system "$plist"
    fi
    /bin/rm -f "$ready"
    printf '%s\n' "$profile" > "$active"
    chmod 644 "$active"
    if /bin/launchctl kickstart "$service"; then
      for ((attempt=0; attempt<40; attempt++)); do
        if [[ -s "$ready" ]] &&
           /sbin/route -n get 1.1.1.1 2>/dev/null | /usr/bin/grep -qE 'interface: utun89$'; then
          if /usr/bin/curl -4fsS --noproxy '*' --max-time 8 https://api.ipify.org >/dev/null 2>&1; then
            exit 0
          fi
          break
        fi
        sleep .25
      done
    fi
    stop_tunnel
    printf 'ERAST_ERROR:connection-failed\n' >&2
    exit 1
    ;;
  *) exit 2 ;;
esac
