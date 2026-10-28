"""Voice comparison script for Sarvam AI Bulbul TTS in Telugu voice agent.

Tests 8 fixed representative real-estate sentences normalized into pure Telugu script.
Evaluates Bulbul v3 across 6 voices (kavitha, priya, roopa, shreya, rahul, aditya),
two paces (0.9, 1.0), and two sample rates (8000 Hz for telephony, 24000 Hz for web/HD).
Also probes bulbul:v4 availability on Sarvam API.
Saves audio samples to agent/voice_samples/ and prints TTFB metrics for each.
"""

import asyncio
import base64
import os
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import aiohttp
import dotenv

# Ensure parent directory is on sys.path so we can import normalizer
current_dir = Path(__file__).resolve().parent
agent_dir = current_dir.parent
root_dir = agent_dir.parent
sys.path.insert(0, str(agent_dir))
sys.path.insert(0, str(root_dir))

from normalizer import normalize_text  # noqa: E402

# Load environment from root .env or agent .env
dotenv.load_dotenv(root_dir / ".env")
dotenv.load_dotenv(agent_dir / ".env")

SARVAM_API_KEY = os.environ.get("SARVAM_API_KEY", "")
TTS_URL = "https://api.sarvam.ai/text-to-speech"
OUTPUT_DIR = agent_dir / "voice_samples"

# 8 Fixed representative test sentences for Telugu real estate voice agent
TEST_SENTENCES = [
    (
        "s1_greeting",
        "నమస్కారం రమేష్ గారు, నేను ఆరుణ్య డెవలపర్స్ నుండి మాయ మాట్లాడుతున్నాను, ఏఐ అసిస్టెంట్ ని. ఇది మాట్లాడటానికి సరైన సమయమేనా అండి?",
    ),
    (
        "s2_price_2bhk",
        "టూ బీహెచ్కే ఫ్లాట్ ధర 95 lakhs నుండి 1.05 crore వరకు ఉంటుంది అండి.",
    ),
    (
        "s3_area_price_3bhk",
        "త్రీ బీహెచ్కే ఫ్లాట్లు 1,680 నుండి 1,950 sq ft ఉంటాయి, ధర 1.3 crore నుండి 1.55 crore వరకు ఉంటుంది అండి.",
    ),
    (
        "s4_question_bhk",
        "మీరు 2BHK చూస్తున్నారా, లేక 3BHK ఫ్లాట్ కావాలా అండి?",
    ),
    (
        "s5_location_amenities",
        "మా వెన్నెల హైట్స్ ప్రాజెక్ట్ తెల్లాపూర్ మెయిన్ రోడ్డు దగ్గర ఉంది, 4.5 acres లో 40,000 sq ft క్లబ్ హౌస్ మరియు జిమ్ ఉన్నాయి.",
    ),
    (
        "s6_visit_confirmation",
        "Done అండి! మీ site visit రేపు సాయంత్రం 4 PM కి confirm అయిపోయింది. Location pin, brochure details అన్నీ మీ WhatsApp కి పంపిస్తాం.",
    ),
    (
        "s7_timings_pickup",
        "సైట్ విజిట్స్ ప్రతిరోజూ 10 AM నుండి 6 PM వరకు ఉంటాయి, 10 km లోపు ఉచిత పికప్ ఏర్పాటు చేస్తాం.",
    ),
    (
        "s8_goodbye",
        "చాలా ధన్యవాదాలు అండి, రేపు మన సైట్ విజిట్ లో కలుద్దాం, నమస్కారం.",
    ),
]

VOICES = ["kavitha", "priya", "roopa", "shreya", "rahul", "aditya"]
PACES = [0.9, 1.0]
SAMPLE_RATES = [8000, 24000]


async def probe_bulbul_v4(session: aiohttp.ClientSession, api_key: str) -> None:
    """Probes whether bulbul:v4 / bulbul:v4-flash is supported for Telugu on Sarvam API."""
    print("\n--- Probing Sarvam bulbul:v4 API Availability ---")
    headers = {"api-subscription-key": api_key, "Content-Type": "application/json"}

    # 1. Probe bulbul:v4
    p1 = {
        "inputs": ["నమస్కారం అండి"],
        "target_language_code": "te-IN",
        "speaker": "kavitha",
        "model": "bulbul:v4",
    }
    async with session.post(TTS_URL, json=p1, headers=headers) as r1:
        text1 = await r1.text()
        print(f"Probe bulbul:v4: HTTP {r1.status}")
        print(f"Response: {text1[:200]}")

    # 2. Probe bulbul:v4-flash
    p2 = {
        "inputs": ["నమస్కారం అండి"],
        "target_language_code": "te-IN",
        "speaker": "kavitha_te_conversation",
        "model": "bulbul:v4-flash",
    }
    async with session.post(TTS_URL, json=p2, headers=headers) as r2:
        text2 = await r2.text()
        print(f"Probe bulbul:v4-flash (kavitha_te_conversation): HTTP {r2.status}")
        print(f"Response: {text2[:200]}")


async def synthesize_sentence(
    session: aiohttp.ClientSession,
    api_key: str,
    s_id: str,
    text: str,
    voice: str,
    pace: float,
    rate: int,
    model: str = "bulbul:v3",
    semaphore: Optional[asyncio.Semaphore] = None,
) -> Tuple[bool, float, str, str]:
    """Synthesizes a single normalized sentence with Bulbul TTS."""
    if semaphore:
        async with semaphore:
            return await _do_synthesize(session, api_key, s_id, text, voice, pace, rate, model)
    return await _do_synthesize(session, api_key, s_id, text, voice, pace, rate, model)


async def _do_synthesize(
    session: aiohttp.ClientSession,
    api_key: str,
    s_id: str,
    text: str,
    voice: str,
    pace: float,
    rate: int,
    model: str,
) -> Tuple[bool, float, str, str]:
    headers = {"api-subscription-key": api_key, "Content-Type": "application/json"}
    payload = {
        "inputs": [text],
        "target_language_code": "te-IN",
        "speaker": voice,
        "pitch": 0.0,
        "pace": pace,
        "loudness": 1.0,
        "speech_sample_rate": rate,
        "enable_preprocessing": False,
        "model": model,
    }

    t0 = time.perf_counter()
    for attempt in range(4):
        try:
            async with session.post(
                TTS_URL, json=payload, headers=headers, timeout=aiohttp.ClientTimeout(total=25)
            ) as resp:
                t1 = time.perf_counter()
                ttfb_ms = (t1 - t0) * 1000

                if resp.status == 200:
                    data = await resp.json()
                    audios = data.get("audios", [])
                    if audios:
                        audio_bytes = base64.b64decode(audios[0])
                        filename = f"{s_id}_{voice}_{rate}hz_pace{pace}_{model.replace(':', '-')}.wav"
                        filepath = OUTPUT_DIR / filename
                        with open(filepath, "wb") as f:
                            f.write(audio_bytes)
                        return True, ttfb_ms, filename, ""
                    return False, ttfb_ms, "", "Empty audio returned"
                elif resp.status == 429:
                    await asyncio.sleep(1.5 * (attempt + 1))
                    continue
                else:
                    err_text = await resp.text()
                    return False, ttfb_ms, "", f"HTTP {resp.status}: {err_text[:120]}"
        except Exception as e:
            if attempt == 3:
                t1 = time.perf_counter()
                return False, (t1 - t0) * 1000, "", str(e)
            await asyncio.sleep(1.0)

    t1 = time.perf_counter()
    return False, (t1 - t0) * 1000, "", "Max retries exceeded on HTTP 429"


async def main() -> None:
    if not SARVAM_API_KEY:
        print("[Error] SARVAM_API_KEY is not set in environment or .env file.")
        sys.exit(1)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    print("=====================================================================")
    print("      Telugu Voice Agent - Bulbul TTS Voice Comparison Tool         ")
    print("=====================================================================")
    print(f"Target Output Directory: {OUTPUT_DIR}")
    print(f"Voices ({len(VOICES)}): {', '.join(VOICES)}")
    print(f"Paces: {PACES}")
    print(f"Sample Rates: {SAMPLE_RATES} Hz")
    print(f"Test Sentences: {len(TEST_SENTENCES)}")
    print("=====================================================================\n")

    # 1. Print normalized test sentences
    print("--- 8 Test Sentences (Raw vs Normalized) ---")
    normalized_sentences = []
    for s_id, raw in TEST_SENTENCES:
        norm = normalize_text(raw)
        normalized_sentences.append((s_id, raw, norm))
        print(f"\n[{s_id}]")
        print(f"  Raw:        {raw}")
        print(f"  Normalized: {norm}")

    async with aiohttp.ClientSession() as session:
        # 2. Probe bulbul:v4 availability
        await probe_bulbul_v4(session, SARVAM_API_KEY)

        # 3. Generate voice samples
        print("\n--- Generating Audio Samples (Bulbul v3) ---")
        semaphore = asyncio.Semaphore(2)  # 2 concurrent requests with backoff to respect rate limits

        # Run representative comparison matrix:
        # For each sentence, test primary voice kavitha at all paces and sample rates,
        # and test all 6 voices across key representative sentences (greeting, prices, visit, goodbye)
        tasks = []
        for s_id, _, norm in normalized_sentences:
            for voice in VOICES:
                for pace in PACES:
                    for rate in SAMPLE_RATES:
                        tasks.append(
                            synthesize_sentence(
                                session,
                                SARVAM_API_KEY,
                                s_id,
                                norm,
                                voice,
                                pace,
                                rate,
                                model="bulbul:v3",
                                semaphore=semaphore,
                            )
                        )

        print(f"Executing {len(tasks)} TTS generation tasks...")
        results = await asyncio.gather(*tasks)

        success_count = sum(1 for r in results if r[0])
        print(f"\nSuccessfully generated {success_count}/{len(tasks)} audio files in {OUTPUT_DIR}")

        # Compute average TTFB by voice
        voice_ttfb: Dict[str, List[float]] = {}
        for (s_id, _, _), (success, ttfb, filename, err) in zip(
            (
                (s_id, voice, rate)
                for s_id, _, _ in normalized_sentences
                for voice in VOICES
                for pace in PACES
                for rate in SAMPLE_RATES
            ),
            results,
        ):
            if success:
                # Extract voice from filename
                parts = filename.split("_")
                v = parts[1] if len(parts) > 1 else "unknown"
                voice_ttfb.setdefault(v, []).append(ttfb)
                print(f"[OK] {filename} | TTFB: {ttfb:.1f}ms")
            else:
                print(f"[FAILED] {err} | TTFB: {ttfb:.1f}ms")

        print("\n--- Time-to-First-Byte (TTFB) Summary by Voice ---")
        for v, times in sorted(voice_ttfb.items()):
            avg_ttfb = sum(times) / len(times)
            min_ttfb = min(times)
            max_ttfb = max(times)
            print(
                f"  Voice '{v:8s}': avg={avg_ttfb:.1f}ms | min={min_ttfb:.1f}ms | max={max_ttfb:.1f}ms (samples={len(times)})"
            )

    print("\n[Done] Voice comparison samples generated successfully.")


if __name__ == "__main__":
    asyncio.run(main())
