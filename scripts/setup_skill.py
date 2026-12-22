#!/usr/bin/env python3
"""One-command setup: deploy the Lambda, create the Alexa skill, link them.

    python3 scripts/setup_skill.py --locale en-US

Needs the AWS SAM CLI (with AWS credentials), the ASK CLI (after
``ask configure``) and alexawol/devices.json. Safe to re-run: an existing
skill is reused. See docs/SETUP.md.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import deploy  # noqa: E402

NA = ("us-east-1", "https://api.amazonalexa.com/v3/events")
EU = ("eu-west-1", "https://api.eu.amazonalexa.com/v3/events")
FE = ("us-west-2", "https://api.fe.amazonalexa.com/v3/events")
# locale: (Lambda region, event gateway, distribution country)
LOCALES = {
    "en-US": (*NA, "US"),
    "en-CA": (*NA, "CA"),
    "en-GB": (*EU, "GB"),
    "en-IN": (*EU, "IN"),
    "en-AU": (*FE, "AU"),
}


def build_manifest(template: dict, locale: str, function_arn: str,
                   device_name: str) -> dict:
    """Fill skill/skill.json for one locale and Lambda."""
    manifest = json.loads(json.dumps(template))
    body = manifest["manifest"]
    info = body["publishingInformation"]
    entry = next(iter(info["locales"].values()))
    entry["examplePhrases"] = [f"Alexa, turn on {device_name}"]
    info["locales"] = {locale: entry}
    info["distributionCountries"] = [LOCALES[locale][2]]
    body["privacyAndCompliance"]["locales"] = {locale: {}}
    body["apis"]["smartHome"]["endpoint"]["uri"] = function_arn
    return manifest


def linking_request(link_url: str, client_id: str, client_secret: str) -> dict:
    base = link_url.rstrip("/")
    return {"accountLinkingRequest": {
        "type": "AUTH_CODE",
        "authorizationUrl": f"{base}/authorize",
        "accessTokenUrl": f"{base}/token",
        "clientId": client_id,
        "clientSecret": client_secret,
        "accessTokenScheme": "HTTP_BASIC",
        "scopes": ["wol"],
        "domains": [],
        "defaultTokenExpirationInSeconds": 31536000,
    }}


def _tool(name: str, local: Path, env: dict) -> list[str]:
    if local.exists():
        return [sys.executable, str(local)] if name == "sam" else [str(local)]
    found = shutil.which(name, path=env.get("PATH"))
    if not found:
        sys.exit(f"'{name}' not found: see docs/SETUP.md, step 1.")
    return [found]


def _env() -> dict:
    env = {**os.environ, "SAM_CLI_TELEMETRY": "0"}
    home = ROOT / ".home"
    # Optional repo-local credentials, matching deploy.py.
    if (home / ".aws").is_dir():
        env["HOME"] = str(home)
    if (ROOT / ".tools" / "pylibs").is_dir():
        env["PYTHONPATH"] = str(ROOT / ".tools" / "pylibs")
    return env


def ask(*args: str) -> dict:
    """Run ``ask smapi ...`` and return its JSON output."""
    env = _env()
    if (ROOT / ".home" / ".ask").is_dir():
        env["HOME"] = str(ROOT / ".home")
    cmd = [*_tool("ask", ROOT / ".tools" / "npm" / "bin" / "ask", env),
           "smapi", *args]
    run = subprocess.run(cmd, env=env, cwd=ROOT, capture_output=True, text=True)
    if run.returncode:
        sys.exit(f"ask smapi {args[0]} failed:\n{run.stderr or run.stdout}")
    start = run.stdout.find("{")
    if start < 0:
        return {}
    # raw_decode: ignore any warning text the CLI prints after the JSON
    return json.JSONDecoder().raw_decode(run.stdout[start:])[0]


def stack_outputs(stack: str, region: str) -> dict:
    env = _env()
    cmd = [*_tool("sam", ROOT / ".tools" / "pylibs" / "bin" / "sam", env),
           "list", "stack-outputs", "--stack-name", stack,
           "--region", region, "--output", "json"]
    out = subprocess.check_output(cmd, env=env, cwd=ROOT, text=True)
    rows = json.loads(out[out.index("["):])
    return {r["OutputKey"]: r["OutputValue"] for r in rows}


def run_deploy() -> None:
    if subprocess.call([sys.executable, str(ROOT / "scripts" / "deploy.py")]):
        sys.exit("Deploy failed (see the output above).")


def save(cfg: dict) -> None:
    deploy.SECRETS.write_text(json.dumps(cfg, indent=2))


def wait_for_skill(skill_id: str, tries: int = 60) -> str:
    for _ in range(tries):
        status = ask("get-skill-status", "-s", skill_id, "--resource", "manifest")
        update = status.get("manifest", {}).get("lastUpdateRequest", {})
        if update.get("status") == "SUCCEEDED":
            return "SUCCEEDED"
        if update.get("status") == "FAILED":
            print(json.dumps(update, indent=2))
            return "FAILED"
        time.sleep(5)
    sys.exit("Skill is still being created; re-run this script in a minute.")


def create_skill(cfg: dict, function_arn: str, device_name: str) -> None:
    """Create the skill, or resume one from an interrupted run."""
    skill_id = cfg.get("PendingSkillId")
    if not skill_id:
        template = json.loads((ROOT / "skill" / "skill.json").read_text())
        path = ROOT / "build" / "skill.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(build_manifest(
            template, cfg["locale"], function_arn, device_name), indent=2))
        skill_id = ask("create-skill-for-vendor", "--manifest",
                       "file:build/skill.json")["skillId"]
        cfg["PendingSkillId"] = skill_id
        save(cfg)
    if wait_for_skill(skill_id) == "FAILED":
        # A skill whose creation failed can't be updated, so start over.
        ask("delete-skill", "-s", skill_id)
        del cfg["PendingSkillId"]
        save(cfg)
        sys.exit("Amazon rejected the manifest (details above). Fix "
                 "skill/skill.json and re-run.")
    cfg["SkillId"] = cfg.pop("PendingSkillId")
    save(cfg)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--locale", choices=sorted(LOCALES),
                    help="your Alexa language (needed on the first run)")
    args = ap.parse_args()

    devices_file = ROOT / "alexawol" / "devices.json"
    if not devices_file.exists():
        sys.exit("alexawol/devices.json not found: see docs/SETUP.md, step 3.")
    device_name = json.loads(devices_file.read_text())[0]["friendlyName"]

    cfg = deploy.load_secrets()
    locale = args.locale or cfg.get("locale")
    if not locale and cfg["SkillId"]:
        locale = "en-AU"  # set up before this script existed
    if not locale:
        ap.error("--locale is required on the first run")
    region, gateway, _ = LOCALES[locale]
    if cfg["SkillId"] and region != cfg["region"]:
        sys.exit(f"Existing skill is in {cfg['region']}; {locale} needs "
                 f"{region}. See 'Uninstall' in docs/SETUP.md first.")
    cfg.update(locale=locale, region=region, EventGateway=gateway)
    save(cfg)

    print(f"==> Deploying the Lambda to {region}")
    run_deploy()
    outputs = stack_outputs(cfg["stack"], region)

    if not cfg["SkillId"]:
        print("==> Creating the Alexa skill")
        create_skill(cfg, outputs["FunctionArn"], device_name)

    print("==> Fetching skill credentials and locking the Lambda to the skill")
    creds = ask("get-skill-credentials", "-s",
                cfg["SkillId"])["skillMessagingCredentials"]
    cfg.update(AlexaClientId=creds["clientId"],
               AlexaClientSecret=creds["clientSecret"])
    save(cfg)
    run_deploy()

    print("==> Configuring account linking")
    path = ROOT / "build" / "account-linking.json"
    path.parent.mkdir(exist_ok=True)
    path.touch(mode=0o600)
    path.write_text(json.dumps(linking_request(
        outputs["LinkUrl"], cfg["OAuthClientId"], cfg["OAuthClientSecret"])))
    try:
        ask("update-account-linking-info", "-s", cfg["SkillId"],
            "--account-linking-request", "file:build/account-linking.json")
    finally:
        path.unlink()

    print(f"""
Done. Finish in the Alexa app:
  1. More > Skills & Games > Your Skills > Dev > AlexaWOL > Enable
  2. Enter this PIN: {cfg['LinkPin']}
  3. Allow the permission to send Alexa events
  4. Discover devices, then say "Alexa, turn on {device_name}" """)


if __name__ == "__main__":
    main()
