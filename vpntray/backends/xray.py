# SPDX-FileCopyrightText: 2026 erastmorgan
# SPDX-License-Identifier: MIT
"""Native xray: vpn-tray runs the xray core itself, with xray's own TUN — no Happ in between.

For configs you own (your server, your client). Each VPN is a root-only config
/etc/vpn-tray/xray/NAME.json run by the system unit vpn-tray-xray@NAME.service; the TUN is
tunx-NAME. Routing and the runtime config are done by /usr/local/libexec/vpn-tray-xray.
"""
from __future__ import annotations

import re

from ..core import (Backend, Profile, State, Status, helper, iface_counters, iface_exists, iface_up_since,
                    register, resolve, runtime_dir, split_hostport, unit_started_at)

NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,10}$")
RESERVED = {"happ"}       # vpn-tray-xray@happ is the Happ proxy chain (backends/happ.py)
DEFAULT_DNS = ["1.1.1.1", "1.0.0.1"]
PROTO = {"vless": "VLESS", "vmess": "VMess", "trojan": "Trojan", "shadowsocks": "Shadowsocks",
         "socks": "SOCKS", "http": "HTTP", "hysteria": "Hysteria"}
NET = {"kcp": "mKCP", "tcp": "TCP", "raw": "TCP", "ws": "WebSocket", "grpc": "gRPC",
       "httpupgrade": "HTTPUpgrade", "xhttp": "XHTTP", "splithttp": "XHTTP"}


def iface_of(name: str) -> str:
    return f"tunx-{name}"


def unit_of(name: str) -> str:
    return f"vpn-tray-xray@{name}.service"


def protocol_label(proto: str, net: str, sec: str, pq: bool) -> str:
    parts = [PROTO.get(proto, proto.upper() or "xray"), NET.get(net, net)]
    if sec in ("tls", "reality"):
        parts.append(sec.upper() if sec == "tls" else "REALITY")
    label = " / ".join(p for p in parts if p)
    if pq:
        label += " + PQ-шифрование"
    return label + " (xray)"


def import_config(name: str, text: str) -> str:
    """Store a vless:// link or xray JSON config as VPN xray:NAME (root-only file)."""
    import json
    from ..xraylink import to_config
    if not NAME_RE.match(name):
        raise ValueError("имя: 1–10 символов, латиница, цифры, - и _")
    if name in RESERVED:
        raise ValueError(f"имя «{name}» занято (служебная цепочка Happ)")
    cfg = to_config(text)
    return helper("xray-install", name, input=json.dumps(cfg)).strip()


@register
class XrayBackend(Backend):
    key = "xray"
    title = "Xray (свой конфиг, без Happ)"

    def discover(self):
        res = []
        for line in helper("xray-list").splitlines():
            parts = line.split("\t")
            if len(parts) < 7 or not NAME_RE.match(parts[0]) or parts[0] in RESERVED:
                continue
            name, ep, proto, net, sec, pq, remarks = parts[:7]
            res.append(Profile(
                id=f"xray:{name}", backend=self.key,
                name=remarks or f"Xray · {name}",
                params={"name": name, "iface": iface_of(name), "endpoint": ep,
                        "protocol": protocol_label(proto, net, sec, pq == "1"), "dns": list(DEFAULT_DNS)},
            ))
        return res

    def _dns_marker(self, iface: str):
        return runtime_dir() / f"dns.{iface}"

    def connect(self, p: Profile):
        name, iface = p.params["name"], p.params["iface"]
        helper("xray-up", name)              # waits for the TUN and the routes (ExecStartPost)
        if not iface_exists(iface):
            raise RuntimeError(f"xray не поднял туннель (нет интерфейса {iface})")
        if p.params.get("dns"):
            helper("dns-set", iface, *p.params["dns"])
            self._dns_marker(iface).touch()

    def disconnect(self, p: Profile):
        name, iface = p.params["name"], p.params["iface"]
        try:
            helper("xray-down", name)
        finally:
            m = self._dns_marker(iface)
            if m.exists():
                try:
                    helper("dns-clear", iface)
                finally:
                    m.unlink(missing_ok=True)

    def status(self, p: Profile) -> Status:
        iface = p.params["iface"]
        host, port = split_hostport(p.params.get("endpoint", ""))
        st = Status(protocol=p.params.get("user_protocol") or p.params.get("protocol", "xray"),
                    server_host=host, server_port=port, iface=iface)
        st.server_ip = resolve(host)
        if iface_exists(iface):
            st.state = State.CONNECTED
            st.rx_bytes, st.tx_bytes = iface_counters(iface)
            st.since = iface_up_since(iface, lambda: unit_started_at(unit_of(p.params["name"])))
        return st
