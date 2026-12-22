#!/usr/bin/env python3
"""Optional $0 LAN gateway — run on anything always-on on the LAN
(a spare PC, Mac, Raspberry Pi, NAS). Stdlib only, no pip needed.

    python3 gateway/server.py [--host 0.0.0.0] [--port 8080]

AlexaWOL Lambda POSTs here on TurnOn (device "gateway" field), or
point it directly at any caller:

    curl -X POST http://<this-host>:8080/wol \
         -d '{"mac": "AA:BB:CC:DD:EE:FF", "broadcast": "192.168.1.255"}'

    curl http://<this-host>:8080/health

Only needed if you don't rely on the Echo itself broadcasting.
"""

from __future__ import annotations

import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from alexawol.wol import send_wol  # noqa: E402


class Handler(BaseHTTPRequestHandler):
    def _json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        if self.path == "/health":
            self._json(200, {"ok": True})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):  # noqa: N802
        if self.path != "/wol":
            self._json(404, {"error": "not found"})
            return
        try:
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            sent = send_wol(mac=data["mac"],
                           broadcast=data.get("broadcast", "255.255.255.255"),
                           repeats=data.get("repeats", 3))
            self._json(200, {"sent": sent, "mac": data["mac"]})
        except Exception as exc:  # noqa: BLE001 — surface any failure as JSON
            self._json(400, {"error": str(exc)})

    def log_message(self, *_args):  # keep stdout clean
        pass


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8080)
    args = ap.parse_args()
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()