"""Carrier WebSocket protocol behind one interface (R2).

The session and the agent work with 8 kHz PCM16 and a small set of events; the protocol converts the
carrier's JSON messages and audio to and from that:

- VobizProtocol: Vobiz bidirectional <Stream> (playAudio / checkpoint / clearAudio / stop out,
  start / media / playedStream / clearedAudio in), docs/telephony/vobiz-stream.md. Streams are authenticated by a
  per-call token carried in the stream URL query and the extraHeaders attribute."""

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional
from urllib.parse import urlsplit, urlunsplit

try:
    from agent.call_stream.audio_io import CHUNK_MULTIPLE, DEFAULT_CHUNK_BYTES, MIN_CHUNK_BYTES
    from agent.call_stream.g711 import pcm16_to_ulaw, ulaw_to_pcm16
except ImportError:
    from call_stream.audio_io import CHUNK_MULTIPLE, DEFAULT_CHUNK_BYTES, MIN_CHUNK_BYTES
    from call_stream.g711 import pcm16_to_ulaw, ulaw_to_pcm16

logger = logging.getLogger("voice_agent.call_stream.protocols")

@dataclass
class StreamEvent:
    """One carrier message in internal form."""

    kind: str  # connected | start | media | mark | dtmf | stop | cleared | unknown
    start: dict[str, Any] = field(default_factory=dict)  # normalized start dict for session.handle_start
    pcm: bytes = b""
    mark_name: str = ""
    digit: str = ""
    stop: dict[str, Any] = field(default_factory=dict)


class StreamProtocol:
    name = "base"
    # Outgoing audio chunking (PCM16 bytes): chunk size, minimum (padding target) and multiple.
    chunk_bytes: Optional[int] = None
    min_chunk_bytes = MIN_CHUNK_BYTES
    chunk_multiple = CHUNK_MULTIPLE
    # Playback-confirmation timeout counted from the expected end of playback instead of from the mark
    # send (Vobiz: a checkpoint ack is conditional, R4.3).
    mark_timeout_after_playback = False

    def parse(self, data: dict[str, Any]) -> StreamEvent:  # pragma: no cover - interface
        raise NotImplementedError

    def verify_start(self, event: StreamEvent) -> bool:
        return True

    def stop_message(self, stream_sid: str) -> Optional[str]:
        """Message sent before the server closes the stream itself (None: just close)."""
        return None

    def media_message(self, stream_sid: str, pcm: bytes) -> str:  # pragma: no cover - interface
        raise NotImplementedError

    def mark_message(self, stream_sid: str, name: str) -> str:  # pragma: no cover - interface
        raise NotImplementedError

    def clear_message(self, stream_sid: str) -> str:  # pragma: no cover - interface
        raise NotImplementedError

    def pad_chunk(self, chunk: bytes) -> bytes:
        rem = len(chunk) % self.chunk_multiple
        if rem:
            chunk += b"\x00" * (self.chunk_multiple - rem)
        if len(chunk) < self.min_chunk_bytes:
            chunk += b"\x00" * (self.min_chunk_bytes - len(chunk))
        return chunk

    @property
    def apology_chunk_bytes(self) -> int:
        return self.chunk_bytes or DEFAULT_CHUNK_BYTES


VOBIZ_FRAME_PCM_BYTES = 320  # 20 ms at 8 kHz PCM16 = 160 mu-law bytes (docs: 20-60 ms chunks recommended)
# Agent audio goes out in 60 ms playAudio chunks by default (STREAM_CHUNK_MS, 20-60): a third of the messages
# of 20 ms frames, so tunnel and network jitter starves the carrier's playback less often.
DEFAULT_VOBIZ_CHUNK_MS = 60


def vobiz_chunk_bytes() -> int:
    """PCM16 bytes per outgoing playAudio chunk: STREAM_CHUNK_MS rounded to 20 ms and kept within 20-60 ms."""
    try:
        ms = int(os.environ.get("STREAM_CHUNK_MS") or DEFAULT_VOBIZ_CHUNK_MS)
    except ValueError:
        ms = DEFAULT_VOBIZ_CHUNK_MS
    frames = max(1, min(3, round(ms / 20)))
    return frames * VOBIZ_FRAME_PCM_BYTES
VOBIZ_CONTENT_TYPE = "audio/x-mulaw"
VOBIZ_SAMPLE_RATE = 8000
_UUID_HEX = re.compile(r"^[0-9a-fA-F]{32}$")


def vobiz_stream_token(auth_token: str, key: str, direction: str) -> str:
    """Per-call stream token: hex HMAC-SHA256(auth token, 'vobiz-stream|<direction>|<key>'), 32 chars.

    key = our call id (outbound) or the Vobiz CallUUID (inbound). Hex only, because the <Stream>
    extraHeaders attribute allows [A-Za-z0-9]. Must match api/src/telephony/vobizAuth.ts.
    """
    mac = hmac.new(auth_token.encode("utf-8"), f"vobiz-stream|{direction}|{key}".encode("utf-8"), hashlib.sha256)
    return mac.hexdigest()[:32]


def vobiz_token_valid(auth_token: str, key: str, direction: str, provided: str) -> bool:
    if not auth_token or not key or not provided or direction not in ("outbound", "inbound"):
        return False
    return hmac.compare_digest(provided, vobiz_stream_token(auth_token, key, direction))


def compact_to_uuid(value: str) -> str:
    """'0123...cdef' (32 hex, as carried in extraHeaders) -> canonical UUID; other values unchanged."""
    v = (value or "").strip()
    if _UUID_HEX.match(v):
        v = v.lower()
        return f"{v[:8]}-{v[8:12]}-{v[12:16]}-{v[16:20]}-{v[20:]}"
    return v


def digits_to_e164(value: str) -> str:
    digits = "".join(c for c in (value or "") if c.isdigit())
    return f"+{digits}" if digits else ""


def parse_vobiz_extra_headers(raw: Any) -> dict[str, str]:
    """start.extra_headers is a JSON string in the docs ("{}"); a dict or 'k=v,k2=v2' is also accepted."""
    if isinstance(raw, dict):
        return {str(k): str(v) for k, v in raw.items()}
    if not isinstance(raw, str) or not raw.strip():
        return {}
    text = raw.strip()
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return {str(k): str(v) for k, v in obj.items()}
    except (json.JSONDecodeError, ValueError):
        pass
    out: dict[str, str] = {}
    for part in re.split(r"[,;&]", text):
        if "=" in part:
            k, v = part.split("=", 1)
            if k.strip():
                out[k.strip()] = v.strip()
    return out


def vobiz_base_url(url: str) -> str:
    """Callback URL with the query string removed (what Vobiz signs)."""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def vobiz_signature_check(url: str, headers: Mapping[str, str], auth_token: str) -> Optional[bool]:
    """X-Vobiz-Signature-V3 / -V2 (docs/telephony/vobiz-stream.md section 6): base64 HMAC-SHA256(auth token,
    baseURL + "." + nonce) for V3 and baseURL + nonce for V2. None when no V2/V3 header is present,
    else True when a present signature matches."""
    base = vobiz_base_url(url)
    present = False
    for header, sep in (("X-Vobiz-Signature-V3", "."), ("X-Vobiz-Signature-V2", "")):
        sig = headers.get(header, "")
        if not sig:
            continue
        present = True
        nonce = headers.get(f"{header}-Nonce", "")
        if not auth_token or not nonce:
            continue
        mac = hmac.new(auth_token.encode("utf-8"), f"{base}{sep}{nonce}".encode("utf-8"), hashlib.sha256)
        if hmac.compare_digest(base64.b64encode(mac.digest()).decode("ascii"), sig):
            return True
    return False if present else None


class NonceCache:
    """Seen signature nonces for a short window: a replayed signed request is ignored (docs advise 5 min)."""

    def __init__(self, ttl_seconds: float = 300.0) -> None:
        self.ttl = ttl_seconds
        self._seen: dict[str, float] = {}

    def seen_before(self, nonce: str) -> bool:
        if not nonce:
            return False
        now = time.monotonic()
        for k in [k for k, exp in self._seen.items() if exp < now]:
            self._seen.pop(k, None)
        if nonce in self._seen:
            return True
        self._seen[nonce] = now + self.ttl
        return False


class VobizProtocol(StreamProtocol):
    """Vobiz bidirectional <Stream> (docs/telephony/vobiz-stream.md). Inbound mu-law/8000 requested in the
    <Stream contentType>; agent audio is sent as playAudio mu-law/8000 in 60 ms chunks (STREAM_CHUNK_MS)."""

    name = "vobiz"
    chunk_bytes = VOBIZ_FRAME_PCM_BYTES  # replaced per call by vobiz_chunk_bytes() in __init__
    min_chunk_bytes = VOBIZ_FRAME_PCM_BYTES
    chunk_multiple = VOBIZ_FRAME_PCM_BYTES
    mark_timeout_after_playback = True

    def __init__(self, query: Optional[Mapping[str, str]] = None, auth_token: Optional[str] = None) -> None:
        self._query = {str(k): str(v) for k, v in (query or {}).items()}
        self._auth_token = auth_token
        self.chunk_bytes = vobiz_chunk_bytes()
        self._encoding = VOBIZ_CONTENT_TYPE
        self._sample_rate = VOBIZ_SAMPLE_RATE
        self._warned_format = False

    @property
    def auth_token(self) -> str:
        return self._auth_token if self._auth_token is not None else os.environ.get("VOBIZ_AUTH_TOKEN", "")

    def parse(self, data: dict[str, Any]) -> StreamEvent:
        event = data.get("event")
        if event == "start":
            start = data.get("start") or {}
            params = dict(self._query)
            params.update(parse_vobiz_extra_headers(data.get("extra_headers")))
            direction = (params.get("dir") or params.get("direction") or "").lower()
            custom: dict[str, str] = {
                "direction": direction,
                "from": digits_to_e164(params.get("from", "")),
                "to": digits_to_e164(params.get("to", "")),
                "token": params.get("token", ""),
            }
            if direction == "outbound" and params.get("callid"):
                custom["call_id"] = compact_to_uuid(params["callid"])
            media_format = start.get("mediaFormat") or {}
            self._encoding = str(media_format.get("encoding") or VOBIZ_CONTENT_TYPE)
            self._sample_rate = int(media_format.get("sampleRate") or VOBIZ_SAMPLE_RATE)
            # The docs nest callId/streamId in start; the official example reads them at the top level.
            return StreamEvent(
                "start",
                start={
                    "stream_sid": start.get("streamId") or data.get("streamId") or "",
                    "call_sid": start.get("callId") or data.get("callId") or "",
                    "account_sid": str(start.get("accountId") or ""),
                    "from": custom["from"],
                    "to": custom["to"],
                    "custom_parameters": custom,
                    "media_format": {"encoding": self._encoding, "sample_rate": str(self._sample_rate)},
                },
            )
        if event == "media":
            payload_b64 = (data.get("media") or {}).get("payload", "")
            if not payload_b64:
                return StreamEvent("media")
            try:
                raw = base64.b64decode(payload_b64)
            except Exception as e:
                logger.warning("[VobizProtocol] Failed to decode media payload: %s", e)
                return StreamEvent("media")
            if "mulaw" in self._encoding:
                return StreamEvent("media", pcm=ulaw_to_pcm16(raw))
            if "l16" in self._encoding and self._sample_rate == 8000:
                # L16 byte order is not stated by the Vobiz docs (UNVERIFIED); little-endian assumed.
                return StreamEvent("media", pcm=raw)
            if not self._warned_format:
                self._warned_format = True
                logger.warning(
                    "[VobizProtocol] Unsupported inbound format %s/%d; caller audio dropped",
                    self._encoding,
                    self._sample_rate,
                )
            return StreamEvent("media")
        if event == "playedStream":
            return StreamEvent("mark", mark_name=str(data.get("name") or ""))
        if event == "clearedAudio":
            return StreamEvent("cleared")
        return StreamEvent("unknown")

    def verify_start(self, event: StreamEvent) -> bool:
        """Checks the per-call token and removes it from the parameters passed on."""
        params = event.start.get("custom_parameters") or {}
        provided = params.pop("token", "")
        direction = params.get("direction", "")
        key = params.get("call_id", "") if direction == "outbound" else event.start.get("call_sid", "")
        return vobiz_token_valid(self.auth_token, key, direction, provided)

    def media_message(self, stream_sid: str, pcm: bytes) -> str:
        payload = base64.b64encode(pcm16_to_ulaw(pcm)).decode("ascii")
        return json.dumps(
            {
                "event": "playAudio",
                "streamId": stream_sid,
                "media": {"contentType": VOBIZ_CONTENT_TYPE, "sampleRate": VOBIZ_SAMPLE_RATE, "payload": payload},
            }
        )

    def mark_message(self, stream_sid: str, name: str) -> str:
        return json.dumps({"event": "checkpoint", "streamId": stream_sid, "name": name})

    def clear_message(self, stream_sid: str) -> str:
        return json.dumps({"event": "clearAudio", "streamId": stream_sid})

    def stop_message(self, stream_sid: str) -> Optional[str]:
        # Server-initiated stop: the stream ends and, with no XML after <Stream>, Vobiz hangs up (4010).
        return json.dumps({"event": "stop", "streamId": stream_sid}) if stream_sid else None
