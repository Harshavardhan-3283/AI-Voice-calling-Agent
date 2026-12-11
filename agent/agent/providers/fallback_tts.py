"""Speak with Cartesia, and with Sarvam when Cartesia returns no audio.

Cartesia's streaming socket hides a billing failure (HTTP 402) and LiveKit then
reports "no audio frames were pushed". The caller hears silence. Sarvam still
synthesizes Telugu speech, so that audio is what goes to the caller.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import replace
from typing import Any, AsyncIterator, Optional

from livekit.agents import tts
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS, APIConnectOptions

logger = logging.getLogger(__name__)

# Once Cartesia has returned no audio, later turns in this process speak with Sarvam
# immediately instead of waiting on the same empty synthesis.
_cartesia_silent = False


def cartesia_marked_silent() -> bool:
    return _cartesia_silent


def mark_cartesia_silent(silent: bool = True) -> None:
    global _cartesia_silent
    _cartesia_silent = silent


def _is_silent_failure(exc: BaseException) -> bool:
    text = str(exc).lower()
    status = getattr(exc, "status_code", None)
    return (
        status == 402
        or "payment required" in text
        or "no audio frames were pushed" in text
        or "402" in text
    )


class _FallbackStream:
    """Forwards a LiveKit TTS stream and replays the text through Sarvam if Cartesia is silent."""

    def __init__(self, owner: "CartesiaWithSarvamFallback", conn_options: APIConnectOptions) -> None:
        self._owner = owner
        self._conn_options = conn_options
        self._events: list[tuple[str, Optional[str]]] = []
        self._target: Any = None
        self._switching = False
        self._late: list[tuple[str, Optional[str]]] = []
        self._primary: Any = None
        self._backup: Any = None
        self._queue: asyncio.Queue[Any] = asyncio.Queue()
        self._pump_task: asyncio.Task[None] | None = None
        self._closed = False
        self._played = 0

    async def __aenter__(self) -> "_FallbackStream":
        if self._owner.using_backup or cartesia_marked_silent():
            self._owner.using_backup = True
            self._backup = self._owner.backup_tts().stream(conn_options=self._conn_options)
            await self._backup.__aenter__()
            self._target = self._backup
        else:
            fast = self._conn_options
            try:
                fast = replace(self._conn_options, max_retry=min(1, self._conn_options.max_retry))
            except Exception:
                fast = self._conn_options
            self._primary = self._owner.primary.stream(conn_options=fast)
            await self._primary.__aenter__()
            self._target = self._primary
        self._pump_task = asyncio.create_task(self._pump())
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.aclose()

    def __aiter__(self) -> AsyncIterator[Any]:
        return self

    async def __anext__(self) -> Any:
        item = await self._queue.get()
        if item is None:
            raise StopAsyncIteration
        if isinstance(item, BaseException):
            raise item
        return item

    def _send(self, kind: str, value: Optional[str]) -> None:
        self._events.append((kind, value))
        if self._switching:
            self._late.append((kind, value))
            return
        if self._target is None:
            return
        if kind == "text" and value is not None:
            self._target.push_text(value)
        elif kind == "flush":
            self._target.flush()
        elif kind == "end":
            self._target.end_input()

    def push_text(self, token: str) -> None:
        if token:
            self._send("text", token)

    def flush(self) -> None:
        self._send("flush", None)

    def end_input(self) -> None:
        self._send("end", None)

    def _apply(self, stream: Any, kind: str, value: Optional[str]) -> None:
        if kind == "text" and value is not None:
            stream.push_text(value)
        elif kind == "flush":
            stream.flush()
        elif kind == "end":
            stream.end_input()

    async def _pump_stream(self, stream: Any) -> int:
        frames = 0
        async for ev in stream:
            frames += 1
            self._played += 1
            await self._queue.put(ev)
        return frames

    async def _speak_with_sarvam(self) -> None:
        self._owner.using_backup = True
        mark_cartesia_silent(True)
        logger.warning("[TTS] Cartesia returned no audio; speaking this turn with Sarvam so the caller hears the agent")
        self._switching = True
        self._target = None
        self._late = []
        try:
            if self._primary is not None:
                try:
                    await self._primary.aclose()
                except Exception:
                    pass
            self._backup = self._owner.backup_tts().stream(conn_options=self._conn_options)
            await self._backup.__aenter__()
            replayed = len(self._events)
            for kind, value in self._events[:replayed]:
                self._apply(self._backup, kind, value)
            for kind, value in self._late:
                self._apply(self._backup, kind, value)
            self._target = self._backup
            self._switching = False
            frames = await self._pump_stream(self._backup)
            if frames == 0:
                logger.error("[TTS] Sarvam fallback also returned no audio frames")
        except Exception as exc:
            self._switching = False
            await self._queue.put(exc)
        finally:
            self._switching = False

    async def _pump(self) -> None:
        try:
            if self._backup is not None and self._primary is None:
                await self._pump_stream(self._backup)
                return
            frames = 0
            failure: BaseException | None = None
            try:
                frames = await self._pump_stream(self._primary)
            except Exception as exc:
                failure = exc
                if self._played > 0:
                    await self._queue.put(exc)
                    return
            if frames > 0:
                return
            if failure is not None and not _is_silent_failure(failure) and "no audio" not in str(failure).lower():
                # Still fall back: a phone caller needs a voice even when Cartesia fails for another reason,
                # as long as nothing was played yet.
                logger.warning("[TTS] Cartesia synthesis failed before audio (%s)", type(failure).__name__)
            await self._speak_with_sarvam()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            await self._queue.put(exc)
        finally:
            await self._queue.put(None)

    async def aclose(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._pump_task is not None and not self._pump_task.done():
            self._pump_task.cancel()
            try:
                await self._pump_task
            except (asyncio.CancelledError, Exception):
                pass
        for stream in (self._primary, self._backup):
            if stream is None:
                continue
            try:
                await stream.aclose()
            except Exception:
                pass


class _CollectedSpeech:
    def __init__(self, events: list[Any]) -> None:
        self._events = events

    def __aiter__(self) -> AsyncIterator[Any]:
        return self._iterate()

    async def _iterate(self) -> AsyncIterator[Any]:
        for event in self._events:
            yield event

    async def __aenter__(self) -> "_CollectedSpeech":
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        return None


class CartesiaWithSarvamFallback(tts.TTS):
    """Cartesia TTS that plays Sarvam audio when Cartesia pushes no frames."""

    def __init__(self, primary: tts.TTS, backup_factory: Any) -> None:
        super().__init__(
            capabilities=tts.TTSCapabilities(
                streaming=bool(primary.capabilities.streaming),
                aligned_transcript=False,
            ),
            sample_rate=primary.sample_rate,
            num_channels=primary.num_channels,
        )
        self.primary = primary
        self._backup_factory = backup_factory
        self._backup: tts.TTS | None = None
        self.using_backup = cartesia_marked_silent()

    def backup_tts(self) -> tts.TTS:
        if self._backup is None:
            self._backup = self._backup_factory()
        return self._backup

    def _active(self) -> tts.TTS:
        if self.using_backup or cartesia_marked_silent():
            return self.backup_tts()
        return self.primary

    @property
    def _opts(self) -> Any:
        return getattr(self._active(), "_opts", None)

    @_opts.setter
    def _opts(self, value: Any) -> None:
        target = self._active()
        setattr(target, "_opts", value)

    @property
    def provider(self) -> str:
        return getattr(self._active(), "provider", "Cartesia")

    @property
    def model(self) -> str:
        return getattr(self._active(), "model", "unknown")

    def update_options(self, *args: Any, **kwargs: Any) -> Any:
        target = self._active()
        update = getattr(target, "update_options", None)
        if update is None:
            return None
        return update(*args, **kwargs)

    def _set_expressive(self, enabled: bool) -> None:
        super()._set_expressive(enabled)
        for engine in (self.primary, self._backup):
            if engine is not None and hasattr(engine, "_set_expressive"):
                engine._set_expressive(enabled)

    def stream(
        self, *, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS
    ) -> _FallbackStream:
        return _FallbackStream(self, conn_options)

    def synthesize(
        self, text: str, *, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS
    ) -> _SynthesizeCall:
        return _SynthesizeCall(self, text, conn_options)

    async def _synthesize_events(
        self, text: str, conn_options: APIConnectOptions
    ) -> list[Any]:
        events: list[Any] = []
        if not (self.using_backup or cartesia_marked_silent()):
            try:
                async for ev in self.primary.synthesize(text, conn_options=conn_options):
                    events.append(ev)
                if events:
                    return events
            except Exception as exc:
                logger.warning("[TTS] Cartesia chunk synthesis failed (%s)", type(exc).__name__)
                events = []
            mark_cartesia_silent(True)
            self.using_backup = True
        async for ev in self.backup_tts().synthesize(text, conn_options=conn_options):
            events.append(ev)
        return events

    def prewarm(self) -> None:
        prewarm = getattr(self.primary, "prewarm", None)
        if prewarm is not None:
            prewarm()

    async def aclose(self) -> None:
        for engine in (self.primary, self._backup):
            if engine is None:
                continue
            close = getattr(engine, "aclose", None)
            if close is not None:
                await close()


class _SynthesizeCall(_CollectedSpeech):
    """Awaitable async iterator so `async for ev in tts.synthesize(...)` works."""

    def __init__(self, owner: CartesiaWithSarvamFallback, text: str, conn_options: APIConnectOptions) -> None:
        super().__init__([])
        self._owner = owner
        self._text = text
        self._conn_options = conn_options
        self._loaded: list[Any] | None = None

    async def _iterate(self) -> AsyncIterator[Any]:
        if self._loaded is None:
            self._loaded = await self._owner._synthesize_events(self._text, self._conn_options)
        for event in self._loaded:
            yield event


def wrap_cartesia_with_sarvam(
    primary: tts.TTS,
    *,
    voice: Optional[str],
    sample_rate: Optional[int],
    pace: Optional[float],
    temperature: Optional[float],
    language: Optional[str],
    output_audio_codec: Optional[str],
    enable_preprocessing: Optional[bool],
) -> CartesiaWithSarvamFallback:
    def _backup() -> tts.TTS:
        from .cartesia import is_valid_uuid
        from .sarvam import SarvamTTSProvider

        sarvam_voice = voice if voice and not is_valid_uuid(voice) else None
        return SarvamTTSProvider().create_tts(
            voice=sarvam_voice,
            sample_rate=sample_rate or 8000,
            pace=pace,
            temperature=temperature,
            language=language,
            output_audio_codec=output_audio_codec or "linear16",
            enable_preprocessing=enable_preprocessing,
        )

    return CartesiaWithSarvamFallback(primary, _backup)
