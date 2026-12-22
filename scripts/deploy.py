#!/usr/bin/env python3
"""Deploy AlexaWOL with SAM: stage a clean package, then ``sam deploy``.

Secrets live in ``.home/alexawol-secrets.json`` (gitignored). Missing
OAuth secrets and the account-linking PIN are generated on first run.

    python3 scripts/deploy.py                # deploy / update
    python3 scripts/deploy.py --print-pin    # show the linking PIN

Needs network, the AWS SAM CLI and AWS credentials. If .home/.aws exists
it is used instead of ~/.aws.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECRETS = ROOT / ".home" / "alexawol-secrets.json"
PACKAGE = ROOT / "build" / "package"

DEFAULTS = {
    "region": "us-west-2",  # en-AU skills are served from the FE region
    "stack": "AlexaWOL",
    "SkillId": "",
    "AlexaClientId": "pending",
    "AlexaClientSecret": "pending",
    "OAuthClientId": "alexa",
    "EventGateway": "https://api.fe.amazonalexa.com/v3/events",
}


def load_secrets() -> dict:
    data = json.loads(SECRETS.read_text()) if SECRETS.exists() else {}
    for k, v in DEFAULTS.items():
        data.setdefault(k, v)
    data.setdefault("OAuthClientSecret", secrets.token_urlsafe(32))
    data.setdefault("OAuthSecret", secrets.token_urlsafe(32))
    data.setdefault("LinkPin", f"{secrets.randbelow(10**6):06d}")
    SECRETS.parent.mkdir(exist_ok=True)
    SECRETS.write_text(json.dumps(data, indent=2))
    SECRETS.chmod(0o600)
    return data


def stage() -> None:
    shutil.rmtree(PACKAGE, ignore_errors=True)
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    shutil.copytree(ROOT / "lambda", PACKAGE / "lambda", ignore=ignore)
    shutil.copytree(ROOT / "alexawol", PACKAGE / "alexawol", ignore=ignore)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--print-pin", action="store_true")
    args = ap.parse_args()
    cfg = load_secrets()
    if args.print_pin:
        print(cfg["LinkPin"])
        return 0
    devices_file = ROOT / "alexawol" / "devices.json"
    if not devices_file.exists():
        sys.exit("alexawol/devices.json not found: copy devices.example.json "
                 "to devices.json and add your PC.")
    devices = json.loads(devices_file.read_text())
    stage()
    params = {k: cfg[k] for k in (
        "SkillId", "AlexaClientId", "AlexaClientSecret", "OAuthClientId",
        "OAuthClientSecret", "OAuthSecret", "LinkPin", "EventGateway")}
    raw = json.dumps(devices, separators=(",", ":")).encode()
    params["DevicesJson"] = "b64:" + base64.b64encode(raw).decode()
    env = {**os.environ, "SAM_CLI_TELEMETRY": "0"}
    # Optional repo-local setup: credentials in .home/, SAM in .tools/.
    if (ROOT / ".home" / ".aws").is_dir():
        env["HOME"] = str(ROOT / ".home")
    local_sam = ROOT / ".tools" / "pylibs" / "bin" / "sam"
    if local_sam.exists():
        env["PYTHONPATH"] = str(ROOT / ".tools" / "pylibs")
        sam = [sys.executable, str(local_sam)]
    elif shutil.which("sam"):
        sam = [shutil.which("sam")]
    else:
        sys.exit("AWS SAM CLI not found: install it, then re-run.")
    cmd = [*sam,
           "deploy", "--template-file", str(ROOT / "template.yaml"),
           "--stack-name", cfg["stack"], "--region", cfg["region"],
           "--resolve-s3", "--capabilities", "CAPABILITY_IAM",
           "--no-confirm-changeset", "--no-fail-on-empty-changeset",
           "--parameter-overrides",
           *[f"{k}={v}" for k, v in params.items() if v]]
    return subprocess.call(cmd, cwd=ROOT, env=env)


if __name__ == "__main__":
    raise SystemExit(main())
