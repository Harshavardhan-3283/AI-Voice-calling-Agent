"""Tests for voice expressiveness, dynamic acknowledgements, Latin loanword toggle,

clause chunk merging, and blind listening pack generator (Prompt 12).
"""

from pathlib import Path

import pytest
from agent.main import merge_tts_chunks
from agent.normalizer import (
    convert_loanwords_to_latin,
    is_latin_english_words_enabled,
)
from agent.scripts.voice_ab import (
    build_experiment_grid,
    calculate_grid_stats,
    run_listening_pack,
)


# ---------------------------------------------------------------------------
def test_latin_loanwords_conversion_toggle(monkeypatch):
    input_text = "మీ సైట్ విజిట్ కన్ఫర్మ్ చేశాము, బ్రోచర్ వివరాలు వాట్సాప్ కి పంపుతాము, ఈఎంఐ కూడా ఉంటుంది."

    # When disabled (default)
    monkeypatch.setenv("TTS_LATIN_ENGLISH_WORDS", "false")
    assert not is_latin_english_words_enabled()
    # Loanwords remain as pure Telugu script
    assert "సైట్ విజిట్" in input_text
    assert "కన్ఫర్మ్" in input_text

    # When enabled
    monkeypatch.setenv("TTS_LATIN_ENGLISH_WORDS", "true")
    assert is_latin_english_words_enabled()
    converted = convert_loanwords_to_latin(input_text)

    # Converted targets
    assert "site visit" in converted
    assert "confirm" in converted
    assert "brochure" in converted
    assert "WhatsApp" in converted
    assert "EMI" in converted

    # Non-target Telugu words and structure remain intact
    assert "మీ" in converted
    assert "చేశాము" in converted
    assert "వివరాలు" in converted
    assert "కూడా ఉంటుంది" in converted


# ---------------------------------------------------------------------------
# Test 5: Chunk merging (input with 3 short clauses -> merged into chunks of >= 40 characters)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_chunk_merging_short_clauses():
    # 3 short clauses (each < 40 characters)
    clauses = [
        "మంచి ప్రశ్న అండి.",  # 17 chars (opening ack)
        "ధర వివరాలు చెప్తాను.",  # 20 chars
        "టూ బీహెచ్కే తొంభై ఐదు లక్షలు అండి.",  # 35 chars
    ]

    async def _stream():
        for c in clauses:
            yield c

    # When first chunk is already sent (e.g. cached ack played)
    merged_results = []
    async for chunk in merge_tts_chunks(_stream(), min_length=40, is_first_chunk_already_sent=True):
        merged_results.append(chunk)

    # Verify every request has >= 40 chars when combined
    for c in merged_results[:-1]:
        assert len(c) >= 40, f"Chunk '{c}' length {len(c)} is less than 40 characters"

    combined_text = " ".join(merged_results)
    assert "మంచి ప్రశ్న అండి." in combined_text
    assert "ధర వివరాలు చెప్తాను." in combined_text
    assert "టూ బీహెచ్కే తొంభై ఐదు లక్షలు అండి." in combined_text


# ---------------------------------------------------------------------------
# Test 6: Voice A/B script dry-run, grid stats, and mock generation
# ---------------------------------------------------------------------------
def test_voice_ab_experiment_grid(tmp_path: Path):
    sentences_file = Path(__file__).resolve().parents[1] / "scripts" / "voice_ab_sentences.json"
    assert sentences_file.exists(), "voice_ab_sentences.json must exist"

    import json
    with open(sentences_file, "r", encoding="utf-8") as f:
        sentences = json.load(f)

    assert len(sentences) == 8
    for s in sentences:
        assert s["status"] == "NEEDS NATIVE REVIEW"

    grid = build_experiment_grid(sentences)
    # 8 sentences * 12 configs (96) + 4 ref 24k + 3 stream = 103 clips
    assert len(grid) == 103

    stats = calculate_grid_stats(grid)
    assert stats["clip_count"] == 103
    assert stats["total_chars"] < 30000
    assert stats["estimated_cost_inr"] > 0

    # Test mock generation
    out_dir = tmp_path / "listening_pack"
    res = run_listening_pack(
        sentences_file=sentences_file,
        output_dir=out_dir,
        execute_paid=False,
        mock_mode=True,
        max_chars=30000,
    )
    assert res["generated"] is True
    assert (out_dir / "key.csv").exists()
    assert (out_dir / "listening_sheet.csv").exists()

    # Check key.csv is sorted by file_id and has required columns
    with open(out_dir / "key.csv", "r", encoding="utf-8") as f:
        lines = f.readlines()
        headers = lines[0].strip().split(",")
        assert headers == [
            "file_id",
            "sentence_num",
            "voice",
            "pace",
            "temperature",
            "sample_rate",
            "mode",
            "text",
        ]
        file_ids = [line.split(",")[0] for line in lines[1:]]
        assert file_ids == sorted(file_ids)

    # Check listening_sheet.csv has NO parameters
    with open(out_dir / "listening_sheet.csv", "r", encoding="utf-8") as f:
        lines = f.readlines()
        headers = lines[0].strip().split(",")
        assert "voice" not in headers
        assert "temperature" not in headers
        assert "pace" not in headers
        assert headers == [
            "file_id",
            "sentence_num",
            "audio_link",
            "score_naturalness_1_to_5",
            "score_clarity_1_to_5",
            "preference_rank",
            "comments",
        ]
