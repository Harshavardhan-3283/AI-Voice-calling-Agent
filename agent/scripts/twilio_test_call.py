#!/usr/bin/env python3
"""One-command live test call to the owner's allowlisted phone via Twilio (Prompt 24 R7).

Places a real outbound call through the TwilioStreamProvider provider code in api.
Bypasses the compliance gate ONLY for the calling-hours window, because this script
calls strictly the owner's allowlisted phone (verified caller ID).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_env() -> None:
    try:
        from dotenv import load_dotenv

        load_dotenv(os.path.join(ROOT, ".env"), override=False)
    except ImportError:
        pass


def last4(phone: str) -> str:
    cleaned = "".join(c for c in phone if c.isdigit())
    return "***" + cleaned[-4:] if len(cleaned) >= 4 else "***"


def main() -> int:
    if "-h" in sys.argv or "--help" in sys.argv:
        print(__doc__)
        print("Usage: scripts/twilio_test_call.py [--dry-run]")
        return 0

    load_env()

    test_to = (os.environ.get("TWILIO_TEST_TO_NUMBER") or "").strip()
    allowlist_raw = (os.environ.get("DIAL_ALLOWLIST") or "").strip()
    allowlist = [n.strip() for n in allowlist_raw.split(",") if n.strip()]

    # R7.1: Refuse to run unless TWILIO_TEST_TO_NUMBER is in DIAL_ALLOWLIST and DIAL_ALLOWLIST has exactly one number
    if not test_to:
        print("FAIL: TWILIO_TEST_TO_NUMBER is not set in environment or .env", file=sys.stderr)
        return 1

    if len(allowlist) != 1:
        print(
            f"FAIL: DIAL_ALLOWLIST must contain exactly one phone number for safety (found {len(allowlist)})",
            file=sys.stderr,
        )
        return 1

    if allowlist[0] != test_to:
        print(
            f"FAIL: TWILIO_TEST_TO_NUMBER ({last4(test_to)}) is not the single number on DIAL_ALLOWLIST ({last4(allowlist[0])})",
            file=sys.stderr,
        )
        return 1

    provider = (os.environ.get("TELEPHONY_PROVIDER") or "").strip()
    if provider != "twilio_stream":
        print(
            f"FAIL: TELEPHONY_PROVIDER is '{provider}' (must be 'twilio_stream'). Update .env or pass TELEPHONY_PROVIDER=twilio_stream",
            file=sys.stderr,
        )
        return 1

    # R7.2: Place call through provider code of R5 via tsx runner
    api_dir = os.path.join(ROOT, "api")
    cmd = ["npx", "tsx", "src/scripts/twilioTestCall.ts"]
    try:
        proc = subprocess.run(cmd, cwd=api_dir, capture_output=True, text=True, check=False)
    except Exception as e:  # noqa: BLE001
        print(f"FAIL: could not invoke API test call runner: {e}", file=sys.stderr)
        return 1

    if proc.returncode != 0:
        print(f"FAIL: test call execution failed:\n{proc.stderr.strip()}", file=sys.stderr)
        return proc.returncode

    # Parse stdout from tsx
    out = proc.stdout.strip()
    data = {}
    lines = out.splitlines()
    for line in reversed(lines):
        try:
            data = json.loads(line)
            break
        except (json.JSONDecodeError, ValueError):
            continue

    call_sid = data.get("call_sid", "UNKNOWN")
    status = data.get("status", "queued")
    to_masked = data.get("to_last4", last4(test_to))

    # R7.3: Print only: call SID, status, next steps. Never print secrets.
    print("\n" + "=" * 60)
    print("               TWILIO LIVE TEST CALL PLACED                 ")
    print(f"Call SID:        {call_sid}")
    print(f"Status:          {status}")
    print(f"Destination:     {to_masked}")
    print("Gate Policy:     Calling window bypassed ONLY for owner test call")
    print("-" * 60)
    print("Next Steps:")
    print("  1. Your allowlisted phone will ring shortly.")
    print("  2. Answer the call.")
    print("  3. On a Twilio trial account, you will hear a trial message notice.")
    print("     If prompted, press any key to proceed.")
    print("  4. Maya (Telugu voice assistant) will introduce itself with AI disclosure.")
    print("  5. Converse with Maya (e.g. ask about 2 BHK / 3 BHK in Vennela Heights).")
    print("  6. Observe stream pacing (20 ms frames) and turn latency in agent logs.")
    print("=" * 60 + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
