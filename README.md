# AlexaWOL — wake your PC with Alexa, for $0

A free, own version of RemoteRelay's Alexa wake: no account, no
subscription, no desktop agent on the PC. The Echo on your LAN does
the Wake-on-LAN broadcast; a tiny AWS Lambda just tells Alexa which
MAC address to use.

**Cost: $0.** Lambda free tier (1M requests/mo, permanent) + a free
Lambda Function URL for account linking. No API Gateway, no DynamoDB,
no server, no Home Assistant Cloud.

```
You: "Alexa, turn on My PC"
  → Alexa → Lambda (this repo) → WakeOnLANController.WakeUp event
  → Alexa tells your Echo → Echo broadcasts magic packet → PC wakes
```

## You need

- An AWS account, the AWS SAM CLI and Python 3
- An Amazon developer account and the ASK CLI
- An Echo on the same LAN as the PC

## 1. Prove WOL works first (no Alexa yet)

1. PC plugged in, **wired Ethernet**. Enable Wake-on-LAN in BIOS/UEFI
   and "Wake on Magic Packet" in Device Manager → Ethernet adapter.
2. Find the Ethernet MAC (not Wi-Fi/virtual):

   ```bash
   python3 scripts/find_mac.py   # Windows: ipconfig /all
   ```
3. Put the PC to sleep, then from another machine on the LAN:

   ```bash
   python3 scripts/test_wol.py --mac AA:BB:CC:DD:EE:FF --broadcast 192.168.1.255
   ```

   Sleep working ≠ shutdown working — test both. If this fails,
   stop here: check BIOS/adapter power. No skill fixes hardware.

## 2. Deploy the Lambda

Smart Home Lambdas must live in the region matching the skill locale:
**en-AU / ja-JP → us-west-2**, NA → us-east-1, EU/IN → eu-west-1
(ap-southeast-2 etc. are not supported by Alexa).

List your PCs first (the file is gitignored):

```bash
cp alexawol/devices.example.json alexawol/devices.json
```

Devices come from that file; secrets (skill id, skill
messaging credentials, OAuth secrets, linking PIN) from
`.home/alexawol-secrets.json` (gitignored, generated on first run).

```bash
python3 scripts/deploy.py              # stages lambda/ + alexawol/, sam deploy
python3 scripts/deploy.py --print-pin  # PIN for account linking
```

## 3. Create the skill (SMAPI / ASK CLI)

Fill in the Lambda ARN placeholder in `skill/skill.json`, and change
the `en-AU` locale and `AU` country if yours differ (and `region` /
`EventGateway` in the secrets file to match).

1. Alexa only accepts a manifest whose Lambda already has an
   "Alexa Smart Home" trigger for *that* skill id, and a failed create
   can't be updated. So: add a temporary trigger without a skill id,
   `ask smapi create-skill-for-vendor --manifest file:skill/skill.json`,
   put the new id in the secrets file, `ask smapi get-skill-credentials`
   → `AlexaClientId`/`AlexaClientSecret`, redeploy, remove the
   temporary trigger.
2. `ask smapi update-account-linking-info` → AUTH_CODE,
   `<LinkUrl>/authorize`, `<LinkUrl>/token`, HTTP_BASIC.
3. Alexa app → Skills → Your Skills → Dev → AlexaWOL → Enable →
   enter the PIN → allow "send Alexa events" → Discover devices →
   **"Alexa, turn on My PC"**.

## Optional: local gateway

If the Echo alone doesn't broadcast (older Echo / weird subnet),
run [`gateway/server.py`](gateway/server.py) on anything always-on
on the LAN and add a `"gateway"` URL to the device. Lambda then also
POSTs to it — so that URL must be reachable *from AWS* (e.g. a
Cloudflare/Tailscale Funnel tunnel), not a bare `192.168.x.x`.

**The gateway has no authentication.** Anyone who can reach its URL
can send wake packets on your LAN, so don't expose it publicly without
putting auth in front of it.

## Layout

| Path | What |
|---|---|
| `alexawol/wol.py` | Magic packet builder/sender (stdlib only) |
| `alexawol/devices.py` | Device config loading |
| `lambda/handler.py` | Alexa Smart Home v3 + account-linking OAuth stub |
| `scripts/deploy.py` | Clean package + `sam deploy` with secrets |
| `gateway/server.py` | Optional LAN gateway |
| `scripts/` | MAC finder + local WOL test |
| `template.yaml` | SAM: Lambda + Function URL + Alexa trigger |

## Test

```bash
python3 -m unittest discover -s tests -v
```

## Troubleshooting

| Symptom | Check |
|---|---|
| Alexa says "OK" but PC stays off | Re-run local test; wrong MAC or subnet |
| Works from sleep, not shutdown | BIOS WOL-from-S5 + adapter power setting |
| "No devices found" | Endpoint URL / cert hash in skill manifest |
| Works, then stops | Lambda env `DEVICES_JSON` overwritten on deploy |

## License

MIT. See [LICENSE](LICENSE).
