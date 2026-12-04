# Security

## Model

* The tray, the applet, the CLI and the agent run as **your user**.
* Exactly one file can be run as root by you: `/usr/local/libexec/vpn-tray-helper`, installed
  root-owned and allowed via `/etc/sudoers.d/vpn-tray` (`NOPASSWD` for that path only). It accepts a
  fixed list of actions (`up`, `down`, `show`, `list-configs`, `dns-set`, `dns-clear`, `dns-base`,
  `killswitch-on`, `killswitch-off`, `killswitch-status`, `xray-list`, `xray-up`, `xray-down`,
  `xray-install`, `xray-remove`, `happ-bypass`, `ping`) and validates every argument (interface names, IPs, CIDRs,
  host names, xray VPN names). It never prints private keys.
* The helper and the `vpn-tray-xray@.service` unit call `/usr/local/libexec/vpn-tray-xray`
  (root-owned, `python3 -I`). The unit keeps only `CAP_NET_ADMIN`/`CAP_NET_RAW`/`CAP_NET_BIND_SERVICE`,
  with `ProtectSystem=strict`, `ProtectHome` and `NoNewPrivileges`.
* `happ-bypass` (Happ in Proxy mode) marks the sockets of one cgroup so that they skip the tunnel
  and pass the kill switch. It takes no arguments: it finds the calling user's (`SUDO_UID`, never
  root) Happ process and refuses unless that cgroup is a unit of its own under the user's slice and
  every process in it runs a binary from `/opt/happ/`. The SOCKS password Happ is given is random,
  kept 0600 in `~/.config/vpn-tray/happ-socks`, and goes to the root config via stdin only.
* VPN credentials are never read or stored by vpn-tray in your home: WireGuard/AmneziaWG keys stay in
  `/etc/wireguard`, `/etc/amnezia/amneziawg`; native xray configs go to `/etc/vpn-tray/xray`
  (directory 0700, files 0600, root) via stdin and are never passed on a command line or printed
  (`xray-list` shows only name, server, protocol and title); the runtime config with the TUN lives in
  `/run/vpn-tray` (0600). Happ keeps (and encrypts) its own subscription; NetworkManager keeps its
  secrets.
* The kill switch is an nftables table `inet vpntray`. It is fail-closed: if vpn-tray crashes,
  the rules stay in the kernel; at boot they are loaded before the network.

## Reporting a vulnerability

Please open a private security advisory on GitHub
(<https://github.com/erastmorgan/vpn-tray/security/advisories/new>) instead of a public issue.
