"""Pure stdlib tests for injected LAN interface inventories and explicit user choice.

No live interface discovery, no real sockets, no cameras, no Qt required.
Run with: python3.13 -m unittest mac_app.test_lan
"""
from __future__ import annotations

import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from mac_app.lan import (
    InterfaceRecord,
    LanCandidate,
    NO_PRIVATE_LAN_MESSAGE,
    collect_interface_inventory,
    discover_lan_inventory,
    evaluate_inventory,
    is_rfc1918_ipv4,
    parse_hardware_ports,
    parse_ifconfig,
    resolve_selection,
    sanitize_diagnostic,
    validate_bind_host,
)


MOCK_NETWORKSETUP = """
Hardware Port: Wi-Fi
Device: en0
Ethernet Address: 02:00:00:00:00:00

Hardware Port: Thunderbolt 1
Device: en1
Ethernet Address: 02:00:00:00:00:01

Hardware Port: Thunderbolt Bridge
Device: bridge0
Ethernet Address: 02:00:00:00:00:02

Hardware Port: USB 10/100/1000 LAN
Device: en5
Ethernet Address: 02:00:00:00:00:05

Hardware Port: Thunderbolt Ethernet Slot 1
Device: en6
Ethernet Address: 02:00:00:00:00:06

Hardware Port: iPhone USB
Device: en9
Ethernet Address: 02:00:00:00:00:09

Hardware Port: Bluetooth PAN
Device: en10
Ethernet Address: 02:00:00:00:00:10
"""

MOCK_IFCONFIG_MULTI = """
lo0: flags=8049<UP,LOOPBACK,RUNNING,MULTICAST> mtu 16384
\tinet 127.0.0.1 netmask 0xff000000
\tinet6 ::1 prefixlen 128
en0: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500
\tinet6 fe80::1%en0 prefixlen 64 secured scopeid 0x4
\tinet 192.168.1.20 netmask 0xffffff00 broadcast 192.168.1.255
\tstatus: active
en1: flags=8963<UP,BROADCAST,SMART,RUNNING,PROMISC,SIMPLEX,MULTICAST> mtu 1500
\tinet 10.99.0.1 netmask 0xffffff00 broadcast 10.99.0.255
\tstatus: active
en5: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500
\tinet6 fe80::5%en5 prefixlen 64 scopeid 0x10
\tinet 10.0.20.15 netmask 0xffffff00 broadcast 10.0.20.255
\tmedia: autoselect (1000baseT <full-duplex>)
\tstatus: active
en6: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500
\tinet 172.16.4.12 netmask 0xfffff000 broadcast 172.16.15.255
\tstatus: active
en9: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500
\tinet 172.20.10.2 netmask 0xfffffff0 broadcast 172.20.10.15
\tstatus: active
en10: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500
\tinet 192.168.44.2 netmask 0xffffff00 broadcast 192.168.44.255
\tstatus: active
bridge0: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500
\tinet 169.254.10.1 netmask 0xffff0000
\tstatus: active
bridge100: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500
\tinet 192.168.2.1 netmask 0xffffff00 broadcast 192.168.2.255
\tstatus: active
utun3: flags=8051<UP,POINTOPOINT,RUNNING,MULTICAST> mtu 1380
\tinet 10.8.0.2 --> 10.8.0.2 netmask 0xffffffff
awdl0: flags=8843<UP,BROADCAST,RUNNING,SIMPLEX,MULTICAST> mtu 1500
\tinet6 fe80::2%awdl0 prefixlen 64 scopeid 0x12
vmenet0: flags=8963<UP,BROADCAST,SMART,RUNNING,PROMISC,SIMPLEX,MULTICAST> mtu 1500
\tinet 192.168.64.1 netmask 0xffffff00 broadcast 192.168.64.255
"""


class LanInventoryTests(unittest.TestCase):
    def test_usb_ethernet_above_en2_is_discovered(self):
        """Directly fixes the e97d679 en0-en2 limitation for USB-C Ethernet (en3+)."""
        records = [
            InterfaceRecord("en0", (), hardware_port="Wi-Fi", status="inactive"),
            InterfaceRecord("en1", ("169.254.1.5",), hardware_port="Thunderbolt 1"),
            InterfaceRecord("en2", (), is_up=False, is_running=False),
            InterfaceRecord(
                "en5",
                ("fe80::5%en5", "10.0.20.15/24"),
                hardware_port="USB 10/100/1000 LAN",
                status="active",
                media="autoselect (1000baseT <full-duplex>)",
            ),
        ]
        inv = evaluate_inventory(records)
        self.assertEqual(len(inv.candidates), 1)
        self.assertFalse(inv.requires_explicit_choice)
        cand = inv.candidates[0]
        self.assertEqual(cand.interface, "en5")
        self.assertEqual(cand.address, "10.0.20.15")
        self.assertEqual(cand.transport, "usb_ethernet")
        self.assertEqual(cand.label, "USB 10/100/1000 LAN (en5) · 10.0.20.15")

        # High-numbered unlabeled USB-C Ethernet dongle (e.g. en12) is also eligible.
        inv_high = evaluate_inventory([
            InterfaceRecord("en12", ("192.168.88.14/24",), media="1000baseT <full-duplex>"),
        ])
        self.assertEqual([c.key for c in inv_high.candidates], ["en12:192.168.88.14"])
        self.assertEqual(inv_high.candidates[0].transport, "ethernet")

    def test_multiple_lans_require_explicit_user_choice(self):
        records = [
            InterfaceRecord("en10", ("192.168.50.10",), hardware_port="Belkin USB-C LAN"),
            InterfaceRecord("en0", ("192.168.1.20",), hardware_port="Wi-Fi"),
            InterfaceRecord("en5", ("10.0.20.15",), hardware_port="USB 10/100/1000 LAN"),
        ]
        inv = evaluate_inventory(records)
        self.assertTrue(inv.requires_explicit_choice)
        # Natural numeric ordering: en0, en5, en10 (not lexicographical en0, en10, en5).
        self.assertEqual([c.interface for c in inv.candidates], ["en0", "en5", "en10"])

        # Never auto-selects when multiple LANs exist, even if allow_single_auto=True.
        for auto in (False, True):
            dec = resolve_selection(inv, selected=None, allow_single_auto=auto)
            self.assertFalse(dec.allowed)
            self.assertIsNone(dec.candidate)
            self.assertEqual(dec.reason, "explicit_choice_required")

        # Explicit selection by key, address, interface, or candidate succeeds.
        for sel in ("en5:10.0.20.15", "10.0.20.15", "en5", inv.candidates[1]):
            dec = resolve_selection(inv, selected=sel)
            self.assertTrue(dec.allowed)
            self.assertEqual(dec.candidate, inv.candidates[1])

        # Unknown or excluded selections fail closed.
        for bad in ("en99:10.0.0.1", "10.8.0.2", "0.0.0.0", "127.0.0.1", "utun0", ""):
            dec = resolve_selection(inv, selected=bad)
            self.assertFalse(dec.allowed)
            self.assertEqual(dec.reason, "selection_not_in_inventory")

    def test_single_lan_default_requires_explicit_confirm(self):
        inv = evaluate_inventory([
            InterfaceRecord("en5", ("10.0.20.15",), hardware_port="USB 10/100/1000 LAN"),
        ])
        self.assertFalse(resolve_selection(inv).allowed)
        self.assertTrue(resolve_selection(inv, allow_single_auto=True).allowed)
        self.assertTrue(resolve_selection(inv, selected="en5:10.0.20.15").allowed)

        empty = evaluate_inventory([])
        dec = resolve_selection(empty, allow_single_auto=True)
        self.assertFalse(dec.allowed)
        self.assertEqual(dec.reason, "no_private_lan")
        self.assertEqual(dec.message, NO_PRIVATE_LAN_MESSAGE)

    def test_inappropriate_addresses_are_excluded(self):
        bad_addresses = [
            ("0.0.0.0", "unspecified_address"),
            ("127.0.0.1", "loopback_address"),
            ("127.0.1.1", "loopback_address"),
            ("169.254.12.34", "link_local_address"),
            ("100.64.0.1", "cgnat_address"),
            ("100.127.255.254", "cgnat_address"),
            ("8.8.8.8", "non_private_ipv4"),
            ("198.51.100.5", "non_private_ipv4"),
            ("224.0.0.1", "multicast_or_reserved_address"),
            ("240.0.0.1", "multicast_or_reserved_address"),
            ("255.255.255.255", "multicast_or_reserved_address"),
            ("fe80::1%en5", "non_ipv4"),
            ("fd00::1", "non_ipv4"),
            ("::1", "non_ipv4"),
            ("192.168.1.0/24", "network_or_broadcast_address"),
            ("192.168.1.255/24", "network_or_broadcast_address"),
            ("not-an-ip", "invalid_address"),
            ("192.168.1.5/99", "invalid_address"),
            ("", "invalid_address"),
        ]
        inv = evaluate_inventory([
            InterfaceRecord("en5", tuple(addr for addr, _ in bad_addresses), hardware_port="USB LAN"),
        ])
        self.assertEqual(inv.candidates, ())
        reasons = [(e.address, e.reason) for e in inv.excluded]
        self.assertEqual(reasons, bad_addresses)

        # Duplicate RFC1918 address is deduplicated rather than offered twice.
        dup = evaluate_inventory([
            InterfaceRecord("en5", ("10.0.20.15/24", "10.0.20.15/24"), hardware_port="USB LAN"),
        ])
        self.assertEqual(len(dup.candidates), 1)
        self.assertEqual([e.reason for e in dup.excluded], ["duplicate_address"])

    def test_inappropriate_interfaces_excluded_even_with_rfc1918(self):
        records = [
            InterfaceRecord("lo0", ("10.0.0.1",), is_loopback=True),
            InterfaceRecord("utun0", ("10.8.0.2",), is_point_to_point=True),
            InterfaceRecord("ipsec0", ("10.1.2.3",)),
            InterfaceRecord("wg0", ("10.2.0.2",)),
            InterfaceRecord("ppp0", ("10.3.0.2",)),
            InterfaceRecord("en4", ("10.4.0.2",), is_point_to_point=True),
            InterfaceRecord("bridge0", ("192.168.2.1",), hardware_port="Thunderbolt Bridge"),
            InterfaceRecord("bridge100", ("192.168.2.1",)),
            InterfaceRecord("vmenet0", ("192.168.64.1",)),
            InterfaceRecord("vmnet8", ("172.16.10.1",)),
            InterfaceRecord("docker0", ("172.17.0.1",)),
            InterfaceRecord("awdl0", ("10.5.0.1",)),
            InterfaceRecord("llw0", ("10.5.0.2",)),
            InterfaceRecord("anpi0", ("10.5.0.3",)),
            InterfaceRecord("ap1", ("10.5.0.4",)),
            InterfaceRecord("pdp_ip0", ("10.5.0.5",)),
            InterfaceRecord("eth0", ("192.168.1.5",)),
            InterfaceRecord("en1", ("10.99.0.1",), hardware_port="Thunderbolt 1"),
            InterfaceRecord("en9", ("172.20.10.2",), hardware_port="iPhone USB"),
            InterfaceRecord("en10", ("192.168.44.2",), hardware_port="Bluetooth PAN"),
            InterfaceRecord("en3", ("192.168.1.30",), is_up=False),
            InterfaceRecord("en4", ("192.168.1.31",), is_running=False),
            InterfaceRecord("en7", ("192.168.1.32",), status="inactive"),
            # Eligible control: Thunderbolt Ethernet IS Ethernet, not bare Thunderbolt/Bridge.
            InterfaceRecord("en6", ("172.16.4.12/20",), hardware_port="Thunderbolt Ethernet Slot 1"),
        ]
        inv = evaluate_inventory(records)
        self.assertEqual([c.key for c in inv.candidates], ["en6:172.16.4.12"])
        self.assertEqual(inv.candidates[0].transport, "ethernet")
        excluded_by_iface = {(e.interface, e.reason) for e in inv.excluded}
        self.assertIn(("utun0", "vpn_or_tunnel"), excluded_by_iface)
        self.assertIn(("bridge100", "virtual_or_bridge"), excluded_by_iface)
        self.assertIn(("vmenet0", "virtual_or_bridge"), excluded_by_iface)
        self.assertIn(("awdl0", "internal_or_peer_to_peer"), excluded_by_iface)
        self.assertIn(("en9", "non_lan_hardware_port"), excluded_by_iface)
        self.assertIn(("en10", "non_lan_hardware_port"), excluded_by_iface)
        self.assertIn(("en1", "non_lan_hardware_port"), excluded_by_iface)
        self.assertIn(("en3", "interface_down"), excluded_by_iface)
        self.assertIn(("en4", "interface_not_running"), excluded_by_iface)
        self.assertIn(("en7", "interface_inactive"), excluded_by_iface)

    def test_mocked_ifconfig_and_networksetup_parsing(self):
        calls = []

        def fake_runner(cmd, **_kwargs):
            calls.append(cmd)
            if cmd[0].endswith("networksetup"):
                return SimpleNamespace(returncode=0, stdout=MOCK_NETWORKSETUP)
            if cmd[0].endswith("ifconfig"):
                return SimpleNamespace(returncode=0, stdout=MOCK_IFCONFIG_MULTI)
            raise AssertionError(f"Unexpected command: {cmd}")

        with patch.object(subprocess, "run", side_effect=AssertionError("live subprocess forbidden")):
            inv = discover_lan_inventory(runner=fake_runner)

        self.assertEqual(len(calls), 2)
        self.assertEqual(
            [(c.interface, c.address, c.transport) for c in inv.candidates],
            [
                ("en0", "192.168.1.20", "wifi"),
                ("en5", "10.0.20.15", "usb_ethernet"),
                ("en6", "172.16.4.12", "ethernet"),
            ],
        )
        self.assertTrue(inv.requires_explicit_choice)

        # Graceful fallback if networksetup fails: USB Ethernet en5 is still discovered via ifconfig.
        def ifconfig_only_runner(cmd, **_kwargs):
            if cmd[0].endswith("networksetup"):
                raise OSError("networksetup unavailable")
            return SimpleNamespace(returncode=0, stdout=MOCK_IFCONFIG_MULTI)

        with patch.object(subprocess, "run", side_effect=AssertionError("live subprocess forbidden")):
            records = collect_interface_inventory(runner=ifconfig_only_runner)
        self.assertTrue(any(r.name == "en5" and "10.0.20.15/24" in r.addresses for r in records))

    def test_injected_inventory_never_calls_subprocess(self):
        with patch.object(subprocess, "run", side_effect=AssertionError("live discovery forbidden")):
            inv = discover_lan_inventory(
                records=[InterfaceRecord("en5", ("10.0.20.15",), hardware_port="USB Ethernet")]
            )
        self.assertEqual([c.key for c in inv.candidates], ["en5:10.0.20.15"])

    def test_validate_bind_host_and_rfc1918(self):
        for ok in ("10.0.0.1", "172.16.0.1", "172.31.255.254", "192.168.1.2"):
            self.assertTrue(is_rfc1918_ipv4(ok))
            self.assertEqual(validate_bind_host(ok), ok)
        self.assertEqual(validate_bind_host("127.0.0.1", allow_loopback=True), "127.0.0.1")
        for bad in (
            "0.0.0.0",
            "127.0.0.1",
            "127.0.0.2",
            "169.254.1.1",
            "100.64.0.1",
            "8.8.8.8",
            "224.0.0.1",
            "::1",
            " 192.168.1.2 ",
            "192.168.1.2/24",
            "",
        ):
            with self.assertRaises(ValueError, msg=bad):
                validate_bind_host(bad, allow_loopback=False)
        with self.assertRaises(ValueError):
            validate_bind_host("127.0.0.2", allow_loopback=True)

    def test_diagnostics_and_sanitizer_never_contain_pairing_secrets(self):
        inv = evaluate_inventory([
            InterfaceRecord("en5", ("10.0.20.15",), hardware_port="USB 10/100/1000 LAN"),
            InterfaceRecord("utun0", ("10.8.0.2",), is_point_to_point=True),
        ])
        summary = inv.diagnostic_summary()
        self.assertEqual(summary["candidate_count"], 1)
        self.assertEqual(summary["excluded_count"], 1)
        self.assertEqual(summary["excluded_reasons"], {"vpn_or_tunnel": 1})
        self.assertNotIn("watchref://", str(summary))

        pin = "a" * 64
        token = "b" * 32
        secret_url = f"watchref://10.0.20.15:54321/{pin}/{token}"
        cleaned = sanitize_diagnostic(
            f"failed for {secret_url} with token={token} pin={pin}",
            secrets=(pin, token),
        )
        self.assertNotIn("watchref://", cleaned)
        self.assertNotIn(pin, cleaned)
        self.assertNotIn(token, cleaned)
        self.assertIn("<redacted-pairing-link>", cleaned)

    def test_multi_ip_single_interface_and_stdlib_purity(self):
        import ast
        from pathlib import Path

        # Two RFC1918 aliases on one interface require unambiguous selection (key or address).
        inv = evaluate_inventory([
            InterfaceRecord("en5", ("10.0.20.15/24", "192.168.99.5/24"), hardware_port="USB LAN"),
        ])
        self.assertTrue(inv.requires_explicit_choice)
        self.assertFalse(resolve_selection(inv, selected="en5").allowed)
        dec = resolve_selection(inv, selected="en5:192.168.99.5")
        self.assertTrue(dec.allowed)
        self.assertEqual(dec.candidate.address, "192.168.99.5")

        # mac_app/lan.py must import stdlib only (no socket, ssl, cryptography, PySide6, ctypes).
        src = (Path(__file__).with_name("lan.py")).read_text(encoding="utf-8")
        tree = ast.parse(src)
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertTrue(
            imported.isdisjoint({"socket", "ssl", "cryptography", "PySide6", "ctypes"}),
            imported,
        )


if __name__ == "__main__":
    unittest.main()
