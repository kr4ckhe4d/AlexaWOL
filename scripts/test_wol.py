#!/usr/bin/env python3
"""Local Wake-on-LAN test — before you touch Alexa at all.

    python3 scripts/test_wol.py --mac AA:BB:CC:DD:EE:FF \
        --broadcast 192.168.1.255

Put the PC to sleep (or shut down), run this from another machine on
the same LAN (this Mac, a phone, a Pi), and watch it wake. Test
sleep first, then shutdown separately — sleep working does not
prove shutdown works. If this fails, no Alexa skill can fix it:
check BIOS/UEFI WOL + Device Manager "Wake on Magic Packet".
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from alexawol.wol import send_wol  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mac", required=True)
    ap.add_argument("--broadcast", default="255.255.255.255",
                    help="directed broadcast, e.g. 192.168.1.255")
    ap.add_argument("--repeats", type=int, default=3)
    args = ap.parse_args()
    sent = send_wol(args.mac, broadcast=args.broadcast, repeats=args.repeats)
    print(f"Sent {sent} magic packets to {args.mac} "
          f"via {args.broadcast}:9 — PC should wake now.")


if __name__ == "__main__":
    main()