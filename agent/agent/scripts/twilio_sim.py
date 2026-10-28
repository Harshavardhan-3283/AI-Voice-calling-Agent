#!/usr/bin/env python3
"""Twilio Media Streams WebSocket Simulator (Prompt 24 R9.1).

Simulates Twilio Media Streams behavior for local testing and CI:
- Connects to /twilio/stream
- Exchanges connected, start (with per-call secret in customParameters), media, mark, clear, stop
- Validates that agent audio is sent as 20 ms mu-law frames (exactly 160 bytes per frame)
- Verifies greeting received, mark echo, clear event on barge-in, and caller turn latency.
"""

from __future__ import annotations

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
logger = logging.getLogger("twilio_sim")

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)
AGENT_DIR = os.path.join(ROOT_DIR, "agent")
if AGENT_DIR not in sys.path:
    sys.path.insert(0, AGENT_DIR)

try:
    from agent.exotel_stream.g711 import pcm16_to_ulaw, ulaw_to_pcm16
    from agent.exotel_stream.protocols import twilio_stream_secret
except ImportError:
    from exotel_stream.g711 import pcm16_to_ulaw, ulaw_to_pcm16
    from exotel_stream.protocols import twilio_stream_secret

TWILIO_FRAME_PCM_BYTES = 320  # 20 ms @ 8 kHz 16-bit mono = 160 mu-law bytes


def generate_synthetic_wav(duration_sec: float = 3.0, sample_rate: int = 8000) -> bytes:
    """Generates synthetic 8 kHz 16-bit mono PCM tone in WAV format."""
    num_samples = int(duration_sec * sample_rate)
    pcm = bytearray()
    freq = 440.0
    for i in range(num_samples):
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


class TwilioSimulator:
    def __init__(
        self,
        url: str = "ws://127.0.0.1:8765/twilio/stream",
        wav_file: Optional[str] = None,
        out_file: str = "out_twilio.wav",
        barge_in: bool = False,
        duration: float = 10.0,
        auth_token: Optional[str] = None,
        call_sid: Optional[str] = None,
        direction: str = "inbound",
        from_phone: str = "+919876543210",
        to_phone: str = "+12055550100",
        secret: Optional[str] = None,
    ) -> None:
        self.url = url
        self.wav_file = wav_file
        self.out_file = out_file
        self.barge_in = barge_in
        self.max_duration = duration
        self.auth_token = auth_token or os.environ.get("TWILIO_AUTH_TOKEN", "test_auth_token")
        self.call_sid = call_sid or f"CA{uuid.uuid4().hex}"
        self.stream_sid = f"MZ{uuid.uuid4().hex}"
        self.account_sid = f"AC{uuid.uuid4().hex[:16]}"
        self.direction = direction
        self.from_phone = from_phone
        self.to_phone = to_phone
        self.secret = secret or twilio_stream_secret(self.auth_token, self.call_sid, direction)

        # Metrics & Validation tracking
        self.bytes_sent = 0
        self.chunks_sent = 0
        self.bytes_received = 0
        self.chunks_received = 0
        self.received_frame_sizes: List[int] = []
        self.frame_size_errors: List[str] = []

        self.marks_received: List[str] = []
        self.marks_echoed: List[str] = []

        self.clear_events_received = 0
        self.received_pcm = bytearray()
        self.barge_in_triggered = False
        self.time_last_caller_chunk_sent: Optional[float] = None
        self.time_first_agent_chunk_after_caller: Optional[float] = None
        self.turnaround_delay_sec: Optional[float] = None
        self.greeting_received: bool = False

    async def run(self) -> bool:
        """Executes the Twilio simulation run."""
        # Load audio or generate
        if self.wav_file and os.path.exists(self.wav_file):
            with wave.open(self.wav_file, "rb") as wf:
                send_pcm = wf.readframes(wf.getnframes())
        else:
            wav_bytes = generate_synthetic_wav(duration_sec=2.5, sample_rate=8000)
            import io

            with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
                send_pcm = wf.readframes(wf.getnframes())

        logger.info("[TwilioSimulator] Connecting to %s with call_sid=%s", self.url, self.call_sid)

        async with aiohttp.ClientSession() as http_session:
            try:
                async with http_session.ws_connect(self.url) as ws:
                    logger.info("[TwilioSimulator] Connected to WebSocket.")

                    # 1. Send connected event
                    await ws.send_str(
                        json.dumps({"event": "connected", "protocol": "Call", "version": "1.0.0"})
                    )

                    # 2. Send start event
                    custom_params = {
                        "direction": self.direction,
                        "from": self.from_phone,
                        "to": self.to_phone,
                        "secret": self.secret,
                    }
                    if self.direction == "outbound":
                        custom_params["call_id"] = self.call_sid

                    start_msg = {
                        "event": "start",
                        "sequenceNumber": "1",
                        "streamSid": self.stream_sid,
                        "start": {
                            "streamSid": self.stream_sid,
                            "accountSid": self.account_sid,
                            "callSid": self.call_sid,
                            "tracks": ["inbound"],
                            "customParameters": custom_params,
                            "mediaFormat": {
                                "encoding": "audio/x-mulaw",
                                "sampleRate": 8000,
                                "channels": 1,
                            },
                        },
                    }
                    await ws.send_str(json.dumps(start_msg))

                    t_start = time.time()
                    stop_sent = False

                    async def _send_audio_task() -> None:
                        nonlocal stop_sent
                        chunk_pcm_bytes = TWILIO_FRAME_PCM_BYTES  # 320 PCM bytes = 160 mu-law bytes (20 ms)
                        offset = 0

                        if self.barge_in:
                            # Wait until agent has started speaking (at least 640 mu-law bytes / 80ms)
                            while self.bytes_received < 640 and not ws.closed and not stop_sent:
                                await asyncio.sleep(0.02)
                            logger.info("[TwilioSimulator] Triggering barge-in: sending caller speech while agent speaks.")
                            self.barge_in_triggered = True
                        else:
                            # Wait for greeting to finish before sending caller query
                            t_wait_start = time.time()
                            while (not self.marks_received) and (not ws.closed) and (not stop_sent):
                                if time.time() - t_wait_start > 15.0:
                                    break
                                await asyncio.sleep(0.1)
                            await asyncio.sleep(0.3)

                        while offset < len(send_pcm) and not ws.closed and not stop_sent:
                            chunk = send_pcm[offset : offset + chunk_pcm_bytes]
                            offset += len(chunk)
                            if len(chunk) < chunk_pcm_bytes:
                                chunk += b"\x00" * (chunk_pcm_bytes - len(chunk))
                            ulaw_chunk = pcm16_to_ulaw(chunk)
                            b64_payload = base64.b64encode(ulaw_chunk).decode("ascii")

                            media_msg = {
                                "event": "media",
                                "sequenceNumber": str(self.chunks_sent + 1),
                                "streamSid": self.stream_sid,
                                "media": {
                                    "track": "inbound",
                                    "chunk": str(self.chunks_sent + 1),
                                    "timestamp": str(int((time.time() - t_start) * 1000)),
                                    "payload": b64_payload,
                                },
                            }
                            await ws.send_str(json.dumps(media_msg))
                            self.bytes_sent += len(ulaw_chunk)
                            self.chunks_sent += 1

                            # Pace at 20 ms
                            await asyncio.sleep(0.02)

                        self.time_last_caller_chunk_sent = time.time()
                        logger.info(
                            "[TwilioSimulator] Finished sending caller audio (%d frames). Streaming silence and waiting for response.",
                            self.chunks_sent,
                        )

                        # Stream silence frames so STT endpointing detects speech end
                        silence_pcm = b"\x00" * chunk_pcm_bytes
                        silence_ulaw = pcm16_to_ulaw(silence_pcm)
                        silence_b64 = base64.b64encode(silence_ulaw).decode("ascii")
                        while not ws.closed and not stop_sent:
                            media_msg = {
                                "event": "media",
                                "sequenceNumber": str(self.chunks_sent + 1),
                                "streamSid": self.stream_sid,
                                "media": {
                                    "track": "inbound",
                                    "chunk": str(self.chunks_sent + 1),
                                    "timestamp": str(int((time.time() - t_start) * 1000)),
                                    "payload": silence_b64,
                                },
                            }
                            await ws.send_str(json.dumps(media_msg))
                            self.bytes_sent += len(silence_ulaw)
                            self.chunks_sent += 1
                            await asyncio.sleep(0.02)

                    send_task = asyncio.create_task(_send_audio_task())

                    try:
                        async for msg in ws:
                            if msg.type == aiohttp.WSMsgType.TEXT:
                                try:
                                    data = json.loads(msg.data)
                                except Exception:
                                    continue
                                event = data.get("event")

                                if event == "media":
                                    payload_b64 = (data.get("media") or {}).get("payload", "")
                                    if payload_b64:
                                        ulaw_bytes = base64.b64decode(payload_b64)
                                        frame_len = len(ulaw_bytes)
                                        self.received_frame_sizes.append(frame_len)
                                        self.bytes_received += frame_len
                                        self.chunks_received += 1

                                        # R4.3 / R9.1 Frame validation: MUST be exactly 160 mu-law bytes (20 ms)
                                        if frame_len != 160:
                                            self.frame_size_errors.append(
                                                f"Frame had {frame_len} mu-law bytes (expected 160)"
                                            )

                                        pcm_data = ulaw_to_pcm16(ulaw_bytes)
                                        self.received_pcm.extend(pcm_data)

                                        if not self.greeting_received:
                                            self.greeting_received = True
                                            logger.info("[TwilioSimulator] First agent audio frame received.")

                                        # Turnaround latency
                                        if (
                                            self.time_last_caller_chunk_sent is not None
                                            and self.time_first_agent_chunk_after_caller is None
                                        ):
                                            self.time_first_agent_chunk_after_caller = time.time()
                                            self.turnaround_delay_sec = (
                                                self.time_first_agent_chunk_after_caller
                                                - self.time_last_caller_chunk_sent
                                            )
                                            logger.info(
                                                "[TwilioSimulator] Caller turn turnaround delay: %.3f s",
                                                self.turnaround_delay_sec,
                                            )

                                elif event == "mark":
                                    mark_name = (data.get("mark") or {}).get("name", "")
                                    self.marks_received.append(mark_name)
                                    logger.info("[TwilioSimulator] Mark received: %s. Echoing back.", mark_name)
                                    # Twilio echoes marks back
                                    await ws.send_str(
                                        json.dumps(
                                            {
                                                "event": "mark",
                                                "streamSid": self.stream_sid,
                                                "mark": {"name": mark_name},
                                            }
                                        )
                                    )
                                    self.marks_echoed.append(mark_name)

                                elif event == "clear":
                                    self.clear_events_received += 1
                                    logger.info("[TwilioSimulator] Clear event received (barge-in confirmed).")
                                    if self.barge_in:
                                        # Stop simulation shortly after barge-in clear
                                        await asyncio.sleep(0.5)
                                        break

                            elif msg.type in (
                                aiohttp.WSMsgType.CLOSED,
                                aiohttp.WSMsgType.ERROR,
                            ):
                                logger.info("[TwilioSimulator] WebSocket closed by server.")
                                break

                            # Duration timeout check
                            if time.time() - t_start > self.max_duration:
                                logger.info("[TwilioSimulator] Reached max test duration (%.1fs). Ending.", self.max_duration)
                                break

                    finally:
                        stop_sent = True
                        send_task.cancel()
                        try:
                            await send_task
                        except asyncio.CancelledError:
                            pass

                        if not ws.closed:
                            stop_msg = {
                                "event": "stop",
                                "streamSid": self.stream_sid,
                                "stop": {
                                    "callSid": self.call_sid,
                                    "accountSid": self.account_sid,
                                },
                            }
                            await ws.send_str(json.dumps(stop_msg))
                            await ws.close()

            except Exception as e:
                logger.error("[TwilioSimulator] Error: %s", e)
                return False

        # Save received audio
        if self.received_pcm and self.out_file:
            try:
                with wave.open(self.out_file, "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(8000)
                    wf.writeframes(bytes(self.received_pcm))
                logger.info("[TwilioSimulator] Saved received agent audio to %s", self.out_file)
            except Exception as e:
                logger.warning("[TwilioSimulator] Could not write output WAV: %s", e)

        return self.print_summary()

    def print_summary(self) -> bool:
        """Prints the simulator verification report and returns pass/fail."""
        print("\n" + "=" * 60)
        print("           TWILIO MEDIA STREAMS SIMULATOR SUMMARY REPORT           ")
        print(f"Greeting Received:     {'YES' if self.greeting_received else 'NO'}")
        print(f"Bytes Sent:            {self.bytes_sent} mu-law bytes ({self.chunks_sent} frames)")
        print(f"Bytes Received:        {self.bytes_received} mu-law bytes ({self.chunks_received} frames)")

        min_frame = min(self.received_frame_sizes) if self.received_frame_sizes else 0
        max_frame = max(self.received_frame_sizes) if self.received_frame_sizes else 0
        avg_frame = (
            sum(self.received_frame_sizes) / len(self.received_frame_sizes)
            if self.received_frame_sizes
            else 0
        )
        print(f"Min Frame Size:        {min_frame} bytes")
        print(f"Max Frame Size:        {max_frame} bytes")
        print(f"Avg Frame Size:        {avg_frame:.1f} bytes")

        frame_valid = len(self.frame_size_errors) == 0 and self.chunks_received > 0 and min_frame == 160 and max_frame == 160
        print(f"Frame Sizes Valid:     {'YES (All exactly 160 bytes / 20ms)' if frame_valid else 'NO'}")
        if self.frame_size_errors:
            for err in self.frame_size_errors[:3]:
                print(f"  - Error: {err}")

        print(f"Marks Received:        {len(self.marks_received)}")
        print(f"Marks Echoed:          {len(self.marks_echoed)}")

        if self.turnaround_delay_sec is not None:
            print(f"Turnaround Delay:      {self.turnaround_delay_sec:.3f} s")

        if self.barge_in:
            print("Barge-in Tested:       YES")
            print(f"Clear Events Received: {self.clear_events_received}")

        # Final decision
        success = self.greeting_received and frame_valid and self.bytes_received > 0
        if self.barge_in and self.clear_events_received == 0:
            success = False

        print("-" * 60)
        print(f"OVERALL RESULT:        {'PASS' if success else 'FAIL'}")
        print("=" * 60 + "\n")
        return success


def main() -> None:
    parser = argparse.ArgumentParser(description="Twilio Media Streams WebSocket Simulator")
    parser.add_argument("--url", default="ws://127.0.0.1:8765/twilio/stream", help="WebSocket URL")
    parser.add_argument("--wav", default=None, help="Input WAV file path")
    parser.add_argument("--out", default="out_twilio.wav", help="Output WAV file path")
    parser.add_argument("--barge-in", action="store_true", help="Trigger barge-in test")
    parser.add_argument("--duration", type=float, default=6.0, help="Total test duration in seconds")
    parser.add_argument("--auth-token", default=None, help="Twilio Auth Token")
    parser.add_argument("--call-sid", default=None, help="Custom call sid")
    parser.add_argument("--direction", default="inbound", help="inbound | outbound")
    parser.add_argument("--from-phone", default="+919876543210", help="Caller phone")
    parser.add_argument("--to-phone", default="+12055550100", help="Twilio phone")
    parser.add_argument("--secret", default=None, help="Custom stream secret")

    args = parser.parse_args()

    sim = TwilioSimulator(
        url=args.url,
        wav_file=args.wav,
        out_file=args.out,
        barge_in=args.barge_in,
        duration=args.duration,
        auth_token=args.auth_token,
        call_sid=args.call_sid,
        direction=args.direction,
        from_phone=args.from_phone,
        to_phone=args.to_phone,
        secret=args.secret,
    )

    passed = asyncio.run(sim.run())
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
