"""The latency tools in agent/scripts: per-turn log report and reply gaps from stereo recordings."""

import importlib.util
import wave
from pathlib import Path

import numpy as np

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


latency_report = _load("latency_report")
recording_gaps = _load("recording_gaps")


def _turn(n, eou, llm, tts, total):
    return f"[turn {n}] eou={eou}ms stt={eou - 2}ms llm_ttft={llm}ms tts_ttfb={tts}ms total={total}ms first_chunk=\"x\""


def test_latency_report_groups_calls_and_skips_turns_without_llm():
    lines = [
        _turn(1, 0, 0, 285, 917),  # greeting: no LLM metrics, skipped
        _turn(2, 444, 255, 272, 1017),
        "noise line",
        _turn(3, 459, 329, 263, 1080),
        _turn(1, 0, 0, 250, 600),  # a new call starts
        _turn(2, 300, 300, 250, 900),
    ]
    calls = latency_report.parse_calls(lines)
    assert [len(c) for c in calls] == [2, 1]
    assert calls[0][0] == {"turn": 2, "eou": 444, "stt": 442, "llm_ttft": 255, "tts_ttfb": 272, "total": 1017}
    stats = latency_report.summarize([t for c in calls for t in c])
    assert stats["total"][0] == 1017  # median of 900, 1017, 1080


def test_latency_report_main_on_file(tmp_path, capsys):
    log = tmp_path / "stream.log"
    log.write_text("\n".join([_turn(2, 444, 255, 272, 1017), _turn(3, 459, 329, 263, 1080)]), encoding="utf-8")
    assert latency_report.main([str(log)]) == 0
    assert "total=1048/1074" in capsys.readouterr().out.replace(" ", "")


def _tone(ms: int, rate: int = 8000) -> np.ndarray:
    t = np.arange(int(rate * ms / 1000)) / rate
    return (4000 * np.sin(2 * np.pi * 300 * t)).astype(np.int16)


def _silence(ms: int, rate: int = 8000) -> np.ndarray:
    return np.zeros(int(rate * ms / 1000), dtype=np.int16)


def test_recording_gaps_measures_caller_stop_to_agent_start(tmp_path):
    # caller speaks 0-1000 ms, agent answers at 1600 ms (600 ms gap); caller again 3000-3500, agent at 4300 (800 ms)
    caller = np.concatenate([_tone(1000), _silence(2000), _tone(500), _silence(2000)])
    agent = np.concatenate([_silence(1600), _tone(1000), _silence(1700), _tone(1000), _silence(200)])
    stereo = np.empty(caller.size * 2, dtype=np.int16)
    stereo[0::2], stereo[1::2] = caller, agent
    path = tmp_path / "call.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(stereo.tobytes())
    gaps = recording_gaps.report(path)
    assert gaps == [600, 800]


def test_recording_gaps_skips_turns_the_agent_talked_over():
    caller = [(0, 1000)]
    agent = [(800, 2000)]  # the agent was already talking when the caller stopped
    assert recording_gaps.reply_gaps(caller, agent) == []
    assert recording_gaps.pause_gaps([(0, 1000), (1500, 2000), (9000, 9500)]) == [(1000, 500)]
