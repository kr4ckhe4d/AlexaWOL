"""Alexa Smart Home skill backend (AWS Lambda, Smart Home API v3).

One function, two kinds of traffic:

  * Alexa directives (invoked by the "Alexa Smart Home" trigger)
      - Alexa.Discovery            -> each device as a COMPUTER endpoint
                                      with PowerController + WakeOnLANController
      - Alexa.Authorization        -> AcceptGrant: store an LWA refresh token
                                      so we can send events to Alexa
      - Alexa.PowerController      -> TurnOn sends WakeOnLANController.WakeUp
                                      to the Alexa Event Gateway; Alexa then
                                      makes an Echo on your LAN broadcast the
                                      magic packet. TurnOff is a no-op.
  * HTTPS requests via the Lambda Function URL: a minimal, PIN-protected
    OAuth 2.0 server used only for Alexa account linking (smart home skills
    must be account-linked). Routes: GET/POST /authorize, POST /token.

Optional: a device with a ``gateway`` URL also gets a POST to
gateway/server.py on an always-on LAN host (belt and braces).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import os
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib import parse
from urllib import request as urlreq

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from alexawol.devices import appliance_id, load_devices  # noqa: E402

MANUFACTURER = "AlexaWOL"
DEVICES = load_devices()

LWA_TOKEN_URL = "https://api.amazon.com/auth/o2/token"
# FE gateway for en-AU / ja-JP; NA: api.amazonalexa.com; EU: api.eu.amazonalexa.com
EVENT_GATEWAY = os.environ.get("EVENT_GATEWAY",
                               "https://api.fe.amazonalexa.com/v3/events")
TOKEN_PARAM = os.environ.get("TOKEN_PARAM", "/alexawol/lwa-refresh-token")
ALLOWED_REDIRECT_HOSTS = {"layla.amazon.com", "pitangui.amazon.com",
                          "alexa.amazon.co.jp"}

_token_cache: dict = {}


# --------------------------------------------------------------- helpers

def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.00Z")


def _header(namespace: str, name: str, correlation: str | None = None) -> dict:
    h = {"namespace": namespace, "name": name, "payloadVersion": "3",
         "messageId": str(uuid.uuid4())}
    if correlation:
        h["correlationToken"] = correlation
    return h


def _error(type_: str, message: str, directive: dict | None = None) -> dict:
    d = directive or {}
    event = {"header": _header("Alexa", "ErrorResponse",
                               d.get("header", {}).get("correlationToken")),
             "payload": {"type": type_, "message": message}}
    if "endpoint" in d:
        event["endpoint"] = {"endpointId": d["endpoint"].get("endpointId")}
    return {"event": event}


def _post_json(url: str, body: dict, headers: dict | None = None) -> dict:
    req = urlreq.Request(url, data=json.dumps(body).encode(), method="POST",
                         headers={"Content-Type": "application/json",
                                  **(headers or {})})
    with urlreq.urlopen(req, timeout=5) as resp:  # noqa: S310
        raw = resp.read()
    return json.loads(raw) if raw else {}


def _post_form(url: str, form: dict) -> dict:
    req = urlreq.Request(url, data=parse.urlencode(form).encode(),
                         method="POST", headers={
                             "Content-Type": "application/x-www-form-urlencoded"})
    with urlreq.urlopen(req, timeout=5) as resp:  # noqa: S310
        return json.loads(resp.read())


# ----------------------------------------------------- LWA token storage

def _ssm():
    import boto3  # provided by the Lambda runtime
    return boto3.client("ssm")


def _store_refresh_token(token: str) -> None:
    _ssm().put_parameter(Name=TOKEN_PARAM, Value=token, Type="String",
                         Overwrite=True)


def _lwa(form: dict) -> dict:
    tokens = _post_form(LWA_TOKEN_URL, {
        **form,
        "client_id": os.environ["ALEXA_CLIENT_ID"],
        "client_secret": os.environ["ALEXA_CLIENT_SECRET"],
    })
    _token_cache.update(access=tokens["access_token"],
                        expires=time.time() + int(tokens.get("expires_in", 3600)) - 60)
    if tokens.get("refresh_token"):
        _store_refresh_token(tokens["refresh_token"])
    return tokens


def _access_token() -> str:
    if _token_cache.get("expires", 0) > time.time():
        return _token_cache["access"]
    refresh = _ssm().get_parameter(Name=TOKEN_PARAM)["Parameter"]["Value"]
    return _lwa({"grant_type": "refresh_token",
                 "refresh_token": refresh})["access_token"]


# ------------------------------------------------------------ directives

def _endpoint(device: dict) -> dict:
    return {
        "endpointId": appliance_id(device),
        "manufacturerName": MANUFACTURER,
        "friendlyName": device["friendlyName"],
        "description": "Wake-on-LAN PC",
        "displayCategories": ["COMPUTER"],
        "capabilities": [
            {"type": "AlexaInterface", "interface": "Alexa", "version": "3"},
            {"type": "AlexaInterface", "interface": "Alexa.PowerController",
             "version": "3",
             "properties": {"supported": [{"name": "powerState"}],
                            "proactivelyReported": False,
                            "retrievable": False}},
            {"type": "AlexaInterface",
             "interface": "Alexa.WakeOnLANController", "version": "3",
             "properties": {},
             "configuration": {"MACAddresses": [device["mac"]]}},
        ],
    }


def _discovery() -> dict:
    return {"event": {
        "header": _header("Alexa.Discovery", "Discover.Response"),
        "payload": {"endpoints": [_endpoint(d) for d in DEVICES]},
    }}


def _find(endpoint_id: str) -> dict | None:
    for d in DEVICES:
        if appliance_id(d) == endpoint_id.lower():
            return d
    return None


def _gateway_wake(device: dict) -> None:
    """Optional: fire the packet via a LAN gateway (gateway/server.py)."""
    if "gateway" not in device:
        return
    _post_json(device["gateway"].rstrip("/") + "/wol", {
        "mac": device["mac"],
        "broadcast": device.get("broadcast", "255.255.255.255"),
    })


def _send_wakeup(directive: dict) -> None:
    """Ask Alexa to have a local Echo broadcast the magic packet."""
    token = _access_token()
    _post_json(EVENT_GATEWAY, {"event": {
        "header": _header("Alexa.WakeOnLANController", "WakeUp",
                          directive["header"].get("correlationToken")),
        "endpoint": {"scope": {"type": "BearerToken", "token": token},
                     "endpointId": directive["endpoint"]["endpointId"]},
        "payload": {},
    }}, {"Authorization": f"Bearer {token}"})


def _power(directive: dict) -> dict:
    endpoint_id = directive["endpoint"]["endpointId"]
    device = _find(endpoint_id)
    if not device:
        return _error("NO_SUCH_ENDPOINT", endpoint_id, directive)
    action = directive["header"]["name"]  # TurnOn | TurnOff
    if action == "TurnOn":
        try:
            _send_wakeup(directive)
        except Exception as exc:  # noqa: BLE001
            print(f"WakeUp event failed: {exc!r}")
            if "gateway" not in device:
                return _error("ENDPOINT_UNREACHABLE", str(exc), directive)
        try:
            _gateway_wake(device)
        except Exception as exc:  # noqa: BLE001
            print(f"LAN gateway failed: {exc!r}")
    return {
        "event": {
            "header": _header("Alexa", "Response",
                              directive["header"].get("correlationToken")),
            "endpoint": {"endpointId": endpoint_id},
            "payload": {},
        },
        "context": {"properties": [{
            "namespace": "Alexa.PowerController", "name": "powerState",
            "value": "ON" if action == "TurnOn" else "OFF",
            "timeOfSample": _now(), "uncertaintyInMilliseconds": 1000,
        }]},
    }


def _accept_grant(directive: dict) -> dict:
    try:
        _lwa({"grant_type": "authorization_code",
              "code": directive["payload"]["grant"]["code"]})
    except Exception as exc:  # noqa: BLE001
        print(f"AcceptGrant failed: {exc!r}")
        return {"event": {
            "header": _header("Alexa.Authorization", "ErrorResponse"),
            "payload": {"type": "ACCEPT_GRANT_FAILED", "message": str(exc)},
        }}
    return {"event": {
        "header": _header("Alexa.Authorization", "AcceptGrant.Response"),
        "payload": {},
    }}


def handle_directive(event: dict) -> dict:
    directive = event["directive"]
    header = directive.get("header", {})
    namespace, name = header.get("namespace"), header.get("name")
    if namespace == "Alexa.Discovery" and name == "Discover":
        return _discovery()
    if namespace == "Alexa.Authorization" and name == "AcceptGrant":
        return _accept_grant(directive)
    if namespace == "Alexa.PowerController":
        return _power(directive)
    return _error("INVALID_DIRECTIVE", f"{namespace}.{name}", directive)


# --------------------------------------- account linking (Function URL)

def _sign(value: str) -> str:
    key = os.environ["OAUTH_SECRET"].encode()
    return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()


def _make_code() -> str:
    ts = str(int(time.time()))
    return f"{ts}.{_sign('code:' + ts)}"


def _code_ok(code: str) -> bool:
    ts, _, sig = code.partition(".")
    return (ts.isdigit() and time.time() - int(ts) < 300
            and hmac.compare_digest(sig, _sign("code:" + ts)))


def _http(status: int, body: str, ctype: str = "application/json",
          headers: dict | None = None) -> dict:
    return {"statusCode": status, "body": body,
            "headers": {"Content-Type": ctype, "Cache-Control": "no-store",
                        **(headers or {})}}


def _form(event: dict) -> dict:
    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body).decode()
    return dict(parse.parse_qsl(body))


_PAGE = """<!doctype html><meta name=viewport content="width=device-width">
<title>AlexaWOL</title><h2>Link AlexaWOL</h2>{msg}
<form method=post><input type=password name=pin placeholder=PIN autofocus>
{hidden}<button>Link</button></form>"""


def _authorize(event: dict) -> dict:
    method = event["requestContext"]["http"]["method"]
    params = dict(event.get("queryStringParameters") or {})
    if method == "POST":
        params.update(_form(event))
    redirect = params.get("redirect_uri", "")
    if (parse.urlparse(redirect).hostname not in ALLOWED_REDIRECT_HOSTS
            or params.get("client_id") != os.environ["OAUTH_CLIENT_ID"]):
        return _http(400, "bad client_id or redirect_uri", "text/plain")
    msg = ""
    if method == "POST":
        if hmac.compare_digest(params.get("pin", ""), os.environ["LINK_PIN"]):
            qs = parse.urlencode({"code": _make_code(),
                                  "state": params.get("state", "")})
            sep = "&" if "?" in redirect else "?"
            return _http(302, "", "text/plain",
                         {"Location": f"{redirect}{sep}{qs}"})
        msg = "<p style=color:red>Wrong PIN</p>"
    keep = ("client_id", "redirect_uri", "state", "response_type", "scope")
    hidden = "".join(
        f'<input type=hidden name={k} value="{html.escape(params[k])}">'
        for k in keep if k in params)
    return _http(200, _PAGE.format(msg=msg, hidden=hidden), "text/html")


def _token(event: dict) -> dict:
    form = _form(event)
    auth = (event.get("headers") or {}).get("authorization", "")
    if auth.lower().startswith("basic "):
        cid, _, secret = base64.b64decode(auth[6:]).decode().partition(":")
        form.setdefault("client_id", parse.unquote(cid))
        form.setdefault("client_secret", parse.unquote(secret))
    if (form.get("client_id") != os.environ["OAUTH_CLIENT_ID"]
            or not hmac.compare_digest(form.get("client_secret", ""),
                                       os.environ["OAUTH_CLIENT_SECRET"])):
        return _http(401, json.dumps({"error": "invalid_client"}))
    grant = form.get("grant_type")
    if grant == "authorization_code" and _code_ok(form.get("code", "")):
        pass
    elif grant == "refresh_token" and hmac.compare_digest(
            form.get("refresh_token", ""), _sign("refresh")):
        pass
    else:
        return _http(400, json.dumps({"error": "invalid_grant"}))
    return _http(200, json.dumps({
        "access_token": _sign("access"), "refresh_token": _sign("refresh"),
        "token_type": "bearer", "expires_in": 31536000,
    }))


def handle_http(event: dict) -> dict:
    path = event.get("rawPath", "/")
    if path == "/authorize":
        return _authorize(event)
    if path == "/token" and event["requestContext"]["http"]["method"] == "POST":
        return _token(event)
    return _http(404, "not found", "text/plain")


# ------------------------------------------------------------ entry point

def handler(event: dict, _context=None) -> dict:
    if "directive" in event:
        out = handle_directive(event)
        print(json.dumps({"in": event["directive"]["header"],
                          "out": out["event"]["header"]["name"]}))
        return out
    if "requestContext" in event:
        return handle_http(event)
    return _error("INVALID_DIRECTIVE", "not an Alexa directive")


if __name__ == "__main__":  # quick local smoke test
    print(json.dumps(handler({"directive": {"header": {
        "namespace": "Alexa.Discovery", "name": "Discover"}}}), indent=2))
