"""Tests for scripts/twilio_test_call.py safety checks (Prompt 24 9.1, 9.2)."""

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "scripts", "twilio_test_call.py")


def test_edge_case_9_1_test_number_not_in_allowlist():
    """9.1: TWILIO_TEST_TO_NUMBER not in DIAL_ALLOWLIST -> refuses with exit code 1."""
    env = os.environ.copy()
    env["TWILIO_TEST_TO_NUMBER"] = "+919876543210"
    env["DIAL_ALLOWLIST"] = "+919999999999"
    env["TELEPHONY_PROVIDER"] = "twilio_stream"

    proc = subprocess.run([sys.executable, SCRIPT], env=env, capture_output=True, text=True, check=False)
    assert proc.returncode == 1
    assert "FAIL" in proc.stderr
    assert "not the single number on DIAL_ALLOWLIST" in proc.stderr


def test_edge_case_9_2_allowlist_multiple_numbers():
    """9.2: DIAL_ALLOWLIST has more than one number -> refuses with exit code 1."""
    env = os.environ.copy()
    env["TWILIO_TEST_TO_NUMBER"] = "+919876543210"
    env["DIAL_ALLOWLIST"] = "+919876543210,+919999999999"
    env["TELEPHONY_PROVIDER"] = "twilio_stream"

    proc = subprocess.run([sys.executable, SCRIPT], env=env, capture_output=True, text=True, check=False)
    assert proc.returncode == 1
    assert "FAIL" in proc.stderr
    assert "DIAL_ALLOWLIST must contain exactly one phone number" in proc.stderr


def test_provider_not_twilio_stream():
    """Refuses if TELEPHONY_PROVIDER is not twilio_stream."""
    env = os.environ.copy()
    env["TWILIO_TEST_TO_NUMBER"] = "+919876543210"
    env["DIAL_ALLOWLIST"] = "+919876543210"
    env["TELEPHONY_PROVIDER"] = "exotel_stream"

    proc = subprocess.run([sys.executable, SCRIPT], env=env, capture_output=True, text=True, check=False)
    assert proc.returncode == 1
    assert "FAIL" in proc.stderr
    assert "must be 'twilio_stream'" in proc.stderr
