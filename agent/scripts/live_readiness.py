#!/usr/bin/env python3
"""Live-call readiness check for the Exotel, Twilio and Vobiz stream paths (Prompt 21 R10.2, 24, 25 R9).

Prints PASS or FAIL per item and never prints variable values (names only).
The only Exotel request is a read-only GET .../Calls.json whose status code is printed. With --provider
vobiz the Vobiz requests are read-only GETs: auth/me (status code), balance (rupees), numbers (match only).

Usage:
  agent/.venv/bin/python scripts/live_readiness.py               # all checks
  agent/.venv/bin/python scripts/live_readiness.py --skip-exotel # no Exotel request
  agent/.venv/bin/python scripts/live_readiness.py --provider vobiz [--skip-vobiz]
  agent/.venv/bin/python scripts/live_readiness.py --clear-credit-block

Exit code 0 when every item passes.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import datetime, time
from urllib.parse import quote, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

REQUIRED_VARS = [
    "DATABASE_URL",
    "REDIS_URL",
    "INTERNAL_API_TOKEN",
    "API_BASE_URL",
    "SARVAM_API_KEY",
    "TELEPHONY_PROVIDER",
    "TELEPHONY_WEBHOOK_SECRET",
    "DIAL_ALLOWLIST",
    "EXOTEL_ACCOUNT_SID",
    "EXOTEL_API_KEY",
    "EXOTEL_API_TOKEN",
    "EXOTEL_SUBDOMAIN",
    "EXOTEL_CALLER_ID",
    "EXOTEL_FLOW_URL",
    "PUBLIC_API_URL",
    "PUBLIC_STREAM_URL",
    "EXOTEL_STREAM_USERNAME",
    "EXOTEL_STREAM_PASSWORD",
]

REQUIRED_VARS_TWILIO = [
    "DATABASE_URL",
    "REDIS_URL",
    "INTERNAL_API_TOKEN",
    "API_BASE_URL",
    "SARVAM_API_KEY",
    "TELEPHONY_PROVIDER",
    "DIAL_ALLOWLIST",
    "TWILIO_ACCOUNT_SID",
    "TWILIO_AUTH_TOKEN",
    "TWILIO_FROM_NUMBER",
    "TWILIO_TEST_TO_NUMBER",
    "PUBLIC_API_URL",
    "PUBLIC_STREAM_URL",
]

REQUIRED_VARS_VOBIZ = [
    "DATABASE_URL",
    "REDIS_URL",
    "INTERNAL_API_TOKEN",
    "API_BASE_URL",
    "SARVAM_API_KEY",
    "TELEPHONY_PROVIDER",
    "DIAL_ALLOWLIST",
    "VOBIZ_AUTH_ID",
    "VOBIZ_AUTH_TOKEN",
    "VOBIZ_FROM_NUMBER",
    "VOBIZ_TEST_TO_NUMBER",
    "PUBLIC_API_URL",
    "PUBLIC_STREAM_URL",
]


def load_env() -> None:
    try:
        from dotenv import load_dotenv

        load_dotenv(os.path.join(ROOT, ".env"), override=False)
    except ImportError:
        pass


def env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def http_get(url: str, headers: dict[str, str] | None = None, timeout: float = 8.0) -> tuple[int, str]:
    req = urllib.request.Request(url, headers=headers or {}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read(4096).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:  # noqa: BLE001
        return 0, type(e).__name__


def http_post(url: str, headers: dict[str, str], timeout: float = 8.0) -> int:
    req = urllib.request.Request(url, data=b"{}", headers={**headers, "Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:  # noqa: BLE001
        return 0


def healthz_url(public_stream_url: str) -> str:
    """wss://host/exotel/stream?x=1 -> https://host/healthz (userinfo removed)."""
    parts = urlsplit(public_stream_url)
    scheme = {"wss": "https", "ws": "http"}.get(parts.scheme, parts.scheme or "https")
    host = parts.hostname or ""
    netloc = host + (f":{parts.port}" if parts.port else "")
    return urlunsplit((scheme, netloc, "/healthz", "", ""))


class Report:
    def __init__(self) -> None:
        self.failed = 0
        self.total = 0

    def item(self, name: str, ok: bool, detail: str = "") -> None:
        self.total += 1
        if not ok:
            self.failed += 1
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f": {detail}" if detail else ""))

    def info(self, name: str, detail: str = "") -> None:
        print(f"INFO  {name}" + (f": {detail}" if detail else ""))


def check_required_vars(r: Report) -> None:
    missing = [v for v in REQUIRED_VARS if not env(v)]
    r.item("required variables present", not missing, f"missing {', '.join(missing)}" if missing else "")


def check_exotel_login(r: Report, skip: bool) -> None:
    if skip:
        r.item("Exotel read-only login check (GET Calls.json)", False, "skipped (--skip-exotel)")
        return
    sid, key, token, sub = env("EXOTEL_ACCOUNT_SID"), env("EXOTEL_API_KEY"), env("EXOTEL_API_TOKEN"), env("EXOTEL_SUBDOMAIN")
    if not (sid and key and token and sub):
        r.item("Exotel read-only login check (GET Calls.json)", False, "credentials not set")
        return
    auth = "Basic " + base64.b64encode(f"{key}:{token}".encode()).decode()
    status, _ = http_get(f"https://{sub}/v1/Accounts/{sid}/Calls.json", {"Authorization": auth})
    r.item("Exotel read-only login check (GET Calls.json)", status == 200, f"HTTP {status}")


def check_caller_and_flow(r: Report) -> None:
    missing = [v for v in ("EXOTEL_CALLER_ID", "EXOTEL_FLOW_URL") if not env(v)]
    r.item("EXOTEL_CALLER_ID and EXOTEL_FLOW_URL set", not missing, f"missing {', '.join(missing)}" if missing else "")


def api_readiness() -> tuple[dict | None, str]:
    base = env("API_BASE_URL") or "http://localhost:3000"
    status, body = http_get(
        f"{base.rstrip('/')}/internal/telephony/readiness", {"x-internal-token": env("INTERNAL_API_TOKEN")}
    )
    if status != 200:
        return None, f"API readiness endpoint HTTP {status} (is the API running?)"
    try:
        return json.loads(body), ""
    except json.JSONDecodeError:
        return None, "API readiness endpoint returned non-JSON"


def check_phone_numbers(r: Report, readiness: dict | None, err: str) -> None:
    if readiness is None:
        r.item("phone_numbers has the caller ID (outbound_enabled)", False, err)
        return
    ok = bool(readiness.get("caller_id_in_phone_numbers"))
    r.item(
        "phone_numbers has the caller ID (outbound_enabled)",
        ok,
        "" if ok else "run `npm --prefix api run seed:phone-numbers`",
    )


def check_allowlist(r: Report) -> None:
    numbers = [n.strip() for n in env("DIAL_ALLOWLIST").split(",") if n.strip()]
    r.item("DIAL_ALLOWLIST contains exactly one number", len(numbers) == 1, f"{len(numbers)} numbers")


def check_provider(r: Report) -> None:
    ok = env("TELEPHONY_PROVIDER") == "exotel_stream"
    r.item("TELEPHONY_PROVIDER is exotel_stream", ok, "" if ok else "TELEPHONY_PROVIDER has another value")


def check_twilio_required_vars(r: Report) -> None:
    missing = [v for v in REQUIRED_VARS_TWILIO if not env(v)]
    r.item("required variables present", not missing, f"missing {', '.join(missing)}" if missing else "")


def check_twilio_login(r: Report, skip: bool) -> None:
    if skip:
        r.item("Twilio read-only login check (GET Accounts/{Sid}.json)", False, "skipped (--skip-twilio)")
        return
    sid, token = env("TWILIO_ACCOUNT_SID"), env("TWILIO_AUTH_TOKEN")
    if not (sid and token):
        r.item("Twilio read-only login check (GET Accounts/{Sid}.json)", False, "credentials not set")
        return
    base = env("TWILIO_API_BASE_URL") or "https://api.twilio.com"
    auth = "Basic " + base64.b64encode(f"{sid}:{token}".encode()).decode()
    url = f"{base.rstrip('/')}/2010-04-01/Accounts/{sid}.json"
    status, _ = http_get(url, {"Authorization": auth})
    r.item("Twilio read-only login check (GET Accounts/{Sid}.json)", status == 200, f"HTTP {status}")


def check_twilio_phone_numbers(r: Report, skip: bool) -> None:
    if skip:
        r.item("TWILIO_FROM_NUMBER is among the account's phone numbers", False, "skipped (--skip-twilio)")
        r.item("TWILIO_TEST_TO_NUMBER is among the verified caller IDs", False, "skipped (--skip-twilio)")
        return
    sid, token = env("TWILIO_ACCOUNT_SID"), env("TWILIO_AUTH_TOKEN")
    from_num = "".join(c for c in (env("TWILIO_FROM_NUMBER") or "") if c.isdigit() or c == "+")
    to_num = "".join(c for c in (env("TWILIO_TEST_TO_NUMBER") or "") if c.isdigit() or c == "+")
    if not (sid and token and from_num and to_num):
        r.item("TWILIO_FROM_NUMBER is among the account's phone numbers", False, "credentials or numbers not set")
        r.item("TWILIO_TEST_TO_NUMBER is among the verified caller IDs", False, "credentials or numbers not set")
        return

    base = env("TWILIO_API_BASE_URL") or "https://api.twilio.com"
    auth = "Basic " + base64.b64encode(f"{sid}:{token}".encode()).decode()

    # 1. IncomingPhoneNumbers
    url_incoming = f"{base.rstrip('/')}/2010-04-01/Accounts/{sid}/IncomingPhoneNumbers.json?PhoneNumber={quote(from_num)}"
    status, body = http_get(url_incoming, {"Authorization": auth})
    found_incoming = False
    if status == 200:
        try:
            data = json.loads(body)
            nums = data.get("incoming_phone_numbers") or []
            found_incoming = any(item.get("phone_number") == from_num for item in nums)
        except Exception:  # noqa: BLE001, S110
            pass
    r.item("TWILIO_FROM_NUMBER is among the account's phone numbers", found_incoming, f"HTTP {status}")

    # 2. OutgoingCallerIds
    url_outgoing = f"{base.rstrip('/')}/2010-04-01/Accounts/{sid}/OutgoingCallerIds.json?PhoneNumber={quote(to_num)}"
    status_out, body_out = http_get(url_outgoing, {"Authorization": auth})
    found_outgoing = False
    if status_out == 200:
        try:
            data_out = json.loads(body_out)
            nums_out = data_out.get("outgoing_caller_ids") or []
            found_outgoing = any(item.get("phone_number") == to_num for item in nums_out)
        except Exception:  # noqa: BLE001, S110
            pass
    r.item("TWILIO_TEST_TO_NUMBER is among the verified caller IDs", found_outgoing, f"HTTP {status_out}")


def check_twilio_provider(r: Report) -> None:
    ok = env("TELEPHONY_PROVIDER") == "twilio_stream"
    r.item("TELEPHONY_PROVIDER is twilio_stream", ok, "" if ok else "TELEPHONY_PROVIDER has another value")


def check_vobiz_required_vars(r: Report) -> None:
    missing = [v for v in REQUIRED_VARS_VOBIZ if not env(v)]
    r.item("required variables present", not missing, f"missing {', '.join(missing)}" if missing else "")


def vobiz_headers() -> dict[str, str]:
    return {"X-Auth-ID": env("VOBIZ_AUTH_ID"), "X-Auth-Token": env("VOBIZ_AUTH_TOKEN"), "Accept": "application/json"}


def vobiz_base() -> str:
    return (env("VOBIZ_API_BASE_URL") or "https://api.vobiz.ai").rstrip("/")


def check_vobiz_login(r: Report, skip: bool, getter: Callable[..., tuple[int, str]] = http_get) -> None:
    name = "Vobiz read-only login check (GET /api/v1/auth/me)"
    if skip:
        r.item(name, False, "skipped (--skip-vobiz)")
        return
    if not (env("VOBIZ_AUTH_ID") and env("VOBIZ_AUTH_TOKEN")):
        r.item(name, False, "credentials not set")
        return
    status, _ = getter(f"{vobiz_base()}/api/v1/auth/me", vobiz_headers())
    r.item(name, status == 200, f"HTTP {status}")


def check_vobiz_balance(r: Report, skip: bool, getter: Callable[..., tuple[int, str]] = http_get) -> None:
    name = "Vobiz balance readable (GET .../balance/INR)"
    if skip or not (env("VOBIZ_AUTH_ID") and env("VOBIZ_AUTH_TOKEN")):
        r.item(name, False, "skipped (--skip-vobiz)" if skip else "credentials not set")
        return
    status, body = getter(f"{vobiz_base()}/api/v1/Account/{quote(env('VOBIZ_AUTH_ID'))}/balance/INR", vobiz_headers())
    available = None
    if status == 200:
        try:
            available = float(json.loads(body).get("available_balance"))
        except (ValueError, TypeError, AttributeError):
            available = None
    if available is None:
        r.item(name, False, f"HTTP {status}")
        return
    # A minute costs about Rs 0.65 (Vobiz pricing pages); Rs 5 leaves room for a few short test calls.
    r.item(name, available >= 5.0, f"Rs {available:.2f} available" + ("" if available >= 5.0 else " (top up first)"))


def check_vobiz_number(r: Report, skip: bool, getter: Callable[..., tuple[int, str]] = http_get) -> None:
    name = "VOBIZ_FROM_NUMBER is among the account's numbers (GET .../numbers)"
    from_num = "+" + "".join(c for c in env("VOBIZ_FROM_NUMBER") if c.isdigit()) if env("VOBIZ_FROM_NUMBER") else ""
    if skip or not (env("VOBIZ_AUTH_ID") and env("VOBIZ_AUTH_TOKEN") and from_num):
        r.item(name, False, "skipped (--skip-vobiz)" if skip else "credentials or number not set")
        return
    url = f"{vobiz_base()}/api/v1/Account/{quote(env('VOBIZ_AUTH_ID'))}/numbers?page=1&per_page=25&search={quote(from_num)}"
    status, body = getter(url, vobiz_headers())
    found = False
    if status == 200:
        try:
            items = json.loads(body).get("items") or []
            found = any("+" + "".join(c for c in str(i.get("e164", "")) if c.isdigit()) == from_num for i in items)
        except (ValueError, AttributeError):
            found = False
    r.item(name, found, f"HTTP {status}" + ("" if found or status != 200 else "; number not listed"))


def check_vobiz_provider(r: Report) -> None:
    ok = env("TELEPHONY_PROVIDER") == "vobiz_stream"
    r.item("TELEPHONY_PROVIDER is vobiz_stream", ok, "" if ok else "TELEPHONY_PROVIDER has another value")


def check_vobiz_phone_numbers(r: Report, readiness: dict | None, err: str) -> None:
    if readiness is None:
        r.item("phone_numbers has VOBIZ_FROM_NUMBER (inbound + outbound)", False, err)
        return
    ok = bool(readiness.get("vobiz_from_in_phone_numbers"))
    r.item(
        "phone_numbers has VOBIZ_FROM_NUMBER (inbound + outbound)",
        ok,
        "" if ok else "run `npm --prefix api run seed:phone-numbers`",
    )


def check_public_stream(r: Report, getter: Callable[..., tuple[int, str]] = http_get) -> None:
    url = env("PUBLIC_STREAM_URL")
    if not url:
        r.item("PUBLIC_STREAM_URL answers /healthz through the tunnel", False, "PUBLIC_STREAM_URL not set")
        return
    status, body = getter(healthz_url(url))
    ok = status == 200 and ("exotel_stream" in body or '"status": "ok"' in body or '"status":"ok"' in body)
    detail = f"HTTP {status}"
    if not ok:
        detail += (
            "; if the tunnel URL changed, update PUBLIC_STREAM_URL and the Voicebot applet URL in the "
            "Exotel flow (docs/telephony/first-live-call.md step 4)"
        )
    r.item("PUBLIC_STREAM_URL answers /healthz through the tunnel", ok, detail)


def check_public_api(r: Report) -> None:
    url = env("PUBLIC_API_URL")
    if not url:
        r.item("PUBLIC_API_URL answers /health (status callbacks)", False, "PUBLIC_API_URL not set")
        return
    status, _ = http_get(f"{url.rstrip('/')}/health")
    r.item("PUBLIC_API_URL answers /health (status callbacks)", status == 200, f"HTTP {status}")


def check_stream_credentials(r: Report) -> None:
    user, pwd = env("EXOTEL_STREAM_USERNAME"), env("EXOTEL_STREAM_PASSWORD")
    ok = bool(user and pwd) and user != env("EXOTEL_API_KEY") and pwd != env("EXOTEL_API_TOKEN")
    r.item(
        "Voicebot stream has its own credentials (not the Exotel API key)",
        ok,
        "" if ok else "set EXOTEL_STREAM_USERNAME / EXOTEL_STREAM_PASSWORD and use them in the applet URL",
    )


def check_credit_block(r: Report, readiness: dict | None, err: str) -> None:
    if readiness is None:
        r.item("no provider credit block", False, err)
        return
    blocked = bool(readiness.get("credit_blocked"))
    r.item("no provider credit block", not blocked, "run with --clear-credit-block after topping up" if blocked else "")


def inside_window(now: datetime | None = None) -> bool:
    tz = ZoneInfo("Asia/Kolkata")
    now = (now or datetime.now(tz)).astimezone(tz)
    start = time.fromisoformat(env("CALL_WINDOW_START") or "09:00")
    end = time.fromisoformat(env("CALL_WINDOW_END") or "21:00")
    return start <= now.time() < end


def check_window(r: Report) -> None:
    ok = inside_window()
    r.item("current time is inside the calling window (Asia/Kolkata)", ok, datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%H:%M IST"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Live-call readiness (prints names only)")
    parser.add_argument(
        "--provider",
        choices=["exotel", "twilio", "vobiz"],
        default=None,
        help="telephony provider to check (defaults to exotel or matching TELEPHONY_PROVIDER)",
    )
    parser.add_argument("--skip-exotel", action="store_true", help="do not call the Exotel API")
    parser.add_argument("--skip-twilio", action="store_true", help="do not call the Twilio API")
    parser.add_argument("--skip-vobiz", action="store_true", help="do not call the Vobiz API")
    parser.add_argument("--clear-credit-block", action="store_true", help="resume dialing after a credit top-up")
    args = parser.parse_args()
    load_env()

    if args.clear_credit_block:
        base = env("API_BASE_URL") or "http://localhost:3000"
        status = http_post(
            f"{base.rstrip('/')}/internal/telephony/credit-block/clear", {"x-internal-token": env("INTERNAL_API_TOKEN")}
        )
        print(f"credit block clear: HTTP {status}")
        return 0 if status == 200 else 1

    provider = args.provider
    if not provider:
        provider = {"twilio_stream": "twilio", "vobiz_stream": "vobiz"}.get(env("TELEPHONY_PROVIDER"), "exotel")

    r = Report()
    readiness, err = api_readiness()

    if provider == "vobiz":
        check_vobiz_required_vars(r)
        check_vobiz_login(r, args.skip_vobiz)
        check_vobiz_balance(r, args.skip_vobiz)
        check_vobiz_number(r, args.skip_vobiz)
        check_allowlist(r)
        check_vobiz_provider(r)
        check_public_stream(r)
        check_public_api(r)
        check_vobiz_phone_numbers(r, readiness, err)
        check_credit_block(r, readiness, err)
        r.info(
            "calling window (dialer only; scripts/vobiz_test_call.py bypasses it)",
            ("inside" if inside_window() else "outside") + " " + datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%H:%M IST"),
        )
    elif provider == "twilio":
        check_twilio_required_vars(r)
        check_twilio_login(r, args.skip_twilio)
        check_twilio_phone_numbers(r, args.skip_twilio)
        check_allowlist(r)
        check_twilio_provider(r)
        check_public_stream(r)
        check_public_api(r)
        check_credit_block(r, readiness, err)
        check_window(r)
    else:
        check_required_vars(r)
        check_exotel_login(r, args.skip_exotel)
        check_caller_and_flow(r)
        check_phone_numbers(r, readiness, err)
        check_allowlist(r)
        check_provider(r)
        check_public_stream(r)
        check_public_api(r)
        check_stream_credentials(r)
        check_credit_block(r, readiness, err)
        check_window(r)

    print(f"\n{'READY' if r.failed == 0 else 'NOT READY'}: {r.total - r.failed}/{r.total} passed")
    return 0 if r.failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
