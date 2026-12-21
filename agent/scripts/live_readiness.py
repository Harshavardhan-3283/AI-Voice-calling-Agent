#!/usr/bin/env python3
"""Live-call readiness check for the Vobiz stream path (Prompt 21 R10.2, 25 R9).

Prints PASS or FAIL per item and never prints variable values (names only).
The Vobiz requests are read-only GETs: auth/me (status code), balance (rupees), numbers (match only).

Usage:
  agent/.venv/bin/python scripts/live_readiness.py                # all checks
  agent/.venv/bin/python scripts/live_readiness.py --skip-vobiz   # no Vobiz request
  agent/.venv/bin/python scripts/live_readiness.py --clear-credit-block

Exit code 0 when every item passes.
"""

from __future__ import annotations

import argparse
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

REQUIRED_VARS_VOBIZ = [
    "DATABASE_URL",
    "REDIS_URL",
    "INTERNAL_API_TOKEN",
    "API_KEY_FOR_WEBHOOKS",
    "TELEPHONY_WEBHOOK_SECRET",
    "VOICE_SERVICE_KEY",
    "CRM_API_TOKEN",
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
    """wss://host/vobiz/stream?x=1 -> https://host/healthz (userinfo removed)."""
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


def check_allowlist(r: Report) -> None:
    numbers = [n.strip() for n in env("DIAL_ALLOWLIST").split(",") if n.strip()]
    r.item("DIAL_ALLOWLIST contains exactly one number", len(numbers) == 1, f"{len(numbers)} numbers")


def check_vobiz_required_vars(r: Report) -> None:
    missing = [v for v in REQUIRED_VARS_VOBIZ if not env(v)]
    r.item("required variables present", not missing, f"missing {', '.join(missing)}" if missing else "")


def check_speech_providers(r: Report) -> None:
    """Sarvam hears the caller and writes the reply. Cartesia speaks when it is the TTS provider."""
    r.item("SARVAM_API_KEY present for speech-to-text and the language model", bool(env("SARVAM_API_KEY")))
    provider = (env("TTS_PROVIDER") or "cartesia").strip().lower()
    if provider == "cartesia":
        r.item("CARTESIA_API_KEY present for text-to-speech", bool(env("CARTESIA_API_KEY")))
        return
    r.item("TTS_PROVIDER is sarvam or cartesia", provider == "sarvam", "" if provider == "sarvam" else provider)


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
    ok = status == 200 and ('"status": "ok"' in body or '"status":"ok"' in body)
    detail = f"HTTP {status}"
    if not ok:
        detail += (
            "; if the tunnel URL changed, update PUBLIC_STREAM_URL in agent/.env and restart the services "
            "(docs/telephony/vobiz-test-call.md)"
        )
    r.item("PUBLIC_STREAM_URL answers /healthz through the tunnel", ok, detail)


def check_public_api(r: Report) -> None:
    url = env("PUBLIC_API_URL")
    if not url:
        r.item("PUBLIC_API_URL answers /health (status callbacks)", False, "PUBLIC_API_URL not set")
        return
    status, _ = http_get(f"{url.rstrip('/')}/health")
    r.item("PUBLIC_API_URL answers /health (status callbacks)", status == 200, f"HTTP {status}")


def check_credit_block(r: Report, readiness: dict | None, err: str) -> None:
    if readiness is None:
        r.item("no provider credit block", False, err)
        return
    blocked = bool(readiness.get("credit_blocked"))
    r.item("no provider credit block", not blocked, "run with --clear-credit-block after topping up" if blocked else "")


def check_service_auth(r: Report, readiness: dict | None, err: str) -> None:
    if readiness is None:
        r.item("service auth secrets configured", False, err)
        return
    for key, env_name in (
        ("internal_api_token_configured", "INTERNAL_API_TOKEN"),
        ("platform_webhook_api_key_configured", "API_KEY_FOR_WEBHOOKS"),
        ("telephony_webhook_secret_configured", "TELEPHONY_WEBHOOK_SECRET"),
        ("crm_service_api_configured", "VOICE_SERVICE_KEY"),
        ("crm_integration_api_configured", "CRM_API_TOKEN"),
        ("crm_event_signing_secret_configured", "VOICE_WEBHOOK_SECRET or VOICE_SERVICE_KEY"),
    ):
        r.item(f"{env_name} configured", bool(readiness.get(key)))


def inside_window(now: datetime | None = None) -> bool:
    tz = ZoneInfo("Asia/Kolkata")
    now = (now or datetime.now(tz)).astimezone(tz)
    start = time.fromisoformat(env("CALL_WINDOW_START") or "09:00")
    end = time.fromisoformat(env("CALL_WINDOW_END") or "21:00")
    return start <= now.time() < end


def main() -> int:
    parser = argparse.ArgumentParser(description="Live-call readiness (prints names only)")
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

    r = Report()
    readiness, err = api_readiness()
    check_vobiz_required_vars(r)
    check_speech_providers(r)
    check_vobiz_login(r, args.skip_vobiz)
    check_vobiz_balance(r, args.skip_vobiz)
    check_vobiz_number(r, args.skip_vobiz)
    check_allowlist(r)
    check_vobiz_provider(r)
    check_public_stream(r)
    check_public_api(r)
    check_vobiz_phone_numbers(r, readiness, err)
    check_credit_block(r, readiness, err)
    check_service_auth(r, readiness, err)
    r.info(
        "calling window (dialer only; scripts/vobiz_test_call.py bypasses it)",
        ("inside" if inside_window() else "outside") + " " + datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%H:%M IST"),
    )

    print(f"\n{'READY' if r.failed == 0 else 'NOT READY'}: {r.total - r.failed}/{r.total} passed")
    return 0 if r.failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
