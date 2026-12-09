"""Call recording for the stream session: customer on the left channel, agent on the right.

Each channel is written to its own temporary 8 kHz 16-bit mono file, aligned to the call start by
wall-clock time: when a frame arrives behind its position, the channel is padded with silence first.
At the end both files are merged into one stereo WAV (or MP3 when RECORDING_FORMAT=mp3 and ffmpeg is
installed). A recording failure only disables the recording; it never raises into the call.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import time
import wave
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np

logger = logging.getLogger("voice_agent.call_stream.recorder")

SAMPLE_RATE = 8000
BYTES_PER_SECOND = SAMPLE_RATE * 2
CUSTOMER = "customer"
AGENT = "agent"
# Frames that arrive up to this much behind their wall-clock position are written as they are
# (normal network jitter over tunnels/Wi-Fi); beyond it the channel is padded with silence.
PAD_THRESHOLD_MS = 250
REPO_ROOT = Path(__file__).resolve().parents[2]


def recording_enabled() -> bool:
    return os.environ.get("RECORD_CALLS", "false").strip().lower() in ("1", "true", "yes")


def recordings_dir() -> Path:
    """RECORDINGS_DIR (default recordings/); relative paths resolve against the repository root."""
    raw = (os.environ.get("RECORDINGS_DIR") or "recordings").strip() or "recordings"
    path = Path(raw)
    return path if path.is_absolute() else (REPO_ROOT / path).resolve()


def recording_format() -> str:
    """'mp3' only when requested and ffmpeg is installed; otherwise 'wav'."""
    fmt = (os.environ.get("RECORDING_FORMAT") or "wav").strip().lower()
    if fmt == "mp3" and shutil.which("ffmpeg"):
        return "mp3"
    if fmt == "mp3":
        logger.info("[Recorder] RECORDING_FORMAT=mp3 but ffmpeg is not installed; writing wav")
    return "wav"


class CallRecorder:
    """Writes the two channels of one call and merges them at the end."""

    def __init__(
        self,
        name: str,
        directory: Optional[Path] = None,
        fmt: Optional[str] = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.name = name
        self.directory = directory or recordings_dir()
        self.format = fmt or recording_format()
        self._clock = clock
        self._t0 = clock()
        self._pad_threshold = int(PAD_THRESHOLD_MS / 1000 * BYTES_PER_SECOND)
        self._written = {CUSTOMER: 0, AGENT: 0}
        self._paths = {ch: self.directory / f".{name}.{ch}.pcm" for ch in (CUSTOMER, AGENT)}
        self._files: dict[str, Any] = {}
        self.failed = False
        self.closed = False
        self.directory.mkdir(parents=True, exist_ok=True)
        for ch, path in self._paths.items():
            self._files[ch] = open(path, "wb")

    def write(self, channel: str, pcm: bytes) -> None:
        """Appends one frame to a channel at its wall-clock position. Never raises."""
        if self.failed or self.closed or not pcm:
            return
        try:
            # Strip WAV / RIFF header if present
            if pcm.startswith(b"RIFF") and len(pcm) >= 44:
                data_idx = pcm[:100].find(b"data")
                if data_idx != -1 and len(pcm) >= data_idx + 8:
                    pcm = pcm[data_idx + 8 :]
                else:
                    pcm = pcm[44:]
            if len(pcm) % 2 != 0:
                pcm = pcm[: len(pcm) - 1]
            if not pcm:
                return

            expected = int(round((self._clock() - self._t0) * BYTES_PER_SECOND)) & ~1
            behind = expected - self._written[channel]
            f = self._files[channel]
            if behind > self._pad_threshold:
                f.write(b"\x00" * behind)
                self._written[channel] += behind
            f.write(pcm)
            self._written[channel] += len(pcm)
        except Exception as e:  # noqa: BLE001
            self.failed = True
            logger.warning("[Recorder] %s write failed (%s); recording disabled for this call", self.name, type(e).__name__)

    def _close_files(self) -> None:
        self.closed = True
        for f in self._files.values():
            try:
                f.close()
            except Exception:  # noqa: BLE001
                pass

    def _remove_temps(self) -> None:
        for path in self._paths.values():
            try:
                path.unlink(missing_ok=True)
            except Exception:  # noqa: BLE001
                pass

    def discard(self) -> None:
        """Deletes everything written for this call (e.g. the recording notice was not played)."""
        self._close_files()
        self._remove_temps()
        for ext in ("wav", "mp3"):
            try:
                (self.directory / f"{self.name}.{ext}").unlink(missing_ok=True)
            except Exception:  # noqa: BLE001
                pass

    def finish(self) -> Optional[dict[str, Any]]:
        """Merges the channels into one stereo file. Blocking: run it in a thread.

        Returns the metadata (path relative to the recordings folder) or None on failure.
        """
        self._close_files()
        if self.failed:
            self._remove_temps()
            return None
        try:
            total_bytes = int(round((self._clock() - self._t0) * BYTES_PER_SECOND)) & ~1
            total_samples = total_bytes // 2

            customer = np.fromfile(self._paths[CUSTOMER], dtype="<i2")
            agent = np.fromfile(self._paths[AGENT], dtype="<i2")

            frames = max(len(customer), len(agent), total_samples)
            if len(customer) < frames:
                customer = np.pad(customer, (0, frames - len(customer)), mode="constant", constant_values=0)
            elif len(customer) > frames:
                customer = customer[:frames]

            if len(agent) < frames:
                agent = np.pad(agent, (0, frames - len(agent)), mode="constant", constant_values=0)
            elif len(agent) > frames:
                agent = agent[:frames]

            # Clip int16 to prevent overflow and digital crackle
            customer = np.clip(customer, -32768, 32767).astype("<i2")
            agent = np.clip(agent, -32768, 32767).astype("<i2")

            stereo = np.zeros(frames * 2, dtype="<i2")
            stereo[0 : frames * 2 : 2] = customer
            stereo[1 : frames * 2 : 2] = agent

            wav_path = self.directory / f"{self.name}.wav"
            with wave.open(str(wav_path), "wb") as w:
                w.setnchannels(2)
                w.setsampwidth(2)
                w.setframerate(SAMPLE_RATE)
                w.writeframes(stereo.tobytes())
            out_path = wav_path
            fmt = "wav"
            if self.format == "mp3":
                mp3_path = self.directory / f"{self.name}.mp3"
                proc = subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav_path), "-ac", "2", "-ar", str(SAMPLE_RATE),
                     "-b:a", "32k", str(mp3_path)],
                    capture_output=True,
                    timeout=60,
                )
                if proc.returncode == 0 and mp3_path.exists():
                    wav_path.unlink(missing_ok=True)
                    out_path, fmt = mp3_path, "mp3"
                else:
                    logger.warning("[Recorder] %s mp3 conversion failed; keeping wav", self.name)
            return {
                "path": out_path.name,
                "format": fmt,
                "duration_ms": int(frames * 1000 / SAMPLE_RATE),
                "size_bytes": out_path.stat().st_size,
                "channels": 2,
            }
        except Exception as e:  # noqa: BLE001
            logger.warning("[Recorder] %s merge failed (%s)", self.name, type(e).__name__)
            return None
        finally:
            self._remove_temps()
