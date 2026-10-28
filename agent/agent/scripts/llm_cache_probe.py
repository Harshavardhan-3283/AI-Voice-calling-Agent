#!/usr/bin/env python3
"""Probe: does Sarvam prompt caching hit on our phone-call prompt? (cost tweak 2)

Runs a short multi-turn conversation through the production LLM setup (SarvamLLMProvider ->
livekit openai.LLM) with the real system prompt, project facts and call tools, and prints the
input / cached / output token counts Sarvam reports per turn. No TTS or STT is used.
Optionally sends one raw request to show which usage fields Sarvam returns (names and counts only).

  agent/.venv/bin/python agent/scripts/llm_cache_probe.py [--turns 3] [--raw]

Cost: about 3.5k input tokens per turn (≈ ₹0.05 per turn at ₹15 / 1M).
"""

import argparse
import asyncio
import json
import os
import re
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
AGENT = os.path.dirname(HERE)
ROOT = os.path.dirname(AGENT)
sys.path.insert(0, ROOT)

from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(ROOT, ".env"), override=False)

import httpx  # noqa: E402
from agent.main import format_system_prompt  # noqa: E402
from agent.providers.sarvam import SarvamLLMProvider  # noqa: E402
from agent.tools import create_call_tools  # noqa: E402
from livekit.agents import llm  # noqa: E402

CALLER_TURNS = [
    "టూ బీహెచ్కే ధర ఎంత అండి?",
    "సైట్ విజిట్ కి ఎలా రావాలి?",
    "సరే, కార్ పార్కింగ్ ఉందా అండి?",
    "క్లబ్ హౌస్ లో ఏమేమి ఉన్నాయి?",
]


def ts_template(name: str) -> str:
    """Reads a template literal (`...`) exported from api/src/prompts/real_estate_prompt.ts."""
    src = open(os.path.join(ROOT, "api", "src", "prompts", "real_estate_prompt.ts"), encoding="utf-8").read()
    m = re.search(rf"export const {name}\s*=\s*`(.*?)`", src, re.S)
    if not m:
        raise SystemExit(f"{name} not found in real_estate_prompt.ts")
    return m.group(1)


class _NoopApi:
    async def record_call_action(self, *a: Any, **k: Any) -> bool:
        return True

    async def log_call_event(self, *a: Any, **k: Any) -> bool:
        return True


def build_context() -> dict[str, Any]:
    return {
        "system_prompt": ts_template("REAL_ESTATE_SYSTEM_PROMPT"),
        "project_facts": ts_template("VENNELA_HEIGHTS_PROJECT_FACTS"),
        "lead_name": "సురేష్",
        "company_name": "ఆరుణ్య డెవలపర్స్",
        "agent_name": "మాయ",
        "project": "వెన్నెల హైట్స్",
        "lead_source": "website",
        "direction": "outbound",
    }


async def run_turns(n_turns: int) -> list[dict[str, Any]]:
    instructions = format_system_prompt(build_context())
    tools = create_call_tools(call_id="probe", api_client=_NoopApi(), on_end_call_requested=lambda r: None)
    model = SarvamLLMProvider().create_llm()
    chat_ctx = llm.ChatContext.empty()
    chat_ctx.add_message(role="system", content=instructions)
    results = []
    for i, caller in enumerate(CALLER_TURNS[:n_turns], start=1):
        chat_ctx.add_message(role="user", content=caller)
        usage = None
        text = ""
        tool_calls = 0
        t0 = time.monotonic()
        async with model.chat(chat_ctx=chat_ctx, tools=list(tools)) as stream:
            async for chunk in stream:
                if chunk.delta and chunk.delta.content:
                    text += chunk.delta.content
                if chunk.delta and chunk.delta.tool_calls:
                    tool_calls += len(chunk.delta.tool_calls)
                if chunk.usage:
                    usage = chunk.usage
        chat_ctx.add_message(role="assistant", content=text or "సరే అండి.")
        results.append(
            {
                "turn": i,
                "input_tokens": usage.prompt_tokens if usage else None,
                "cached_tokens": usage.prompt_cached_tokens if usage else None,
                "output_tokens": usage.completion_tokens if usage else None,
                "tool_calls": tool_calls,
                "reply_chars": len(text),
                "seconds": round(time.monotonic() - t0, 2),
            }
        )
        await asyncio.sleep(0.5)
    await model.aclose()
    return results


def raw_usage_fields() -> dict[str, Any]:
    """One non-streaming request; returns the usage object's field names and numeric values only."""
    base = os.environ.get("SARVAM_LLM_BASE_URL", "https://api.sarvam.ai/v1").rstrip("/")
    body = {
        "model": os.environ.get("LLM_MODEL", "sarvam-105b-conversations"),
        "messages": [
            {"role": "system", "content": format_system_prompt(build_context())},
            {"role": "user", "content": CALLER_TURNS[0]},
        ],
        "max_tokens": 40,
    }
    resp = httpx.post(
        f"{base}/chat/completions",
        json=body,
        headers={"Authorization": f"Bearer {os.environ.get('SARVAM_API_KEY', '')}"},
        timeout=20.0,
    )
    usage = resp.json().get("usage", {}) if resp.status_code == 200 else {}
    return {"http_status": resp.status_code, "usage": usage}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--turns", type=int, default=3)
    parser.add_argument("--raw", action="store_true", help="also send one raw request to show usage fields")
    args = parser.parse_args()
    if not os.environ.get("SARVAM_API_KEY"):
        raise SystemExit("SARVAM_API_KEY is not set")
    out: dict[str, Any] = {"model": os.environ.get("LLM_MODEL", "sarvam-105b-conversations")}
    out["turns"] = asyncio.run(run_turns(min(args.turns, len(CALLER_TURNS))))
    if args.raw:
        out["raw"] = raw_usage_fields()
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
