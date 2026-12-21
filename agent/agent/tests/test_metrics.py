"""Unit tests for turn latency, interruption metrics, and financial cost calculations."""

from unittest.mock import AsyncMock

import pytest
from agent.api_client import ApiClient
from agent.metrics_tracker import TurnMetricsTracker


@pytest.mark.asyncio
async def test_turn_latency_and_event_logging():
    mock_api = AsyncMock(spec=ApiClient)
    tracker = TurnMetricsTracker("call_lat_123", mock_api, tts_voice="ananya", tts_pace=1.0)

    # Simulate turn milestones
    tracker.t_eou = 100.000  # End of user speech
    tracker.t_stt_final = 100.250  # STT final: 250ms
    tracker.t_llm_first = 100.650  # LLM first token: 400ms after STT
    tracker.t_tts_audio_first = 100.900  # TTS first byte: 250ms after LLM (Total: 900ms)

    tracker.on_first_tts_chunk("సరే అండి.")
    tracker.current_user_text = "What is the price of 2BHK?"
    tracker.current_agent_text = "2BHK starts around 95 lakhs."

    await tracker.complete_turn()

    mock_api.log_call_event.assert_called_once()
    call_id, event_type, payload = mock_api.log_call_event.call_args[0]

    assert call_id == "call_lat_123"
    assert event_type == "turn_completed"
    assert payload["caller_transcript"] == "What is the price of 2BHK?"
    assert payload["agent_text"] == "2BHK starts around 95 lakhs."
    assert payload["first_tts_chunk"] == "సరే అండి."
    assert payload["had_tool_call"] is False

    timings = payload["timings_ms"]
    assert timings["eou"] == 0
    assert timings["stt"] == 250
    assert timings["llm_ttft"] == 400
    assert timings["tts_ttfb"] == 250
    assert timings["total"] == 900
    assert timings["time_to_first_audio"] == 900
    assert timings["end_of_caller_speech_to_stt_final"] == 250

    settings = payload["settings"]
    assert settings["stt_mode"] == "sarvam:saaras:fast:te-IN"
    assert settings["llm_model"] == "sarvam-105b-conversations"
    assert settings["tts_voice"] == "ananya"
    assert settings["tts_pace"] == 1.0


@pytest.mark.asyncio
async def test_livekit_metrics_matching_and_tool_call(capsys):
    mock_api = AsyncMock(spec=ApiClient)
    tracker = TurnMetricsTracker("call_lk_456", mock_api, tts_pace=1.1)

    # Simulate LiveKit metrics objects
    class FakeEOU:
        speech_id = "speech_1"
        end_of_utterance_delay = 0.320
        transcription_delay = 0.180
        timestamp = 1000.500

    class FakeLLM:
        speech_id = "speech_1"
        ttft = 0.450
        prompt_tokens = 120
        completion_tokens = 30
        timestamp = 1000.950

    class FakeTTS:
        speech_id = "speech_1"
        ttfb = 0.380
        characters_count = 65
        timestamp = 1001.330

    tracker.on_eou_metrics(FakeEOU())
    tracker.on_stt_final_transcript("లొకేషన్ ఎక్కడ అండి?")
    tracker.on_tool_called()
    tracker.on_llm_metrics(FakeLLM())
    tracker.on_tts_text("లొకేషన్ తెల్లాపూర్ అండి.")
    tracker.on_tts_metrics(FakeTTS())

    await tracker.complete_turn("speech_1")

    # Check console print format:
    # [turn 1] eou=320ms stt=180ms llm_ttft=450ms tts_ttfb=380ms total=1150ms tool=yes
    captured = capsys.readouterr().out
    assert "[turn 1] eou=320ms stt=180ms llm_ttft=450ms tts_ttfb=380ms" in captured
    assert "tool=yes" in captured

    call_id, event_type, payload = mock_api.log_call_event.call_args[0]
    assert call_id == "call_lk_456"
    assert payload["had_tool_call"] is True
    assert payload["timings_ms"]["eou"] == 320
    assert payload["timings_ms"]["stt"] == 180
    assert payload["timings_ms"]["llm_ttft"] == 450
    assert payload["timings_ms"]["tts_ttfb"] == 380
    # total = 1001.330 - (1000.500 - 0.320) = 1001.330 - 1000.180 = 1.150s = 1150ms
    assert payload["timings_ms"]["total"] == 1150
    assert payload["settings"]["tts_pace"] == 1.1


def test_clean_plain_text():
    from agent.metrics_tracker import clean_plain_text

    assert clean_plain_text(None) == ""
    assert clean_plain_text("నమస్కారం అండి") == "నమస్కారం అండి"
    assert clean_plain_text(["నమస్కారం", "అండి"]) == "నమస్కారం అండి"
    assert clean_plain_text("['నమస్కారం అండి']") == "నమస్కారం అండి"
    assert clean_plain_text('["హలో", "అండి"]') == "హలో అండి"


@pytest.mark.asyncio
async def test_interruption_tracking_stopped_within_300ms():
    mock_api = AsyncMock(spec=ApiClient)
    tracker = TurnMetricsTracker("call_int_123", mock_api)

    # User interrupts at t=10.000, agent stops at t=10.200 (200ms duration <= 300ms)
    tracker.t_interruption_start = 10.000
    with pytest.MonkeyPatch().context() as m:
        m.setattr("time.time", lambda: 10.200)
        await tracker.on_interruption_stopped()

    mock_api.log_call_event.assert_called_once()
    _, event_type, payload = mock_api.log_call_event.call_args[0]
    assert event_type == "call_interruption"
    assert payload["stop_duration_ms"] == 200
    assert payload["stopped_within_300ms"] is True


def test_financial_cost_calculation(monkeypatch):
    mock_api = AsyncMock(spec=ApiClient)
    tracker = TurnMetricsTracker("call_cost_123", mock_api)

    # Set known env rates
    monkeypatch.setenv("SARVAM_STT_RATE_PER_HOUR", "15.0")  # 15 per hour
    monkeypatch.setenv("SARVAM_LLM_INPUT_RATE_PER_M", "10.0")  # 10 per 1M in
    monkeypatch.setenv("SARVAM_LLM_OUTPUT_RATE_PER_M", "30.0")  # 30 per 1M out
    monkeypatch.setenv("SARVAM_TTS_RATE_PER_10K_CHARS", "15.0")  # 15 per 10K chars

    # Set usage
    tracker.stt_audio_seconds = 180.0  # 3 minutes = 0.05 hours -> 0.05 * 15 = 0.75
    tracker.llm_input_tokens = 50_000  # 50K / 1M * 10 = 0.50
    tracker.llm_output_tokens = 10_000  # 10K / 1M * 30 = 0.30 -> total LLM = 0.80
    tracker.tts_characters = 2_000  # 2K / 10K * 15 = 3.00

    costs = tracker.calculate_costs()
    assert costs["cost_stt"] == 0.75
    assert costs["cost_llm"] == 0.80
    assert costs["cost_tts"] == 3.00
    assert costs["cost_telephony"] == 0.0


@pytest.mark.asyncio
async def test_task_spawning_and_draining():
    mock_api = AsyncMock(spec=ApiClient)
    tracker = TurnMetricsTracker("call_drain_123", mock_api)

    tracker.on_first_tts_chunk("హా అండి.")
    tracker.current_agent_text = "వివరాలు చెప్పండి."

    task = tracker.spawn_complete_turn()
    assert len(tracker._pending_tasks) == 1

    await tracker.drain_pending_tasks(timeout=2.0)
    assert len(tracker._pending_tasks) == 0
    assert task.done()
    mock_api.log_call_event.assert_called_once()


def test_cost_tracking_call_844e46a8_recalculation(monkeypatch):
    """Recomputes costs for call 844e46a8 with standard Sarvam pricing.

    Call 844e46a8 had:
    - Duration: 231s
    - STT rate: Rs 27/hr -> 231 / 3600 * 27 = 1.7325
    - LLM rate: Rs 15/M in, Rs 50/M out -> 0.6318
    - Spoken text: 1,686 characters -> 1,686 / 10,000 * 30.0 = Rs 5.058 (previously 0.33)
    """
    mock_api = AsyncMock(spec=ApiClient)
    tracker = TurnMetricsTracker("844e46a8-ac2b-4eba-ad01-3c5d772025ab", mock_api)

    monkeypatch.setenv("SARVAM_STT_RATE_PER_HOUR", "27.0")
    monkeypatch.setenv("SARVAM_LLM_INPUT_RATE_PER_M", "15.0")
    monkeypatch.setenv("SARVAM_LLM_OUTPUT_RATE_PER_M", "50.0")
    monkeypatch.setenv("SARVAM_TTS_RATE_PER_10K_CHARS", "30.0")

    tracker.tts_characters = 1_686
    tracker.llm_input_tokens = 30_000
    tracker.llm_output_tokens = 3_636

    costs = tracker.calculate_costs(call_duration_seconds=231.0)
    assert costs["cost_stt"] == 1.7325
    assert costs["cost_llm"] == 0.6318
    assert costs["cost_tts"] == 5.058
    assert costs["cost_telephony"] == 0.0

    total_cost = round(costs["cost_stt"] + costs["cost_llm"] + costs["cost_tts"], 4)
    assert total_cost == 7.4223


def test_cost_tracking_official_sarvam_published_pricing(monkeypatch):
    """Validates cost computation using the rates published on Sarvam's pricing page (checked 2026-10-20).

    Published rates (also the code defaults when the variables are unset):
    - Speech Recognition (STT): ₹30.0 / hour
    - Sarvam 105B input: ₹15 / 1M tokens (cached input ₹5 / 1M)
    - Sarvam 105B output: ₹60 / 1M tokens
    - Bulbul v3 TTS: ₹30.0 / 10k characters

    For call 844e46a8 (231s, 30k in, 3.636k out, 1,686 chars):
    - STT = (231 / 3600) * 30.0 = 1.9250
    - LLM = (30,000 / 1M * 15) + (3,636 / 1M * 60) = 0.4500 + 0.2182 = 0.6682
    - TTS = (1,686 / 10,000) * 30.0 = 5.0580
    - Total = 7.6512
    """
    for name in (
        "SARVAM_STT_RATE_PER_HOUR",
        "SARVAM_LLM_INPUT_RATE_PER_M",
        "SARVAM_LLM_CACHED_INPUT_RATE_PER_M",
        "SARVAM_LLM_OUTPUT_RATE_PER_M",
        "SARVAM_TTS_RATE_PER_10K_CHARS",
    ):
        monkeypatch.delenv(name, raising=False)  # use the code defaults, not .env
    mock_api = AsyncMock(spec=ApiClient)
    tracker = TurnMetricsTracker("844e46a8-official", mock_api)

    tracker.tts_characters = 1_686
    tracker.llm_input_tokens = 30_000
    tracker.llm_output_tokens = 3_636

    costs = tracker.calculate_costs(call_duration_seconds=231.0)
    assert costs["cost_stt"] == 1.925
    assert costs["cost_llm"] == 0.6682
    assert costs["cost_tts"] == 5.058
    assert costs["cost_telephony"] == 0.0

    total_cost = round(costs["cost_stt"] + costs["cost_llm"] + costs["cost_tts"], 4)
    assert total_cost == 7.6512


def test_cached_tts_clips_cost_zero_and_track_saved_chars(monkeypatch):
    """Cached opening acknowledgements cost 0 but are tracked in chars_saved_by_cache."""
    mock_api = AsyncMock(spec=ApiClient)
    tracker = TurnMetricsTracker("call_cache_test", mock_api)

    monkeypatch.setenv("SARVAM_TTS_RATE_PER_10K_CHARS", "30.0")

    # Cached acknowledgements
    tracker.on_cached_tts("సరే అండి.")  # 9 chars
    tracker.on_cached_tts("మంచిది అండి.")  # 12 chars

    # Live speech
    tracker.on_live_tts("మీకు టూ బీహెచ్కే ఫ్లాట్ కావాలా లేక త్రీ బీహెచ్కే చూస్తున్నారా అండి?")  # 67 chars

    assert tracker.chars_saved_by_cache == 9 + 12  # 21 chars saved
    assert tracker.tts_characters == 67

    costs = tracker.calculate_costs(call_duration_seconds=60.0)
    # 67 chars / 10,000 * 30.0 = 0.201
    assert costs["cost_tts"] == round((67 / 10_000.0) * 30.0, 4)
    # Ensure cached characters did not contribute to cost_tts
    uncached_cost = round(((67 + 21) / 10_000.0) * 30.0, 4)
    assert costs["cost_tts"] < uncached_cost


def test_stt_billed_on_full_call_duration_even_if_speech_shorter(monkeypatch):
    """STT must be billed on the full call duration because audio is streamed continuously."""
    mock_api = AsyncMock(spec=ApiClient)
    tracker = TurnMetricsTracker("call_stt_dur_test", mock_api)

    monkeypatch.setenv("SARVAM_STT_RATE_PER_HOUR", "27.0")

    # Suppose speech was detected for only 15 seconds in a 120-second call
    tracker.stt_audio_seconds = 15.0

    costs = tracker.calculate_costs(call_duration_seconds=120.0)
    # Billable seconds must be max(15.0, 120.0) = 120.0s
    assert tracker.stt_audio_seconds == 120.0
    # 120s = 0.03333 hr -> 0.03333 * 27.0 = 0.9000
    assert costs["cost_stt"] == 0.9


def test_all_speech_components_counted_in_live_tts():
    """All agent utterances (greeting, fillers, fixed lines, goodbye) count towards tts_characters."""
    mock_api = AsyncMock(spec=ApiClient)
    tracker = TurnMetricsTracker("call_components_test", mock_api)

    greeting = "నమస్తే అండి, సురేష్ రెడ్డి గారేనా? నేను ఆరుణ్య డెవలపర్స్ నుంచి మాయ."
    filler = "ఒక్క నిమిషం అండి."
    fixed_line = "సైట్ విజిట్ ప్రతిరోజూ ఉదయం పది గంటల నుంచి సాయంత్రం ఆరు గంటల వరకు ఉంటుంది."
    goodbye = "సరే అండి, ధన్యవాదాలు. మంచి రోజు గడపండి."

    tracker.on_live_tts(greeting)
    tracker.on_live_tts(filler)
    tracker.on_live_tts(fixed_line)
    tracker.on_live_tts(goodbye)

    expected_total = len(greeting) + len(filler) + len(fixed_line) + len(goodbye)
    assert tracker.tts_characters == expected_total


@pytest.mark.asyncio
async def test_finalize_call_logs_tts_cost_summary_event(monkeypatch):
    """finalize_call logs a tts_cost_summary event with billed and saved characters."""
    mock_api = AsyncMock(spec=ApiClient)
    tracker = TurnMetricsTracker("call_final_evt_test", mock_api)

    monkeypatch.setenv("SARVAM_STT_RATE_PER_HOUR", "27.0")
    monkeypatch.setenv("SARVAM_TTS_RATE_PER_10K_CHARS", "30.0")

    tracker.on_cached_tts("సరే అండి.")
    tracker.on_live_tts("ధన్యవాదాలు.")

    await tracker.finalize_call("visit_booked")

    # Check update_call_outcome called
    mock_api.update_call_outcome.assert_called_once()
    cid, payload = mock_api.update_call_outcome.call_args[0]
    assert cid == "call_final_evt_test"
    assert payload["status"] == "completed"
    assert payload["outcome"] == "visit_booked"
    assert payload["cost_tts"] > 0

    # Check log_call_event called with tts_cost_summary
    event_calls = [c[0] for c in mock_api.log_call_event.call_args_list]
    tts_events = [c for c in event_calls if c[1] == "tts_cost_summary"]
    assert len(tts_events) == 1
    cid_evt, evt_type, evt_data = tts_events[0]
    assert cid_evt == "call_final_evt_test"
    assert evt_type == "tts_cost_summary"
    assert evt_data["tts_characters_billed"] == len("ధన్యవాదాలు.")
    assert evt_data["chars_saved_by_cache"] == len("సరే అండి.")
    assert evt_data["cost_tts"] == round((len("ధన్యవాదాలు.") / 10_000.0) * 30.0, 4)


def test_llm_prompt_caching_cost_calculation(monkeypatch):
    """Cached input tokens are billed at SARVAM_LLM_CACHED_INPUT_RATE_PER_M (₹10.98/1M)

    Uncached input tokens are billed at SARVAM_LLM_INPUT_RATE_PER_M (₹29.28/1M).
    Output tokens are billed at SARVAM_LLM_OUTPUT_RATE_PER_M (₹73.20/1M).
    """
    mock_api = AsyncMock(spec=ApiClient)
    tracker = TurnMetricsTracker("call_cache_cost", mock_api)

    monkeypatch.setenv("SARVAM_STT_RATE_PER_HOUR", "30.0")
    monkeypatch.setenv("SARVAM_LLM_INPUT_RATE_PER_M", "29.28")
    monkeypatch.setenv("SARVAM_LLM_CACHED_INPUT_RATE_PER_M", "10.98")
    monkeypatch.setenv("SARVAM_LLM_OUTPUT_RATE_PER_M", "73.2")
    monkeypatch.setenv("SARVAM_TTS_RATE_PER_10K_CHARS", "30.0")

    # 100K total input tokens: 70K cached, 30K uncached; 10K output tokens
    tracker.llm_input_tokens = 100_000
    tracker.llm_cached_tokens = 70_000
    tracker.llm_output_tokens = 10_000

    costs = tracker.calculate_costs(call_duration_seconds=60.0)

    # Uncached input: 30,000 / 1M * 29.28 = 0.8784
    # Cached input: 70,000 / 1M * 10.98 = 0.7686
    # Output: 10,000 / 1M * 73.2 = 0.7320
    # Expected LLM cost = 0.8784 + 0.7686 + 0.7320 = 2.3790
    expected_cost_llm = round(
        (30_000 / 1_000_000.0 * 29.28) + (70_000 / 1_000_000.0 * 10.98) + (10_000 / 1_000_000.0 * 73.2),
        4,
    )
    assert costs["cost_llm"] == expected_cost_llm
    assert costs["cost_llm"] == 2.379

    # Compare with fully uncached: 100K uncached would cost (100K * 29.28/1M) + 0.7320 = 2.928 + 0.732 = 3.660
    uncached_total_llm = round((100_000 / 1_000_000.0 * 29.28) + (10_000 / 1_000_000.0 * 73.2), 4)
    assert costs["cost_llm"] < uncached_total_llm
    # Savings: 3.660 - 2.379 = 1.281 (approx 35% savings)
    assert round(uncached_total_llm - costs["cost_llm"], 4) == 1.281


@pytest.mark.asyncio
async def test_llm_metrics_captures_prompt_cached_tokens(capsys):
    """on_llm_metrics extracts prompt_cached_tokens and reports cached vs uncached."""
    mock_api = AsyncMock(spec=ApiClient)
    tracker = TurnMetricsTracker("call_cached_metrics", mock_api)

    class FakeLLMMetricsWithCache:
        speech_id = "speech_c1"
        ttft = 0.350
        prompt_tokens = 1500
        prompt_cached_tokens = 1200
        completion_tokens = 45
        timestamp = 2000.0

    tracker.on_llm_metrics(FakeLLMMetricsWithCache())
    assert tracker.llm_input_tokens == 1500
    assert tracker.llm_cached_tokens == 1200
    assert tracker.llm_output_tokens == 45

    await tracker.complete_turn("speech_c1")

    # Check console print contains token telemetry
    out = capsys.readouterr().out
    assert "tokens: in=1500 (cached=1200, uncached=300) out=45" in out

    # Check event payload contains token breakdown
    call_id, event_type, payload = mock_api.log_call_event.call_args[0]
    assert call_id == "call_cached_metrics"
    assert event_type == "turn_completed"
    assert payload["llm_tokens"]["input"] == 1500
    assert payload["llm_tokens"]["cached"] == 1200
    assert payload["llm_tokens"]["uncached"] == 300
    assert payload["llm_tokens"]["output"] == 45
    assert payload["cumulative_llm_tokens"]["input"] == 1500
    assert payload["cumulative_llm_tokens"]["cached"] == 1200
    assert payload["cumulative_llm_tokens"]["uncached"] == 300


@pytest.mark.asyncio
async def test_finalize_call_logs_llm_cost_summary_with_cached_tokens():
    """finalize_call logs an llm_cost_summary event with cached vs uncached breakdown."""
    mock_api = AsyncMock(spec=ApiClient)
    tracker = TurnMetricsTracker("call_final_llm_test", mock_api)

    tracker.llm_input_tokens = 4000
    tracker.llm_cached_tokens = 3200
    tracker.llm_output_tokens = 150

    await tracker.finalize_call("visit_booked")

    mock_api.update_call_outcome.assert_called_once()
    _, outcome_payload = mock_api.update_call_outcome.call_args[0]
    assert outcome_payload["tokens_llm_input"] == 4000
    assert outcome_payload["tokens_llm_cached"] == 3200
    assert outcome_payload["tokens_llm_uncached"] == 800
    assert outcome_payload["tokens_llm_output"] == 150

    # Verify llm_cost_summary event was logged
    event_calls = [c[0] for c in mock_api.log_call_event.call_args_list]
    llm_events = [c for c in event_calls if c[1] == "llm_cost_summary"]
    assert len(llm_events) == 1
    llm_event_data = llm_events[0][2]
    assert llm_event_data["llm_input_tokens_total"] == 4000
    assert llm_event_data["llm_cached_tokens"] == 3200
    assert llm_event_data["llm_uncached_tokens"] == 800
    assert llm_event_data["llm_output_tokens"] == 150
    assert llm_event_data["cost_llm"] > 0


def test_system_prompt_static_prefix_is_byte_identical_across_calls():
    """The static rules, examples, and project facts prefix must be 100% byte-identical

    across calls with different dates, times, lead names, and lead sources.
    Only the trailing dynamic call context at the END should differ.
    """
    import json
    import subprocess
    from pathlib import Path

    api_dir = Path(__file__).resolve().parents[2] / "api"

    # Fetch REAL_ESTATE_SYSTEM_PROMPT from real_estate_prompt.ts via node
    node_script = """
    const { REAL_ESTATE_SYSTEM_PROMPT, VENNELA_HEIGHTS_PROJECT_FACTS } = require('./dist/prompts/real_estate_prompt.js');
    console.log(JSON.stringify({ prompt: REAL_ESTATE_SYSTEM_PROMPT, facts: VENNELA_HEIGHTS_PROJECT_FACTS }));
    """
    res = subprocess.run(
        ["node", "-e", node_script],
        cwd=api_dir,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if res.returncode != 0:
        # Fallback to direct reading or tsx if dist not built
        res = subprocess.run(
            [
                "npx",
                "tsx",
                "-e",
                "import { REAL_ESTATE_SYSTEM_PROMPT, VENNELA_HEIGHTS_PROJECT_FACTS } from './src/prompts/real_estate_prompt'; console.log(JSON.stringify({ prompt: REAL_ESTATE_SYSTEM_PROMPT, facts: VENNELA_HEIGHTS_PROJECT_FACTS }));",
            ],
            cwd=api_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )

    data = json.loads(res.stdout)
    template = data["prompt"]
    facts = data["facts"]

    # Call 1: Morning call for Ramesh from website
    call1 = template.format(
        lead_name="రమేష్",
        lead_source="website",
        project_name="వెన్నెల హైట్స్",
        company_name="ఆరుణ్య డెవలపర్స్",
        agent_name="మాయ",
        project_facts=facts,
        current_datetime_header="CURRENT DATE & TIME (Asia/Kolkata):\n- Today's Date: 2026-10-01\n- Weekday: Thursday (గురువారం)\n- Current Time: 10:15 IST",
        current_date="2026-10-01",
        current_weekday="Thursday (గురువారం)",
        current_time="10:15",
    )

    # Call 2: Evening call for Priya from property_portal
    call2 = template.format(
        lead_name="ప్రియ",
        lead_source="property_portal",
        project_name="వెన్నెల హైట్స్",
        company_name="ఆరుణ్య డెవలపర్స్",
        agent_name="మాయ",
        project_facts=facts,
        current_datetime_header="CURRENT DATE & TIME (Asia/Kolkata):\n- Today's Date: 2026-10-02\n- Weekday: Friday (శుక్రవారం)\n- Current Time: 17:45 IST",
        current_date="2026-10-02",
        current_weekday="Friday (శుక్రవారం)",
        current_time="17:45",
    )

    split_marker = "CURRENT CALL CONTEXT (DYNAMIC - AT END FOR PROMPT CACHING):"
    assert split_marker in call1
    assert split_marker in call2

    prefix1, suffix1 = call1.split(split_marker)
    prefix2, suffix2 = call2.split(split_marker)

    # CRITICAL: The entire prefix must be byte-identical!
    assert prefix1 == prefix2
    # Verify the prefix contains the static rules, examples, and project facts
    assert "MANDATORY RULES:" in prefix1
    assert "STRICT TELUGU SCRIPT ONLY" in prefix1
    assert "ఉదాహరణ సంభాషణలు:" in prefix1
    assert "PROJECT FACTS:" in prefix1
    assert "తెల్లాపూర్" in prefix1

    # Verify the dynamic parts differ and appear only in the suffix
    assert suffix1 != suffix2
    assert "రమేష్" in suffix1 and "రమేష్" not in suffix2
    assert "ప్రియ" in suffix2 and "ప్రియ" not in suffix1
    assert "10:15 IST" in suffix1
    assert "17:45 IST" in suffix2


@pytest.mark.asyncio
async def test_turn_timestamp_reset_prevents_leaking():
    """Verify that per-turn timestamps (including cached_frame_pushed) are reset every turn."""
    mock_api = AsyncMock(spec=ApiClient)
    tracker = TurnMetricsTracker("call_test_reset", mock_api)

    # Turn 1: has cached frame pushed
    tracker.on_user_speech_started()
    tracker.on_stt_final_transcript("హలో అండి")
    tracker.on_cached_frame_pushed()
    assert tracker.t_cached_frame_pushed is not None
    await tracker.complete_turn()

    # After turn completes, timestamps must be completely reset
    assert tracker.t_cached_frame_pushed is None
    assert tracker.t_eou is None
    assert tracker.t_first_sentence_ready is None

    # Turn 2: live TTS (uncached), starts clean
    tracker.on_user_speech_started()
    assert tracker.t_cached_frame_pushed is None
    # Cached frame must NOT leak into turn 2
    assert tracker.t_cached_frame_pushed is None


@pytest.mark.asyncio
async def test_playout_start_and_instant_ack_recorded():
    """Verify playout_start and instant_ack are recorded in TurnTiming and payload."""
    mock_api = AsyncMock(spec=ApiClient)
    tracker = TurnMetricsTracker("call_test_ack", mock_api)

    tracker.on_user_speech_started()
    tracker.on_instant_ack_played("సరే అండి.")
    tracker.on_agent_speaking_started()

    speech_id = tracker.active_speech_id or "default"
    timing = tracker.turn_timings[speech_id]
    assert timing.instant_ack_played == "సరే అండి."
    assert timing.t_playout_started is not None

    tracker.on_tts_text("మా వెన్నెల హైట్స్ తెల్లాపూర్ లో ఉంది.")
    await tracker.complete_turn(speech_id)

    call_id, event_type, payload = mock_api.log_call_event.call_args[0]
    assert payload["instant_ack_played"] == "సరే అండి."
    assert payload["timings_ms"]["playout_start"] is not None


def test_telephony_cost_unset_rate_returns_none(monkeypatch, caplog):
    """When TELEPHONY_RATE_PER_MINUTE is unset, cost_telephony is None and WARN is logged."""
    import logging
    mock_api = AsyncMock(spec=ApiClient)
    tracker = TurnMetricsTracker("call_telephony_unset", mock_api, is_telephony=True)

    monkeypatch.delenv("TELEPHONY_RATE_PER_MINUTE", raising=False)
    with caplog.at_level(logging.WARNING):
        costs = tracker.calculate_costs(call_duration_seconds=75.0)

    assert costs["cost_telephony"] is None
    assert any("TELEPHONY_RATE_PER_MINUTE not set" in record.message for record in caplog.records)


def test_telephony_cost_pulse_60(monkeypatch):
    """When pulse is 60s, a 75s call is billed as 2 pulses (120s = 2 mins) * rate."""
    mock_api = AsyncMock(spec=ApiClient)
    tracker = TurnMetricsTracker("call_telephony_pulse60", mock_api, is_telephony=True)

    monkeypatch.setenv("TELEPHONY_RATE_PER_MINUTE", "0.60")
    monkeypatch.setenv("TELEPHONY_BILLING_PULSE_SECONDS", "60")

    costs = tracker.calculate_costs(call_duration_seconds=75.0)
    # ceil(75 / 60) * (60 / 60) * 0.60 = 2 * 1 * 0.60 = 1.20
    assert costs["cost_telephony"] == 1.20


def test_telephony_cost_pulse_1(monkeypatch):
    """When pulse is 1s, a 75s call is billed as 75 pulses (75 / 60 mins) * rate."""
    mock_api = AsyncMock(spec=ApiClient)
    tracker = TurnMetricsTracker("call_telephony_pulse1", mock_api, is_telephony=True)

    monkeypatch.setenv("TELEPHONY_RATE_PER_MINUTE", "0.60")
    monkeypatch.setenv("TELEPHONY_BILLING_PULSE_SECONDS", "1")

    costs = tracker.calculate_costs(call_duration_seconds=75.0)
    # ceil(75 / 1) * (1 / 60) * 0.60 = 75 * 0.01 = 0.75
    assert costs["cost_telephony"] == 0.75

