"""Tests for EchoGuard, acoustic echo suppression, and barge-in signal validation."""

import pytest
from agent.echo_guard import EchoGuard, keep_call_script, tokenize_words
from agent.metrics_tracker import TurnMetricsTracker


def test_telugu_call_drops_another_script():
    heard = keep_call_script("நீங்க அது hello నమస్తే", "te-IN")
    assert "ந" not in heard
    assert "నమస్తే" in heard
    assert "hello" in heard
    assert keep_call_script("நீங்க அது அது நீங்க", "te-IN") == ""


def test_tokenize_words_preserves_telugu_characters():
    """Verify that Telugu unicode words with viramas and vowel markers are preserved."""
    telugu_text = "నమస్కారం అండి! మనం ఈజీగా ఉంటాం కదా? (Vennela Heights: 3BHK)"
    words = tokenize_words(telugu_text)
    assert "నమస్కారం" in words
    assert "అండి" in words
    assert "మనం" in words
    assert "ఈజీగా" in words
    assert "ఉంటాం" in words
    assert "కదా" in words
    assert "vennela" in words
    assert "heights" in words
    assert "3bhk" in words
    # Punctuation characters must not be standalone tokens
    assert "!" not in words
    assert "?" not in words
    assert "(" not in words


def test_echo_guard_exact_agent_speech_while_speaking_is_suppressed():
    """Requirement 4: The full sentence 'మనం ఈజీగా ఉంటాం కదా' spoken while the agent is speaking must be ignored."""
    guard = EchoGuard(window_seconds=10.0, similarity_threshold=0.6, min_consecutive_words=3)
    t0 = 100.0
    guard.record_agent_speech("మనం ఈజీగా ఉంటాం కదా", timestamp=t0)
    guard.on_agent_speech_started(t0)

    # Caller transcript picked up while agent is speaking
    caller_transcript = "మనం ఈజీగా ఉంటాం కదా"
    is_echo, ratio, details = guard.check_echo(
        caller_transcript,
        caller_speech_start_time=t0 + 0.5,
        is_agent_speaking=True,
        current_time=t0 + 1.0,
    )

    assert is_echo is True
    assert details["is_echo"] is True
    assert details["max_consecutive_run"] >= 3
    assert ratio >= 0.6


def test_echo_guard_short_answers_must_be_answered():
    """Requirement 4: '3BHK అండి', 'శనివారం ఓకే అండి', 'అవును అండి', 'సరే అండి బడ్జెట్ 90 లక్షలు' must all be answered."""
    guard = EchoGuard(window_seconds=10.0, similarity_threshold=0.6, min_consecutive_words=3)
    t0 = 200.0
    # Agent asked: "2BHK కావాలా, 3BHK కావాలా అండి?" and stopped speaking at t0 + 2.0
    guard.record_agent_speech("2BHK కావాలా 3BHK కావాలా అండి", timestamp=t0)
    guard.on_agent_speech_stopped(t0 + 2.0)

    # 1. "3BHK అండి" spoken after agent finished (> 1.5s after stop)
    is_echo_1, _, details_1 = guard.check_echo(
        "3BHK అండి",
        caller_speech_start_time=t0 + 4.0,
        is_agent_speaking=False,
        current_time=t0 + 4.5,
    )
    assert is_echo_1 is False
    assert details_1["is_echo"] is False

    # Even if spoken within 1.5s of stop: no 3-word consecutive run exists
    is_echo_1_quick, _, details_1_quick = guard.check_echo(
        "3BHK అండి",
        caller_speech_start_time=t0 + 2.5,
        is_agent_speaking=False,
        current_time=t0 + 3.0,
    )
    assert is_echo_1_quick is False

    # 2. "శనివారం ఓకే అండి"
    # Agent asked about site visit timing
    guard.record_agent_speech("మీరు సైట్ విజిట్ కోసం ఏ రోజు రాగలరు అండి", timestamp=t0 + 5.0)
    guard.on_agent_speech_stopped(t0 + 7.0)
    is_echo_2, _, details_2 = guard.check_echo(
        "శనివారం ఓకే అండి",
        caller_speech_start_time=t0 + 9.0,
        is_agent_speaking=False,
        current_time=t0 + 9.5,
    )
    assert is_echo_2 is False

    # 3. "అవును అండి"
    # Agent asked: "ఇది మాట్లాడటానికి సరైన సమయమేనా అండి?"
    guard.record_agent_speech("ఇది మాట్లాడటానికి సరైన సమయమేనా అండి", timestamp=t0 + 10.0)
    guard.on_agent_speech_stopped(t0 + 12.0)
    is_echo_3, _, details_3 = guard.check_echo(
        "అవును అండి",
        caller_speech_start_time=t0 + 14.0,
        is_agent_speaking=False,
        current_time=t0 + 14.5,
    )
    assert is_echo_3 is False

    # 4. "సరే అండి బడ్జెట్ 90 లక్షలు"
    # Agent spoke base pricing
    guard.record_agent_speech("ఫ్లాట్ ధర 95 లక్షల నుండి ప్రారంభం అవుతుంది అండి", timestamp=t0 + 15.0)
    guard.on_agent_speech_stopped(t0 + 17.0)
    is_echo_4, _, details_4 = guard.check_echo(
        "సరే అండి బడ్జెట్ 90 లక్షలు",
        caller_speech_start_time=t0 + 19.0,
        is_agent_speaking=False,
        current_time=t0 + 20.0,
    )
    assert is_echo_4 is False


def test_truly_empty_and_punctuation_always_ignored():
    """Truly empty or punctuation-only transcripts are ALWAYS ignored, regardless of agent speaking state."""
    guard = EchoGuard()

    # Empty and whitespace
    assert guard.is_truly_empty("") is True
    assert guard.is_truly_empty("    ") is True
    assert guard.is_empty_or_single_filler("", is_agent_speaking=True)[0] is True
    assert guard.is_empty_or_single_filler("", is_agent_speaking=False)[0] is True
    assert guard.is_empty_or_single_filler("   ", is_agent_speaking=True)[0] is True
    assert guard.is_empty_or_single_filler("   ", is_agent_speaking=False)[0] is True

    # Punctuation only
    assert guard.is_truly_empty("... ??? ,,, !") is True
    assert guard.is_truly_empty("।॥—–") is True
    assert guard.is_empty_or_single_filler("... ??? ,,, !", is_agent_speaking=True)[0] is True
    assert guard.is_empty_or_single_filler("... ??? ,,, !", is_agent_speaking=False)[0] is True


def test_single_filler_while_agent_speaking_is_backchannel_ignored():
    """While agent is speaking: single filler is a backchannel (ignored and does not interrupt)."""
    # Explicit thresholds: the defaults come from the environment (agent/.env may be loaded by other tests)
    guard = EchoGuard(min_interruption_words=2, min_interruption_duration=0.6)
    guard.on_agent_speech_started(100.0)

    # Telugu fillers that mean yes / acknowledgment: "ఆ", "ఊ", "ఉం", "హా", "హాఁ"
    fillers = ["ఆ", "ఊ", "ఉం", "హా", "హాఁ", "మ్", "హ్మ్", "uh", "um"]
    for word in fillers:
        is_filler, filler_word = guard.is_single_filler(word)
        assert is_filler is True, f"Expected {word} to be recognized as single filler"
        assert filler_word == word

        # When agent is speaking, must be flagged as backchannel to ignore
        is_discarded, reason = guard.is_empty_or_single_filler(word, is_agent_speaking=True)
        assert is_discarded is True, f"Expected {word} to be ignored while agent speaking"
        assert "backchannel" in reason

        # Must not cause interruption
        valid_int, int_reason = guard.is_valid_interruption(word, speech_duration=0.5, is_agent_speaking=True)
        assert valid_int is False, f"Expected {word} not to interrupt agent"
        assert "insufficient_words" in int_reason


def test_single_filler_after_agent_finished_is_answer_accepted():
    """After agent finished speaking: a single filler ("ఆ", "ఊ", "హా", etc.) is an answer and must NOT be ignored."""
    guard = EchoGuard(window_seconds=10.0, similarity_threshold=0.6, min_consecutive_words=3)
    t0 = 200.0
    guard.record_agent_speech("ఇది మాట్లాడటానికి సరైన సమయమేనా అండి?", timestamp=t0)
    guard.on_agent_speech_stopped(t0 + 2.0)

    telugu_yes_fillers = ["ఆ", "ఊ", "ఉం", "హా", "హాఁ"]
    for word in telugu_yes_fillers:
        # 1. Not truly empty
        assert guard.is_truly_empty(word) is False

        # 2. After agent finished, must NOT be ignored as empty/filler
        is_discarded, reason = guard.is_empty_or_single_filler(word, is_agent_speaking=False)
        assert is_discarded is False, f"Expected single filler '{word}' to NOT be discarded after agent speech"
        assert reason == ""

        # 3. Echo check must NOT drop it (1 word cannot form a >= 3 consecutive run)
        is_echo, ratio, details = guard.check_echo(
            word,
            caller_speech_start_time=t0 + 3.0,
            is_agent_speaking=False,
            current_time=t0 + 3.5,
        )
        assert is_echo is False, f"Expected single filler '{word}' to not be treated as echo"
        assert details["is_echo"] is False


def test_real_multi_word_answers_always_pass():
    """Real multi-word answers must never be flagged as empty, filler, or echo."""
    guard = EchoGuard()
    for phrase in ["3BHK అండి", "శనివారం ఓకే అండి", "అవును అండి", "సరే అండి బడ్జెట్ 90 లక్షలు"]:
        assert guard.is_truly_empty(phrase) is False
        assert guard.is_single_filler(phrase)[0] is False
        assert guard.is_empty_or_single_filler(phrase, is_agent_speaking=False)[0] is False
        assert guard.is_empty_or_single_filler(phrase, is_agent_speaking=True)[0] is False


def test_echo_guard_rolling_window_expires_old_speech():
    """Utterances older than window_seconds (10s) must be pruned and not cause false matches."""
    guard = EchoGuard(window_seconds=10.0, similarity_threshold=0.6)
    t0 = 400.0
    guard.record_agent_speech("మనం ఈజీగా ఉంటాం కదా", timestamp=t0)
    guard.on_agent_speech_stopped(t0 + 1.0)

    # 15 seconds later (> 10s window)
    caller_transcript = "మనం ఈజీగా ఉంటాం కదా"
    is_echo, ratio, details = guard.check_echo(
        caller_transcript,
        caller_speech_start_time=t0 + 15.0,
        is_agent_speaking=False,
        current_time=t0 + 16.0,
    )

    assert is_echo is False
    assert ratio == 0.0
    assert details["reason"] == "no_recent_agent_speech"


def test_echo_guard_configurable_threshold_and_ignore_words():
    """Verify similarity threshold and ignore words can be customized."""
    # Custom ignore words
    custom_guard = EchoGuard(
        window_seconds=10.0,
        similarity_threshold=0.8,
        min_consecutive_words=3,
        ignore_words={"అండి", "గారు"},
    )
    t0 = 500.0
    custom_guard.record_agent_speech("ఈ ప్రాజెక్ట్ లో క్లబ్ హౌస్ స్విమ్మింగ్ పూల్ ఉన్నాయి", timestamp=t0)
    custom_guard.on_agent_speech_started(t0)

    # Matching contiguous 4 words while speaking
    is_echo, ratio, details = custom_guard.check_echo(
        "క్లబ్ హౌస్ స్విమ్మింగ్ పూల్",
        caller_speech_start_time=t0 + 0.5,
        is_agent_speaking=True,
        current_time=t0 + 1.0,
    )
    assert is_echo is True
    assert details["max_consecutive_run"] == 4


def test_is_valid_interruption_rules_while_agent_speaking():
    """Requirement 13: While agent is speaking, requires at least 2 words AND 0.6s speech not matching agent words."""
    guard = EchoGuard(
        window_seconds=10.0,
        similarity_threshold=0.6,
        min_interruption_words=2,
        min_interruption_duration=0.6,
        min_consecutive_words=3,
    )
    t0 = 600.0
    guard.record_agent_speech("వెన్నెల హైట్స్ ప్రాజెక్ట్ లో 2BHK మరియు 3BHK ఫ్లాట్లు ఉన్నాయి", timestamp=t0)
    guard.on_agent_speech_started(t0)

    # 1. Caller speaks 1 word while agent is speaking -> REJECTED (insufficient words)
    valid, reason = guard.is_valid_interruption(
        "హా",
        speech_duration=0.8,
        is_agent_speaking=True,
        caller_speech_start_time=t0 + 0.5,
        current_time=t0 + 1.0,
    )
    assert valid is False
    assert "insufficient_words" in reason

    # 2. Caller speaks 3 words but duration is only 0.3s (< 0.6s) -> REJECTED (insufficient duration)
    valid, reason = guard.is_valid_interruption(
        "నాకు ధర చెప్పండి",
        speech_duration=0.3,
        is_agent_speaking=True,
        caller_speech_start_time=t0 + 0.5,
        current_time=t0 + 1.0,
    )
    assert valid is False
    assert "insufficient_duration" in reason

    # 3. Caller speech matches agent speech (echo while speaking, consecutive 3 words) -> REJECTED
    valid, reason = guard.is_valid_interruption(
        "మరియు 3BHK ఫ్లాట్లు",
        speech_duration=0.8,
        is_agent_speaking=True,
        caller_speech_start_time=t0 + 0.5,
        current_time=t0 + 1.0,
    )
    assert valid is False
    assert "echo" in reason

    # 4. Caller speaks >= 2 words AND >= 0.6s duration AND distinct words -> ACCEPTED
    valid, reason = guard.is_valid_interruption(
        "ఆగండి ఒక్క నిమిషం వినండి",
        speech_duration=0.75,
        is_agent_speaking=True,
        caller_speech_start_time=t0 + 0.5,
        current_time=t0 + 1.0,
    )
    assert valid is True
    assert reason == "valid_interruption"


@pytest.mark.asyncio
async def test_metrics_tracker_turn_printing_and_cancellation(capsys):
    """Requirement 10: Verify worker console prints each turn format and finalize_call guard."""
    logged_events = []

    class MockApiClient:
        async def log_call_event(self, call_id, event_type, payload):
            logged_events.append((call_id, event_type, payload))

        async def update_call_outcome(self, call_id, payload):
            logged_events.append((call_id, "update_outcome", payload))

    tracker = TurnMetricsTracker("call-test-echo", MockApiClient())

    # Turn 1: Ignored empty turn
    tracker.log_ignored_turn("...", "empty")

    # Turn 2: Ignored echo turn
    tracker.log_ignored_turn("మనం ఈజీగా ఉంటాం కదా", "echo")

    # Turn 3: Answered turn
    tracker.current_user_text = "3BHK అండి"
    tracker.current_agent_text = "3BHK ఫ్లాట్లు 1680 నుండి 1950 చదరపు అడుగులు ఉంటాయి అండి."
    await tracker.complete_turn()

    captured = capsys.readouterr().out
    assert "[turn 1] ignored(empty) | total latency 0ms" in captured
    assert "[turn 2] ignored(echo) | total latency 0ms" in captured
    assert "మనం ఈజీగా ఉంటాం కదా" not in captured
    assert "3BHK" not in captured
    assert "[turn 3] eou=" in captured and "stt=" in captured and "llm_ttft=" in captured and "tool=no" in captured

    # Finalize call
    await tracker.finalize_call("completed")
    assert tracker.is_finalized is True
    # Calling finalize again must not duplicate update_call_outcome
    await tracker.finalize_call("completed")
    outcome_calls = [ev for ev in logged_events if ev[1] == "update_outcome"]
    assert len(outcome_calls) == 1
    assert "transcript" in outcome_calls[0][2]
