#!/usr/bin/env python3
"""Find the MAC of the *wired Ethernet* adapter — the one to register.

    python3 scripts/find_mac.py            # Windows: ipconfig /all
                                           # macOS/Linux: ifconfig
    python3 scripts/find_mac.py --text ipconfig.txt

Wi-Fi and virtual adapters (VMware, VirtualBox, Hyper-V, TAP) are
ignored: they usually can't wake the PC. Print the MAC, put it in
alexawol/devices.json, then test with scripts/test_wol.py.
"""

from __future__ import annotations

import argparse
import platform
import re
import subprocess
import sys

_MAC = re.compile(r"^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$", re.M)
_SKIP = ("wi-fi", "wifi", "wireless", "vmware", "virtualbox", "hyper-v",
         "tap", "vethernet", "loopback", "bluetooth", "anpi", "utun",
         "lo", "gif", "stf")


def _candidates(text: str, system: str) -> list[tuple[str, str]]:
    """Return [(adapter_name, mac)] in file order."""
    out, current = [], ""
    for line in text.splitlines():
        # Windows adapter headers: "Ethernet adapter Ethernet0:" / "Wireless LAN adapter Wi-Fi:"
        m = re.match(r"^(?:Ethernet|Wireless LAN|Local Area Connection|Tunnel|WAN) adapter (.+):", line)
        if m:
            current = m.group(1)
            continue
        m = re.search(r"Physical Address[^:]*:\s*([0-9A-Fa-f-]{17})", line)
        if m and current:
            out.append((current, m.group(1).replace("-", ":")))
            continue
        # macOS/Linux ifconfig: "en0: flags=..." then "ether AA:BB:..."
        m = re.match(r"^(\w+):\s", line)
        if m:
            current = m.group(1)
            continue
        m = re.search(r"\bether\s+([0-9A-Fa-f:]{17})\b", line)
        if m and current:
            out.append((current, m.group(1)))
    return out


def pick_ethernet(candidates: list[tuple[str, str]]) -> tuple[str, str] | None:
    """First non-Wi-Fi, non-virtual candidate (en* interfaces win on
    macOS/Linux, where en0/en1 are the real NICs)."""
    ok = [(n, m) for n, m in candidates
          if _MAC.match(m) and not any(s in n.lower() for s in _SKIP)]
    for name, mac in ok:
        if name.startswith("en"):
            return name, mac
    return ok[0] if ok else None


def _run(system: str) -> str:
    if system == "Windows":
        return subprocess.check_output(["ipconfig", "/all"], text=True,
                                      errors="replace")
    return subprocess.check_output(["ifconfig"], text=True, errors="replace")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", help="read ipconfig/ifconfig output from a file")
    args = ap.parse_args()
    system = platform.system()
    text = open(args.text, encoding="utf-8", errors="replace").read() \
        if args.text else _run(system)
    pick = pick_ethernet(_candidates(text, system))
    if not pick:
        print("No Ethernet adapter found. Start with wired Ethernet, "
              "then re-run.", file=sys.stderr)
        sys.exit(1)
    print(f"{pick[0]}  ->  {pick[1].upper()}")


if __name__ == "__main__":
    main()