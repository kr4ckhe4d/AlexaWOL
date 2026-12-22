"""Device config: the only thing Alexa needs to know.

Devices are stored as a JSON list in the ``DEVICES_JSON`` env var
(used by Lambda) or in ``devices.json`` next to this package for local
runs. Each device:

    {
      "friendlyName": "Living room PC",
      "mac": "AA:BB:CC:DD:EE:FF",
      "broadcast": "192.168.1.255",   # optional, directed broadcast
      "gateway": "http://192.168.1.50:8080"  # optional, see gateway/
    }

``mac`` is the *wired Ethernet* adapter's MAC — never Wi-Fi or a
virtual adapter. See scripts/find_mac.py.
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path

from .wol import parse_mac


def _validate(device: dict) -> dict:
    name = str(device.get("friendlyName", "")).strip()
    mac = str(device.get("mac", "")).strip()
    if not name:
        raise ValueError("device is missing friendlyName")
    parse_mac(mac)  # raises on a bad MAC
    out = {"friendlyName": name, "mac": mac.upper()}
    if device.get("broadcast"):
        out["broadcast"] = str(device["broadcast"])
    if device.get("gateway"):
        out["gateway"] = str(device["gateway"])
    return out


def load_devices(env: str | None = None) -> list[dict]:
    """Load devices from DEVICES_JSON, else devices.json, else []."""
    raw = env if env is not None else os.environ.get("DEVICES_JSON", "")
    if raw.startswith("b64:"):  # deploy.py base64s it to survive SAM quoting
        raw = base64.b64decode(raw[4:]).decode()
    if raw.strip():
        data = json.loads(raw)
    else:
        path = Path(__file__).with_name("devices.json")
        data = json.loads(path.read_text()) if path.exists() else []
    if not isinstance(data, list):
        raise ValueError("devices config must be a JSON list")
    return [_validate(d) for d in data]


def appliance_id(device: dict) -> str:
    """Stable Alexa appliance id derived from the friendly name."""
    return device["friendlyName"].lower().replace(" ", "-")