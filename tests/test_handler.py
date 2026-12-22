import base64
import importlib
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock
from urllib import parse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ.update({
    "DEVICES_JSON": json.dumps([
        {"friendlyName": "Living room PC", "mac": "AA:BB:CC:DD:EE:FF",
         "broadcast": "192.168.1.255"},
        {"friendlyName": "Bedroom PC", "mac": "11:22:33:44:55:66"},
    ]),
    "OAUTH_SECRET": "s3cret", "OAUTH_CLIENT_ID": "alexa",
    "OAUTH_CLIENT_SECRET": "csecret", "LINK_PIN": "1234",
    "ALEXA_CLIENT_ID": "amzn1.client", "ALEXA_CLIENT_SECRET": "x",
})

h = importlib.import_module("lambda.handler")  # folder named `lambda`

REDIRECT = "https://pitangui.amazon.com/api/skill/link/EXAMPLEVENDOR"


def directive(namespace, name, endpoint_id=None, payload=None):
    d = {"header": {"namespace": namespace, "name": name, "messageId": "1",
                    "correlationToken": "corr", "payloadVersion": "3"},
         "payload": payload or {}}
    if endpoint_id:
        d["endpoint"] = {"endpointId": endpoint_id,
                         "scope": {"type": "BearerToken", "token": "t"}}
    return {"directive": d}


def http(method, path, query=None, form=None, headers=None):
    return {"rawPath": path, "requestContext": {"http": {"method": method}},
            "queryStringParameters": query, "headers": headers or {},
            "body": parse.urlencode(form) if form else None,
            "isBase64Encoded": False}


class TestDirectives(unittest.TestCase):
    def test_discovery(self):
        out = h.handler(directive("Alexa.Discovery", "Discover"))
        self.assertEqual(out["event"]["header"]["name"], "Discover.Response")
        eps = out["event"]["payload"]["endpoints"]
        self.assertEqual(len(eps), 2)
        self.assertEqual(eps[0]["endpointId"], "living-room-pc")
        self.assertEqual(eps[0]["displayCategories"], ["COMPUTER"])
        wol = [c for c in eps[0]["capabilities"]
               if c["interface"] == "Alexa.WakeOnLANController"][0]
        self.assertEqual(wol["configuration"]["MACAddresses"],
                         ["AA:BB:CC:DD:EE:FF"])

    def test_turn_on_sends_wakeup_event(self):
        with mock.patch.object(h, "_access_token", return_value="tok"), \
             mock.patch.object(h, "_post_json") as post:
            out = h.handler(directive("Alexa.PowerController", "TurnOn",
                                      "living-room-pc"))
        url, body, hdrs = post.call_args[0]
        self.assertEqual(url, h.EVENT_GATEWAY)
        self.assertEqual(body["event"]["header"]["name"], "WakeUp")
        self.assertEqual(body["event"]["header"]["correlationToken"], "corr")
        self.assertEqual(hdrs["Authorization"], "Bearer tok")
        self.assertEqual(out["event"]["header"]["name"], "Response")
        self.assertEqual(out["context"]["properties"][0]["value"], "ON")

    def test_turn_on_without_token_is_unreachable(self):
        with mock.patch.object(h, "_access_token",
                               side_effect=RuntimeError("no token")):
            out = h.handler(directive("Alexa.PowerController", "TurnOn",
                                      "living-room-pc"))
        self.assertEqual(out["event"]["payload"]["type"],
                         "ENDPOINT_UNREACHABLE")

    def test_turn_on_with_gateway_posts(self):
        h.DEVICES[0]["gateway"] = "http://192.168.1.50:8080"
        try:
            with mock.patch.object(h, "_access_token", return_value="tok"), \
                 mock.patch.object(h, "_post_json") as post:
                h.handler(directive("Alexa.PowerController", "TurnOn",
                                    "living-room-pc"))
            self.assertEqual(post.call_args_list[1][0][0],
                             "http://192.168.1.50:8080/wol")
        finally:
            h.DEVICES[0].pop("gateway", None)

    def test_turn_off(self):
        out = h.handler(directive("Alexa.PowerController", "TurnOff",
                                  "bedroom-pc"))
        self.assertEqual(out["context"]["properties"][0]["value"], "OFF")

    def test_unknown_endpoint(self):
        out = h.handler(directive("Alexa.PowerController", "TurnOn", "nope"))
        self.assertEqual(out["event"]["payload"]["type"], "NO_SUCH_ENDPOINT")

    def test_accept_grant_stores_refresh_token(self):
        with mock.patch.object(h, "_post_form", return_value={
                "access_token": "a", "refresh_token": "r",
                "expires_in": 3600}) as form, \
             mock.patch.object(h, "_store_refresh_token") as store:
            out = h.handler(directive("Alexa.Authorization", "AcceptGrant",
                                      payload={"grant": {"code": "g"}}))
        self.assertEqual(form.call_args[0][1]["code"], "g")
        store.assert_called_once_with("r")
        self.assertEqual(out["event"]["header"]["name"],
                         "AcceptGrant.Response")


class TestAccountLinking(unittest.TestCase):
    q = {"client_id": "alexa", "redirect_uri": REDIRECT, "state": "xyz",
         "response_type": "code"}

    def test_authorize_page(self):
        out = h.handler(http("GET", "/authorize", self.q))
        self.assertEqual(out["statusCode"], 200)
        self.assertIn("PIN", out["body"])

    def test_authorize_rejects_foreign_redirect(self):
        q = {**self.q, "redirect_uri": "https://evil.example/cb"}
        self.assertEqual(h.handler(http("GET", "/authorize", q))["statusCode"],
                         400)

    def test_wrong_pin(self):
        out = h.handler(http("POST", "/authorize", form={**self.q, "pin": "0"}))
        self.assertIn("Wrong PIN", out["body"])

    def test_full_flow(self):
        out = h.handler(http("POST", "/authorize",
                             form={**self.q, "pin": "1234"}))
        self.assertEqual(out["statusCode"], 302)
        loc = parse.urlparse(out["headers"]["Location"])
        qs = dict(parse.parse_qsl(loc.query))
        self.assertEqual(qs["state"], "xyz")
        basic = base64.b64encode(b"alexa:csecret").decode()
        tok = h.handler(http("POST", "/token",
                             form={"grant_type": "authorization_code",
                                   "code": qs["code"]},
                             headers={"authorization": f"Basic {basic}"}))
        self.assertEqual(tok["statusCode"], 200)
        refresh = json.loads(tok["body"])["refresh_token"]
        again = h.handler(http("POST", "/token", form={
            "grant_type": "refresh_token", "refresh_token": refresh,
            "client_id": "alexa", "client_secret": "csecret"}))
        self.assertEqual(again["statusCode"], 200)

    def test_token_bad_secret(self):
        out = h.handler(http("POST", "/token", form={
            "grant_type": "authorization_code", "code": "x",
            "client_id": "alexa", "client_secret": "nope"}))
        self.assertEqual(out["statusCode"], 401)


class TestFindMac(unittest.TestCase):
    def test_windows_pick_ethernet_not_wifi(self):
        from scripts.find_mac import _candidates, pick_ethernet
        text = """
Ethernet adapter Ethernet0:
   Physical Address. . . . . . . . . : AA-BB-CC-DD-EE-FF
Wireless LAN adapter Wi-Fi:
   Physical Address. . . . . . . . . : 11-22-33-44-55-66
"""
        self.assertEqual(pick_ethernet(_candidates(text, "Windows")),
                         ("Ethernet0", "AA:BB:CC:DD:EE:FF"))

    def test_macos_pick_en0(self):
        from scripts.find_mac import _candidates, pick_ethernet
        text = "en0: flags=8863<UP>\n\tether 11:22:33:44:55:66\n"
        self.assertEqual(pick_ethernet(_candidates(text, "Darwin")),
                         ("en0", "11:22:33:44:55:66"))


if __name__ == "__main__":
    unittest.main()
