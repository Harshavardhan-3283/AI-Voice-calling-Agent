"""Live transcript for the stream session.

Completed turns are put on a bounded queue (non-blocking for the audio loop) and written to the API
by one background task. When the queue is full the oldest turn is dropped with a WARN. A failed write
logs a WARN with the call id and never ends the call. Turn text is never logged.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from typing import Any, Optional

logger = logging.getLogger("voice_agent.exotel_stream.transcript")

MAX_QUEUE = 200
BATCH_SIZE = 20


class TranscriptWriter:
    def __init__(
        self,
        call_id: str,
        api_client: Any,
        t0_wall: Optional[float] = None,
        max_queue: int = MAX_QUEUE,
        batch_size: int = BATCH_SIZE,
    ) -> None:
        self.call_id = call_id
        self.api_client = api_client
        self.t0_wall = t0_wall if t0_wall is not None else time.time()
        self.max_queue = max_queue
        self.batch_size = batch_size
        self._queue: deque[dict[str, Any]] = deque()
        self._seq = 0
        self._wake = asyncio.Event()
        self._closing = False
        self.dropped = 0
        self.failed_writes = 0
        self._task = asyncio.create_task(self._run(), name=f"transcript_writer_{call_id}")

    def _ms(self, wall: Optional[float]) -> Optional[int]:
        if wall is None:
            return None
        return max(0, int((wall - self.t0_wall) * 1000))

    def add_turn(
        self,
        speaker: str,
        text: str,
        started_at: Optional[float] = None,
        ended_at: Optional[float] = None,
        interrupted: bool = False,
    ) -> None:
        """Queues one completed turn (wall-clock times). Never blocks, never raises."""
        text = (text or "").strip()
        if not text or self._closing:
            return
        self._seq += 1
        turn = {
            "seq": self._seq,
            "speaker": speaker,
            "text": text,
            "started_ms": self._ms(started_at),
            "ended_ms": self._ms(ended_at if ended_at is not None else time.time()),
            "interrupted": bool(interrupted),
        }
        if len(self._queue) >= self.max_queue:
            self._queue.popleft()
            self.dropped += 1
            logger.warning("[Transcript] call=%s writer queue full: dropped the oldest turn", self.call_id)
        self._queue.append(turn)
        self._wake.set()

    async def _run(self) -> None:
        while True:
            await self._wake.wait()
            self._wake.clear()
            while self._queue:
                batch = [self._queue.popleft() for _ in range(min(self.batch_size, len(self._queue)))]
                ok = False
                try:
                    ok = bool(await self.api_client.save_transcript_turns(self.call_id, batch))
                except asyncio.CancelledError:
                    raise
                except Exception as e:  # noqa: BLE001
                    logger.warning("[Transcript] call=%s write error: %s", self.call_id, type(e).__name__)
                if not ok:
                    self.failed_writes += 1
                    logger.warning("[Transcript] call=%s failed to write %d turn(s)", self.call_id, len(batch))
            if self._closing:
                return

    async def aclose(self, timeout: float = 3.0) -> None:
        """Writes what is queued (bounded by timeout) and stops the writer."""
        self._closing = True
        self._wake.set()
        try:
            await asyncio.wait_for(asyncio.shield(self._task), timeout=timeout)
        except asyncio.TimeoutError:
            logger.warning("[Transcript] call=%s flush timed out; %d turn(s) not written", self.call_id, len(self._queue))
            self._task.cancel()
        except Exception:  # noqa: BLE001
            pass
