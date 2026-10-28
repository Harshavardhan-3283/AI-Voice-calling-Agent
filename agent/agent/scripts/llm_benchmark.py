#!/usr/bin/env python3
"""LLM Benchmark Script for Sarvam AI.

Measures Time-to-First-Token (TTFT) for sarvam-105b-conversations using:
- Real Telugu Real-Estate System Prompt from Postgres database
- Real short Telugu caller message
- 10 benchmark runs WITHOUT tools attached
- 10 benchmark runs WITH tools attached
- Computes and prints median and p95 for both conditions.
"""

import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import dotenv
import httpx
import numpy as np

# Ensure paths
script_dir = Path(__file__).resolve().parent
agent_dir = script_dir.parent
repo_dir = agent_dir.parent

# Load environment
dotenv.load_dotenv(repo_dir / ".env")
dotenv.load_dotenv(agent_dir / ".env")

SARVAM_API_KEY = os.environ.get("SARVAM_API_KEY", "")
LLM_MODEL = os.environ.get("LLM_MODEL", "sarvam-105b-conversations")
COMPLETIONS_URL = os.environ.get("SARVAM_LLM_BASE_URL", "https://api.sarvam.ai/v1").rstrip("/") + "/chat/completions"

# 5 Function tools exposed in real calls
REAL_ESTATE_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "book_site_visit",
            "description": "Book a site visit for the customer to inspect model apartments in Tellapur.",
            "parameters": {
                "type": "object",
                "properties": {
                    "date": {"type": "string", "description": "Day or date requested by customer"},
                    "time_slot": {"type": "string", "description": "Preferred time slot (e.g. 11:00 AM, 4:00 PM)"},
                },
                "required": ["date", "time_slot"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "request_callback",
            "description": "Schedule a callback if customer is busy or driving right now.",
            "parameters": {
                "type": "object",
                "properties": {
                    "time": {"type": "string", "description": "When the customer wants to be called back"},
                },
                "required": ["time"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "mark_not_interested",
            "description": "Mark the lead as not interested when they decline purchasing property.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_to_dnc",
            "description": "Permanently add customer to Do Not Call list when they ask not to call.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "end_call",
            "description": "End the call when conversation has reached conclusion.",
            "parameters": {
                "type": "object",
                "properties": {
                    "reason": {"type": "string", "description": "Reason for ending call"},
                },
                "required": ["reason"],
            },
        },
    },
]

CALLER_MESSAGE = "నమస్కారం అండి, వెన్నెల హైట్స్ లో టూ బీహెచ్కే ఫ్లాట్ ధర ఎంత ఉంటుంది?"


def fetch_real_system_prompt_from_db() -> str:
    """Fetches the real system prompt directly from Postgres agents table."""
    try:
        cmd = [
            "psql",
            "-h",
            "localhost",
            "-p",
            "5434",
            "-U",
            "postgres",
            "-d",
            "voice_agent",
            "-t",
            "-A",
            "-c",
            "SELECT system_prompt FROM agents LIMIT 1;",
        ]
        env = os.environ.copy()
        env["PGPASSWORD"] = "postgres"
        res = subprocess.run(cmd, capture_output=True, text=True, check=True, env=env)
        prompt = res.stdout.strip()
        if prompt:
            return prompt
    except Exception as e:
        print(f"[Warning] Could not query database directly: {e}. Falling back to file.")

    # Fallback to local prompt definition
    prompt_file = repo_dir / "api" / "src" / "prompts" / "real_estate_prompt.ts"
    if prompt_file.exists():
        content = prompt_file.read_text()
        start = content.find("export const REAL_ESTATE_SYSTEM_PROMPT = `")
        if start != -1:
            start += len("export const REAL_ESTATE_SYSTEM_PROMPT = `")
            end = content.find("`.trim();", start)
            if end != -1:
                return content[start:end].strip()

    raise RuntimeError("Could not retrieve real system prompt from database or source files.")


def get_formatted_system_prompt() -> str:
    raw_prompt = fetch_real_system_prompt_from_db()
    # Format with demo context
    facts = (
        "1. Location: Tellapur, Hyderabad.\n"
        "2. 2BHK: 1,245 to 1,340 sq ft, 95 lakhs to 1 crore 5 lakhs.\n"
        "3. 3BHK: 1,680 to 1,950 sq ft, 1 crore 30 lakhs to 1 crore 55 lakhs.\n"
        "4. Base rate: 7,600 rupees per sq ft.\n"
        "5. Possession: December 2028."
    )
    return raw_prompt.format(
        lead_name="రమేష్",
        project_name="వెన్నెల హైట్స్",
        company_name="ఆరున్య డెవలపర్స్",
        agent_name="రూప",
        project_facts=facts,
    )


async def measure_single_run(
    client: httpx.AsyncClient,
    headers: Dict[str, str],
    payload: Dict[str, Any],
) -> Tuple[float, str]:
    """Measures TTFT for one streaming request."""
    t0 = time.perf_counter()
    first_token_time: Optional[float] = None
    first_token_text = ""

    async with client.stream("POST", COMPLETIONS_URL, json=payload, headers=headers) as resp:
        if resp.status_code != 200:
            err = await resp.aread()
            raise RuntimeError(f"HTTP {resp.status_code}: {err.decode()[:200]}")

        async for line in resp.aiter_lines():
            line = line.strip()
            if not line or not line.startswith("data: "):
                continue
            if line == "data: [DONE]":
                break

            data_str = line[6:]
            try:
                chunk = json.loads(data_str)
                choices = chunk.get("choices", [])
                if choices:
                    delta = choices[0].get("delta", {})
                    content = delta.get("content") or ""
                    tool_calls = delta.get("tool_calls")
                    if content or tool_calls:
                        if first_token_time is None:
                            first_token_time = time.perf_counter()
                            first_token_text = content or (
                                str(tool_calls[0].get("function", {}).get("name")) if tool_calls else ""
                            )
                            # Once first token time is recorded, we can safely abort stream
                            break
            except Exception:
                continue

    if first_token_time is None:
        first_token_time = time.perf_counter()

    ttft_ms = (first_token_time - t0) * 1000.0
    return ttft_ms, first_token_text


async def run_benchmark(num_runs: int = 10) -> None:
    if not SARVAM_API_KEY:
        print("[Error] SARVAM_API_KEY not set.")
        sys.exit(1)

    print("=========================================================================")
    print("      Sarvam-105b-conversations LLM TTFT Benchmark                      ")
    print("=========================================================================")
    print(f"Model: {LLM_MODEL}")
    print(f"Endpoint: {COMPLETIONS_URL}")
    print(f"Runs per condition: {num_runs}")
    print(f"Caller message: '{CALLER_MESSAGE}'")
    print("=========================================================================\n")

    system_prompt = get_formatted_system_prompt()
    print(f"[Info] System prompt loaded successfully ({len(system_prompt)} characters).\n")

    headers = {
        "Authorization": f"Bearer {SARVAM_API_KEY}",
        "Content-Type": "application/json",
    }

    base_messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": CALLER_MESSAGE},
    ]

    async with httpx.AsyncClient(timeout=45.0) as client:
        # Condition A: WITHOUT tools
        print(f"--- Condition A: WITHOUT Tools ({num_runs} runs) ---")
        no_tools_latencies: List[float] = []
        payload_no_tools = {
            "model": LLM_MODEL,
            "messages": base_messages,
            "stream": True,
            "temperature": 0.3,
        }

        for i in range(1, num_runs + 1):
            try:
                ttft, first_tok = await measure_single_run(client, headers, payload_no_tools)
                no_tools_latencies.append(ttft)
                print(f"  Run {i:2d}/{num_runs}: TTFT = {ttft:6.1f} ms  (first token: '{first_tok.strip()}')")
            except Exception as e:
                print(f"  Run {i:2d}/{num_runs}: FAILED - {e}")
            await asyncio.sleep(0.4)

        print()

        # Condition B: WITH tools attached
        print(f"--- Condition B: WITH Tools Attached ({num_runs} runs) ---")
        with_tools_latencies: List[float] = []
        payload_with_tools = {
            "model": LLM_MODEL,
            "messages": base_messages,
            "stream": True,
            "temperature": 0.3,
            "tools": REAL_ESTATE_TOOLS,
        }

        for i in range(1, num_runs + 1):
            try:
                ttft, first_tok = await measure_single_run(client, headers, payload_with_tools)
                with_tools_latencies.append(ttft)
                print(f"  Run {i:2d}/{num_runs}: TTFT = {ttft:6.1f} ms  (first token/call: '{first_tok.strip()}')")
            except Exception as e:
                print(f"  Run {i:2d}/{num_runs}: FAILED - {e}")
            await asyncio.sleep(0.4)

    # Summary Statistics
    print("\n=========================================================================")
    print("                        BENCHMARK RESULTS                                ")
    print("=========================================================================")

    def print_stats(name: str, values: List[float]):
        if not values:
            print(f"{name}: No successful runs.")
            return
        arr = np.array(values)
        median = np.median(arr)
        p95 = np.percentile(arr, 95)
        mean = np.mean(arr)
        min_v = np.min(arr)
        max_v = np.max(arr)
        print(f"[{name}] (n={len(values)})")
        print(f"  Median: {median:6.1f} ms")
        print(f"  p95:    {p95:6.1f} ms")
        print(f"  Mean:   {mean:6.1f} ms")
        print(f"  Min:    {min_v:6.1f} ms")
        print(f"  Max:    {max_v:6.1f} ms")

    print_stats("Without Tools", no_tools_latencies)
    print()
    print_stats("With Tools Attached", with_tools_latencies)
    print("=========================================================================\n")


if __name__ == "__main__":
    asyncio.run(run_benchmark(10))
