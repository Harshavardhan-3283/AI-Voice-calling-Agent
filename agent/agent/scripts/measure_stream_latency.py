#!/usr/bin/env python3
"""R9 (Prompt 21): caller-audio-end -> first agent audio chunk, with the real Sarvam providers.

Runs the call stream server in-process (same code as `python -m agent.call_stream`) with the
real Sarvam STT/LLM/TTS, and drives it with the fake Vobiz stream (scripts/fake_vobiz.py)
using the committed caller fixtures. Sarvam TTS requests are counted and capped (default 10);
a request over the cap raises, so the budget can never be exceeded.

Requires the API (API_BASE_URL) with phone_numbers seeded for VOBIZ_FROM_NUMBER, e.g. scripts/run-local.sh.
The caller number is a fixed fake number; nothing is dialed. Prints no secret values or numbers.

  agent/.venv/bin/python agent/scripts/measure_stream_latency.py [--runs 3] [--tts-budget 10]
"""

import argparse
import asyncio
import json
import os
import statistics
import sys
import uuid
import wave
from array import array
from typing import Any
from urllib.parse import urlencode

HERE = os.path.dirname(os.path.abspath(__file__))
AGENT = os.path.dirname(HERE)
ROOT = os.path.dirname(AGENT)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(ROOT, ".env"), override=False)

from agent.call_stream.protocols import vobiz_stream_token  # noqa: E402
from agent.call_stream.server import CallStreamServer  # noqa: E402
from fake_vobiz import VobizStreamOptions, VobizStreamRun  # noqa: E402
from livekit.plugins import sarvam  # noqa: E402

FIXTURES = [
    ("q1_price", "టూ బీహెచ్కే ధర ఎంత అండి?"),
    ("q2_directions", "సైట్ విజిట్ కి ఎలా రావాలి?"),
    ("q3_visit_time", "శనివారం సాయంత్రం నాలుగు గంటలకి వస్తాను."),
]
FAKE_CALLER = "+919000000001"


class TtsBudget:
    def __init__(self, limit: int) -> None:
        self.limit = limit
        self.synthesize = 0
        self.stream = 0

    @property
    def used(self) -> int:
        return self.synthesize + self.stream

    def install(self) -> None:
        orig_synth = sarvam.TTS.synthesize
        orig_stream = sarvam.TTS.stream
        budget = self

        def synthesize(tts_self: Any, *args: Any, **kwargs: Any) -> Any:
            if budget.used >= budget.limit:
                raise RuntimeError("Sarvam TTS request budget reached")
            budget.synthesize += 1
            return orig_synth(tts_self, *args, **kwargs)

        def stream(tts_self: Any, *args: Any, **kwargs: Any) -> Any:
            if budget.used >= budget.limit:
                raise RuntimeError("Sarvam TTS request budget reached")
            budget.stream += 1
            return orig_stream(tts_self, *args, **kwargs)

        sarvam.TTS.synthesize = synthesize  # type: ignore[method-assign]
        sarvam.TTS.stream = stream  # type: ignore[method-assign]


def trailing_silence_seconds(path: str, threshold: float = 300.0) -> float:
    with wave.open(path, "rb") as wf:
        samples = array("h", wf.readframes(wf.getnframes()))
        rate = wf.getframerate()
    frame = rate // 50
    last = 0
    for i in range(0, len(samples), frame):
        seg = samples[i : i + frame]
        if seg and (sum(x * x for x in seg) / len(seg)) ** 0.5 > threshold:
            last = i + len(seg)
    return (len(samples) - last) / rate


async def main_async(args: argparse.Namespace) -> int:
    to_number = os.environ.get("VOBIZ_FROM_NUMBER", "").strip()
    auth_token = os.environ.get("VOBIZ_AUTH_TOKEN", "")
    if not to_number or not auth_token:
        print("VOBIZ_FROM_NUMBER and VOBIZ_AUTH_TOKEN must be set (the inbound 'to' number and the stream token key)")
        return 2

    budget = TtsBudget(args.tts_budget)
    budget.install()

    server = CallStreamServer(host="127.0.0.1", port=0, fake_providers=False)
    await server.start()
    port = server._site._server.sockets[0].getsockname()[1]  # type: ignore[union-attr]

    out_dir = os.path.join(AGENT, "sim_output")
    os.makedirs(out_dir, exist_ok=True)
    results: list[dict[str, Any]] = []
    try:
        for name, text in FIXTURES[: args.runs]:
            if budget.used >= budget.limit:
                results.append({"fixture": name, "skipped": "TTS budget reached"})
                continue
            wav = os.path.join(AGENT, "tests", "fixtures", f"{name}.wav")
            out_wav = os.path.join(out_dir, f"r9_{name}_agent.wav")
            call_uuid = str(uuid.uuid4())
            query = urlencode({"dir": "inbound", "token": vobiz_stream_token(auth_token, call_uuid, "inbound"),
                               "from": FAKE_CALLER.lstrip("+"), "to": to_number.lstrip("+")})
            run = VobizStreamRun(
                VobizStreamOptions(
                    stream_url=f"ws://127.0.0.1:{port}/vobiz/stream?{query}",
                    call_sid=call_uuid,
                    from_=FAKE_CALLER,
                    to=to_number,
                    extra_headers="{}",
                    wav=wav,
                    hangup="after_replies",
                    expect_replies=1,
                    max_seconds=45.0,
                    out_wav=out_wav,
                ),
                auth_token=auth_token,
            )
            res = await run.run()
            trail = trailing_silence_seconds(wav)
            first = res.turnaround_seconds[0] if res.turnaround_seconds else None
            results.append(
                {
                    "fixture": name,
                    "caller_text": text,
                    "delay_from_wav_end_s": first,
                    "delay_from_speech_end_s": round(first + trail, 3) if first is not None else None,
                    "greeting_bytes": res.greeting_bytes,
                    "agent_bytes": res.agent_bytes,
                    "chunk_size_errors": len(res.chunk_size_errors),
                    "close_code": res.close_code,
                    "error": res.error,
                    "out_wav": os.path.relpath(out_wav, ROOT),
                }
            )
            await asyncio.sleep(1.0)
    finally:
        await server.stop()

    delays = [r["delay_from_wav_end_s"] for r in results if r.get("delay_from_wav_end_s") is not None]
    speech = [r["delay_from_speech_end_s"] for r in results if r.get("delay_from_speech_end_s") is not None]
    summary = {
        "runs": results,
        "delay_from_wav_end": {
            "values_s": delays,
            "median_s": round(statistics.median(delays), 3) if delays else None,
            "max_s": max(delays) if delays else None,
        },
        "delay_from_speech_end": {
            "values_s": speech,
            "median_s": round(statistics.median(speech), 3) if speech else None,
            "max_s": max(speech) if speech else None,
        },
        "sarvam_tts_requests": {"synthesize": budget.synthesize, "stream": budget.stream, "limit": budget.limit},
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if len(delays) == len(results) else 1


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--tts-budget", type=int, default=10)
    args = parser.parse_args()
    sys.exit(asyncio.run(main_async(args)))


if __name__ == "__main__":
    main()
