"""Pure local private-LAN interface inventory and explicit choice logic.

Stdlib-only. Accepts injected interface inventories or a mocked command runner so
tests never probe live interfaces or open sockets. Never handles pairing secrets.
"""
from __future__ import annotations

from dataclasses import dataclass
import ipaddress
import re
import subprocess
from typing import Any, Callable, Iterable, Mapping, Sequence

RFC1918_NETWORKS: tuple[ipaddress.IPv4Network, ...] = (
    ipaddress.IPv4Network("10.0.0.0/8"),
    ipaddress.IPv4Network("172.16.0.0/12"),
    ipaddress.IPv4Network("192.168.0.0/16"),
)
CGNAT_NETWORK = ipaddress.IPv4Network("100.64.0.0/10")

_EN_NAME_RE = re.compile(r"^en(\d+)$")
_BARE_THUNDERBOLT_RE = re.compile(r"^thunderbolt(?:\s+\d+)?$", re.IGNORECASE)
_PAIRING_URI_RE = re.compile(r"watchref://[^\s'\"<>]+", re.IGNORECASE)

_VPN_PREFIXES = (
    "utun", "tun", "tap", "ipsec", "ppp", "gif", "stf", "wg", "tailscale", "feth",
)
_VIRTUAL_PREFIXES = (
    "bridge", "vmenet", "vmnet", "vboxnet", "docker", "veth", "virbr", "podman",
    "cni", "flannel",
)
_INTERNAL_PREFIXES = (
    "awdl", "llw", "anpi", "ap", "pdp_ip", "pktap", "iptap", "xhc", "vh",
)
_EXCLUDED_PORT_SUBSTRINGS = (
    "iphone usb",
    "ipad usb",
    "bluetooth",
    "hotspot",
    "cellular",
    "wwan",
    "modem",
    "vpn",
    "wireguard",
    "tailscale",
    "docker",
    "virtual",
    "vmware",
    "parallels",
    "bridge",
    "loopback",
    "firewire",
)

NO_PRIVATE_LAN_MESSAGE = "No private LAN available. Use manual entry or CSV."
MULTIPLE_LAN_CHOICE_MESSAGE = (
    "Multiple private LANs available. Choose the interface shared with your iPhone."
)
EXPLICIT_CHOICE_REQUIRED_MESSAGE = (
    "Confirm the private LAN interface before opening a local listener."
)


class NoPrivateLanError(OSError):
    """Raised when no eligible private RFC1918 LAN interface is available."""


class MultipleLanChoicesError(ValueError):
    """Raised when multiple eligible LANs exist and none was explicitly chosen."""

    def __init__(self, inventory: LanInventory, message: str = MULTIPLE_LAN_CHOICE_MESSAGE):
        super().__init__(message)
        self.inventory = inventory


@dataclass(frozen=True)
class InterfaceRecord:
    """Injected or parsed snapshot of one host network interface."""

    name: str
    addresses: tuple[str, ...] = ()
    hardware_port: str = ""
    is_up: bool = True
    is_running: bool = True
    is_loopback: bool = False
    is_point_to_point: bool = False
    is_broadcast: bool = True
    status: str = ""
    media: str = ""
    kind: str = ""


@dataclass(frozen=True)
class LanCandidate:
    """Eligible RFC1918 IPv4 LAN interface available for explicit user choice."""

    interface: str
    address: str
    transport: str
    hardware_port: str
    label: str

    @property
    def key(self) -> str:
        return f"{self.interface}:{self.address}"


@dataclass(frozen=True)
class ExcludedEntry:
    """Non-secret diagnostic record explaining why an interface/address was excluded."""

    interface: str
    address: str
    reason: str


@dataclass(frozen=True)
class LanInventory:
    """Evaluated LAN inventory separated into eligible choices and excluded entries."""

    candidates: tuple[LanCandidate, ...]
    excluded: tuple[ExcludedEntry, ...] = ()

    @property
    def has_candidates(self) -> bool:
        return bool(self.candidates)

    @property
    def requires_explicit_choice(self) -> bool:
        return len(self.candidates) > 1

    def find_candidate(self, selection: LanCandidate | str | None) -> LanCandidate | None:
        """Resolve an explicit user selection against this inventory only."""
        if selection is None:
            return None
        if isinstance(selection, LanCandidate):
            for candidate in self.candidates:
                if candidate == selection:
                    return candidate
            return None
        token = str(selection).strip()
        if not token:
            return None
        for candidate in self.candidates:
            if token == candidate.key:
                return candidate
        by_address = [c for c in self.candidates if c.address == token]
        if len(by_address) == 1:
            return by_address[0]
        by_interface = [c for c in self.candidates if c.interface == token]
        if len(by_interface) == 1:
            return by_interface[0]
        return None

    def diagnostic_summary(self) -> dict[str, Any]:
        """Return a safe, secret-free diagnostic summary of this inventory."""
        reason_counts: dict[str, int] = {}
        for item in self.excluded:
            reason_counts[item.reason] = reason_counts.get(item.reason, 0) + 1
        return {
            "candidate_count": len(self.candidates),
            "requires_explicit_choice": self.requires_explicit_choice,
            "candidates": [
                {
                    "interface": c.interface,
                    "address": c.address,
                    "transport": c.transport,
                    "hardware_port": c.hardware_port,
                }
                for c in self.candidates
            ],
            "excluded_count": len(self.excluded),
            "excluded_reasons": dict(sorted(reason_counts.items())),
        }


@dataclass(frozen=True)
class SelectionDecision:
    """Result of validating an explicit LAN choice against an inventory."""

    allowed: bool
    candidate: LanCandidate | None
    reason: str
    message: str


def is_rfc1918_ipv4(host: str | ipaddress.IPv4Address) -> bool:
    """Return True iff host is a canonical RFC1918 private IPv4 address."""
    try:
        address = host if isinstance(host, ipaddress.IPv4Address) else ipaddress.IPv4Address(host)
    except (ValueError, TypeError):
        return False
    return any(address in network for network in RFC1918_NETWORKS)


def validate_bind_host(host: str, *, allow_loopback: bool = False) -> str:
    """Validate an explicit bind host (strict RFC1918 IPv4, or 127.0.0.1 if allowed)."""
    if not isinstance(host, str) or not host or host != host.strip():
        raise ValueError("Expected a private LAN IPv4 address")
    try:
        address = ipaddress.IPv4Address(host)
    except ValueError as exc:
        raise ValueError("Expected a private LAN IPv4 address") from exc
    canonical = str(address)
    if allow_loopback and canonical == "127.0.0.1":
        return canonical
    if not is_rfc1918_ipv4(address):
        raise ValueError("Expected a private LAN address")
    return canonical


def sanitize_diagnostic(text: str, *, secrets: Iterable[str] = ()) -> str:
    """Strip pairing URIs and any supplied secret substrings from diagnostic text."""
    cleaned = _PAIRING_URI_RE.sub("<redacted-pairing-link>", str(text))
    for secret in secrets:
        if secret:
            cleaned = cleaned.replace(secret, "<redacted>")
    return cleaned


def _clean_text(value: str) -> str:
    return " ".join(str(value or "").split())


def _excluded_interface_reason(record: InterfaceRecord) -> str | None:
    name = _clean_text(record.name)
    lower = name.lower()
    kind = _clean_text(record.kind).lower()
    port = _clean_text(record.hardware_port)
    port_lower = port.lower()

    if not name:
        return "non_lan_interface_name"
    if record.is_loopback or lower == "lo0" or lower.startswith("lo"):
        return "loopback_interface"
    if (
        record.is_point_to_point
        or kind in ("vpn", "tunnel")
        or any(lower.startswith(prefix) for prefix in _VPN_PREFIXES)
    ):
        return "vpn_or_tunnel"
    if kind in ("virtual", "bridge", "docker", "vm") or any(
        lower.startswith(prefix) for prefix in _VIRTUAL_PREFIXES
    ):
        return "virtual_or_bridge"
    if kind in ("internal", "p2p", "cellular", "tether") or any(
        lower.startswith(prefix) for prefix in _INTERNAL_PREFIXES
    ):
        return "internal_or_peer_to_peer"
    if not _EN_NAME_RE.fullmatch(name):
        return "non_lan_interface_name"
    if port_lower:
        if any(token in port_lower for token in _EXCLUDED_PORT_SUBSTRINGS):
            return "non_lan_hardware_port"
        if _BARE_THUNDERBOLT_RE.fullmatch(port_lower):
            return "non_lan_hardware_port"
    if not record.is_up:
        return "interface_down"
    if not record.is_running:
        return "interface_not_running"
    if _clean_text(record.status).lower() == "inactive":
        return "interface_inactive"
    return None


def _classify_transport(record: InterfaceRecord) -> str:
    kind = _clean_text(record.kind).lower()
    if kind in ("usb_ethernet", "ethernet", "wifi", "lan"):
        return kind
    port_lower = _clean_text(record.hardware_port).lower()
    media_lower = _clean_text(record.media).lower()
    if any(tok in port_lower for tok in ("wi-fi", "wifi", "airport")):
        return "wifi"
    if "usb" in port_lower:
        return "usb_ethernet"
    if "ethernet" in port_lower or "lan" in port_lower:
        return "ethernet"
    if any(tok in media_lower for tok in ("baset", "ethernet", "full-duplex", "half-duplex")):
        return "ethernet"
    return "lan"


def _format_candidate_label(interface: str, address: str, transport: str, hardware_port: str) -> str:
    clean_port = _clean_text(hardware_port)
    if clean_port:
        prefix = clean_port
    elif transport == "usb_ethernet":
        prefix = "USB Ethernet"
    elif transport == "ethernet":
        prefix = "Ethernet"
    elif transport == "wifi":
        prefix = "Wi-Fi"
    else:
        prefix = "Private LAN"
    return f"{prefix} ({interface}) · {address}"


def _classify_address(raw: str) -> tuple[str | None, str | None]:
    """Return (canonical_ipv4, None) if eligible, else (None, exclusion_reason)."""
    text = _clean_text(raw)
    if not text:
        return None, "invalid_address"
    prefixlen: int | None = None
    addr_part = text
    if "/" in text:
        parts = text.split("/")
        if len(parts) != 2:
            return None, "invalid_address"
        addr_part, prefix_str = parts
        try:
            prefixlen = int(prefix_str)
        except ValueError:
            return None, "invalid_address"
    # Strip IPv6 zone suffix (e.g., fe80::1%en0) so IPv6 is classified cleanly.
    if "%" in addr_part:
        addr_part = addr_part.split("%", 1)[0]
    try:
        parsed = ipaddress.ip_address(addr_part)
    except ValueError:
        return None, "invalid_address"
    if isinstance(parsed, ipaddress.IPv6Address):
        return None, "non_ipv4"
    if prefixlen is not None and not (0 <= prefixlen <= 32):
        return None, "invalid_address"
    if parsed.is_unspecified:
        return None, "unspecified_address"
    if parsed.is_loopback:
        return None, "loopback_address"
    if parsed.is_link_local:
        return None, "link_local_address"
    if parsed in CGNAT_NETWORK:
        return None, "cgnat_address"
    if parsed.is_multicast or parsed.is_reserved or parsed == ipaddress.IPv4Address("255.255.255.255"):
        return None, "multicast_or_reserved_address"
    if not is_rfc1918_ipv4(parsed):
        return None, "non_private_ipv4"
    if prefixlen is not None and prefixlen < 31:
        network = ipaddress.IPv4Network((parsed, prefixlen), strict=False)
        if parsed == network.network_address or parsed == network.broadcast_address:
            return None, "network_or_broadcast_address"
    return str(parsed), None


def _natural_interface_key(candidate: LanCandidate) -> tuple[int, str, str]:
    match = _EN_NAME_RE.fullmatch(candidate.interface)
    num = int(match.group(1)) if match else 10**9
    return (num, candidate.interface, candidate.address)


def evaluate_inventory(records: Iterable[InterfaceRecord]) -> LanInventory:
    """Evaluate injected interface records into eligible LAN candidates and exclusions."""
    candidates: list[LanCandidate] = []
    excluded: list[ExcludedEntry] = []
    seen_addresses: set[str] = set()

    for record in records:
        name = _clean_text(record.name)
        iface_reason = _excluded_interface_reason(record)
        if iface_reason is not None:
            if record.addresses:
                for raw in record.addresses:
                    excluded.append(ExcludedEntry(name, _clean_text(raw), iface_reason))
            else:
                excluded.append(ExcludedEntry(name, "", iface_reason))
            continue
        if not record.addresses:
            excluded.append(ExcludedEntry(name, "", "no_addresses"))
            continue

        transport = _classify_transport(record)
        hardware_port = _clean_text(record.hardware_port)
        for raw in record.addresses:
            canonical, addr_reason = _classify_address(raw)
            if addr_reason is not None or canonical is None:
                excluded.append(ExcludedEntry(name, _clean_text(raw), addr_reason or "invalid_address"))
                continue
            if canonical in seen_addresses:
                excluded.append(ExcludedEntry(name, canonical, "duplicate_address"))
                continue
            seen_addresses.add(canonical)
            candidates.append(
                LanCandidate(
                    interface=name,
                    address=canonical,
                    transport=transport,
                    hardware_port=hardware_port,
                    label=_format_candidate_label(name, canonical, transport, hardware_port),
                )
            )

    candidates.sort(key=_natural_interface_key)
    return LanInventory(candidates=tuple(candidates), excluded=tuple(excluded))


def resolve_selection(
    inventory: LanInventory,
    *,
    selected: LanCandidate | str | None = None,
    allow_single_auto: bool = False,
) -> SelectionDecision:
    """Validate an explicit interface choice against an evaluated inventory.

    Never auto-selects when multiple LANs exist, even if allow_single_auto is True.
    """
    if not inventory.candidates:
        return SelectionDecision(
            allowed=False,
            candidate=None,
            reason="no_private_lan",
            message=NO_PRIVATE_LAN_MESSAGE,
        )
    if selected is not None:
        match = inventory.find_candidate(selected)
        if match is None:
            return SelectionDecision(
                allowed=False,
                candidate=None,
                reason="selection_not_in_inventory",
                message="Selected interface is not an eligible private LAN.",
            )
        return SelectionDecision(
            allowed=True,
            candidate=match,
            reason="selected",
            message=f"Selected {match.label}.",
        )
    if len(inventory.candidates) > 1:
        return SelectionDecision(
            allowed=False,
            candidate=None,
            reason="explicit_choice_required",
            message=MULTIPLE_LAN_CHOICE_MESSAGE,
        )
    if allow_single_auto:
        only = inventory.candidates[0]
        return SelectionDecision(
            allowed=True,
            candidate=only,
            reason="single_lan",
            message=f"Selected {only.label}.",
        )
    return SelectionDecision(
        allowed=False,
        candidate=None,
        reason="explicit_choice_required",
        message=EXPLICIT_CHOICE_REQUIRED_MESSAGE,
    )


def parse_hardware_ports(text: str) -> dict[str, str]:
    """Parse `/usr/sbin/networksetup -listallhardwareports` into {device: port_name}."""
    ports: dict[str, str] = {}
    current_port = ""
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            current_port = ""
            continue
        if line.startswith("Hardware Port:"):
            current_port = line.split(":", 1)[1].strip()
        elif line.startswith("Device:") and current_port:
            device = line.split(":", 1)[1].strip()
            if device:
                ports[device] = current_port
    return ports


def _netmask_to_prefixlen(mask_token: str) -> int | None:
    token = mask_token.strip()
    if token.lower().startswith("0x"):
        try:
            value = int(token, 16)
        except ValueError:
            return None
        if not (0 <= value <= 0xFFFFFFFF):
            return None
        bits = f"{value:032b}"
        if "01" in bits:
            return None
        return bits.count("1")
    try:
        net = ipaddress.IPv4Network(f"0.0.0.0/{token}", strict=False)
        return net.prefixlen
    except ValueError:
        return None


_IFCONFIG_HEADER_RE = re.compile(r"^([A-Za-z0-9_.:-]+):\s+flags=[0-9a-fA-Fx]+<([^>]*)>")
_INET4_RE = re.compile(r"^\s+inet\s+(\S+)(?:\s+-->\s+\S+)?(?:\s+netmask\s+(\S+))?")
_INET6_RE = re.compile(r"^\s+inet6\s+(\S+)")


def parse_ifconfig(
    text: str,
    hardware_ports: Mapping[str, str] | None = None,
) -> tuple[InterfaceRecord, ...]:
    """Parse macOS/BSD `/sbin/ifconfig -a` output into InterfaceRecord snapshots."""
    ports = hardware_ports or {}
    records: list[InterfaceRecord] = []
    current: dict[str, Any] | None = None

    def flush() -> None:
        if current is None:
            return
        flags = current["flags"]
        records.append(
            InterfaceRecord(
                name=current["name"],
                addresses=tuple(current["addresses"]),
                hardware_port=ports.get(current["name"], ""),
                is_up="UP" in flags,
                is_running="RUNNING" in flags,
                is_loopback="LOOPBACK" in flags,
                is_point_to_point="POINTOPOINT" in flags,
                is_broadcast="BROADCAST" in flags,
                status=current["status"],
                media=current["media"],
            )
        )

    for line in text.splitlines():
        header = _IFCONFIG_HEADER_RE.match(line)
        if header:
            flush()
            name = header.group(1)
            flags = {f.strip().upper() for f in header.group(2).split(",") if f.strip()}
            current = {
                "name": name,
                "flags": flags,
                "addresses": [],
                "status": "",
                "media": "",
            }
            continue
        if current is None:
            continue
        m4 = _INET4_RE.match(line)
        if m4:
            ip_str, mask_str = m4.group(1), m4.group(2)
            if mask_str:
                prefix = _netmask_to_prefixlen(mask_str)
                current["addresses"].append(f"{ip_str}/{prefix}" if prefix is not None else ip_str)
            else:
                current["addresses"].append(ip_str)
            continue
        m6 = _INET6_RE.match(line)
        if m6:
            current["addresses"].append(m6.group(1))
            continue
        stripped = line.strip()
        if stripped.startswith("status:"):
            current["status"] = stripped.split(":", 1)[1].strip()
        elif stripped.startswith("media:"):
            current["media"] = stripped.split(":", 1)[1].strip()

    flush()
    return tuple(records)


def collect_interface_inventory(
    *,
    runner: Callable[..., Any] | None = None,
) -> tuple[InterfaceRecord, ...]:
    """Read local macOS interface state on demand via ifconfig and networksetup.

    Performs no network traffic, socket creation, or DNS/mDNS lookup. Call only
    when the user explicitly initiates Watch Reference LAN pairing.
    """
    run = runner or subprocess.run
    hardware_ports: dict[str, str] = {}
    try:
        ns = run(
            ["/usr/sbin/networksetup", "-listallhardwareports"],
            capture_output=True,
            text=True,
            timeout=2,
        )
        if getattr(ns, "returncode", 1) == 0 and getattr(ns, "stdout", ""):
            hardware_ports = parse_hardware_ports(ns.stdout)
    except (OSError, subprocess.SubprocessError):
        hardware_ports = {}

    try:
        ifc = run(
            ["/sbin/ifconfig", "-a"],
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return ()
    if getattr(ifc, "returncode", 1) != 0 or not getattr(ifc, "stdout", ""):
        return ()
    return parse_ifconfig(ifc.stdout, hardware_ports)


def discover_lan_inventory(
    records: Iterable[InterfaceRecord] | None = None,
    *,
    runner: Callable[..., Any] | None = None,
) -> LanInventory:
    """Evaluate either injected records or an on-demand system interface snapshot."""
    if records is not None:
        return evaluate_inventory(records)
    return evaluate_inventory(collect_interface_inventory(runner=runner))
