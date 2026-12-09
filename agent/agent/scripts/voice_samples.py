"""Telugu voice samples for choosing the agent's voice by ear: the same replies in each voice and temperature.

Each sample is five typical agent replies (run through the call's TTS normalizer, as on a live call) with a short
pause between them, at 8 kHz by default so it sounds like the phone. These sentences are listening material only;
on calls every word still comes from the LLM.

Usage (from agent/):
    .venv/bin/python -m agent.scripts.voice_samples --out /path/to/samples
    .venv/bin/python -m agent.scripts.voice_samples --out /tmp/s --voices kavitha,priya --temperatures 0.6,0.72

Writes <out>/<voice>_t<temperature>_p<pace>.wav. Needs SARVAM_API_KEY in agent/.env. Costs Sarvam TTS credits
(about 300 characters per sample).
"""

import argparse
import asyncio
import base64
import io
import os
import wave
from pathlib import Path

import httpx
from dotenv import load_dotenv

AGENT_ROOT = Path(__file__).resolve().parents[2]  # agent/
load_dotenv(AGENT_ROOT / ".env")

from agent.normalizer import bind_speech_language, normalize_text  # noqa: E402

SARVAM_TTS = "https://api.sarvam.ai/text-to-speech"
REPLIES = [
    "అవునండి, మా ప్రాజెక్ట్ కోకాపేట్ లో ఉంది, ఔటర్ రింగ్ రోడ్డు కి పది నిమిషాలు అండి.",
    "తప్పకుండా సార్, 2 BHK 1250 sqft నుంచి మొదలవుతుంది, 85 lakhs నుంచి ఉంటుంది.",
    "ఆ చెప్పండి సార్, మీ budget సుమారుగా ఎంత అనుకుంటున్నారు?",
    "చూడండి సార్, gated community, clubhouse, swimming pool అన్నీ ఉన్నాయి. మీరు ఈ వారం site visit కి రాగలరా?",
    "సరే అండి, శనివారం ఉదయం పదకొండు గంటలకి బుక్ చేశాను, location WhatsApp లో పంపుతాను.",
]
PAUSE_MS = 700


async def synth(http: httpx.AsyncClient, key: str, text: str, voice: str, temperature: float, pace: float,
                sample_rate: int) -> bytes:
    """16-bit mono PCM from Sarvam's REST TTS (bulbul:v3)."""
    payload = {"inputs": [text], "target_language_code": "te-IN", "speaker": voice, "model": "bulbul:v3",
               "pace": pace, "temperature": temperature, "speech_sample_rate": sample_rate}
    for attempt in range(6):
        r = await http.post(SARVAM_TTS, json=payload, headers={"api-subscription-key": key})
        if r.status_code == 429 and attempt < 5:
            await asyncio.sleep(2 ** attempt + 1)
            continue
        r.raise_for_status()
        with wave.open(io.BytesIO(base64.b64decode(r.json()["audios"][0]))) as w:
            return w.readframes(w.getnframes())
    raise RuntimeError("TTS retries exhausted")


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--voices", default="kavitha,priya,neha,tanya")
    ap.add_argument("--temperatures", default="0.6,0.72")
    ap.add_argument("--pace", type=float, default=float(os.environ.get("TTS_PACE", "1.05")))
    ap.add_argument("--sample-rate", type=int, default=8000, help="8000 = as on the phone")
    args = ap.parse_args()

    key = os.environ["SARVAM_API_KEY"]
    bind_speech_language({"lang": "te-IN"})
    texts = [normalize_text(t) for t in REPLIES]
    silence = b"\x00\x00" * int(args.sample_rate * PAUSE_MS / 1000)
    args.out.mkdir(parents=True, exist_ok=True)

    async with httpx.AsyncClient(timeout=60) as http:
        for voice in args.voices.split(","):
            for temperature in (float(t) for t in args.temperatures.split(",")):
                pcm = b""
                for text in texts:
                    pcm += await synth(http, key, text, voice, temperature, args.pace, args.sample_rate) + silence
                path = args.out / f"{voice}_t{temperature:g}_p{args.pace:g}.wav"
                with wave.open(str(path), "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(args.sample_rate)
                    w.writeframes(pcm)
                print(f"wrote {path}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
