"""Wake-on-LAN magic packet — pure stdlib, no dependencies.

A magic packet is 6 bytes of 0xFF followed by the target MAC repeated
16 times. Any machine that can UDP-broadcast it to port 9 wakes the PC
whose NIC has Wake-on-LAN enabled and stays powered.
"""

from __future__ import annotations

import re
import socket
import time

_MAC_RE = re.compile(r"^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$")


def parse_mac(mac: str) -> bytes:
    """Validate and normalise a MAC address to 6 raw bytes."""
    mac = mac.strip()
    if not _MAC_RE.match(mac):
        raise ValueError(f"Not a MAC address: {mac!r} (expected AA:BB:CC:DD:EE:FF)")
    return bytes(int(part, 16) for part in re.split(r"[:-]", mac))


def format_mac(mac_bytes: bytes) -> str:
    return ":".join(f"{b:02X}" for b in mac_bytes)


def build_magic_packet(mac: str) -> bytes:
    """Build the 102-byte magic packet for *mac*."""
    mac_bytes = parse_mac(mac)
    return b"\xff" * 6 + mac_bytes * 16


def send_wol(mac: str, broadcast: str = "255.255.255.255", port: int = 9,
             repeats: int = 3, delay: float = 0.2) -> int:
    """Broadcast a magic packet. Returns the number of packets sent.

    Use a *directed* broadcast (e.g. 192.168.1.255) when you know the
    subnet; the limited broadcast 255.255.255.255 works only when the
    sender is on the same LAN as the sleeping PC.
    """
    packet = build_magic_packet(mac)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sent = 0
        for i in range(repeats):
            sock.sendto(packet, (broadcast, port))
            sent += 1
            if i + 1 < repeats:
                time.sleep(delay)
    return sent