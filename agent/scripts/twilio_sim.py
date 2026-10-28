#!/usr/bin/env python3
"""Twilio simulator launcher at repository root."""
import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)
AGENT_DIR = os.path.join(ROOT_DIR, "agent")
if AGENT_DIR not in sys.path:
    sys.path.insert(0, AGENT_DIR)

from agent.scripts.twilio_sim import main  # noqa: E402

if __name__ == "__main__":
    main()
