#!/usr/bin/env python3
"""Exotel Voicebot WebSocket Simulator.

Simulates Exotel Voicebot applet behavior for local end-to-end testing of the
WebSocket streaming server without connecting to live telephony.
"""

import argparse
import asyncio
import base64
import json
import logging
import math
import os
import struct
import sys
import time
import uuid
import wave
from typing import List, Optional

import aiohttp
from dotenv import find_dotenv, load_dotenv

load_dotenv(find_dotenv())

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("exotel_sim")


def generate_synthetic_wav(duration_sec: float = 3.0, sample_rate: int = 8000) -> bytes:
    """Generates synthetic 8 kHz 16-bit mono PCM tone/silence in WAV format."""
    num_samples = int(duration_sec * sample_rate)
    pcm = bytearray()
    freq = 440.0
    for i in range(num_samples):
        # 440 Hz sine wave tone
        sample = int(10000 * math.sin(2 * math.pi * freq * (i / sample_rate)))
        pcm.extend(struct.pack("<h", sample))

    import io

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)
    return buf.getvalue()


class ExotelSimulator:
    def __init__(
        self,
        url: str = "ws://127.0.0.1:8765/exotel/stream",
        wav_file: Optional[str] = None,
        out_file: str = "out.wav",
        barge_in: bool = False,
        duration: float = 10.0,
        auth: Optional[str] = None,
        call_sid: Optional[str] = None,
        from_phone: str = "+919999999999",
        to_phone: str = "+918000000000",
    ) -> None:
        self.url = url
        self.wav_file = wav_file
        self.out_file = out_file
        self.barge_in = barge_in
        self.max_duration = duration
        self.auth = auth or f"{os.environ.get('EXOTEL_API_KEY', 'test_key')}:{os.environ.get('EXOTEL_API_TOKEN', 'test_token')}"
        self.call_sid = call_sid or f"sim_call_{uuid.uuid4().hex[:12]}"
        self.stream_sid = f"sim_stream_{uuid.uuid4().hex[:12]}"
        self.account_sid = f"sim_acc_{uuid.uuid4().hex[:8]}"
        self.from_phone = from_phone
        self.to_phone = to_phone

        # Metrics & Validation tracking
        self.bytes_sent = 0
        self.chunks_sent = 0
        self.bytes_received = 0
        self.chunks_received = 0
        self.received_chunk_sizes: List[int] = []
        self.chunk_size_errors: List[str] = []

        self.marks_received: List[str] = []
        self.marks_echoed: List[str] = []
        self.mark_latencies: List[float] = []
        self.mark_send_times: dict[str, float] = {}

        self.clear_events_received = 0
        self.received_pcm = bytearray()
        self.barge_in_triggered = False
        self.time_last_caller_chunk_sent: Optional[float] = None
        self.time_first_agent_chunk_after_caller: Optional[float] = None
        self.turnaround_delay_sec: Optional[float] = None
        self.greeting_received: bool = False

    async def run(self) -> bool:
        """Executes the simulation run."""
        headers = {}
        if self.auth:
            b64_auth = base64.b64encode(self.auth.encode("utf-8")).decode("ascii")
            headers["Authorization"] = f"Basic {b64_auth}"

        # Load or generate audio frames to send
        if self.wav_file and os.path.exists(self.wav_file):
            with wave.open(self.wav_file, "rb") as wf:
                send_pcm = wf.readframes(wf.getnframes())
        else:
            wav_bytes = generate_synthetic_wav(duration_sec=3.0, sample_rate=8000)
            import io

            with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
                send_pcm = wf.readframes(wf.getnframes())

        logger.info("[Simulator] Connecting to %s with call_sid=%s", self.url, self.call_sid)

        async with aiohttp.ClientSession() as http_session:
            try:
                async with http_session.ws_connect(self.url, headers=headers) as ws:
                    logger.info("[Simulator] Connected to WebSocket.")

                    # 1. Send connected event
                    await ws.send_str(
                        json.dumps({"event": "connected", "protocol": "Call", "version": "1.0.0"})
                    )

                    # 2. Send start event
                    await ws.send_str(
                        json.dumps(
                            {
                                "event": "start",
                                "sequence_number": "1",
                                "start": {
                                    "stream_sid": self.stream_sid,
                                    "account_sid": self.account_sid,
                                    "call_sid": self.call_sid,
                                    "from": self.from_phone,
                                    "to": self.to_phone,
                                    "direction": "inbound",
                                },
                                "stream_sid": self.stream_sid,
                            }
                        )
                    )

                    t_start = time.time()
                    stop_sent = False

                    async def _send_audio_task() -> None:
                        nonlocal stop_sent
                        chunk_size = 3200  # 200ms at 8kHz 16-bit mono
                        offset = 0

                        if self.barge_in:
                            # Wait until agent has started speaking (at least 6400 bytes / 400ms)
                            while self.bytes_received < 6400 and not ws.closed and not stop_sent:
                                await asyncio.sleep(0.05)
                            logger.info("[Simulator] Triggering barge-in: sending caller speech while agent speaks.")
                            self.barge_in_triggered = True
                        else:
                            # Wait for greeting to finish before sending caller query
                            t_wait_start = time.time()
                            while (not self.marks_received) and (not ws.closed) and (not stop_sent):
                                if time.time() - t_wait_start > 15.0:
                                    break
                                await asyncio.sleep(0.1)
                            await asyncio.sleep(0.5)

                        while offset < len(send_pcm) and not ws.closed and not stop_sent:
                            chunk = send_pcm[offset : offset + chunk_size]
                            offset += len(chunk)
                            b64_payload = base64.b64encode(chunk).decode("ascii")
                            media_msg = {
                                "event": "media",
                                "sequence_number": str(self.chunks_sent + 1),
                                "media": {
                                    "track": "inbound",
                                    "chunk": str(self.chunks_sent + 1),
                                    "timestamp": str(int(time.time() * 1000)),
                                    "payload": b64_payload,
                                },
                                "stream_sid": self.stream_sid,
                            }
                            await ws.send_str(json.dumps(media_msg))
                            self.bytes_sent += len(chunk)
                            self.chunks_sent += 1

                            # Pace at 200ms
                            await asyncio.sleep(len(chunk) / 16000.0)

                        self.time_last_caller_chunk_sent = time.time()
                        logger.info("[Simulator] Finished sending caller audio (%d chunks). Streaming silence and waiting for response.", self.chunks_sent)

                        # Stream silence chunks so telephony STT/VAD endpointing detects speech end
                        silence_chunk = b"\x00" * chunk_size
                        silence_b64 = base64.b64encode(silence_chunk).decode("ascii")
                        while not ws.closed and not stop_sent:
                            media_msg = {
                                "event": "media",
                                "sequence_number": str(self.chunks_sent + 1),
                                "media": {
                                    "track": "inbound",
                                    "chunk": str(self.chunks_sent + 1),
                                    "timestamp": str(int(time.time() * 1000)),
                                    "payload": silence_b64,
                                },
                                "stream_sid": self.stream_sid,
                            }
                            await ws.send_str(json.dumps(media_msg))
                            self.chunks_sent += 1
                            await asyncio.sleep(len(silence_chunk) / 16000.0)

                    send_task = asyncio.create_task(_send_audio_task())

                    # Receiver loop
                    while not ws.closed:
                        now = time.time()
                        if now - t_start >= self.max_duration and not stop_sent:
                            logger.info("[Simulator] Max test duration reached (%.1fs). Sending stop.", self.max_duration)
                            stop_msg = {
                                "event": "stop",
                                "stream_sid": self.stream_sid,
                                "stop": {
                                    "account_sid": self.account_sid,
                                    "call_sid": self.call_sid,
                                    "reason": "callended",
                                },
                            }
                            await ws.send_str(json.dumps(stop_msg))
                            stop_sent = True
                            await asyncio.sleep(0.5)
                            break

                        try:
                            msg = await asyncio.wait_for(ws.receive(), timeout=1.0)
                        except asyncio.TimeoutError:
                            continue

                        if msg.type == aiohttp.WSMsgType.TEXT:
                            data = json.loads(msg.data)
                            event = data.get("event")

                            if event == "media":
                                payload_b64 = data.get("media", {}).get("payload", "")
                                pcm_chunk = base64.b64decode(payload_b64)
                                chunk_len = len(pcm_chunk)
                                self.bytes_received += chunk_len
                                self.chunks_received += 1
                                self.received_chunk_sizes.append(chunk_len)
                                self.received_pcm.extend(pcm_chunk)

                                if not self.greeting_received:
                                    self.greeting_received = True

                                if self.time_last_caller_chunk_sent is not None and self.time_first_agent_chunk_after_caller is None:
                                    self.time_first_agent_chunk_after_caller = time.time()
                                    self.turnaround_delay_sec = self.time_first_agent_chunk_after_caller - self.time_last_caller_chunk_sent
                                    logger.info("[Simulator] Turnaround delay measured: %.3fs", self.turnaround_delay_sec)

                                # Validation: multiple of 320
                                if chunk_len % 320 != 0:
                                    err = f"Chunk length {chunk_len} is not a multiple of 320 bytes"
                                    logger.error("[Simulator] %s", err)
                                    self.chunk_size_errors.append(err)

                                if chunk_len > 100000:
                                    err = f"Chunk length {chunk_len} exceeds 100,000 bytes maximum"
                                    logger.error("[Simulator] %s", err)
                                    self.chunk_size_errors.append(err)

                            elif event == "mark":
                                mark_info = data.get("mark", {})
                                mark_name = mark_info.get("name", "")
                                self.marks_received.append(mark_name)
                                t_mark_rx = time.time()
                                self.mark_send_times[mark_name] = t_mark_rx

                                logger.info("[Simulator] Received mark event: %s. Echoing back.", mark_name)
                                # Echo mark back after simulating playback delay
                                echo_mark_msg = {
                                    "event": "mark",
                                    "sequence_number": str(len(self.marks_echoed) + 1),
                                    "stream_sid": self.stream_sid,
                                    "mark": {"name": mark_name},
                                }
                                await ws.send_str(json.dumps(echo_mark_msg))
                                self.marks_echoed.append(mark_name)

                            elif event == "clear":
                                logger.info("[Simulator] Received clear event from agent (barge-in confirmed).")
                                self.clear_events_received += 1

                        elif msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSE):
                            logger.info("[Simulator] Server closed connection (code=%s).", ws.close_code)
                            break
                        elif msg.type == aiohttp.WSMsgType.ERROR:
                            logger.error("[Simulator] Connection error: %s", ws.exception())
                            break

                    send_task.cancel()
                    if not ws.closed:
                        await ws.close()

            except Exception as e:
                logger.error("[Simulator] Run failed with exception: %s", e)
                return False

        # Write output WAV file
        if self.received_pcm:
            with wave.open(self.out_file, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(8000)
                wf.writeframes(self.received_pcm)
            logger.info("[Simulator] Saved output audio to %s (%d bytes)", self.out_file, len(self.received_pcm))

        return self.print_summary()

    def print_summary(self) -> bool:
        """Prints the simulator verification report and returns pass/fail."""
        print("\n" + "=" * 60)
        print("           EXOTEL VOICEBOT SIMULATOR SUMMARY REPORT           ")
        print(f"Greeting Received:     {'YES' if self.greeting_received else 'NO'}")
        print(f"Bytes Sent:            {self.bytes_sent} bytes ({self.chunks_sent} chunks)")
        print(f"Bytes Received:        {self.bytes_received} bytes ({self.chunks_received} chunks)")

        min_chunk = min(self.received_chunk_sizes) if self.received_chunk_sizes else 0
        max_chunk = max(self.received_chunk_sizes) if self.received_chunk_sizes else 0
        avg_chunk = (
            sum(self.received_chunk_sizes) / len(self.received_chunk_sizes)
            if self.received_chunk_sizes
            else 0
        )
        print(f"Min Chunk Size:        {min_chunk} bytes")
        print(f"Max Chunk Size:        {max_chunk} bytes")
        print(f"Avg Chunk Size:        {avg_chunk:.1f} bytes")

        # Chunk validation: every chunk must be a multiple of 320 and <= 100,000 bytes
        chunk_valid = len(self.chunk_size_errors) == 0 and self.chunks_received > 0
        print(f"Chunk Sizes Valid:     {'YES (All multiple of 320)' if chunk_valid else 'NO'}")
        if self.chunk_size_errors:
            for err in self.chunk_size_errors[:3]:
                print(f"  - Error: {err}")

        print(f"Marks Received:        {len(self.marks_received)}")
        print(f"Marks Echoed:          {len(self.marks_echoed)}")

        if self.turnaround_delay_sec is not None:
            print(f"Turnaround Delay:      {self.turnaround_delay_sec:.3f} s")

        if self.barge_in:
            print("Barge-in Tested:       YES")
            print(f"Clear Events Received: {self.clear_events_received}")

        # Final decision
        success = chunk_valid and self.bytes_received > 0
        if self.barge_in and self.clear_events_received == 0:
            success = False

        print("-" * 60)
        print(f"OVERALL RESULT:        {'PASS' if success else 'FAIL'}")
        print("=" * 60 + "\n")
        return success


def main() -> None:
    parser = argparse.ArgumentParser(description="Exotel Voicebot WebSocket Simulator")
    parser.add_argument("--url", default="ws://127.0.0.1:8765/exotel/stream", help="WebSocket URL")
    parser.add_argument("--wav", default=None, help="Input WAV file path")
    parser.add_argument("--out", default="out.wav", help="Output WAV file path")
    parser.add_argument("--barge-in", action="store_true", help="Trigger barge-in test")
    parser.add_argument("--duration", type=float, default=6.0, help="Total test duration in seconds")
    parser.add_argument("--auth", default=None, help="Basic auth credentials (key:token)")
    parser.add_argument("--call-sid", default=None, help="Custom call sid")
    parser.add_argument("--from-phone", default="+919999999999", help="Caller phone")
    parser.add_argument("--to-phone", default="+918000000000", help="ExoPhone")

    args = parser.parse_args()

    sim = ExotelSimulator(
        url=args.url,
        wav_file=args.wav,
        out_file=args.out,
        barge_in=args.barge_in,
        duration=args.duration,
        auth=args.auth,
        call_sid=args.call_sid,
        from_phone=args.from_phone,
        to_phone=args.to_phone,
    )

    passed = asyncio.run(sim.run())
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
