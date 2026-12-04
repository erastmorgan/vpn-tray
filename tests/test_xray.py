# SPDX-FileCopyrightText: 2026 erastmorgan
# SPDX-License-Identifier: MIT
"""Native xray backend: link conversion, the root script's runtime config, the backend (no root, no network)."""
import importlib.machinery
import importlib.util
import io
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("VPN_TRAY_CONFIG_DIR", tempfile.mkdtemp())
os.environ.setdefault("XDG_RUNTIME_DIR", tempfile.mkdtemp())

from vpntray import xraylink  # noqa: E402
from vpntray.backends import xray as xb  # noqa: E402
from vpntray.core import State  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
UUID = "11111111-2222-3333-4444-555555555555"
ENC = "mlkem768x25519plus.native.0rtt.AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"


def load_root_script():
    loader = importlib.machinery.SourceFileLoader("vpn_tray_xray", str(ROOT / "helper" / "vpn-tray-xray"))
    spec = importlib.util.spec_from_loader("vpn_tray_xray", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class XrayLinkTest(unittest.TestCase):
    def test_vless_kcp_with_pq_encryption(self):
        cfg = xraylink.to_config(f"vless://{UUID}@203.0.113.5:8443?type=kcp&headerType=dtls"
                                 f"&security=none&encryption={ENC}#My%20VPN")
        self.assertEqual(cfg["remarks"], "My VPN")
        proxy = cfg["outbounds"][0]
        user = proxy["settings"]["vnext"][0]["users"][0]
        self.assertEqual((user["id"], user["encryption"]), (UUID, ENC))
        self.assertEqual(proxy["settings"]["vnext"][0]["address"], "203.0.113.5")
        ss = proxy["streamSettings"]
        self.assertEqual(ss["network"], "kcp")
        self.assertEqual(ss["kcpSettings"]["header"], {"type": "dtls"})
        self.assertFalse(ss["kcpSettings"]["congestion"])

    def test_vless_reality_and_ws_tls(self):
        r = xraylink.to_config(f"vless://{UUID}@example.org:443?type=tcp&security=reality&sni=www.example.com"
                               f"&pbk=PUBKEY&sid=ab12&fp=firefox&flow=xtls-rprx-vision")
        ss = r["outbounds"][0]["streamSettings"]
        self.assertEqual(ss["realitySettings"]["publicKey"], "PUBKEY")
        self.assertEqual(ss["realitySettings"]["fingerprint"], "firefox")
        self.assertEqual(r["outbounds"][0]["settings"]["vnext"][0]["users"][0]["flow"], "xtls-rprx-vision")
        w = xraylink.to_config(f"vless://{UUID}@example.org:443?type=ws&security=tls&path=%2Fws&host=cdn.example.org")
        ss = w["outbounds"][0]["streamSettings"]
        self.assertEqual(ss["wsSettings"], {"path": "/ws", "host": "cdn.example.org"})
        self.assertEqual(ss["tlsSettings"]["serverName"], "cdn.example.org")

    def test_json_passthrough_and_errors(self):
        cfg = {"outbounds": [{"protocol": "vless"}]}
        self.assertEqual(xraylink.to_config(json.dumps(cfg)), cfg)
        for bad in ("{not json", '{"inbounds": []}', "vmess://abc", f"vless://{UUID}@h:1?security=reality",
                    f"vless://{UUID}@h:1?type=quic", "vless://h:1"):
            with self.assertRaises(ValueError, msg=bad):
                xraylink.to_config(bad)


class RootScriptTest(unittest.TestCase):
    def setUp(self):
        self.x = load_root_script()
        self.dir = tempfile.mkdtemp()
        self.x.CONF_DIR = self.dir
        self.cfg = xraylink.to_config(f"vless://{UUID}@203.0.113.5:8443?type=kcp&headerType=dtls"
                                      f"&encryption={ENC}#Erast%20VPN")
        self.cfg["inbounds"] = [{"protocol": "socks", "listen": "0.0.0.0", "port": 1080}]

    def test_runtime_config_has_only_our_tun_and_marks_outbounds(self):
        rt = self.x.runtime_config("erast", self.cfg)
        self.assertEqual([i["protocol"] for i in rt["inbounds"]], ["tun"])
        self.assertEqual(rt["inbounds"][0]["settings"]["name"], "tunx-erast")
        marks = {o["tag"]: o.get("streamSettings", {}).get("sockopt", {}).get("mark") for o in rt["outbounds"]}
        self.assertEqual(marks, {"proxy": self.x.MARK, "direct": self.x.MARK, "block": None})
        # the stored config is not modified
        self.assertEqual(self.cfg["inbounds"][0]["protocol"], "socks")
        self.assertNotIn("sockopt", self.cfg["outbounds"][0]["streamSettings"])

    def test_names_must_fit_an_interface(self):
        for bad in ("", "x" * 11, "a b", "../etc", "a;b"):
            with self.assertRaises(SystemExit, msg=bad):
                self.x.check_name(bad)
        self.x.check_name("erast-2_x")
        self.assertLessEqual(len(self.x.iface_of("x" * 10)), 15)

    def test_install_then_list_without_secrets(self):
        with mock.patch("sys.stdin", io.StringIO(json.dumps(self.cfg))), mock.patch("sys.stdout", io.StringIO()):
            self.x.cmd_install("erast")
        path = Path(self.dir) / "erast.json"
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            self.x.cmd_list()
        line = out.getvalue().strip()
        self.assertEqual(line.split("\t"), ["erast", "203.0.113.5:8443", "vless", "kcp", "none", "1", "Erast VPN"])
        self.assertNotIn(UUID, line)
        self.assertNotIn("mlkem", line)

    def test_install_rejects_bad_config(self):
        for bad in ("{not json", '{"outbounds": []}', '{"outbounds": [{}]}', "[]"):
            with mock.patch("sys.stdin", io.StringIO(bad)), self.assertRaises(SystemExit, msg=bad):
                self.x.cmd_install("bad")
        self.assertFalse((Path(self.dir) / "bad.json").exists())

    def test_endpoint_forms(self):
        self.assertEqual(self.x.endpoint({"outbounds": [{"protocol": "trojan", "settings": {
            "servers": [{"address": "t.example", "port": 443}]}}]}), "t.example:443")
        self.assertEqual(self.x.endpoint({"outbounds": [{"protocol": "freedom"}]}), "")


class XrayBackendTest(unittest.TestCase):
    LIST = "erast\t203.0.113.5:8443\tvless\tkcp\tnone\t1\tErast VPN\n"

    def setUp(self):
        self.calls = []

        def fake_helper(*args, **kw):
            self.calls.append(args)
            return self.LIST if args[0] == "xray-list" else ""
        p = mock.patch.object(xb, "helper", side_effect=fake_helper)
        p.start()
        self.addCleanup(p.stop)
        self.b = xb.XrayBackend()

    def profile(self):
        return self.b.discover()[0]

    def test_discover(self):
        p = self.profile()
        self.assertEqual((p.id, p.name, p.params["iface"]), ("xray:erast", "Erast VPN", "tunx-erast"))
        self.assertEqual(p.params["protocol"], "VLESS / mKCP + PQ-шифрование (xray)")

    def test_connect_and_disconnect(self):
        p = self.profile()
        with mock.patch.object(xb, "iface_exists", return_value=True):
            self.b.connect(p)
        self.assertEqual(self.calls[1], ("xray-up", "erast"))
        self.assertEqual(self.calls[2][:2], ("dns-set", "tunx-erast"))
        self.b.disconnect(p)
        self.assertEqual(self.calls[3:], [("xray-down", "erast"), ("dns-clear", "tunx-erast")])

    def test_connect_fails_without_tun(self):
        with mock.patch.object(xb, "iface_exists", return_value=False):
            with self.assertRaises(RuntimeError):
                self.b.connect(self.profile())

    def test_status(self):
        p = self.profile()
        with mock.patch.object(xb, "iface_exists", return_value=False):
            st = self.b.status(p)
        self.assertEqual((st.state, st.server_host, st.server_port), (State.DISCONNECTED, "203.0.113.5", 8443))
        with mock.patch.object(xb, "iface_exists", return_value=True), \
                mock.patch.object(xb, "iface_counters", return_value=(5, 7)), \
                mock.patch.object(xb, "unit_started_at", return_value=None):
            st = self.b.status(p)
        self.assertEqual((st.state, st.rx_bytes, st.tx_bytes), (State.CONNECTED, 5, 7))

    def test_import_validates_before_root(self):
        with self.assertRaises(ValueError):
            xb.import_config("bad name", "{}")
        with self.assertRaises(ValueError):
            xb.import_config("ok", "ftp://x")
        self.assertEqual(self.calls, [])
        xb.import_config("ok", f"vless://{UUID}@h.example:443?type=tcp")
        self.assertEqual(self.calls[0], ("xray-install", "ok"))


if __name__ == "__main__":
    unittest.main()


class HappChainRootTest(unittest.TestCase):
    """routes-up/down of the reserved VPN "happ" add/remove the cgroup bypass for Happ's core."""

    def test_bypass_marks_happ_cgroup_and_routes_down_drops_it(self):
        x = load_root_script()
        calls = []

        def fake_run(args, input=None, **kw):
            calls.append((args, input))
            # "ip rule del" succeeds until no rule is left: fail it so routes-down's loop ends
            return mock.Mock(returncode=1 if "del" in args else 0, stdout="", stderr="")
        cg = "user.slice/user-1000.slice/user@1000.service/app.slice/vpn-tray-happ.service"
        with mock.patch.object(x.subprocess, "run", fake_run), mock.patch.object(x, "happ_cgroup", return_value=cg):
            x.cmd_bypass_on("1000")
        rules = calls[0][1]
        self.assertIn(f'socket cgroupv2 level 5 "{cg}" meta mark set 0x7674', rules)
        self.assertIn("type route hook output", rules)
        self.assertIn("meta mark 0x7674 ip saddr 10.255.250.0/30 masquerade", rules)
        calls.clear()
        with mock.patch.object(x.subprocess, "run", fake_run):
            x.cmd_routes_down("happ")
        self.assertEqual(calls[-1][0], ["nft", "delete", "table", "inet", "vpntray_bypass"])

    def test_bypass_refuses_root_and_bad_uid(self):
        x = load_root_script()
        for bad in ("0", "", "1000; rm", "-1"):
            with self.assertRaises(SystemExit, msg=bad):
                x.happ_cgroup(bad)

    def test_other_names_get_no_bypass(self):
        x = load_root_script()
        calls = []
        def fake_run(a, **k):
            calls.append(a)
            return mock.Mock(returncode=1 if "del" in a else 0, stdout="")
        with mock.patch.object(x.subprocess, "run", fake_run), \
                mock.patch.object(x.os.path, "exists", return_value=True):
            x.cmd_routes_up("erast")
            x.cmd_routes_down("erast")
        self.assertFalse([a for a in calls if a[0] == "nft"])

    def test_xray_backend_hides_the_happ_chain(self):
        line = "happ\t127.0.0.1:10808\tsocks\ttcp\tnone\t0\tHapp (proxy chain)\nerast\th:1\tvless\tkcp\tnone\t1\tE\n"
        with mock.patch.object(xb, "helper", return_value=line):
            self.assertEqual([p.id for p in xb.XrayBackend().discover()], ["xray:erast"])
        with self.assertRaises(ValueError):
            xb.import_config("happ", '{"outbounds":[{"protocol":"freedom"}]}')

