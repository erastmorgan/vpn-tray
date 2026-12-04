# SPDX-FileCopyrightText: 2026 erastmorgan
# SPDX-License-Identifier: MIT
"""vless:// share link -> xray client config (JSON), for the native xray backend.

Only what share links commonly carry: transports tcp/kcp/ws/grpc/httpupgrade/xhttp, security
none/tls/reality, VLESS Encryption and flow. Anything fancier: pass a full xray JSON config instead.
"""
from __future__ import annotations

import json
import urllib.parse as up

# mKCP: xray's client defaults (uplink 5 / downlink 20 MB/s) throttle downloads; these match
# what the server side usually allows and what vpn-tray was tested with.
KCP_DEFAULTS = {"mtu": 1350, "tti": 20, "uplinkCapacity": 20, "downlinkCapacity": 200,
                "congestion": False, "readBufferSize": 8, "writeBufferSize": 4}


def _csv(v: str):
    return [x for x in (v or "").split(",") if x]


def vless_to_config(link: str) -> dict:
    link = link.strip()
    u = up.urlsplit(link)
    if u.scheme != "vless":
        raise ValueError("нужна ссылка vless:// или JSON-конфиг xray")
    if not u.username or not u.hostname or not u.port:
        raise ValueError("в ссылке нет id, адреса или порта сервера")
    q = dict(up.parse_qsl(u.query, keep_blank_values=True))
    net = q.get("type", "tcp") or "tcp"
    sec = q.get("security", "none") or "none"

    user = {"id": up.unquote(u.username), "encryption": q.get("encryption", "none") or "none", "level": 0}
    if q.get("flow"):
        user["flow"] = q["flow"]

    ss: dict = {"network": net, "security": sec}
    host, path = q.get("host", ""), up.unquote(q.get("path", ""))
    if net == "tcp" and q.get("headerType") == "http":
        ss["tcpSettings"] = {"header": {"type": "http", "request": {
            "path": [path or "/"], "headers": {"Host": _csv(host)}}}}
    elif net == "kcp":
        kcp = dict(KCP_DEFAULTS)
        kcp["header"] = {"type": q.get("headerType", "none") or "none"}
        if q.get("seed"):
            kcp["seed"] = q["seed"]
        ss["kcpSettings"] = kcp
    elif net == "ws":
        ss["wsSettings"] = {"path": path or "/", **({"host": host} if host else {})}
    elif net == "grpc":
        ss["grpcSettings"] = {"serviceName": q.get("serviceName", ""), "multiMode": q.get("mode") == "multi"}
    elif net == "httpupgrade":
        ss["httpupgradeSettings"] = {"path": path or "/", **({"host": host} if host else {})}
    elif net in ("xhttp", "splithttp"):
        ss["network"] = "xhttp"
        ss["xhttpSettings"] = {"path": path or "/", "mode": q.get("mode", "auto") or "auto",
                               **({"host": host} if host else {})}
    elif net != "tcp":
        raise ValueError(f"транспорт {net} не поддерживается в ссылке — дайте JSON-конфиг xray")

    if sec == "tls":
        tls = {"serverName": q.get("sni") or host or u.hostname}
        if q.get("fp"):
            tls["fingerprint"] = q["fp"]
        if q.get("alpn"):
            tls["alpn"] = _csv(up.unquote(q["alpn"]))
        if q.get("allowInsecure") in ("1", "true"):
            tls["allowInsecure"] = True
        ss["tlsSettings"] = tls
    elif sec == "reality":
        if not q.get("pbk"):
            raise ValueError("reality: в ссылке нет pbk")
        ss["realitySettings"] = {"serverName": q.get("sni", ""), "fingerprint": q.get("fp") or "chrome",
                                 "publicKey": q["pbk"], "shortId": q.get("sid", ""),
                                 "spiderX": up.unquote(q.get("spx", "")) or "/"}
    elif sec != "none":
        raise ValueError(f"security={sec} не поддерживается")

    remarks = up.unquote(u.fragment) if u.fragment else ""
    return {
        **({"remarks": remarks} if remarks else {}),
        "log": {"loglevel": "warning"},
        "outbounds": [
            {"tag": "proxy", "protocol": "vless",
             "settings": {"vnext": [{"address": u.hostname, "port": u.port, "users": [user]}]},
             "streamSettings": ss},
            {"tag": "direct", "protocol": "freedom"},
            {"tag": "block", "protocol": "blackhole"},
        ],
    }


def to_config(text: str) -> dict:
    """A full xray JSON config, or a vless:// link converted to one."""
    text = text.strip()
    if text.startswith("{"):
        try:
            cfg = json.loads(text)
        except ValueError as e:
            raise ValueError(f"неверный JSON: {e}") from None
        if not isinstance(cfg, dict) or not cfg.get("outbounds"):
            raise ValueError("в JSON-конфиге нет outbounds")
        return cfg
    return vless_to_config(text)
