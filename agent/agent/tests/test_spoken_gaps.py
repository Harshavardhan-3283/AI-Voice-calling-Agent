"""Turn handling for the Cornsy call. No live call is placed."""

import pytest

from agent.spoken_lines import (
    CONTINUE_AFTER_SECONDS,
    GREETING_CONTINUE_NOTE,
    ask_once_if_still_waiting,
    caller_turn_should_wait,
    greeting_turn_note,
    is_acknowledgement_only,
    is_greeting_question_or_stop,
    is_opening_continuer,
    smooth_spoken_text,
)


def test_go_ahead_during_greeting_continues_once_without_repeating_the_question():
    note = greeting_turn_note("ఆ చెప్పండి.", said_before_greeting_ended=True)
    assert note == GREETING_CONTINUE_NOTE
    assert "Continue once" in note
    assert "do not ask that question again" in note.lower()
    assert greeting_turn_note("ఆ చెప్పండి.", said_before_greeting_ended=False) is None


def test_a_question_or_stop_during_the_greeting_is_not_a_go_ahead():
    assert is_greeting_question_or_stop("మీరు ఎవరు?")
    assert is_greeting_question_or_stop("ఆపండి")
    assert is_greeting_question_or_stop("stop")
    assert greeting_turn_note("మీరు ఎవరు?", said_before_greeting_ended=True) is None
    assert greeting_turn_note("ఆపండి", said_before_greeting_ended=True) is None
    assert not is_opening_continuer("మీరు ఎవరు?")
    assert not is_opening_continuer("ఆపండి")


def test_half_sentence_about_the_business_waits():
    assert caller_turn_should_wait("నా బిజినెస్")
    assert caller_turn_should_wait("ఆ. నా బిజినెస్.")
    assert not caller_turn_should_wait("clothing store, 20 crores")


@pytest.mark.asyncio
async def test_unfinished_line_asks_once_after_about_one_and_a_half_seconds(monkeypatch):
    slept: list[float] = []

    async def fake_sleep(delay: float) -> None:
        slept.append(delay)

    monkeypatch.setattr("agent.spoken_lines.asyncio.sleep", fake_sleep)
    asked: list[str] = []

    async def ask() -> None:
        asked.append("once")

    token = 1
    spoke = await ask_once_if_still_waiting(token, lambda: token, ask)
    assert spoke is True
    assert slept == [CONTINUE_AFTER_SECONDS]
    assert CONTINUE_AFTER_SECONDS == 1.5
    assert asked == ["once"]

    spoke_again = await ask_once_if_still_waiting(token, lambda: token + 1, ask)
    assert spoke_again is False
    assert asked == ["once"]


def test_repeated_acknowledgement_is_spoken_once():
    spoken = smooth_spoken_text("ఆహా, సరే అండి. సరే అండి, మీ business ఏంటో చెప్తారా?")
    assert spoken.count("సరే అండి") == 1
    assert "మీ business ఏంటో చెప్తారా?" in spoken
    assert "అండి అండి" not in smooth_spoken_text("చాలా థాంక్స్ అండి అండి, ఉంటాను!")


def test_a_real_sentence_is_not_treated_as_an_acknowledgement():
    assert is_acknowledgement_only("సరే అండి")
    assert is_acknowledgement_only("ఆహా, సరే అండి.")
    assert not is_acknowledgement_only("మీకు వీటిలో ఏది కావాలి?")


@pytest.mark.asyncio
async def test_a_short_acknowledgement_is_spoken_when_nothing_follows():
    import sys
    import types

    sys.modules.setdefault("livekit.plugins.noise_cancellation", types.ModuleType("livekit.plugins.noise_cancellation"))
    sys.modules.setdefault("livekit.plugins.silero", types.ModuleType("livekit.plugins.silero"))
    from agent.main import filter_tts_chunks

    async def nothing():
        if False:
            yield ""

    spoken = "".join([chunk async for chunk in filter_tts_chunks("సరే అండి", nothing())])
    assert "సరే అండి" in spoken


def test_call_recording_gap_regressions():
    from agent.main import _pickup_intro
    from agent.normalizer import _clean_tts_chunk, normalize_bookish_to_spoken, normalize_times

    # Gap 3: Complete grammatical Telugu opening instead of fragment "మా Invoice Financing."
    intro = _pickup_intro("te-IN", "రవికుమార్", "Tara", "Karncy", "Invoice Financing", "")
    assert "మా Invoice Financing." not in intro
    assert "మేము Invoice Financing సేవలు అందిస్తున్నాము." in intro

    # Gap 5: Never speak "రాత్రి పద్దెనిమిది గంటల" (literal 18h)
    fixed_time = normalize_times("ఉదయం 10 నుంచి రాత్రి 18 గంటల మధ్యలో ఏ టైం వీలవుతుంది?")
    assert "పద్దెనిమిది" not in fixed_time
    assert "సాయంత్రం ఆరు గంటల మధ్యలో" in fixed_time
    fixed_word_time = normalize_times("రాత్రి పద్దెనిమిది గంటల మధ్యలో")
    assert "సాయంత్రం ఆరు గంటల మధ్యలో" in fixed_word_time

    # Gap 6: Never emit double "అండి అండి" after bookish-to-spoken replacement
    cleaned_bye = _clean_tts_chunk("చాలా ధన్యవాదాలు అండి, ఉంటాను!")
    assert "అండి అండి" not in cleaned_bye
    assert "థాంక్స్ అండి" in cleaned_bye
    assert "అండి అండి" not in normalize_bookish_to_spoken("చాలా ధన్యవాదాలు అండి.")

    # Gap 2: Mid-clause Telugu continuation waits before cutting off caller
    assert caller_turn_should_wait("నేను క్లోతింగ్ బిజినెస్ చేస్తానండి")
