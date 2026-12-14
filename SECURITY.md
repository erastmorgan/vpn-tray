# Security

## Linux

* The tray, the applet, the CLI and the agent run as **your user**.
* Exactly one file runs as root: `/usr/local/libexec/vpn-tray-helper`, installed root-owned and
  allowed via `/etc/sudoers.d/vpn-tray` (`NOPASSWD` for that path only). It accepts a fixed list of
  actions (`up`, `down`, `show`, `list-configs`, `dns-set`, `dns-clear`, `dns-base`, `killswitch-on`,
  `killswitch-off`, `killswitch-status`, `ping`) and validates every argument (interface names,
  IPs, CIDRs, host names). It never prints private keys.
* VPN credentials are never read or stored by vpn-tray: WireGuard/AmneziaWG keys stay in
  `/etc/wireguard`, `/etc/amnezia/amneziawg`; Happ keeps (and encrypts) its own subscription;
  NetworkManager keeps its secrets.
* The kill switch is an nftables table `inet vpntray`. It is fail-closed: if vpn-tray crashes,
  the rules stay in the kernel; at boot they are loaded before the network.

## macOS

* The Qt interface and profile manager run as your user. The installer places the Xray service,
  tunnel launcher, validator and privileged helper in root-owned system locations.
* Starting or stopping a tunnel requires macOS administrator authorization. The helper serializes
  system changes and hands untrusted profile input to a separate validator. The validator accepts
  fixed VLESS and mKCP fields and generates the TUN and logging configuration.
* Imports contain VPN credentials. The app writes them to the local user profile store, with the
  active configuration in a separate root-only file. Keep profile files and the profile store private.
* The app registers temporary DNS settings for the tunnel. It stops a new tunnel when the startup
  connection check fails. The Linux nftables kill switch and auto-reconnect agent are Linux features.

## Reporting a vulnerability

Please open a private security advisory on GitHub
(<https://github.com/erastmorgan/vpn-tray/security/advisories/new>) instead of a public issue.
