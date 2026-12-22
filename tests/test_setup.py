import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import deploy, setup_skill as s  # noqa: E402

ARN = "arn:aws:lambda:us-east-1:111111111111:function:f"


class TestSetup(unittest.TestCase):
    def test_manifest(self):
        template = json.loads((ROOT / "skill" / "skill.json").read_text())
        body = s.build_manifest(template, "en-US", ARN, "Desk PC")["manifest"]
        info = body["publishingInformation"]
        self.assertEqual(list(info["locales"]), ["en-US"])
        self.assertEqual(info["distributionCountries"], ["US"])
        self.assertEqual(list(body["privacyAndCompliance"]["locales"]), ["en-US"])
        self.assertEqual(body["apis"]["smartHome"]["endpoint"]["uri"], ARN)

    def test_fresh_setup_then_rerun(self):
        """Whole flow with AWS and Amazon faked."""
        calls = []

        def fake_ask(*args):
            calls.append(args[0])
            return {
                "create-skill-for-vendor": {"skillId": "skill-1"},
                "get-skill-status": {"manifest": {"lastUpdateRequest": {
                    "status": "SUCCEEDED"}}},
                "get-skill-credentials": {"skillMessagingCredentials": {
                    "clientId": "cid", "clientSecret": "csec"}},
            }.get(args[0], {})

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "alexawol").mkdir()
            (root / "skill").mkdir()
            (root / "alexawol" / "devices.json").write_text(
                '[{"friendlyName": "Desk PC", "mac": "AA:BB:CC:DD:EE:FF"}]')
            (root / "skill" / "skill.json").write_text(
                (ROOT / "skill" / "skill.json").read_text())
            secrets = root / ".home" / "secrets.json"
            with mock.patch.object(s, "ROOT", root), \
                 mock.patch.object(deploy, "SECRETS", secrets), \
                 mock.patch.object(s, "ask", fake_ask), \
                 mock.patch.object(s, "run_deploy"), \
                 mock.patch.object(s, "stack_outputs", return_value={
                     "FunctionArn": ARN, "LinkUrl": "https://x.example/"}), \
                 mock.patch("builtins.print"):
                with mock.patch.object(sys, "argv", ["x", "--locale", "en-US"]):
                    s.main()
                cfg = json.loads(secrets.read_text())
                self.assertEqual(
                    (cfg["SkillId"], cfg["region"], cfg["AlexaClientId"]),
                    ("skill-1", "us-east-1", "cid"))
                self.assertIn("update-account-linking-info", calls)
                self.assertFalse(
                    (root / "build" / "account-linking.json").exists())

                calls.clear()
                with mock.patch.object(sys, "argv", ["x"]):
                    s.main()
                self.assertNotIn("create-skill-for-vendor", calls)


if __name__ == "__main__":
    unittest.main()
