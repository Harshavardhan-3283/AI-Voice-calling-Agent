#!/usr/bin/env python3
"""One-command live test call to the owner's allowlisted phone via Vobiz (Prompt 25 R8).

Places a real outbound call through the VobizStreamProvider code in api (api/src/scripts/vobizTestCall.ts).
The dial gate runs with ONLY the calling-hours window bypassed, because this script calls strictly the
owner's allowlisted phone: allowlist, DNC, attempt cap and concurrency still apply.

Usage: agent/.venv/bin/python scripts/vobiz_test_call.py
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


def preflight(environ: dict[str, str]) -> str | None:
    """Returns the refusal message, or None when the test call may be placed (R8.1)."""
    test_to = (environ.get("VOBIZ_TEST_TO_NUMBER") or "").strip()
    allowlist = [n.strip() for n in (environ.get("DIAL_ALLOWLIST") or "").split(",") if n.strip()]
    if not test_to:
        return "VOBIZ_TEST_TO_NUMBER is not set"
    if len(allowlist) != 1:
        return f"DIAL_ALLOWLIST must contain exactly one number (found {len(allowlist)})"
    if allowlist[0] != test_to:
        return "VOBIZ_TEST_TO_NUMBER is not the number on DIAL_ALLOWLIST"
    provider = (environ.get("TELEPHONY_PROVIDER") or "").strip()
    if provider != "vobiz_stream":
        return "TELEPHONY_PROVIDER must be vobiz_stream"
    return None


def main() -> int:
    if "-h" in sys.argv or "--help" in sys.argv:
        print(__doc__)
        return 0
    load_env()
    refusal = preflight(dict(os.environ))
    if refusal:
        print(f"FAIL: {refusal}", file=sys.stderr)
        return 1

    proc = subprocess.run(
        ["npx", "tsx", "src/scripts/vobizTestCall.ts"],
        cwd=os.path.join(ROOT, "api"),
        capture_output=True,
        text=True,
        check=False,
    )
    data: dict = {}
    for line in reversed(proc.stdout.strip().splitlines()):
        try:
            data = json.loads(line)
            break
        except ValueError:
            continue
    if proc.returncode != 0 or not data:
        # The runner prints FAIL lines without secrets or full numbers
        err = "\n".join(line for line in proc.stderr.splitlines() if line.startswith("FAIL")) or "see api logs"
        print(f"FAIL: test call not placed: {err}", file=sys.stderr)
        if data:
            print(f"Status: {data.get('status')}  outcome: {data.get('outcome')}", file=sys.stderr)
        return 1

    print("Vobiz test call")
    print(f"  Vobiz call id: {data.get('vobiz_call_id') or 'not known yet (API timeout; reconciled from callbacks)'}")
    print(f"  Status:        {data.get('status')}")
    print(f"  Destination:   {data.get('to_last4') or last4(os.environ.get('VOBIZ_TEST_TO_NUMBER', ''))}")
    print("  Gate:          calling window bypassed for this owner test call only")
    print("Next steps:")
    print("  1. Answer your phone. The agent greets you in Telugu and says it is an AI assistant.")
    print("  2. Talk to it (for example ask about 2 BHK flats and book a site visit).")
    print("  3. Watch the stream server log for [Latency] lines and the API log for /webhooks/vobiz.")
    print("  4. See docs/telephony/vobiz-test-call.md section 7 if the call does not ring or drops.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
