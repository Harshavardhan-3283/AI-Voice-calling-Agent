#!/usr/bin/env python3
"""Vobiz stream simulator (Prompt 25 R10.1).

Speaks Vobiz's protocol to the stream server (docs/telephony/vobiz-stream.md): start with the per-call token in
the URL query and extra_headers, 20 ms mu-law media, playedStream answers to checkpoints (over the HTTP
status route by default), and a WebSocket close at the end (Vobiz sends no stop event). Checks the
frames the server sends (playAudio: 160-480 mu-law bytes = 20-60 ms, audio/x-mulaw, 8000, streamId) and the clearAudio
on barge-in. Uses the same client as scripts/fake_vobiz.py.

  agent/.venv/bin/python scripts/vobiz_sim.py --barge-in
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import statistics
import sys
import uuid
from urllib.parse import urlencode, urlsplit

import aiohttp

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in (ROOT_DIR, os.path.join(ROOT_DIR, "agent")):
    if p not in sys.path:
        sys.path.insert(0, p)

try:
    from agent.call_stream.protocols import vobiz_stream_token
    from agent.scripts.fake_vobiz import VobizStreamOptions, VobizStreamResult, VobizStreamRun
except ImportError:
    from call_stream.protocols import vobiz_stream_token
    from scripts.fake_vobiz import VobizStreamOptions, VobizStreamResult, VobizStreamRun

logger = logging.getLogger("vobiz_sim")


def build_options(args: argparse.Namespace) -> VobizStreamOptions:
    call_uuid = args.call_uuid or str(uuid.uuid4())
    params = {"dir": args.direction, "from": "".join(c for c in args.from_phone if c.isdigit()), "to": "".join(c for c in args.to_phone if c.isdigit())}
    if args.direction == "outbound":
        call_id = args.call_id or str(uuid.uuid4())
        params["callid"] = call_id.replace("-", "")
        params["token"] = vobiz_stream_token(args.auth_token, call_id, "outbound")
    else:
        params["token"] = vobiz_stream_token(args.auth_token, call_uuid, "inbound")
    status_q = {k: v for k, v in params.items() if k in ("dir", "token", "callid")}
    return VobizStreamOptions(
        stream_url=f"{args.url}?{urlencode(params)}",
        call_sid=call_uuid,
        from_=args.from_phone,
        to=args.to_phone,
        extra_headers=json.dumps(params),
        status_url=f"{args.status_url}?{urlencode(status_q)}" if args.played_via in ("http", "both") else "",
        played_via=args.played_via,
        wav=args.wav,
        barge_in=args.barge_in,
        barge_wav=args.barge_wav,
        expect_replies=2 if args.barge_in else 1,
        max_seconds=args.duration,
    )


async def run_sim(args: argparse.Namespace) -> VobizStreamResult:
    if args.transcripts:
        # Fake-provider server only: the transcripts the fake STT returns for the caller utterances
        u = urlsplit(args.status_url)
        async with aiohttp.ClientSession() as http:
            await http.post(f"{u.scheme}://{u.netloc}/_fake/stt-script", json={"transcripts": args.transcripts})
    result = await VobizStreamRun(build_options(args), auth_token=args.auth_token).run()
    return result  # type: ignore[return-value]


def summary(r: VobizStreamResult, args: argparse.Namespace) -> bool:
    frames_ok = r.agent_chunks > 0 and not r.chunk_size_errors
    round_trip_ok = r.checkpoints > 0 and (
        args.played_via == "none"
        or (args.played_via == "ws" and r.played_ws > 0)
        or (args.played_via in ("http", "both") and r.played_http_matched > 0)
    )
    clear_ok = (not args.barge_in) or r.clears_received > 0
    print("=" * 60)
    print("VOBIZ STREAM SIMULATOR")
    print(f"Greeting received:        {'YES' if r.greeting_bytes > 0 else 'NO'} ({r.greeting_bytes} PCM bytes)")
    print(f"Agent frames:             {r.agent_chunks} playAudio, sizes {'all whole 20 ms frames, 20-60 ms per chunk' if frames_ok else r.chunk_size_errors[:3]}")
    print(f"Protocol errors:          {r.protocol_errors[:3] or 'none'}")
    print(f"Checkpoints received:     {r.checkpoints}")
    print(f"playedStream sent:        WebSocket {r.played_ws}, HTTP {r.played_http} (HTTP status {sorted(set(map(str, r.played_http_status)))}, matched {r.played_http_matched})")
    print(f"Barge-in clearAudio:      {r.clears_received}" + ("" if args.barge_in else " (barge-in not tested)"))
    if r.turnaround_seconds:
        ms = [int(x * 1000) for x in r.turnaround_seconds]
        print(f"Caller end -> agent audio: median {int(statistics.median(ms))} ms, max {max(ms)} ms ({len(ms)} turns)")
    print(f"WebSocket close code:     {r.close_code}  error: {r.error or 'none'}")
    ok = r.greeting_bytes > 0 and frames_ok and not r.protocol_errors and round_trip_ok and clear_ok
    print(f"RESULT:                   {'PASS' if ok else 'FAIL'}")
    print("=" * 60)
    return ok


def main() -> None:
    parser = argparse.ArgumentParser(description="Vobiz stream simulator")
    parser.add_argument("--url", default="ws://127.0.0.1:8765/vobiz/stream")
    parser.add_argument("--status-url", default="http://127.0.0.1:8765/vobiz/stream-status")
    parser.add_argument("--auth-token", default=os.environ.get("VOBIZ_AUTH_TOKEN", "fake_vobiz_token"))
    parser.add_argument("--direction", choices=["inbound", "outbound"], default="inbound")
    parser.add_argument("--call-id", default=None, help="outbound: our call id")
    parser.add_argument("--call-uuid", default=None, help="Vobiz CallUUID")
    parser.add_argument("--from-phone", default="+919876543210")
    parser.add_argument("--to-phone", default="+918071387423")
    parser.add_argument("--wav", default=None, help="8 kHz mono 16-bit caller WAV")
    parser.add_argument("--barge-wav", default=None, help="caller WAV spoken over the agent reply")
    parser.add_argument("--transcripts", nargs="*", default=None, help="fake STT transcripts (fake-provider server)")
    parser.add_argument("--played-via", choices=["ws", "http", "both", "none"], default="http")
    parser.add_argument("--barge-in", action="store_true")
    parser.add_argument("--duration", type=float, default=25.0)
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)
    sys.exit(0 if summary(asyncio.run(run_sim(args)), args) else 1)


if __name__ == "__main__":
    main()
