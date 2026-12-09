#!/usr/bin/env python3
"""Per-turn latency report from the voice worker's log.

Reads the "[turn N] eou=..ms stt=..ms llm_ttft=..ms tts_ttfb=..ms total=..ms" lines that metrics_tracker prints
for every turn and shows the median and 90th percentile of each stage, per call and for all calls together.
Turns without an LLM call (greeting, silence check: llm_ttft=0) are left out, so the numbers are the time from
the caller stopping to the agent's first audio on real answers.

Usage: agent/agent/.venv/bin/python agent/scripts/latency_report.py [log ...]   (default: agent/logs/stream.log)
"""

import argparse
import re
import statistics
import sys
from pathlib import Path

STAGES = ("eou", "stt", "llm_ttft", "tts_ttfb", "total")
_TURN = re.compile(r"\[turn (\d+)\] " + r" ".join(rf"{s}=(\d+)ms" for s in STAGES))


def parse_calls(lines) -> list[list[dict]]:
    """Answered turns grouped by call; a call starts where the turn number goes back down."""
    calls: list[list[dict]] = []
    last_turn = None
    for line in lines:
        m = _TURN.search(line)
        if not m:
            continue
        turn = int(m.group(1))
        if last_turn is None or turn <= last_turn:
            calls.append([])
        last_turn = turn
        values = dict(zip(STAGES, (int(v) for v in m.groups()[1:])))
        if values["llm_ttft"] > 0 and values["total"] > 0:
            calls[-1].append({"turn": turn, **values})
    return [c for c in calls if c]


def percentile(values: list[int], pct: float) -> int:
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    return round(statistics.quantiles(ordered, n=100, method="inclusive")[int(pct) - 1])


def summarize(turns: list[dict]) -> dict[str, tuple[int, int]]:
    return {s: (percentile([t[s] for t in turns], 50), percentile([t[s] for t in turns], 90)) for s in STAGES}


def _row(label: str, turns: list[dict]) -> str:
    stats = summarize(turns)
    cells = "  ".join(f"{s}={stats[s][0]:>4}/{stats[s][1]:<4}" for s in STAGES)
    return f"{label:<10} turns={len(turns):<3} {cells}"


def main(argv=None) -> int:
    default_log = Path(__file__).resolve().parent.parent / "logs" / "stream.log"
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("logs", nargs="*", default=[str(default_log)])
    args = parser.parse_args(argv)

    lines: list[str] = []
    for path in args.logs:
        lines.extend(Path(path).read_text(encoding="utf-8", errors="replace").splitlines())
    calls = parse_calls(lines)
    if not calls:
        print("No answered turns found.")
        return 1

    print("median/p90 in ms (caller stops -> agent's first audio)")
    for i, turns in enumerate(calls, 1):
        print(_row(f"call {i}", turns))
    print(_row("all", [t for c in calls for t in c]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
