"""Run from agent/: python -m agent.evals.voice_roundtrip --live OUTPUT.wav

Uses paid providers with the synthetic evaluation project. No dialer or CRM tools.
"""
import argparse
import asyncio
import logging
import os
import re
import time
import wave
from contextlib import AsyncExitStack
from pathlib import Path
from unittest.mock import patch

from dotenv import load_dotenv

CASES = [
    ("te-IN", "అవునండి, సురేష్ మాట్లాడుతున్నాను. టూ బీ హెచ్ కే చూస్తున్నాను. స్టార్టింగ్ ప్రైస్ ఎంత?"),
    ("te-IN", "నా బడ్జెట్ ఎనభై ఐదు లక్షలే అండి. ఆ రేటుకి వస్తుందా?"),
    ("en-IN", "Can you explain in English please? Is car parking included in the price?"),
    ("en-IN", "What is the booking amount? Please don't book anything yet."),
    ("te-IN", "తెలుగులో చెప్పండి. బుకింగ్ అమౌంట్ ఎంత? ఇప్పుడే బుక్ చేయకండి."),
    ("te-IN", "సరే అండి, ఇంట్లో మాట్లాడి ఆలోచించుకుంటాను. ఇప్పటికి ఇంతే, థాంక్యూ."),
]


def display(label, text):
    print(label, re.sub(r"(?:\d[\s-]*){8,}", "[redacted]", text), flush=True)


def company_words_match(name: str, transcript: str) -> bool:
    """Ignore ASR punctuation between words, preserving Telugu vowel signs."""
    words = [re.escape(word) for word in name.split()]
    if not words:
        return False
    phrase = r"[\s,.;:!?।]+".join(words)
    return bool(re.search(rf"(?<![\w\u0c00-\u0c7f]){phrase}(?![\w\u0c00-\u0c7f])", transcript, re.I))


async def run(path, pronunciation=None, greeting_only=False, greeting_repeats=1, second_project=False):
    logging.disable(logging.CRITICAL)
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
    from agent.evals.run import build_test_context, format_system_prompt, get_greeting_text
    from agent.main import EchoGuard, TeluguVoiceAgent, spoken_name_spellings
    from agent.normalizer import bind_call_names, normalize_speech
    from agent.providers.cartesia import SINDHU_VOICE_ID, CartesiaTTSProvider, call_pace, call_voice, local_profile
    from agent.providers.sarvam import SarvamLLMProvider, SarvamSTTProvider, SarvamTTSProvider, switch_tts_language
    from agent.training_grounding import validate_response_claims
    from livekit import rtc
    from livekit.agents import Agent, llm, utils
    from livekit.plugins.cartesia.tts import _to_cartesia_options

    context = build_test_context("S26" if second_project else None)
    if second_project:
        context.update(tenant_id="eval-other", voice="divya")
    else:
        context["tenant_id"] = "00000000-0000-0000-0000-000000000001"
    if pronunciation:
        context["company_name_pronunciation_te"] = pronunciation
    prompt = format_system_prompt(context)
    if context["project_facts"] not in prompt:
        raise ValueError("Evaluation template missing project facts")
    agent = TeluguVoiceAgent(prompt, "audio-eval", None, EchoGuard(), None, None, None, context=context)
    controller = agent.language_controller
    bind_call_names(await spoken_name_spellings(context))
    chat = llm.ChatContext()
    chat.add_message(role="system", content=prompt)
    greeting = get_greeting_text(context)
    chat.add_message(role="assistant", content=greeting)
    async with utils.http_context.open(), AsyncExitStack() as stack:
        out = stack.enter_context(path.open("xb"))
        wav = stack.enter_context(wave.open(out, "wb"))
        wav.setparams((1, 2, 8000, 0, "NONE", "NONE"))
        model = SarvamLLMProvider().create_llm()
        stt = SarvamSTTProvider().create_stt(language="te-IN", sample_rate=8000)
        stack.push_async_callback(model.aclose)
        stack.push_async_callback(stt.aclose)
        project_voice = call_voice(context, context.get("voice") or os.environ.get("TTS_VOICE", ""))
        speaker = CartesiaTTSProvider().create_tts(
            voice=project_voice, language="te-IN", sample_rate=8000, pace=call_pace("te-IN", 0.92),
        )
        stack.push_async_callback(speaker.aclose)

        async def speak(provider, text, lang):
            display(type(provider).__name__, text)
            if provider is speaker:
                switch_tts_language(speaker, lang, telugu_voice=project_voice)
                if local_profile():
                    wire = _to_cartesia_options(speaker._opts, streaming=True)
                    assert wire["model_id"] == "sonic-3.6" and wire["voice"]["id"] == SINDHU_VOICE_ID
                    assert wire["language"] == {"te-IN": "te", "en-IN": "en-IN"}[lang]
                    print("Verified Sindhu stream:", wire["language"], flush=True)
                async with speaker.stream() as audio:
                    audio.push_text(text)
                    audio.end_input()
                    frame = rtc.combine_audio_frames([event.frame async for event in audio])
            else:
                voice = provider.create_tts(language=lang, sample_rate=8000)
                try:
                    async with voice.synthesize(text) as audio:
                        frame = await audio.collect()
                finally:
                    await voice.aclose()
            assert frame.sample_rate == 8000 and frame.num_channels == 1
            wav.writeframes(bytes(frame.data))
            wav.writeframes(bytes(6400))
            return frame

        async def reply(text, lang):
            spoken = normalize_speech(text, language=lang)
            frame = await speak(speaker, spoken, lang)
            check = await stt.recognize(frame, language=lang)
            display("Reply audio decoded:", check.alternatives[0].text)
            return check.alternatives[0].text

        requests = 0
        async def live_model(_agent, turn, _tools, _settings):
            nonlocal requests
            requests += 1
            # Replace only the LiveKit room adapter, leaving the worker's
            # prompt construction and empty-stream recovery in the path.
            async with model.chat(chat_ctx=turn) as stream:
                async for chunk in stream:
                    yield chunk

        hits = word_hits = 0
        for _ in range(greeting_repeats):
            transcript = await reply(greeting, "te-IN")
            hits += context["company_name"] in transcript
            word_hits += company_words_match(context["company_name"], transcript)
        print("Exact company matches:", hits, "/", greeting_repeats, flush=True)
        print("Company words matched:", word_hits, "/", greeting_repeats, flush=True)
        if greeting_only:
            return
        failures = 0
        cases = CASES if not second_project else CASES[2:5]
        for lang, customer in cases:
            frame = await speak(SarvamTTSProvider(), customer, lang)
            start = time.monotonic()
            heard = (await stt.recognize(frame, language=controller.stt_language)).alternatives[0].text
            display("Heard:", heard)
            if not heard.strip():
                raise ValueError("empty transcript")
            controller.process_caller_turn(heard)
            target = controller.active_language
            print("Selected language:", target, flush=True)
            chat.add_message(role="user", content=heard)
            previous_requests = requests
            with patch.object(Agent.default, "llm_node", live_model):
                chunks = [c async for c in agent.llm_node(chat, [], None)]
            answer = "".join(c if isinstance(c, str) else getattr(getattr(c, "delta", None), "content", "") or ""
                             for c in chunks).strip()
            if not answer:
                failures += 1
                print("Empty answer")
                continue
            print("Batch STT + response seconds:", round(time.monotonic() - start, 2), flush=True)
            print("Model requests:", requests - previous_requests, flush=True)
            display("Draft:", answer)
            result = validate_response_claims(
                answer, agent._training_spec, language=target, caller_text=heard,
                active_offering=agent.conversation_memory.active_offering or agent._last_flat_type,
            )
            spoken = result.spoken
            print("Guard blocked:", result.blocked, [r.split(":")[0] for r in result.reasons], flush=True)
            chat.add_message(role="assistant", content=spoken)
            try:
                await reply(spoken, target)
            except Exception as error:
                failures += 1
                print("Reply audio error:", type(error).__name__, getattr(error, "status_code", ""), flush=True)
        if failures:
            raise RuntimeError("Incomplete audio turns")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", type=Path, required=True)
    parser.add_argument("--pronunciation", help="Telugu pronunciation of the demo company name")
    parser.add_argument("--greeting-only", action="store_true")
    parser.add_argument("--second-project", action="store_true")
    parser.add_argument("--greeting-repeats", type=int, choices=range(1, 6), default=1)
    args = parser.parse_args()
    try:
        asyncio.run(asyncio.wait_for(run(
            args.live, args.pronunciation, args.greeting_only, args.greeting_repeats, args.second_project
        ), timeout=180))
    except Exception as error:
        import traceback
        for entry in traceback.extract_tb(error.__traceback__)[-6:]:
            print(Path(entry.filename).name, entry.lineno, entry.name)
        print(type(error).__name__, getattr(error, "status_code", ""))
        raise SystemExit(1) from None
