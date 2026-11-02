"""Sample calls for prospects: one per language and business type, made with the real agent.

The agent side is what a live call does: the dynamic business prompt (rendered from the API code),
Sarvam's LLM with the real call tools, the TTS normalizer and the language's voice
(providers/sarvam.py LANGUAGE_VOICES). The customer is an LLM role-play with a male v3 voice. Each
call has one interruption: the customer cuts in mid-sentence, the agent's audio stops there, and its
history keeps only the part that was heard, as on a live call.

Usage (from agent/):
    .venv/bin/python -m agent.scripts.make_demo_calls --out /path/to/demos --languages te-IN,hi-IN,en-IN
    .venv/bin/python -m agent.scripts.make_demo_calls --out /path/to/demos --categories real_estate

Writes <out>/<language>/<category>.mp3 and .json (turns with speaker, text, English gloss, timings).
Needs SARVAM_API_KEY in agent/.env, node (npx tsx) and ffmpeg. Costs Sarvam LLM and TTS credits.
"""

import argparse
import asyncio
import base64
import io
import json
import logging
import os
import re
import subprocess
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional
from unittest.mock import AsyncMock

import httpx
from dotenv import load_dotenv

AGENT_ROOT = Path(__file__).resolve().parents[2]  # agent/
load_dotenv(AGENT_ROOT / ".env")

from agent.known_facts import known_facts_note  # noqa: E402
from agent.main import (  # noqa: E402
    enforce_max_two_sentences,
    format_system_prompt,
    get_greeting_text,
    split_greeting_text,
)
from agent.normalizer import normalize_text  # noqa: E402
from agent.providers.sarvam import voice_for_language  # noqa: E402
from agent.spoken_lines import (  # noqa: E402
    GOODBYE_INSTRUCTION,
    greeting_instruction,
    has_said_goodbye,
    opening_note,
)
from agent.tools import create_call_tools  # noqa: E402
from livekit.agents.llm import utils as llm_utils  # noqa: E402

logger = logging.getLogger("make_demo_calls")

SARVAM = "https://api.sarvam.ai"
SAMPLE_RATE = 24000  # clear audio for listening on a page (live calls are 8 kHz)
CUSTOMER_VOICE = "rahul"  # bulbul:v3 male: easy to tell apart from the agent
GAP_AFTER_AGENT = 0.55  # customer starts answering
GAP_AFTER_CUSTOMER = 0.85  # agent's response time on a live call (end of speech -> first audio)
MAX_AGENT_TURNS = 11

LANGUAGE_NAMES = {
    "te-IN": "Telugu", "hi-IN": "Hindi", "kn-IN": "Kannada", "ta-IN": "Tamil", "ml-IN": "Malayalam",
    "mr-IN": "Marathi", "bn-IN": "Bengali", "gu-IN": "Gujarati", "pa-IN": "Punjabi", "or-IN": "Odia",
    "en-IN": "English (India)",
}


@dataclass
class Category:
    key: str
    title: str
    company: str
    project: str
    lead_source: str
    direction: str
    facts: str
    persona: str
    plan: str
    interrupt: str  # what the customer cuts in to ask
    lead_name: str = ""  # the customer the agent asks for; empty for an inbound call
    visit_hours: tuple[str, str] = ("10:00", "18:00")  # bookable hours for book_site_visit
    local_company: dict[str, str] = field(default_factory=dict)


CATEGORIES: list[Category] = [
    Category(
        key="real_estate",
        title="Apartments: new enquiry",
        company="Sri Lakshmi Homes",
        project="Green Meadows",
        lead_source="website",
        direction="outbound",
        local_company={"te-IN": "శ్రీ లక్ష్మి హోమ్స్", "hi-IN": "श्री लक्ष्मी होम्स"},
        facts=(
            "Sri Lakshmi Homes - Green Meadows apartments, Kokapet, Hyderabad.\n"
            "- 2BHK: 1,250 sq ft, Rs 85 lakhs to 95 lakhs. 3BHK: 1,650 sq ft, Rs 1.15 crore to 1.3 crore.\n"
            "- 3 towers, G+15 floors, 70% open space, clubhouse, swimming pool, gym, children's play area.\n"
            "- RERA approved. Possession December 2027. Home loans from SBI and HDFC.\n"
            "- 1 covered car parking for 2BHK, 2 for 3BHK.\n"
            "- Site visits every day 10 AM to 6 PM; model flat ready at the site."
        ),
        lead_name="Ravi",
        persona="Ravi, 52, a man, a bank employee buying a home for his family; polite and a little careful with money.",
        plan=(
            "confirm who you are; agree to talk; say you are looking for a 3BHK; budget about 1.2 crore; "
            "you want to buy within 6 months; agree to a site visit next Saturday at 11 AM; ask for the location "
            "on WhatsApp; thank them and say goodbye."
        ),
        interrupt="ask whether the project is RERA approved",
    ),
    Category(
        key="plots",
        title="Open plots: land sale",
        company="Sri Lakshmi Homes",
        project="Sunrise Valley plots",
        lead_source="facebook",
        direction="outbound",
        local_company={"te-IN": "శ్రీ లక్ష్మి హోమ్స్", "hi-IN": "श्री लक्ष्मी होम्स"},
        facts=(
            "Sri Lakshmi Homes - Sunrise Valley open plots, Shadnagar (on the Bengaluru highway, 45 minutes "
            "from Hyderabad airport).\n"
            "- Plot sizes: 200 sq yards Rs 24 lakhs, 300 sq yards Rs 36 lakhs (Rs 12,000 per sq yard).\n"
            "- DTCP approved layout, clear title, bank loans available.\n"
            "- 30 ft and 40 ft roads, compound wall, gated entry, water and electricity lines, avenue trees.\n"
            "- Registration within 30 days of full payment. Site visits daily 9 AM to 5 PM, free pickup from "
            "Shamshabad."
        ),
        lead_name="Suresh",
        persona="Suresh, 45, a man, a businessman who wants a plot as an investment; asks direct questions.",
        plan=(
            "confirm who you are; agree to talk; say it is for investment; you want 200 sq yards; budget "
            "around 25 lakhs; ask if pickup is possible; agree to visit next Saturday at 10 AM; say goodbye."
        ),
        interrupt="ask whether the layout is DTCP approved and the title is clear",
        visit_hours=("09:00", "17:00"),
    ),
    Category(
        key="edtech",
        title="Education: course enquiry",
        company="BrightPath Academy",
        project="Data Science course",
        lead_source="website",
        direction="outbound",
        local_company={"te-IN": "బ్రైట్‌పాత్ అకాడమీ", "hi-IN": "ब्राइटपाथ अकैडमी"},
        facts=(
            "BrightPath Academy - Data Science and AI course.\n"
            "- 6 months. Live online batch Rs 45,000; classroom batch in Hyderabad (Ameerpet) Rs 60,000.\n"
            "- EMI from Rs 7,500 per month. Certificate on completion, 3 real projects, placement support with "
            "mock interviews. No coding background needed: the course starts from basics (Excel, Python from "
            "zero).\n"
            "- New batch starts 15 November: weekday evening batch 7-9 PM, weekend batch Saturday-Sunday "
            "10 AM-1 PM.\n"
            "- Free demo class every Saturday 11 AM (online). Counselling call with a senior mentor on request."
        ),
        lead_name="Kiran",
        persona="Kiran, 24, a man, a B.Com graduate working in a call centre who wants to move to IT; unsure about coding.",
        plan=(
            "confirm who you are; agree to talk; say the course is for yourself; you prefer online; ask if "
            "someone without coding can join; ask about EMI; agree to attend the free demo class next "
            "Saturday; say goodbye."
        ),
        interrupt="ask whether there is a certificate and placement help",
    ),
    Category(
        key="hospital_appointment",
        title="Hospital: doctor appointment",
        company="CareWell Hospital",
        project="doctor appointments",
        lead_source="inbound",
        direction="inbound",
        local_company={"te-IN": "కేర్‌వెల్ హాస్పిటల్", "hi-IN": "केयरवेल हॉस्पिटल"},
        facts=(
            "CareWell Multispeciality Hospital, Kukatpally, Hyderabad.\n"
            "- Departments: General Medicine, Orthopaedics (bones and joints), Cardiology (heart), "
            "Gynaecology, Paediatrics (children).\n"
            "- OP timings Monday to Saturday 9 AM-1 PM and 4 PM-8 PM. Sunday only emergency.\n"
            "- Orthopaedics: Dr. Prasad, Monday to Saturday mornings. Consultation fee Rs 500 (follow-up "
            "within 7 days free).\n"
            "- Emergency 24x7. The call agent books appointments only and never gives medical advice."
        ),
        persona="Mahesh, 35, a man, calling for his 62-year-old mother who has knee pain.",
        plan=(
            "say you want a doctor appointment; it is for your mother; she has knee pain for two weeks; "
            "prefer the day after tomorrow, morning; give the mother's name Lakshmi; say thank you and goodbye."
        ),
        interrupt="ask whether the doctor is also available on Sunday",
        visit_hours=("09:00", "20:00"),
    ),
    Category(
        key="lab_packages",
        title="Diagnostics: blood test packages",
        company="CareWell Diagnostics",
        project="health check packages",
        lead_source="website",
        direction="outbound",
        local_company={"te-IN": "కేర్‌వెల్ డయాగ్నస్టిక్స్", "hi-IN": "केयरवेल डायग्नोस्टिक्स"},
        facts=(
            "CareWell Diagnostics - health check packages.\n"
            "- Basic Health Check Rs 999: CBC, blood sugar, lipid profile, thyroid (TSH).\n"
            "- Full Body Check Rs 2,499: 70+ tests incl. liver, kidney, vitamin D, vitamin B12, HbA1c.\n"
            "- Diabetes Care Rs 699: HbA1c, fasting sugar, post-lunch sugar.\n"
            "- Free home sample collection 6 AM-10 AM every day. 10-12 hours fasting needed for sugar and "
            "lipid tests (water is fine).\n"
            "- Reports on WhatsApp within 24 hours. 10% off for senior citizens."
        ),
        lead_name="Venkat",
        persona="Venkat, 58, a man, retired, wants a check-up for himself and his wife; hard of hearing, asks to repeat once.",
        plan=(
            "confirm who you are; agree to talk; it is for you and your wife; ask the agent to repeat the "
            "package prices once; choose the Full Body Check; want home collection the day after tomorrow at 7 AM; "
            "say goodbye."
        ),
        interrupt="ask whether you need to come fasting",
        visit_hours=("06:00", "10:00"),
    ),
    Category(
        key="follow_up",
        title="Follow-up: confirming a site visit",
        company="Sri Lakshmi Homes",
        project="Green Meadows",
        lead_source="callback",
        direction="outbound",
        local_company={"te-IN": "శ్రీ లక్ష్మి హోమ్స్", "hi-IN": "श्री लक्ष्मी होम्स"},
        facts=(
            "Sri Lakshmi Homes - Green Meadows apartments, Kokapet, Hyderabad.\n"
            "- Previous call (last Tuesday): the customer asked about 3BHK flats (1,650 sq ft, Rs 1.15-1.3 "
            "crore) and asked us to call back this week to fix a site visit.\n"
            "- RERA approved, possession December 2027. Model flat ready. Site visits daily 10 AM-6 PM.\n"
            "- Location: Green Meadows site office, near Kokapet Neopolis road, 10 minutes from the Financial "
            "District."
        ),
        lead_name="Anil",
        persona="Anil, 40, a man, an IT manager; busy but interested; his wife will also come.",
        plan=(
            "say yes you can talk briefly; say you are still interested; ask if next Saturday evening works; agree "
            "to next Saturday 5 PM; say your wife will come too; ask for the location on WhatsApp; say goodbye."
        ),
        interrupt="ask if they can send the location on WhatsApp",
    ),
]

AGENT_NAMES = {"te-IN": "మాయ", "hi-IN": "माया"}


def render_prompt(cat: Category, language: str, company: str) -> str:
    """The dynamic business system prompt, rendered by the API's own TypeScript code."""
    script = (
        'import { buildDynamicBusinessSystemPrompt } from "./src/prompts/dynamic_business_prompt";\n'
        "const p = JSON.parse(process.env.DEMO_PROMPT_PARAMS || '{}');\n"
        "process.stdout.write(buildDynamicBusinessSystemPrompt(p));\n"
    )
    params = {"companyName": company, "projectName": cat.project, "agentName": "{agent_name}",
              "concept": cat.facts, "languageMode": language}
    out = subprocess.run(
        ["npx", "tsx", "-e", script], cwd=AGENT_ROOT / "api", capture_output=True, text=True, check=True,
        env={**os.environ, "DEMO_PROMPT_PARAMS": json.dumps(params)},
    )
    return out.stdout


class Sarvam:
    def __init__(self) -> None:
        self.key = os.environ["SARVAM_API_KEY"]
        self.http = httpx.AsyncClient(timeout=60)
        self.tts_slots = asyncio.Semaphore(2)  # Sarvam answers 429 to many parallel TTS requests
        self.llm_url = os.environ.get("SARVAM_LLM_BASE_URL", f"{SARVAM}/v1").rstrip("/") + "/chat/completions"
        self.model = os.environ.get("LLM_MODEL", "sarvam-105b-conversations")

    async def chat(self, messages: list[dict], tools: Optional[list[dict]] = None, max_tokens: int = 150) -> dict:
        body: dict[str, Any] = {"model": self.model, "messages": messages, "max_tokens": max_tokens}
        if tools:
            body.update(tools=tools, parallel_tool_calls=False)
        for attempt in range(8):
            r = await self.http.post(self.llm_url, json=body, headers={"Authorization": f"Bearer {self.key}"})
            if r.status_code == 429 and attempt < 7:
                await asyncio.sleep(min(30, 2 ** attempt + 1))
                continue
            if r.status_code == 400:
                # Sarvam's reason (no secrets in it) and the message roles, to see what it rejected
                roles = [m["role"] + ("+tools" if m.get("tool_calls") else "") for m in messages]
                logger.error("LLM 400: %s | roles: %s", r.text[:300], roles)
            r.raise_for_status()
            return r.json()["choices"][0]["message"]
        raise RuntimeError("LLM retries exhausted")

    async def tts(self, text: str, language: str, model: str, speaker: str, pace: float) -> bytes:
        """16-bit mono PCM at SAMPLE_RATE."""
        payload: dict[str, Any] = {"inputs": [text], "target_language_code": language, "speaker": speaker,
                                   "model": model, "pace": pace, "speech_sample_rate": SAMPLE_RATE}
        if model.startswith("bulbul:v3"):
            payload["temperature"] = float(os.environ.get("TTS_TEMPERATURE", "0.6"))
        for attempt in range(8):
            async with self.tts_slots:
                r = await self.http.post(f"{SARVAM}/text-to-speech", json=payload,
                                         headers={"api-subscription-key": self.key})
            if r.status_code == 429 and attempt < 7:
                await asyncio.sleep(min(30, 2 ** attempt + 1))
                continue
            r.raise_for_status()
            with wave.open(io.BytesIO(base64.b64decode(r.json()["audios"][0]))) as w:
                assert w.getframerate() == SAMPLE_RATE and w.getsampwidth() == 2
                return w.readframes(w.getnframes())
        raise RuntimeError("TTS retries exhausted")


def tool_schemas(tools: Any) -> list[dict]:
    return [llm_utils.build_legacy_openai_schema(t) for t in tools]  # {"type": "function", "function": ...}


def tool_by_name(tools: Any) -> dict[str, Any]:
    return {t.info.name: t for t in tools}


def customer_system(cat: Category, language: str) -> str:
    return (
        f"You are role-playing the CUSTOMER in a phone call with an agent from {cat.company}. "
        f"Persona: {cat.persona}\n"
        f"Speak ONLY {LANGUAGE_NAMES[language]}, the way ordinary people in India talk on the phone: simple, "
        "colloquial, short. Common English words people really use (flat, BHK, booking, WhatsApp, EMI, "
        "course) are fine. Write in the language's own script.\n"
        "You are a man: in Hindi, Marathi and similar languages use masculine verb forms (bol raha hoon).\n"
        "Reply with ONE short sentence (at most 14 words). No narration, quotes, emojis or stage directions.\n"
        f"Your plan for the call, one step per reply, reacting to what the agent just said: {cat.plan}\n"
        "Answer what the agent actually asked; if it asks something your plan does not cover, answer "
        "naturally and briefly. After you have said goodbye, reply with exactly [END]."
    )


@dataclass
class Turn:
    speaker: str  # agent | customer
    text: str
    pcm: bytes = b""
    interrupted: bool = False
    note: str = ""


def level(pcm: bytes, target_rms: float = 3300.0) -> bytes:
    """Evens out loudness between voices (v3 and v4 voices, agent and customer), about -20 dBFS."""
    import numpy as np

    x = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    voiced = x[np.abs(x) > 300]
    if voiced.size == 0:
        return pcm
    gain = min(4.0, target_rms / float(np.sqrt(np.mean(voiced ** 2))))
    return np.clip(x * gain, -32768, 32767).astype(np.int16).tobytes()


def cut_at_fraction(text: str, pcm: bytes, fraction: float) -> tuple[str, bytes]:
    """The part of an agent line the caller heard before cutting in, with a short fade-out."""
    n = int(len(pcm) // 2 * fraction) * 2
    cut = bytearray(pcm[:n])
    fade = min(len(cut) // 2, int(SAMPLE_RATE * 0.06))
    for i in range(fade):
        idx = len(cut) - 2 * (fade - i)
        sample = int.from_bytes(cut[idx:idx + 2], "little", signed=True)
        cut[idx:idx + 2] = int(sample * i / fade).to_bytes(2, "little", signed=True)
    words = text.split()
    heard = " ".join(words[: max(1, int(len(words) * fraction))])
    return heard + "…", bytes(cut)


async def make_call(sarvam: Sarvam, cat: Category, language: str, out_dir: Path) -> dict:
    company = cat.local_company.get(language, cat.company)
    agent_name = AGENT_NAMES.get(language, "Maya")
    context = {
        "language_mode": language, "lead_name": cat.lead_name, "lead_source": cat.lead_source,
        "direction": cat.direction, "company_name": company, "agent_name": agent_name, "project": cat.project,
        "call_type": "callback" if cat.lead_source == "callback" else "", "project_facts": cat.facts,
        "greeting_templates": {},
    }
    context["system_prompt"] = render_prompt(cat, language, company)
    system = format_system_prompt(context)
    # As on a live call: the greeting template guides the opening; the LLM says it in its own words
    opener, intro = split_greeting_text(get_greeting_text(context), context)
    if intro:
        system += opening_note(intro, recorded=True)
    model, speaker = voice_for_language(language)
    agent_pace = float(os.environ.get("TTS_PACE", "1.0"))
    tts_lang = "od-IN" if language == "or-IN" else language

    tools = create_call_tools(call_id=f"demo-{cat.key}", api_client=AsyncMock(), visit_hours=cat.visit_hours,
                              language_fn=lambda: language)
    schemas, by_name = tool_schemas(tools), tool_by_name(tools)

    agent_msgs: list[dict] = [{"role": "system", "content": system}]
    cust_msgs: list[dict] = [{"role": "system", "content": customer_system(cat, language)}]
    turns: list[Turn] = []

    def agent_messages(instruction: Optional[str] = None) -> list[dict]:
        """What the live LLM step sends: the history, the 'already known' note, and an instruction if any."""
        msgs = list(agent_msgs)
        note = known_facts_note(m["content"] for m in agent_msgs if m["role"] == "user")
        if note:
            msgs.append({"role": "system", "content": note})
        if instruction:
            msgs.append({"role": "system", "content": instruction})
        return msgs

    async def agent_instructed(instruction: str) -> Optional[Turn]:
        """generate_reply(instructions=...): greeting and goodbye, written by the LLM."""
        text = enforce_max_two_sentences(((await sarvam.chat(agent_messages(instruction))).get("content") or "").strip())
        return await agent_says(text) if text else None

    async def agent_says(text: str, remember: bool = True) -> Turn:
        spoken = normalize_text(text)  # the live TTS path (it leaves non-Telugu text as it is)
        t = Turn("agent", text, level(await sarvam.tts(spoken, tts_lang, model, speaker, agent_pace)))
        turns.append(t)
        if remember:
            agent_msgs.append({"role": "assistant", "content": text})
            cust_msgs.append({"role": "user", "content": text})
        return t

    async def customer_says(instruction: Optional[str] = None) -> Optional[Turn]:
        msgs = cust_msgs + ([{"role": "system", "content": instruction}] if instruction else [])
        reply = ((await sarvam.chat(msgs, max_tokens=60)).get("content") or "").strip().strip('"')
        reply = re.sub(r"\s*\[END\]\s*", "", reply).strip() if "[END]" in reply and len(reply) > 6 else reply
        if not reply or reply == "[END]":
            return None
        t = Turn("customer", reply, level(await sarvam.tts(reply, tts_lang, "bulbul:v3", CUSTOMER_VOICE, 1.0)))
        turns.append(t)
        cust_msgs.append({"role": "assistant", "content": reply})
        agent_msgs.append({"role": "user", "content": reply})
        tools.reset_turn(reply)  # as the live agent does for every caller turn (end_call checks it)
        tools.reset_round()
        return t

    # Opening as on a live call: the LLM greets (asking for the lead first on an outbound call); the
    # introduction follows the caller's answer, through the opening note in the system prompt
    await agent_instructed(greeting_instruction(opener, asks_for_lead=bool(intro), recorded=True, language=language))

    interrupted_done = False
    customer_already_spoke = False  # the interruption was the customer's turn: the agent answers it next
    ended = False
    for agent_turn in range(MAX_AGENT_TURNS):
        if not customer_already_spoke and await customer_says() is None:
            break
        customer_already_spoke = False
        # Agent reply, with the real tools
        for _ in range(3):
            msg = await sarvam.chat(agent_messages(), tools=schemas)
            calls = msg.get("tool_calls") or []
            if not calls:
                break
            agent_msgs.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
            for call in calls:
                name = call["function"]["name"]
                args = json.loads(call["function"].get("arguments") or "{}")
                try:
                    result = await by_name[name](**args) if name in by_name else "Unknown tool."
                except Exception as e:  # noqa: BLE001
                    result = f"Tool error: {e}"
                if name == "end_call" and str(result).startswith("Call ending"):
                    ended = True
                agent_msgs.append({"role": "tool", "tool_call_id": call["id"], "content": str(result)})
        reply = enforce_max_two_sentences((msg.get("content") or "").strip())
        if not reply:
            if ended:
                break
            continue
        t = await agent_says(reply)

        # One interruption per call, on a longer agent line after the opening questions
        if not interrupted_done and agent_turn >= 1 and len(reply) > 60:
            heard, cut_pcm = cut_at_fraction(reply, t.pcm, 0.55)
            t.text, t.pcm, t.interrupted = heard, cut_pcm, True
            agent_msgs[-1]["content"] = heard
            cust_msgs[-1]["content"] = heard
            interrupted_done = True
            ci = await customer_says(
                f"The agent is still speaking ('{heard}'). Cut in politely right now and {cat.interrupt}. "
                "Start with a short word like 'one minute' / 'wait' in your language."
            )
            if ci is not None:
                ci.note = "interrupts"
                customer_already_spoke = True
                continue
        if ended or has_said_goodbye(reply) and agent_turn > 3:
            break

    if not turns or turns[-1].speaker != "agent" or not has_said_goodbye(turns[-1].text):
        await agent_instructed(GOODBYE_INSTRUCTION)

    return await write_call(sarvam, cat, language, turns, out_dir, model, speaker)


async def english_gloss(sarvam: Sarvam, language: str, lines: list[str]) -> list[str]:
    if language == "en-IN":
        return lines
    numbered = "\n".join(f"{i + 1}. {line}" for i, line in enumerate(lines))
    msg = await sarvam.chat(
        [{"role": "system", "content": "Translate each numbered line to simple English. Reply with the same "
          "numbered lines only, one per line, nothing else."},
         {"role": "user", "content": numbered}],
        max_tokens=2000,
    )
    out = [""] * len(lines)
    for row in (msg.get("content") or "").splitlines():
        m = re.match(r"\s*(\d+)[.)]\s*(.+)", row)
        if m and 1 <= int(m.group(1)) <= len(lines):
            out[int(m.group(1)) - 1] = m.group(2).strip()
    if sum(1 for x in out if x) < len(lines) // 2:
        logger.warning("English gloss incomplete for %s", language)
    return out


async def write_call(sarvam: Sarvam, cat: Category, language: str, turns: list[Turn], out_dir: Path,
                     model: str, speaker: str) -> dict:
    pcm = bytearray()
    timeline: list[dict] = []
    glosses = await english_gloss(sarvam, language, [t.text for t in turns])
    for i, t in enumerate(turns):
        if i:
            prev = turns[i - 1]
            if prev.interrupted:
                # The customer starts a moment before the agent stops: the overlap of a real interruption
                overlap = int(SAMPLE_RATE * 0.25) * 2
                start = max(0, len(pcm) - overlap)
                mixed = bytearray(pcm[start:])
                for j in range(0, min(len(mixed), len(t.pcm)), 2):
                    a = int.from_bytes(mixed[j:j + 2], "little", signed=True)
                    b = int.from_bytes(t.pcm[j:j + 2], "little", signed=True)
                    mixed[j:j + 2] = max(-32768, min(32767, a + b)).to_bytes(2, "little", signed=True)
                pcm[start:] = mixed
                begin = start / 2 / SAMPLE_RATE
                pcm.extend(t.pcm[len(mixed):])
            else:
                gap = GAP_AFTER_AGENT if prev.speaker == "agent" else GAP_AFTER_CUSTOMER
                if prev.speaker == t.speaker:
                    gap = 0.35
                pcm.extend(b"\x00\x00" * int(SAMPLE_RATE * gap))
                begin = len(pcm) / 2 / SAMPLE_RATE
                pcm.extend(t.pcm)
        else:
            pcm.extend(b"\x00\x00" * int(SAMPLE_RATE * 0.4))
            begin = len(pcm) / 2 / SAMPLE_RATE
            pcm.extend(t.pcm)
        timeline.append({"speaker": t.speaker, "text": t.text, "english": glosses[i], "start": round(begin, 2),
                         "end": round(len(pcm) / 2 / SAMPLE_RATE, 2), "interrupted": t.interrupted,
                         "note": t.note})
    pcm.extend(b"\x00\x00" * int(SAMPLE_RATE * 0.6))

    target = out_dir / language
    target.mkdir(parents=True, exist_ok=True)
    mp3 = target / f"{cat.key}.mp3"
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-y", "-f", "s16le", "-ar", str(SAMPLE_RATE), "-ac", "1", "-i", "-",
         "-codec:a", "libmp3lame", "-b:a", "48k", str(mp3)],
        input=bytes(pcm), check=True,
    )
    meta = {"language": language, "category": cat.key, "title": cat.title, "company": cat.company,
            "agent_voice": f"{model} / {speaker}", "customer_voice": f"bulbul:v3 / {CUSTOMER_VOICE}",
            "duration": round(len(pcm) / 2 / SAMPLE_RATE, 1), "turns": timeline}
    (target / f"{cat.key}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return meta


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--languages", default="te-IN,hi-IN,en-IN")
    ap.add_argument("--categories", default=",".join(c.key for c in CATEGORIES))
    ap.add_argument("--parallel", type=int, default=2)
    ap.add_argument("--skip-existing", action="store_true", help="keep calls that already have an .mp3")
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING)

    sarvam = Sarvam()
    wanted = set(args.categories.split(","))
    jobs = [(c, lang) for lang in args.languages.split(",") for c in CATEGORIES if c.key in wanted
            and not (args.skip_existing and (args.out / lang / f"{c.key}.mp3").exists())]
    sem = asyncio.Semaphore(args.parallel)

    async def run(cat: Category, lang: str) -> None:
        async with sem:
            try:
                meta = await make_call(sarvam, cat, lang, args.out)
                print(f"ok   {lang} {cat.key}: {meta['duration']}s, {len(meta['turns'])} turns", flush=True)
            except Exception as e:  # noqa: BLE001
                print(f"FAIL {lang} {cat.key}: {type(e).__name__}: {e}", flush=True)

    await asyncio.gather(*(run(c, lang) for c, lang in jobs))


if __name__ == "__main__":
    asyncio.run(main())
