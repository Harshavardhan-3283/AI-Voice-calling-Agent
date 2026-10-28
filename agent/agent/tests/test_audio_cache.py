"""Unit tests for pre-rendered audio cache and instant acknowledgement playback."""

from pathlib import Path

from agent.audio_cache import COMMON_ACKNOWLEDGEMENTS, AudioCache, create_mock_wav_bytes, wav_to_audio_frames


def test_wav_to_audio_frames():
    wav_bytes = create_mock_wav_bytes("test", sample_rate=16000, duration_seconds=0.2)
    frames = wav_to_audio_frames(wav_bytes, target_sample_rate=16000)
    # 0.2 seconds = 10 frames of 20ms each
    assert len(frames) == 10
    assert frames[0].sample_rate == 16000
    assert frames[0].num_channels == 1
    assert frames[0].samples_per_channel == 320


def test_audio_cache_ensure_and_match(tmp_path: Path):
    cache = AudioCache(cache_dir=tmp_path)
    cache.ensure_cache(voice="roopa", pace=1.0, sample_rate=16000, temperature=0.3, api_key="fake_test_key")

    assert len(cache._frames_cache) == len(COMMON_ACKNOWLEDGEMENTS)

    # Test exact acknowledgement match
    match = cache.get_acknowledgement_match("సరే అండి. మీకు టూ బీహెచ్కే కావాలా?")
    assert match is not None
    matched_phrase, remainder, frames = match
    assert matched_phrase == "సరే అండి."
    assert remainder == "మీకు టూ బీహెచ్కే కావాలా?"
    assert len(frames) > 0

    # Test match without trailing period
    match2 = cache.get_acknowledgement_match("మంచిది అండి వివరాలు పంపుతాను.")
    assert match2 is not None
    assert match2[0] == "మంచిది అండి."
    assert "వివరాలు" in match2[1]

    # Test non-matching utterance
    no_match = cache.get_acknowledgement_match("నమస్తే అండి, నేను మాట్లాడుతున్నాను.")
    assert no_match is None


def test_audio_cache_automatic_regeneration(tmp_path: Path):
    cache = AudioCache(cache_dir=tmp_path)
    cache.ensure_cache(voice="roopa", pace=1.0, sample_rate=16000, temperature=0.3, api_key="fake_test_key")
    assert cache.current_voice == "roopa"
    assert cache.current_pace == 1.0

    # Change voice & pace -> must regenerate
    cache.ensure_cache(voice="kavitha", pace=0.9, sample_rate=8000, temperature=0.3, api_key="fake_test_key")
    assert cache.current_voice == "kavitha"
    assert cache.current_pace == 0.9
    assert cache.current_sample_rate == 8000
    assert len(cache._frames_cache) == len(COMMON_ACKNOWLEDGEMENTS)
