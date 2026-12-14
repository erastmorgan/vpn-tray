# SPDX-FileCopyrightText: 2026 erastmorgan
# SPDX-License-Identifier: MIT
import json
from subprocess import CompletedProcess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vpntray.core import BACKENDS, Manager, ProfileStore, State, Status
from vpntray.backends.xray_macos import XrayMac, parse_outbound, privileged


def fixture():
    return {
        "protocol": "vless",
        "settings": {"address": "vpn.example", "port": 8443,
                     "id": "c0f00000-0000-4000-8000-000000000001",
                     "encryption": "mlkem768x25519plus.native.1rtt.example"},
        "streamSettings": {"network": "kcp", "kcpSettings": {"header": {"type": "dtls"}}},
    }


class MacProfiles(unittest.TestCase):
    def test_import_only_keeps_the_supported_outbound(self):
        data = {"inbounds": [{"protocol": "socks"}], "outbounds": [fixture()],
                "log": {"error": "/path/from/import.json"}}
        config = parse_outbound(json.dumps(data))
        expected = fixture()
        expected["streamSettings"]["kcpSettings"] = {}
        self.assertEqual(config, expected)

    def test_rejects_non_kcp_and_unsafe_transport_options(self):
        for stream in ({"network": "tcp"}, {"network": "kcp", "sockopt": {"mark": 5}},
                       {"network": "kcp", "security": "tls"}):
            with self.subTest(stream=stream):
                data = fixture()
                data["streamSettings"] = stream
                with self.assertRaises(ValueError):
                    parse_outbound(json.dumps(data))

    def test_profiles_persist_and_switch_using_the_common_manager(self):
        active = []
        backend = XrayMac()
        with tempfile.TemporaryDirectory() as d, patch.dict(BACKENDS, {backend.key: backend}, clear=True):
            path = Path(d)
            with patch("vpntray.core.runtime_dir", return_value=path), \
                 patch.object(backend, "status", side_effect=lambda p: Status(
                     State.CONNECTED if p.id in active else State.DISCONNECTED)), \
                 patch.object(backend, "connect", side_effect=lambda p: active.append(p.id)), \
                 patch.object(backend, "disconnect", side_effect=lambda p: active.remove(p.id)):
                manager = Manager(ProfileStore(path / "profiles.json"))
                first = manager.import_profile(backend.key, "First", json.dumps(fixture()))
                second = manager.import_profile(backend.key, "Second", json.dumps(fixture()))
                manager.discover()
                self.assertEqual([p.name for p in manager.profiles()], ["First", "Second"])
                manager.connect(first.id, remember=False)
                manager.connect(second.id, remember=False, log=lambda _: None)
                self.assertEqual(active, [second.id])
                with self.assertRaises(ValueError):
                    manager.remove_profile(second.id)
                manager.remove_profile(first.id)
                self.assertEqual([p.id for p in ProfileStore(path / "profiles.json").visible()], [second.id])

    def test_timed_out_switch_stops_new_job_before_restoring_previous(self):
        backend = XrayMac()
        states, calls = {}, []

        def connect(profile):
            calls.append(("up", profile.name))
            states[profile.id] = State.CONNECTING if profile.name == "Second" else State.CONNECTED

        def disconnect(profile):
            calls.append(("down", profile.name))
            states[profile.id] = State.DISCONNECTED

        with tempfile.TemporaryDirectory() as d, patch.dict(BACKENDS, {backend.key: backend}, clear=True):
            path = Path(d)
            with patch("vpntray.core.runtime_dir", return_value=path), \
                 patch.object(backend, "status", side_effect=lambda p: Status(states.get(p.id, State.DISCONNECTED))), \
                 patch.object(backend, "connect", side_effect=connect), \
                 patch.object(backend, "disconnect", side_effect=disconnect):
                manager = Manager(ProfileStore(path / "profiles.json"))
                first = manager.import_profile(backend.key, "First", json.dumps(fixture()))
                second = manager.import_profile(backend.key, "Second", json.dumps(fixture()))
                manager.connect(first.id, remember=False)
                with patch.object(manager, "_wait", side_effect=[True, False, True, True]):
                    with self.assertRaises(RuntimeError):
                        manager.connect(second.id, remember=False, log=lambda _: None)
                self.assertEqual(calls, [
                    ("up", "First"), ("down", "First"), ("up", "Second"),
                    ("down", "Second"), ("up", "First"),
                ])

    def test_passwordless_operation_uses_the_installed_helper_once(self):
        with patch("vpntray.backends.xray_macos.HELPER") as helper, \
             patch("vpntray.backends.xray_macos.subprocess.run") as run:
            helper.__str__.return_value = "/Library/Application Support/Erast VPN/vpn-helper"
            run.return_value = CompletedProcess([], 0, stdout="", stderr="")
            privileged("disconnect", "xray-macos:00000000-0000-4000-8000-000000000001")
            self.assertEqual(run.call_count, 1)
            self.assertEqual(run.call_args.args[0][:3], ["/usr/bin/sudo", "-n", "--"])

    def test_password_prompt_only_after_sudo_rejects_noninteractive_access(self):
        with patch("vpntray.backends.xray_macos.HELPER"), \
             patch("vpntray.backends.xray_macos.subprocess.run") as run:
            run.side_effect = [
                CompletedProcess([], 1, stdout="", stderr="sudo: a password is required"),
                CompletedProcess([], 0, stdout="", stderr=""),
            ]
            privileged("disconnect", "xray-macos:00000000-0000-4000-8000-000000000001")
            self.assertEqual(run.call_count, 2)
            self.assertEqual(run.call_args.args[0][0], "/usr/bin/osascript")

    def test_helper_failure_does_not_repeat_the_operation_with_a_prompt(self):
        with patch("vpntray.backends.xray_macos.HELPER"), \
             patch("vpntray.backends.xray_macos.subprocess.run") as run:
            run.return_value = CompletedProcess([], 1, stdout="", stderr="ERAST_ERROR:connection-failed")
            with self.assertRaises(RuntimeError):
                privileged("disconnect", "xray-macos:00000000-0000-4000-8000-000000000001")
            self.assertEqual(run.call_count, 1)
