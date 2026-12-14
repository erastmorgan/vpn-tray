# SPDX-FileCopyrightText: 2026 erastmorgan
# SPDX-License-Identifier: MIT
"""Native macOS Xray TUN backend. Profiles carry data only."""
import json
import os
import re
import shlex
import socket
import subprocess
import tempfile
import uuid
from pathlib import Path

from ..core import Backend, Profile, State, Status, register
from ..localization import tr

SERVICE = "system/io.github.erastmorgan.vpntray.tunnel"
ACTIVE = Path("/var/run/erast-vpn-active")
HELPER = Path("/Library/Application Support/Erast VPN/vpn-helper")
INTERFACE = "utun89"
PROTOCOL = "VLESS / mKCP"
ERRORS = {
    "stop-failed": "Не удалось остановить системный туннель.",
    "legacy-running": "Сначала отключите туннель в предыдущей версии приложения.",
    "already-running": "Другой туннель Erast VPN уже работает.",
    "invalid-profile": "Xray отклонил параметры профиля.",
    "connection-failed": "VPN не прошёл проверку связи. Попробуйте другую сеть или проверьте параметры профиля.",
}
KCP_FIELDS = {"mtu", "tti", "uplinkCapacity", "downlinkCapacity",
              "cwndMultiplier", "maxSendingWindow"}
LEGACY_KCP_FIELDS = {"readBufferSize", "writeBufferSize", "header", "seed", "congestion"}


def parse_outbound(data):
    parsed = json.loads(data)
    if not isinstance(parsed, dict):
        raise ValueError(tr("Ожидается объект JSON Xray."))
    candidates = parsed.get("outbounds", [parsed])
    if not isinstance(candidates, list):
        raise ValueError(tr("Поле outbounds должно быть массивом."))
    matches = [
        item for item in candidates if isinstance(item, dict)
        and item.get("protocol") == "vless" and isinstance(item.get("streamSettings"), dict)
        and item["streamSettings"].get("network") in ("kcp", "mkcp")
    ]
    if len(matches) != 1:
        raise ValueError(tr("Нужен JSON Xray с одним исходящим профилем VLESS / mKCP."))

    outbound = matches[0]
    settings = outbound.get("settings", {})
    if not isinstance(settings, dict):
        raise ValueError(tr("Некорректные параметры VLESS."))
    if "vnext" in settings:
        peers = settings["vnext"]
        if not isinstance(peers, list) or len(peers) != 1 or not isinstance(peers[0], dict):
            raise ValueError(tr("В профиле должен быть один сервер."))
        peer = peers[0]
        users = peer.get("users")
        if not isinstance(users, list) or len(users) != 1 or not isinstance(users[0], dict):
            raise ValueError(tr("В профиле должна быть одна учётная запись."))
        settings = {**users[0], "address": peer.get("address"), "port": peer.get("port")}

    address, port = settings.get("address"), settings.get("port")
    encryption, user_id = settings.get("encryption"), settings.get("id")
    if not isinstance(address, str) or not re.fullmatch(r"[a-zA-Z0-9.:-]{1,253}", address):
        raise ValueError(tr("Некорректный адрес сервера."))
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError(tr("Некорректный порт сервера."))
    if not isinstance(user_id, str) or not user_id or len(user_id.encode()) > 36:
        raise ValueError(tr("Некорректный идентификатор VLESS."))
    if not isinstance(encryption, str) or not re.fullmatch(
            r"mlkem768x25519plus\.(native|xorpub|random)\.[01]rtt\.[a-zA-Z0-9_.-]{1,8000}",
            encryption):
        raise ValueError(tr("Нужны параметры постквантового шифрования VLESS."))
    if settings.get("flow"):
        raise ValueError(tr("Параметр flow для этого профиля пока не поддерживается."))

    stream = outbound["streamSettings"]
    if stream.get("security", "none") != "none" or (stream.keys() - {
            "network", "security", "kcpSettings"}):
        raise ValueError(tr("Дополнительные параметры транспорта для этого профиля пока не поддерживаются."))
    kcp = stream.get("kcpSettings", {})
    if not isinstance(kcp, dict) or kcp.keys() - (KCP_FIELDS | LEGACY_KCP_FIELDS):
        raise ValueError(tr("В JSON есть неподдерживаемые параметры mKCP."))
    # Xray v26.11.9 ignores these legacy fields. Old profiles can still be imported.
    kcp = {key: value for key, value in kcp.items() if key in KCP_FIELDS}
    for value in kcp.values():
        if type(value) is not int or not 0 <= value <= 65535:
            raise ValueError(tr("Некорректное числовое значение mKCP."))

    return {
        "protocol": "vless",
        "settings": {"address": address, "port": port, "id": user_id, "encryption": encryption},
        "streamSettings": {"network": "kcp", "kcpSettings": kcp},
    }


def privileged(action, *args):
    if not HELPER.is_file():
        raise RuntimeError(tr("Установите системный компонент из пакета Erast VPN."))
    arguments = [str(HELPER), action, *args]
    environment = {**os.environ, "LC_ALL": "C"}
    result = subprocess.run(
        ["/usr/bin/sudo", "-n", "--", *arguments], env=environment,
        stdin=subprocess.DEVNULL, text=True, capture_output=True, timeout=180,
    )
    denied = result.returncode and any(
        line == "sudo: a password is required" or
        (line.startswith("sudo: ") and ("not allowed to" in line or "not in the sudoers" in line))
        for line in result.stderr.splitlines()
    )
    if denied:
        script = (
            "on run argv\n"
            "do shell script (item 1 of argv) with prompt (item 2 of argv) with administrator privileges\n"
            "end run"
        )
        result = subprocess.run(
            ["/usr/bin/osascript", "-e", script, shlex.join(arguments), "Erast VPN"],
            text=True, capture_output=True, timeout=180,
        )
    if result.returncode:
        if "(-128)" in result.stderr:
            raise RuntimeError(tr("Операция отменена."))
        detail = (result.stderr or result.stdout).strip()
        match = re.search(r"ERAST_ERROR:([a-z-]+)", detail)
        if match and match[1] in ERRORS:
            detail = tr(ERRORS[match[1]])
        raise RuntimeError(detail)


def interface_bytes():
    counters = subprocess.run(["/usr/sbin/netstat", "-I", INTERFACE, "-b", "-n"],
                              capture_output=True, text=True, timeout=3).stdout.splitlines()
    if len(counters) < 2:
        return 0, 0
    fields, values = counters[0].split(), counters[1].split()
    try:
        # The link-layer row has two address columns, although its address may be empty.
        tail = fields[fields.index("Ipkts"):]
        data = dict(zip(tail, values[-len(tail):]))
        return int(data["Ibytes"]), int(data["Obytes"])
    except (KeyError, ValueError):
        return 0, 0


def migrate_previous_profile(manager):
    old = Path.home() / "Library" / "Application Support" / "BackendGroup VPN" / "macos-client.json"
    if old.is_file():
        manager.import_profile("xray-macos", "Erast VPN", old.read_text(encoding="utf-8"))


@register
class XrayMac(Backend):
    key = "xray-macos"
    title = PROTOCOL
    auto_discover = False
    import_extensions = ("json",)

    def import_profile(self, name, data):
        return Profile(f"{self.key}:{uuid.uuid4()}", self.key, name,
                       {"outbound": parse_outbound(data)})

    def status(self, profile):
        settings = profile.params["outbound"]["settings"]
        state = State.DISCONNECTED
        running = False
        detail = ""
        try:
            active = ACTIVE.read_text().strip() == profile.id
            since = ACTIVE.stat().st_mtime if active else None
        except FileNotFoundError:
            active = False
            since = None
        if active:
            job = subprocess.run(["/bin/launchctl", "print", SERVICE], capture_output=True,
                                 text=True, timeout=3)
            if job.returncode == 0 and re.search(r"^\s*state = running$", job.stdout, re.M):
                route = subprocess.run(["/sbin/route", "-n", "get", "1.1.1.1"], capture_output=True,
                                       text=True, timeout=3)
                routed = re.search(rf"^\s*interface: {INTERFACE}$", route.stdout, re.M)
                running = True
                state = State.CONNECTED if routed else State.ERROR
                if not routed:
                    detail = tr("Системный маршрут недоступен.")
        rx, tx = interface_bytes() if state == State.CONNECTED else (0, 0)
        return Status(state, profile.params.get("user_protocol") or PROTOCOL,
                      server_host=settings["address"], server_port=settings["port"],
                      iface=INTERFACE if state == State.CONNECTED else "",
                      detail=detail, can_disconnect=running, since=since, rx_bytes=rx, tx_bytes=tx)

    def connect(self, profile):
        outbound = parse_outbound(json.dumps(profile.params["outbound"]))
        settings = outbound["settings"]
        addresses = socket.getaddrinfo(settings["address"], settings["port"], type=socket.SOCK_DGRAM)
        endpoint = next((address for address in addresses if address[0] == socket.AF_INET), addresses[0])
        settings["address"] = endpoint[4][0]
        with tempfile.TemporaryDirectory(prefix="erast-vpn-", dir="/private/tmp") as directory:
            config = Path(directory) / "client.json"
            config.write_text(json.dumps(outbound))
            privileged("connect", profile.id, str(config))

    def disconnect(self, profile):
        if self.status(profile).state != State.DISCONNECTED:
            privileged("disconnect", profile.id)
