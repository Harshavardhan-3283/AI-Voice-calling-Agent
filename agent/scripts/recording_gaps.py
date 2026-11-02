#!/usr/bin/env python3
"""Response gaps measured from call recordings: how long the caller waits after they stop talking.

Stereo WAV (our recordings, call_stream/recorder.py: caller left, agent right): for every stretch of caller speech,
the time until the agent's voice starts. Turns where the agent was already talking are skipped.
Mono WAV (for example a competitor's call recorded on a phone, both voices on one track): every pause between
two stretches of speech, with its time in the call, so you can listen and keep the agent's replies.

Speech is found by loudness (20 ms frames above the track's noise floor), which is enough for phone audio.
MP3 recordings: convert first, e.g. `ffmpeg -i call.mp3 call.wav`.

Usage: agent/agent/.venv/bin/python agent/scripts/recording_gaps.py call1.wav [call2.wav ...]
"""

import argparse
import statistics
import sys
import wave
from pathlib import Path

import numpy as np

FRAME_MS = 20
MIN_SPEECH_MS = 120  # shorter bursts are clicks or noise
JOIN_PAUSE_MS = 400  # pauses shorter than this are inside one turn
MAX_REPLY_GAP_MS = 5000  # longer waits are not a reply to that turn


def read_wav(path: Path) -> tuple[list[np.ndarray], int]:
    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2:
            raise ValueError(f"{path}: only 16-bit WAV is supported")
        rate, channels = w.getframerate(), w.getnchannels()
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    return [data[c::channels].astype(np.float32) for c in range(channels)], rate


def speech_segments(samples: np.ndarray, rate: int) -> list[tuple[float, float]]:
    """(start_ms, end_ms) of speech, pauses under JOIN_PAUSE_MS joined."""
    frame = int(rate * FRAME_MS / 1000)
    n = len(samples) // frame
    if n == 0:
        return []
    rms = np.sqrt(np.mean(samples[: n * frame].reshape(n, frame) ** 2, axis=1))
    noise_floor = float(np.percentile(rms, 20))
    threshold = max(200.0, noise_floor * 4)
    voiced = rms > threshold

    segments: list[tuple[float, float]] = []
    start = None
    for i, v in enumerate(list(voiced) + [False]):
        if v and start is None:
            start = i
        elif not v and start is not None:
            segments.append((start * FRAME_MS, i * FRAME_MS))
            start = None

    joined: list[tuple[float, float]] = []
    for s, e in segments:
        if joined and s - joined[-1][1] < JOIN_PAUSE_MS:
            joined[-1] = (joined[-1][0], e)
        else:
            joined.append((s, e))
    return [(s, e) for s, e in joined if e - s >= MIN_SPEECH_MS]


def reply_gaps(caller: list[tuple[float, float]], agent: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """(caller_end_ms, gap_ms) for every caller turn the agent answered after a silence."""
    gaps = []
    for _, end in caller:
        if any(s < end < e for s, e in agent):
            continue  # the agent was talking when the caller stopped
        nxt = next((s for s, _ in agent if s >= end), None)
        if nxt is not None and nxt - end <= MAX_REPLY_GAP_MS:
            gaps.append((end, nxt - end))
    return gaps


def pause_gaps(segments: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """(pause_start_ms, pause_ms) between consecutive speech stretches of a mono track."""
    return [
        (a_end, b_start - a_end)
        for (_, a_end), (b_start, _) in zip(segments, segments[1:])
        if b_start - a_end <= MAX_REPLY_GAP_MS
    ]


def _fmt_time(ms: float) -> str:
    return f"{int(ms // 60000)}:{(ms % 60000) / 1000:04.1f}"


def report(path: Path) -> list[float]:
    channels, rate = read_wav(path)
    if len(channels) >= 2:
        gaps = reply_gaps(speech_segments(channels[0], rate), speech_segments(channels[1], rate))
        kind = "agent reply gaps (caller stops -> agent starts)"
    else:
        gaps = pause_gaps(speech_segments(channels[0], rate))
        kind = "pauses between speech (mono: listen to tell replies apart)"
    print(f"\n{path.name}: {kind}")
    for at, gap in gaps:
        print(f"  at {_fmt_time(at)}  {gap:>5.0f} ms")
    values = [g for _, g in gaps]
    if values:
        print(f"  median {statistics.median(values):.0f} ms, max {max(values):.0f} ms, n={len(values)}")
    else:
        print("  no gaps found")
    return values


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("recordings", nargs="+")
    args = parser.parse_args(argv)
    all_gaps: list[float] = []
    for p in args.recordings:
        all_gaps.extend(report(Path(p)))
    if len(args.recordings) > 1 and all_gaps:
        print(f"\nall: median {statistics.median(all_gaps):.0f} ms, n={len(all_gaps)}")
    return 0 if all_gaps else 1


if __name__ == "__main__":
    sys.exit(main())
