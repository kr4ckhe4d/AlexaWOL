# AlexaWOL — wake your PC with Alexa, for $0

A free, self-hosted Alexa Wake-on-LAN skill: no third-party account, no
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

## Set it up

**[docs/SETUP.md](docs/SETUP.md)** walks through everything from a fresh
clone. In short, once the AWS and Amazon tools are signed in:

```bash
git clone https://github.com/kr4ckhe4d/AlexaWOL.git && cd AlexaWOL
cp alexawol/devices.example.json alexawol/devices.json   # add your PC
python3 scripts/setup_skill.py --locale en-US            # your Alexa language
```

Then enable the skill in the Alexa app with the PIN the script prints.

**Using an AI assistant?** Point it at [AGENTS.md](AGENTS.md) and say
"help me set this up".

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
| `scripts/setup_skill.py` | First-time setup: deploy, create skill, link |
| `scripts/deploy.py` | Clean package + `sam deploy` with secrets |
| `gateway/server.py` | Optional LAN gateway |
| `scripts/` | MAC finder + local WOL test |
| `template.yaml` | SAM: Lambda + Function URL + Alexa trigger |

## Test

```bash
python3 -m unittest discover -s tests -v
```

See [troubleshooting](docs/SETUP.md#troubleshooting).

## License

MIT. See [LICENSE](LICENSE).
