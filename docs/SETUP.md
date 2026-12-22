# Setup from scratch

Allow time for the two sign-ups if you don't have accounts yet. Commands
are written for macOS/Linux; on Windows use `python` for `python3`.

## What you need

- An **Echo device** that supports Wake-on-LAN, on the same LAN as the PC
- A PC connected by **wired Ethernet**
- An [AWS account](https://aws.amazon.com/) (needs a payment card; this
  project is designed to stay within the free tier)
- An [Amazon developer account](https://developer.amazon.com/), signed up
  with **the same Amazon account your Alexa app uses**. Otherwise the
  skill won't appear in the app.
- Python 3.9+, Node.js and Git

## 1. Install the tools

macOS (Homebrew):

```bash
brew install awscli aws-sam-cli node
npm install -g ask-cli
```

Windows / Linux: install the
[AWS CLI](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html),
[AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html)
and Node.js, then `npm install -g ask-cli`.

## 2. Sign in

**AWS.** In the IAM console create a user for this, attach
`AdministratorAccess` (simplest; SAM creates IAM roles, Lambda, S3 and
CloudFormation resources), and create an access key. Then:

```bash
aws configure          # paste the key; any default region is fine
```

**Alexa.**

```bash
ask configure          # opens a browser; answer "no" to linking AWS
```

## 3. Add your PC

Get the PC ready:

1. BIOS/UEFI: enable Wake-on-LAN (may be called "Power on by PCI-E").
   Disable "ErP" / deep sleep if present.
2. Windows: Device Manager → your Ethernet adapter → Power Management:
   allow it to wake the computer; Advanced: enable "Wake on Magic Packet".
   To wake from shutdown, also turn off Fast Startup.
3. Linux: `sudo ethtool -s <interface> wol g` (and make it persist).

Clone the repo and create your device list:

```bash
git clone https://github.com/kr4ckhe4d/AlexaWOL.git
cd AlexaWOL
cp alexawol/devices.example.json alexawol/devices.json
python3 scripts/find_mac.py      # run on the PC you want to wake
```

Edit `alexawol/devices.json`:

| Field | Meaning |
|---|---|
| `friendlyName` | What you say to Alexa. Keep it easy to pronounce. |
| `mac` | The PC's **wired** MAC, `AA:BB:CC:DD:EE:FF` |
| `broadcast` | Your subnet's broadcast address, often your IP with `.255` at the end. Used by the local test and gateway. |

Add more objects to the list for more PCs.

## 4. Test Wake-on-LAN without Alexa

Put the PC to sleep and run this from **another** computer on the LAN:

```bash
python3 scripts/test_wol.py --mac AA:BB:CC:DD:EE:FF --broadcast 192.168.1.255
```

Test sleep and shutdown separately. If the PC doesn't wake, fix that
first: Alexa can't do better than this test.

## 5. Run the setup

Pick the language your Echo is set to:

| `--locale` | AWS region used |
|---|---|
| `en-US`, `en-CA` | us-east-1 |
| `en-GB`, `en-IN` | eu-west-1 |
| `en-AU` | us-west-2 |

```bash
python3 scripts/setup_skill.py --locale en-US
```

The region is chosen by Alexa's rules, not by where you live. The script:

1. deploys the Lambda (`sam deploy`, stack `AlexaWOL`)
2. creates a private (development stage) skill pointing at it
3. stores the skill's credentials and restricts the Lambda to that skill
4. configures account linking, then prints your PIN

It's safe to re-run: it reuses the skill it already made. Secrets are
kept in `.home/alexawol-secrets.json`. It is gitignored; don't share it,
and keep it, because losing it means setting up again.

## 6. Enable it in the Alexa app

1. More → Skills & Games → Your Skills → **Dev** → AlexaWOL → Enable
2. Enter the PIN (`python3 scripts/deploy.py --print-pin` shows it again)
3. **Allow the permission to send Alexa events.** Without it, turning on
   the PC fails.
4. Say "Alexa, discover devices"
5. With the PC asleep: "Alexa, turn on My PC"

The skill stays in development stage. It works for your own account and
needs no certification.

## Changing devices later

Edit `alexawol/devices.json`, run `python3 scripts/deploy.py`, then say
"Alexa, discover devices".

## Troubleshooting

| Symptom | Check |
|---|---|
| `'sam' not found` / `'ask' not found` | Step 1; open a new terminal |
| Deploy says access denied or no credentials | `aws sts get-caller-identity`; redo step 2 |
| `ask smapi ...` fails with an auth error | Run `ask configure` again |
| Skill not listed under Dev | Developer account and Alexa app use different Amazon accounts |
| Linking fails | Wrong PIN, or check the logs below |
| "No devices found" | Locale/region mismatch; disable and re-enable the skill |
| "Device is unresponsive" | Disable and re-enable the skill, and allow the events permission |
| Alexa says OK but PC stays off | Redo step 4; check the MAC is the wired one; Echo on same LAN |
| Wakes from sleep, not shutdown | BIOS wake-from-S5, Windows Fast Startup |

Logs:

```bash
sam logs --stack-name AlexaWOL --region <your region> --tail
```

## Uninstall

Disable the skill in the Alexa app, then:

```bash
ask smapi delete-skill -s <SkillId from .home/alexawol-secrets.json>
sam delete --stack-name AlexaWOL --region <your region>
aws ssm delete-parameter --name /alexawol/lwa-refresh-token --region <your region>
rm .home/alexawol-secrets.json
```

Two things are left behind:

- **Logs.** Find the log group, then delete it:

  ```bash
  aws logs describe-log-groups --log-group-name-prefix /aws/lambda/AlexaWOL- --region <your region>
  aws logs delete-log-group --log-group-name <name from above> --region <your region>
  ```

- **Old uploaded code.** SAM's `aws-sam-cli-managed-default` S3 bucket is
  versioned, so deleted files remain as old versions. If nothing else of
  yours uses it, empty it in the S3 console ("Empty" removes all versions).
