#!/bin/bash
# SPDX-FileCopyrightText: 2026 erastmorgan
# SPDX-License-Identifier: MIT
# Run once as an administrator for the local account that runs Erast VPN.
set -euo pipefail
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
umask 077

account=${1:-}
helper='/Library/Application Support/Erast VPN/vpn-helper'
directory='/private/etc/sudoers.d'
active_rule="$directory/erast-vpn"
if [[ "$EUID" != 0 || ! "$account" =~ ^[a-zA-Z_][a-zA-Z0-9_-]*$ ||
      "$account" == root || ! -f "$helper" || ! -d "$directory" ]] ||
   ! /usr/bin/id "$account" >/dev/null 2>&1 ||
   [[ $(/usr/bin/stat -f '%Su %Sp' "$helper") != 'root -rwxr-xr-x' ]]; then
  printf 'The Erast VPN system component and a local user are required.\n' >&2
  exit 1
fi

stage=$(/usr/bin/mktemp -d "$directory/.erast-vpn.XXXXXX")
trap '/bin/rm -f "$stage/rule" "$stage/previous"; /bin/rmdir "$stage"' EXIT
policy_path='/Library/Application\ Support/Erast\ VPN/vpn-helper'
printf '%s ALL=(root) NOPASSWD: NOSETENV: %s %s\n' "$account" "$policy_path" \
  '^connect xray-macos:[0-9a-f-]{36} /private/tmp/erast-vpn-[A-Za-z0-9_-]+/client[.]json$' > "$stage/rule"
printf '%s ALL=(root) NOPASSWD: NOSETENV: %s %s\n' "$account" "$policy_path" \
  '^disconnect xray-macos:[0-9a-f-]{36}$' >> "$stage/rule"
/usr/sbin/visudo -cf "$stage/rule"
/usr/sbin/chown root:wheel "$stage/rule"
/bin/chmod 0440 "$stage/rule"
if [[ -f "$active_rule" ]]; then
  /bin/cp -p "$active_rule" "$stage/previous"
fi
/bin/mv -f "$stage/rule" "$active_rule"
if ! /usr/sbin/visudo -c; then
  if [[ -f "$stage/previous" ]]; then
    /bin/mv -f "$stage/previous" "$active_rule"
  else
    /bin/rm -f "$active_rule"
  fi
  exit 1
fi
