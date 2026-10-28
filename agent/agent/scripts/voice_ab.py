#!/usr/bin/env python3
"""Blind listening pack generator for Sarvam TTS (Bulbul v3) voice evaluation.

Generates an audio grid across voice, pace, temperature, and sample rate,
and produces:
  - agent/listening_pack/*.wav: audio files named with random 8-character IDs
  - agent/listening_pack/key.csv: secret key mapping file_id to parameters and text (sorted by file_id)
  - agent/listening_pack/listening_sheet.csv: blind evaluation sheet without parameter columns
Dry-run by default: calculates character count and estimated cost (Rs 30 / 10k chars).
Requires --yes to execute paid API requests. Enforces --max-chars (default: 30,000).
"""

import argparse
import base64
import csv
import io
import json
import logging
import os
import secrets
import sys
import wave
from pathlib import Path
from typing import Any, Dict, List

import httpx

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("voice_ab")

SARVAM_COST_PER_10K_CHARS_INR = 30.0


def create_mock_wav(sample_rate: int = 8000, duration_seconds: float = 1.0) -> bytes:
    """Generates synthetic silence WAV bytes for offline / mock testing."""
    buf = io.BytesIO()
    num_frames = int(sample_rate * duration_seconds)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * num_frames)
    return buf.getvalue()


def build_experiment_grid(sentences: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Builds the full experiment grid as specified in Prompt 12:

    1. Phone quality: 8000 Hz, voices roopa and priya, temperatures 0.5, 0.7, 0.8, paces 1.0, 1.15.
    2. 4 reference clips at 24000 Hz.
    3. 3 comparison points in streaming mode.
    """
    items: List[Dict[str, Any]] = []

    # 1. Phone quality grid (8000 Hz, 2 voices * 3 temps * 2 paces = 12 configs * 8 sentences = 96 clips)
    voices = ["roopa", "priya"]
    temperatures = [0.5, 0.7, 0.8]
    paces = [1.0, 1.15]

    for s in sentences:
        s_num = s["id"]
        text = s["text"]
        for voice in voices:
            for temp in temperatures:
                for pace in paces:
                    items.append({
                        "sentence_num": s_num,
                        "text": text,
                        "voice": voice,
                        "pace": pace,
                        "temperature": temp,
                        "sample_rate": 8000,
                        "mode": "rest",
                    })

    # 2. 4 reference clips at 24000 Hz
    ref_sentences = [s for s in sentences if s["id"] in (1, 2, 3, 6)]
    for s in ref_sentences:
        items.append({
            "sentence_num": s["id"],
            "text": s["text"],
            "voice": "roopa",
            "pace": 1.0,
            "temperature": 0.7,
            "sample_rate": 24000,
            "mode": "rest",
        })

    # 3. 3 comparison points in streaming mode
    stream_sentences = [s for s in sentences if s["id"] in (1, 3, 7)]
    for s in stream_sentences:
        items.append({
            "sentence_num": s["id"],
            "text": s["text"],
            "voice": "roopa",
            "pace": 1.0,
            "temperature": 0.7,
            "sample_rate": 8000,
            "mode": "stream",
        })

    return items


def calculate_grid_stats(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Calculates total character count and estimated Sarvam API cost."""
    total_chars = sum(len(item["text"]) for item in items)
    cost_inr = (total_chars / 10000.0) * SARVAM_COST_PER_10K_CHARS_INR
    return {
        "clip_count": len(items),
        "total_chars": total_chars,
        "estimated_cost_inr": cost_inr,
    }


def synthesize_rest(
    text: str,
    voice: str,
    pace: float,
    temperature: float,
    sample_rate: int,
    api_key: str,
) -> bytes:
    """Synthesizes speech using Sarvam TTS REST API."""
    headers = {
        "api-subscription-key": api_key,
        "Content-Type": "application/json",
    }
    payload = {
        "inputs": [text],
        "target_language_code": "te-IN",
        "speaker": voice,
        "pace": pace,
        "temperature": temperature,
        "speech_sample_rate": sample_rate,
        "enable_preprocessing": False,
        "model": "bulbul:v3",
    }
    with httpx.Client(timeout=30.0) as client:
        resp = client.post("https://api.sarvam.ai/text-to-speech", json=payload, headers=headers)
        if resp.status_code != 200:
            raise RuntimeError(f"Sarvam REST TTS error (HTTP {resp.status_code}): {resp.text[:200]}")
        data = resp.json()
        audios = data.get("audios", [])
        if not audios:
            raise RuntimeError("Sarvam REST TTS returned empty audio list")
        return base64.b64decode(audios[0])


def synthesize_stream(
    text: str,
    voice: str,
    pace: float,
    temperature: float,
    sample_rate: int,
    api_key: str,
) -> bytes:
    """Synthesizes speech using Sarvam TTS REST stream API."""
    headers = {
        "api-subscription-key": api_key,
        "Content-Type": "application/json",
    }
    payload = {
        "inputs": [text],
        "target_language_code": "te-IN",
        "speaker": voice,
        "pace": pace,
        "temperature": temperature,
        "speech_sample_rate": sample_rate,
        "enable_preprocessing": False,
        "model": "bulbul:v3",
    }
    with httpx.Client(timeout=30.0) as client:
        resp = client.post("https://api.sarvam.ai/text-to-speech/stream", json=payload, headers=headers)
        if resp.status_code != 200:
            # Fallback to rest if stream endpoint has different routing
            logger.warning("Stream request failed (HTTP %d); falling back to standard REST", resp.status_code)
            return synthesize_rest(text, voice, pace, temperature, sample_rate, api_key)
        return resp.content


def run_listening_pack(
    sentences_file: Path,
    output_dir: Path,
    execute_paid: bool = False,
    mock_mode: bool = False,
    max_chars: int = 30000,
    api_key: str = "",
) -> Dict[str, Any]:
    """Generates the blind listening pack files and sheets."""
    if not sentences_file.exists():
        raise FileNotFoundError(f"Sentences file not found: {sentences_file}")

    with open(sentences_file, "r", encoding="utf-8") as f:
        sentences = json.load(f)

    grid = build_experiment_grid(sentences)
    stats = calculate_grid_stats(grid)

    print("==================================================")
    print("      SARVAM BULBUL V3 LISTENING PACK PREVIEW     ")
    print("==================================================")
    print(f"Sentences count:     {len(sentences)}")
    print(f"Total audio clips:   {stats['clip_count']}")
    print(f"Total characters:    {stats['total_chars']}")
    print(f"Maximum chars limit: {max_chars}")
    print(f"Estimated cost:      ₹ {stats['estimated_cost_inr']:.2f} INR (@ ₹30/10k chars)")
    print(f"Output directory:    {output_dir}")
    print("==================================================")

    if stats["total_chars"] > max_chars:
        raise ValueError(
            f"Total characters ({stats['total_chars']}) exceeds --max-chars limit ({max_chars}). "
            "Aborting execution before making any API calls."
        )

    if not execute_paid and not mock_mode:
        print("\n[DRY RUN COMPLETE] No audio files generated.")
        print("To generate real audio clips and make paid API requests, rerun with '--yes'.\n")
        return {"stats": stats, "generated": False}

    output_dir.mkdir(parents=True, exist_ok=True)

    # Assign random 8-character hex IDs
    used_ids = set()
    rows_for_key: List[Dict[str, Any]] = []
    rows_for_sheet: List[Dict[str, Any]] = []

    for item in grid:
        while True:
            file_id = secrets.token_hex(4)
            if file_id not in used_ids:
                used_ids.add(file_id)
                break

        filename = f"{file_id}.wav"
        filepath = output_dir / filename

        # Synthesize audio
        if mock_mode:
            wav_bytes = create_mock_wav(sample_rate=item["sample_rate"])
        else:
            if not api_key:
                raise ValueError("SARVAM_API_KEY environment variable is required to synthesize audio.")
            if item["mode"] == "stream":
                wav_bytes = synthesize_stream(
                    text=item["text"],
                    voice=item["voice"],
                    pace=item["pace"],
                    temperature=item["temperature"],
                    sample_rate=item["sample_rate"],
                    api_key=api_key,
                )
            else:
                wav_bytes = synthesize_rest(
                    text=item["text"],
                    voice=item["voice"],
                    pace=item["pace"],
                    temperature=item["temperature"],
                    sample_rate=item["sample_rate"],
                    api_key=api_key,
                )

        filepath.write_bytes(wav_bytes)

        # Key CSV row (full parameters and text)
        rows_for_key.append({
            "file_id": file_id,
            "sentence_num": item["sentence_num"],
            "voice": item["voice"],
            "pace": item["pace"],
            "temperature": item["temperature"],
            "sample_rate": item["sample_rate"],
            "mode": item["mode"],
            "text": item["text"],
        })

        # Listening sheet CSV row (blind, no parameters)
        rows_for_sheet.append({
            "file_id": file_id,
            "sentence_num": item["sentence_num"],
            "audio_link": filename,
            "score_naturalness_1_to_5": "",
            "score_clarity_1_to_5": "",
            "preference_rank": "",
            "comments": "",
        })

    # Sort key rows by file_id
    rows_for_key.sort(key=lambda r: r["file_id"])
    key_file = output_dir / "key.csv"
    with open(key_file, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "file_id",
                "sentence_num",
                "voice",
                "pace",
                "temperature",
                "sample_rate",
                "mode",
                "text",
            ],
        )
        writer.writeheader()
        writer.writerows(rows_for_key)

    # Sort listening sheet by file_id for clean randomized blind evaluation
    rows_for_sheet.sort(key=lambda r: r["file_id"])
    sheet_file = output_dir / "listening_sheet.csv"
    with open(sheet_file, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "file_id",
                "sentence_num",
                "audio_link",
                "score_naturalness_1_to_5",
                "score_clarity_1_to_5",
                "preference_rank",
                "comments",
            ],
        )
        writer.writeheader()
        writer.writerows(rows_for_sheet)

    logger.info(
        "Successfully generated %d audio files, key.csv, and listening_sheet.csv in %s",
        len(rows_for_key),
        output_dir,
    )
    return {
        "stats": stats,
        "generated": True,
        "clips_count": len(rows_for_key),
        "key_file": str(key_file),
        "sheet_file": str(sheet_file),
    }


def main():
    parser = argparse.ArgumentParser(description="Sarvam TTS Bulbul v3 Blind Listening Pack Generator")
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Execute generation and paid API requests (dry-run without this flag)",
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Generate synthetic mock audio without making paid API calls",
    )
    parser.add_argument(
        "--max-chars",
        type=int,
        default=30000,
        help="Safety threshold for maximum characters (default: 30000)",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default="agent/listening_pack",
        help="Target folder for audio files and CSV sheets",
    )
    parser.add_argument(
        "--sentences-file",
        type=str,
        default="agent/scripts/voice_ab_sentences.json",
        help="Path to sentences JSON file",
    )

    args = parser.parse_args()

    sentences_path = Path(args.sentences_file)
    output_path = Path(args.output_dir)
    api_key = os.environ.get("SARVAM_API_KEY", "")

    try:
        run_listening_pack(
            sentences_file=sentences_path,
            output_dir=output_path,
            execute_paid=args.yes,
            mock_mode=args.mock,
            max_chars=args.max_chars,
            api_key=api_key,
        )
    except Exception as e:
        logger.error("Error generating listening pack: %s", e)
        sys.exit(1)


if __name__ == "__main__":
    main()
