# Instructions for AI assistants

This repo wakes a PC with Alexa: a Lambda (`lambda/handler.py`) asks the
user's Echo to send the Wake-on-LAN packet. Full human instructions are in
[docs/SETUP.md](docs/SETUP.md); follow them and don't invent other steps.

## Helping someone set it up

Work through SETUP.md in order. Check each step before the next one.

**First, check what's already there** (all read-only):

```bash
python3 --version; sam --version; ask --version; aws --version
aws sts get-caller-identity
ask smapi get-vendor-list
ls alexawol/devices.json .home/alexawol-secrets.json
```

**The user has to do these themselves.** Explain and wait:

- creating AWS and Amazon developer accounts, and the AWS access key
- `aws configure` and `ask configure` (interactive; never ask them to
  paste keys or passwords into the chat)
- BIOS/UEFI and network adapter settings
- confirming the PC actually woke
- enabling the skill and entering the PIN in the Alexa app

**Ask them for:** the PC's name and wired MAC, their subnet broadcast
address, and their Echo's language (`--locale`).

**Ask before running** `scripts/setup_skill.py`, `scripts/deploy.py`, or
anything that creates or deletes AWS or Alexa resources.

Don't move on to Alexa until `scripts/test_wol.py` has woken the PC.

## Rules

- Never print, commit or upload `.home/`, `alexawol/devices.json` or any
  key, secret or PIN. Run `deploy.py --print-pin` only if the user asks.
- Keep real MAC addresses, account IDs and skill IDs out of tracked files.
- Smart Home Lambdas must be in the region that matches the locale.
- A skill whose creation failed can't be updated. Delete it and create a
  new one (the setup script does this).

## Changing the code

Standard library only (the Lambda runtime supplies `boto3`). Run:

```bash
python3 -m unittest discover -s tests -v
```

Tests fake AWS and Amazon, so passing doesn't prove a deploy works.
