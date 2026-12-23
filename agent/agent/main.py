"""LiveKit Voice Agent Worker for Telugu-first Real Estate Platform.

Orchestrates real-time conversational voice interaction:
- STT: Sarvam Saaras realtime streaming (te-IN with code switching)
- LLM: Sarvam-105b conversational (reasoning OFF) with timeout fallback
- TTS: Cartesia Sonic streaming (pcm 8 kHz on the phone) after the price check
- VAD: Silero VAD with configurable endpointing & barge-in thresholds
- Safety: Silence detection (8s) and maximum call duration (360s)
- Telemetry: End-to-end turn latency, barge-in timings, and exact cost accounting
"""

import asyncio
import json
import logging
import os
import re
import sys
import time
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, AsyncGenerator, AsyncIterable, Callable, Optional
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from livekit import rtc
from livekit.agents import (
    Agent,
    AgentSession,
    JobContext,
    PreemptiveGenerationOptions,
    StopResponse,
    TurnHandlingOptions,
    WorkerOptions,
    cli,
    llm,
    room_io,
    stt,
    tokenize,
    tts,
    utils,
)
from livekit.agents.llm import FallbackAdapter
from livekit.agents.metrics import (
    EOUMetrics,
    InterruptionMetrics,
    LLMMetrics,
    TTSMetrics,
)
from livekit.agents.voice.agent import FlushSentinel, ModelSettings
from livekit.agents.voice.turn import EndpointingOptions, InterruptionOptions
from livekit.plugins import noise_cancellation, silero

# Ensure parent and agent directory are in sys.path
_agent_dir = Path(__file__).resolve().parent
_repo_dir = _agent_dir.parent
for p in (str(_repo_dir), str(_agent_dir)):
    if p not in sys.path:
        sys.path.insert(0, p)

# Load environment
env_path = _repo_dir / ".env"
if env_path.exists():
    load_dotenv(dotenv_path=env_path)
else:
    load_dotenv()

try:
    from agent.api_client import ApiClient
    from agent.call_lifecycle import (
        CallState,
        CallStateMachine,
        TimingConfig,
        classify_interruption_utterance,
    )
    from agent.conversation_state import ConversationMemory, ConversationStageController
    from agent.echo_guard import EchoGuard, detect_non_telugu_indic_scripts, keep_call_script
    from agent.known_facts import known_facts_note
    from agent.language_controller import LanguageController
    from agent.lead_scoring import build_sales_lead_summary, compute_lead_score
    from agent.metrics_tracker import TurnMetricsTracker, clean_plain_text
    from agent.normalizer import (
        bind_speech_language,
        convert_loanwords_to_latin,
        detect_text_language,
        is_latin_english_words_enabled,
        normalize_speech,
        normalize_telugu_speech,
        live_speech_transform,
    )
    from agent.providers import get_tts_provider
    from agent.providers.cartesia import call_pace, call_voice, local_speaker_context
    from agent.providers.sarvam import (
        SarvamLLMProvider,
        SarvamSTTProvider,
        apply_project_vocabulary,
        is_low_confidence_critical_turn,
        normalize_tts_language,
        switch_stt_language,
        switch_tts_language,
        validate_model_configuration,
        validate_tts_pace,
    )
    from agent.safety import CallSafetyManager
    from agent.spoken_lines import (
        CONTINUE_AFTER_SECONDS,
        GOODBYE_INSTRUCTION,
        UNFINISHED_CONTINUE_NOTE,
        ask_once_if_still_waiting,
        caller_turn_should_wait,
        greeting_instruction,
        greeting_turn_note,
        has_said_goodbye,
        is_acknowledgement_only,
        language_name,
        opening_note,
        smooth_spoken_text,
    )
    from agent.tools import create_call_tools
    from agent.training_grounding import (
        funding_requirement,
        training_facts,
        finance_answer,
        ANSWER_POLICY,
        business_figures_from_caller,
        extract_prompt_facts,
        flat_types,
        project_fact_answer,
        retrieve,
        stream_grounded_text,
        unknown_line,
    )
    from agent.training_spec import is_real_estate_vertical, parse_training_spec
except ImportError:
    from api_client import ApiClient
    from call_lifecycle import (
        CallState,
        CallStateMachine,
        TimingConfig,
        classify_interruption_utterance,
    )
    from conversation_state import ConversationMemory, ConversationStageController
    from echo_guard import EchoGuard, detect_non_telugu_indic_scripts, keep_call_script
    from known_facts import known_facts_note
    from language_controller import LanguageController
    from lead_scoring import build_sales_lead_summary, compute_lead_score
    from metrics_tracker import TurnMetricsTracker, clean_plain_text
    from normalizer import (
        bind_speech_language,
        convert_loanwords_to_latin,
        detect_text_language,
        is_latin_english_words_enabled,
        normalize_speech,
        normalize_telugu_speech,
        live_speech_transform,
    )
    from providers import get_tts_provider
    from providers.cartesia import call_pace, call_voice, local_speaker_context
    from providers.sarvam import (
        SarvamLLMProvider,
        SarvamSTTProvider,
        apply_project_vocabulary,
        is_low_confidence_critical_turn,
        normalize_tts_language,
        switch_stt_language,
        switch_tts_language,
        validate_model_configuration,
        validate_tts_pace,
    )
    from safety import CallSafetyManager
    from spoken_lines import (
        CONTINUE_AFTER_SECONDS,
        GOODBYE_INSTRUCTION,
        UNFINISHED_CONTINUE_NOTE,
        ask_once_if_still_waiting,
        caller_turn_should_wait,
        greeting_instruction,
        greeting_turn_note,
        has_said_goodbye,
        is_acknowledgement_only,
        language_name,
        opening_note,
        smooth_spoken_text,
    )
    from tools import create_call_tools
    from training_grounding import (
        funding_requirement,
        training_facts,
        finance_answer,
        ANSWER_POLICY,
        business_figures_from_caller,
        extract_prompt_facts,
        flat_types,
        project_fact_answer,
        retrieve,
        stream_grounded_text,
        unknown_line,
    )
    from training_spec import is_real_estate_vertical, parse_training_spec

def configure_logging() -> None:
    """Configures logging handlers once.
    LiveKit CLI (cli.run_app) automatically attaches its own StreamHandler to stdout/stderr.
    Adding a manual console_handler causes every log line to be printed twice.
    """
    logs_dir = _agent_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    worker_log_file = logs_dir / "worker.log"

    root = logging.getLogger()
    root.setLevel(logging.INFO)

    # Check if a RotatingFileHandler targeting worker_log_file already exists
    for h in root.handlers:
        if isinstance(h, RotatingFileHandler) and getattr(h, "baseFilename", None) == str(worker_log_file):
            return

    file_handler = RotatingFileHandler(
        worker_log_file,
        maxBytes=10 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.INFO)
    file_formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    file_handler.setFormatter(file_formatter)
    root.addHandler(file_handler)


configure_logging()

logger = logging.getLogger("voice_agent.worker")


async def handle_transcript_script_check(
    text: str,
    call_id: Optional[str] = None,
    api_client: Optional[Any] = None,
) -> str:
    """R3.4: If transcript > 3 chars contains non-Telugu Indic characters,
    keep text, log WARN with script name only, and add 'transcript_script_mismatch' to call_events.
    """
    clean = text.strip()
    if len(clean) > 3:
        scripts = detect_non_telugu_indic_scripts(clean)
        if scripts:
            logger.warning("transcript_script_mismatch detected: %s", ", ".join(scripts))
            if api_client and call_id and hasattr(api_client, "log_call_event"):
                # In the background: the caller's turn must not wait for a diagnostic event
                asyncio.create_task(api_client.log_call_event(call_id, "transcript_script_mismatch", {"scripts": scripts}))
    return text


_TRANSLITERATION_CACHE: dict[tuple[str, str], str] = {}


_TE_LETTER = {
    "A": "ఏ", "B": "బీ", "C": "సీ", "D": "డీ", "E": "ఈ", "F": "ఎఫ్",
    "G": "జీ", "H": "హెచ్", "I": "ఐ", "J": "జే", "K": "కే", "L": "ఎల్",
    "M": "ఎం", "N": "ఎన్", "O": "ఓ", "P": "పీ", "Q": "క్యూ", "R": "ఆర్",
    "S": "ఎస్", "T": "టీ", "U": "యూ", "V": "వీ", "W": "డబ్ల్యూ", "X": "ఎక్స్",
    "Y": "వై", "Z": "జెడ్",
}
_HI_LETTER = {
    "A": "ए", "B": "बी", "C": "सी", "D": "डी", "E": "ई", "F": "एफ",
    "G": "जी", "H": "एच", "I": "आई", "J": "जे", "K": "के", "L": "एल",
    "M": "एम", "N": "एन", "O": "ओ", "P": "पी", "Q": "क्यू", "R": "आर",
    "S": "एस", "T": "टी", "U": "यू", "V": "वी", "W": "डब्ल्यू", "X": "एक्स",
    "Y": "वाई", "Z": "जेड",
}


def _spell_acronym(token: str, norm_lang: str) -> str:
    """NTR spoken as one word becomes 'nati nati'. Say the letters."""
    letters = {
        "te-IN": _TE_LETTER,
        "hi-IN": _HI_LETTER,
    }.get(norm_lang)
    if letters:
        return " ".join(letters[ch] for ch in token)
    return " ".join(token)


def transliterate_name_to_language(name: str, target_lang: str = "te-IN", keep_on_failure: bool = False) -> str:
    """Transliterates English name to target language script using Sarvam API, fallback to first name
    (or the whole name unchanged with keep_on_failure: a company name must not shrink to its first word)."""
    if not name:
        return ""
    norm_lang = normalize_tts_language(target_lang)
    if norm_lang == "en-IN":
        return name.strip()

    acronyms = []
    for token in name.strip().split():
        if re.fullmatch(r"[A-Z]{2,6}", token) and not re.search(r"[AEIOU]", token):
            acronyms.append(_spell_acronym(token, norm_lang))
        else:
            acronyms = []
            break
    if acronyms:
        return " ".join(acronyms)

    # If no ASCII letters, already in native script
    if not any(c.isascii() and c.isalpha() for c in name):
        return name

    cache_key = (name.strip().lower(), norm_lang)
    if cache_key in _TRANSLITERATION_CACHE:
        return _TRANSLITERATION_CACHE[cache_key]

    # Split camelCase and hyphens/underscores so compound brand names transliterate cleanly
    clean_input = re.sub(r"([a-z])([A-Z])", r"\1 \2", name.strip())
    clean_input = re.sub(r"[-_]+", " ", clean_input).strip()

    api_key = os.environ.get("SARVAM_API_KEY", "")
    if not api_key:
        return name.strip() if keep_on_failure else name.split()[0]

    try:
        import httpx

        with httpx.Client(timeout=3.0) as client:
            resp = client.post(
                "https://api.sarvam.ai/transliterate",
                headers={"api-subscription-key": api_key, "Content-Type": "application/json"},
                json={
                    "input": clean_input,
                    "source_language_code": "en-IN",
                    "target_language_code": norm_lang,
                },
            )
            if resp.status_code == 200:
                trans = resp.json().get("transliterated_text", "").strip()
                if trans:
                    _TRANSLITERATION_CACHE[cache_key] = trans
                    return trans
    except Exception as e:
        logger.warning("[Worker] Transliteration fallback: %s", e)

    return name.strip() if keep_on_failure else name.split()[0]


async def spoken_name_spellings(context: dict, timeout: float = 1.5) -> dict[str, str]:
    """The call's company, agent and project names written in English letters, mapped to Telugu script
    ({"Demo Builders": "డెమో బిల్డర్స్"}). Looked up in parallel and cached per name; names not back within the
    timeout stay as they are for this call (the lookup still finishes and fills the cache for the next one)."""
    approved = {}
    for field in ("company_name", "agent_name", "project"):
        original = str(context.get(field) or "").strip()
        pronunciation = str(context.get(field + "_pronunciation_te") or "").strip()
        if original and re.fullmatch(r"[\u0c00-\u0c7f ]{1,100}", pronunciation):
            approved[original] = pronunciation
        elif original.casefold() in {"karncy", "karncyy"}:
            approved.setdefault(original, "కర్న్ సీ")
    api_key = os.environ.get("SARVAM_API_KEY", "")
    if not api_key or api_key.startswith("fake"):
        return approved
    names = {
        raw
        for key in ("company_name", "agent_name", "project")
        if (raw := str(context.get(key) or "").split("(")[0].strip()) and any(c.isascii() and c.isalpha() for c in raw)
    }
    names.difference_update(approved)
    if not names:
        return approved

    async def _one(name: str) -> tuple[str, str]:
        return name, await asyncio.to_thread(transliterate_name_to_language, name, "te-IN", True)

    try:
        results = await asyncio.wait_for(asyncio.gather(*(_one(n) for n in names)), timeout)
    except asyncio.TimeoutError:
        logger.warning("[Names] Telugu spelling of %d name(s) not back within %.1fs; kept as written", len(names), timeout)
        return approved
    return {**approved, **{name: spelled for name, spelled in results if spelled and spelled != name}}


def name_spelling_note(spellings: dict[str, str]) -> str:
    """Prompt line telling the LLM how to write the call's names in a Telugu reply."""
    if not spellings:
        return ""
    pairs = ", ".join(f"{latin} → {telugu}" for latin, telugu in spellings.items())
    return f"\n- Names in Telugu replies, always in Telugu script: {pairs}"


CLOSING_QUESTION_PATTERN = re.compile(
    r"(?:ఇంకేమైనా|ఏమైనా)[\s\S]{0,40}?(?:వివరాలు|సహాయం|అడగాలా|కావాలా|ఉన్నాయా)"
)

_closing_questions_stripped_count = 0


def is_question_sentence(sentence: str) -> bool:
    """Checks if a sentence contains a question."""
    if "?" in sentence:
        return True
    return any(q in sentence for q in ("కదా?", "కదూ?", "ఎప్పుడు", "ఎక్కడ", "ఎంత", "ఏంటి", "ఏమిటి"))


def is_closing_question(sentence: str) -> bool:
    """Checks if sentence matches the closing question pattern:
    a sentence containing 'ఇంకేమైనా' or 'ఏమైనా' and, within 40 characters after it,
    one of: వివరాలు, సహాయం, అడగాలా, కావాలా, ఉన్నాయా.
    """
    if not sentence:
        return False
    return bool(CLOSING_QUESTION_PATTERN.search(sentence))


def is_forbidden_closing(sentence: str) -> bool:
    """Checks if sentence matches the forbidden closing question pattern."""
    return is_closing_question(sentence)


def _split_sentences_with_delims(text: str, include_tail: bool = True) -> tuple[list[tuple[str, str]], str]:
    """Splits text on SENTENCE_END_SPLIT into (sentence, delimiter) pairs plus any trailing fragment."""
    parts = re.split(SENTENCE_END_SPLIT, text)
    pairs: list[tuple[str, str]] = []
    i = 0
    while i < len(parts) - 1:
        s = parts[i].strip()
        if s:
            pairs.append((s, parts[i + 1]))
        i += 2
    tail = parts[-1]
    if include_tail:
        if tail.strip():
            pairs.append((tail.strip(), ""))
        return pairs, ""
    return pairs, tail


def filter_closing_questions(
    reply: str,
    allow_exception: bool = False,
) -> tuple[str, int]:
    """Filters closing questions from reply text before it goes to voice.

    Rules:
    - Replace the exact-phrase list with pattern: a sentence containing 'ఇంకేమైనా' or 'ఏమైనా'
      and, within 40 characters after it, one of: వివరాలు, సహాయం, అడగాలా, కావాలా, ఉన్నాయా.
    - Allow at most 1 such sentence per call, and only in the turn after a successful booking.
    - Remove any other match from the reply before it goes to voice.
    - Log 'closing_question_stripped' with a count. Log no caller text.
    - If removal leaves an empty reply, speak the fixed line 'చెప్పండి అండి.'.
    """
    global _closing_questions_stripped_count
    if not reply or not reply.strip():
        return reply, 0

    sentences_with_delims, _ = _split_sentences_with_delims(reply, include_tail=True)

    kept_sentences: list[str] = []
    stripped_count = 0
    exception_used = not allow_exception

    for s, d in sentences_with_delims:
        full_s = f"{s}{d}".strip()
        if is_closing_question(s) or is_closing_question(full_s):
            if not exception_used:
                exception_used = True
                kept_sentences.append(full_s)
            else:
                stripped_count += 1
                _closing_questions_stripped_count += 1
                logger.info("closing_question_stripped count=%d", _closing_questions_stripped_count)
        else:
            kept_sentences.append(full_s)

    filtered_text = " ".join(kept_sentences).strip()
    if not filtered_text:
        return "చెప్పండి అండి.", stripped_count

    return filtered_text, stripped_count


def strip_leading_acknowledgement(text: str) -> str:
    """Strips leading acknowledgement from text when instant ack was played."""
    pattern = (
        r"^\s*("
        r"ఓ,\s*చాలా\s*మంచిది\s*అండి|"
        r"హా,\s*చెప్తాను\s*అండి|"
        r"మంచి\s*ప్రశ్న\s*అండి|"
        r"సరే\s*అండి|"
        r"హా\s*అండి|"
        r"అలాగే\s*అండి|"
        r"అవునా\s*అండి|"
        r"అర్థమైందండి|"
        r"నిజమే\s*అండి|"
        r"మంచిది\s*అండి|"
        r"సరే|"
        r"హా"
        r")[.,?!|।\s]*\s*"
    )
    stripped = re.sub(pattern, "", text, count=1)
    return stripped.strip() if stripped.strip() else text


def is_dnc_or_complaint_turn(text: str) -> bool:
    """Checks if the caller's utterance is a DNC request, complaint, or angry refusal."""
    if not text:
        return False
    t_low = text.lower()
    dnc_patterns = (
        "డోంట్ కాల్",
        "కాల్ చేయొద్దు",
        "ఫోన్ చేయొద్దు",
        "చేయకండి",
        "రాంగ్ నెంబర్",
        "డిస్టర్బ్",
        "ఇష్టం లేదు",
        "వద్దు",
        "dnc",
        "do not call",
        "stop calling",
        "wrong number",
        "don't call",
        "dont call",
        "not interested",
        "కంప్లైంట్",
        "ఫిర్యాదు",
        "మోసం",
        "వేస్ట్",
        "చెత్త",
        "complaint",
        "fraud",
        "cheat",
        "useless",
        "scam",
    )
    return any(p in t_low for p in dnc_patterns)


def is_chat_message(item: Any) -> bool:
    """Returns True if the item is an actual ChatMessage item."""
    return isinstance(item, llm.ChatMessage) or getattr(item, "type", None) == "message"


def clean_telugu_text(text: str) -> str:
    """Strips zero-width non-joiners/joiners and normalizes whitespace."""
    if not text:
        return ""
    return re.sub(r"[\u200c\u200d]", "", text)


def extract_caller_bhk(user_texts: list[str]) -> str:
    """Extracts BHK preference strictly from what the caller actually said.
    CRITICAL: Does not infer 2BHK from bare 'రెండు' or 3BHK from bare 'మూడు'.
    """
    combined = clean_telugu_text(" ".join(user_texts)).lower()
    needs = []
    # 1BHK
    if re.search(r"\b1\s*[-–]?\s*bhk\b|వన్\s*[-–]?\s*బీ?హెచ్‌?కే|1\s*[-–]?\s*బీ?హెచ్‌?కే|(?:1|వన్|ఒక)\s*బెడ్\s*రూ[మ్ం]", combined):
        needs.append("1BHK")
    # 2BHK (strictly NO bare 'రెండు' alone)
    if re.search(r"\b2\s*[-–]?\s*bhk\b|టూ\s*[-–]?\s*బీ?హెచ్‌?కే|2\s*[-–]?\s*బీ?హెచ్‌?కే|(?:2|టూ|రెండు)\s*బెడ్\s*రూ[మ్ం]", combined):
        needs.append("2BHK")
    # 3BHK (strictly NO bare 'మూడు' alone)
    if re.search(r"\b3\s*[-–]?\s*bhk\b|త్రీ\s*[-–]?\s*బీ?హెచ్‌?కే|3\s*[-–]?\s*బీ?హెచ్‌?కే|(?:3|త్రీ|మూడు)\s*బెడ్\s*రూ[మ్ం]", combined):
        needs.append("3BHK")
    # 4BHK
    if re.search(r"\b4\s*[-–]?\s*bhk\b|ఫోర్\s*[-–]?\s*బీ?హెచ్‌?కే|4\s*[-–]?\s*బీ?హెచ్‌?కే|(?:4|ఫోర్|నాలుగు)\s*బెడ్\s*రూ[మ్ం]", combined):
        needs.append("4BHK")

    return "/".join(needs) if needs else "తెలియజేయలేదు"


def _find_tool_call_args(items: list[Any], tool_name: str) -> Optional[dict[str, Any]]:
    """Returns parsed JSON arguments for the first matching function_call item, or None."""
    for it in items:
        if getattr(it, "type", None) == "function_call" and getattr(it, "name", None) == tool_name:
            args = getattr(it, "arguments", {})
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except Exception:
                    args = {}
            if isinstance(args, dict):
                return args
    return None


def extract_caller_budget(user_texts: list[str]) -> str:
    """Extracts budget strictly from what the caller actually said.
    Filters out pure price/budget questions ('ధర ఎంత?', 'బడ్జెట్ ఎంత?')
    and captures stated figures or ranges (e.g. '80 లక్షలు', '1.2 Cr', 'కోటి లోపు').
    """
    if not user_texts:
        return "తెలియజేయలేదు"

    telugu_numbers = r"(?:ఒక|రెండు|మూడు|నాలుగు|ఐదు|యాభై|అరవై|డెబ్బై|ఎనభై|తొంభై|\d+(?:\.\d+)?)"
    amount_units = r"(?:కోట్లు?|కోటి|లక్షలు?|లక్షల?|cr|crores?|lakhs?|lacs?)"

    candidates = []
    for raw in user_texts:
        t = clean_telugu_text(raw).strip()
        t_low = t.lower()

        # Skip pure price queries without amounts
        if re.search(r"^(?:ధర|బడ్జెట్|రేటు|price|cost)\s*(?:ఎంత|చెప్పండి|ఉంటుంది|\?)*$", t_low):
            continue
        if re.search(r"(?:ఎంత|చెప్పండి|చెప్తారా)\s*(?:ఉంటుంది|\?)*$", t_low) and not re.search(r"\d|(?:కోటి|లక్ష|cr|lakh)", t_low):
            continue

        # Stated amount with number or word + unit
        m = re.search(
            rf"({telugu_numbers}?\s*(?:to|-)?\s*{telugu_numbers}?\s*{amount_units}(?:\s*(?:రూపాయలు?|రూపాయల?|వరకు|లోపు|మాత్రమే|మాక్స్))?)",
            t_low,
        )
        if m and m.group(1).strip() and not re.search(r"^(?:ఎంత|చెప్పండి)$", m.group(1).strip()):
            candidates.append(m.group(1).strip())
            continue

        m2 = re.search(r"(కోటి(?:\s*(?:రూపాయలు|వరకు|లోపు))?|లక్షలు(?:\s*(?:వరకు|లోపు))?)", t_low)
        if m2 and "ఎంత" not in t_low:
            candidates.append(m2.group(1).strip())

    if candidates:
        return candidates[-1]
    return "తెలియజేయలేదు"


def build_conversation_summary(items: list[Any], tools_context: Optional[Any] = None) -> str:
    """Builds running summary using real state:
    - Booked visit date and time & callback time from tool state where booking is stored
    - BHK type and budget strictly from what the caller actually said (user messages only)
    - Never infers 2BHK from bare 'రెండు'
    """
    # 1. Caller utterances only
    user_texts = [
        getattr(it, "text_content", "") or ""
        for it in items
        if is_chat_message(it) and getattr(it, "role", None) == "user"
    ]

    needs_str = extract_caller_bhk(user_texts)
    budget_str = extract_caller_budget(user_texts)

    # 2. Booked visit and callback from tool state
    b_state = None
    cb_state = None
    if tools_context is not None:
        b_state = getattr(tools_context, "booking_state", None)
        if b_state is None and isinstance(tools_context, dict):
            b_state = tools_context.get("booking_state")

        cb_state = getattr(tools_context, "callback_state", None)
        if cb_state is None and isinstance(tools_context, dict):
            cb_state = tools_context.get("callback_state")

    # Fallback to function calls in items if tools_context does not have them yet
    if not b_state or not b_state.get("has_booked"):
        args = _find_tool_call_args(items, "book_site_visit")
        if args:
            b_date = args.get("date")
            b_time = args.get("time_slot") or args.get("time")
            if b_date or b_time:
                b_state = {"has_booked": True, "date": b_date, "time_slot": b_time}

    if not cb_state or not cb_state.get("has_callback"):
        args = _find_tool_call_args(items, "request_callback")
        if args:
            cb_time = args.get("time")
            cb_date = args.get("date")
            if cb_time or cb_date:
                cb_state = {"has_callback": True, "time": cb_time, "date": cb_date}

    if b_state and b_state.get("has_booked"):
        date_val = b_state.get("date") or ""
        time_val = b_state.get("time_slot") or b_state.get("time") or ""
        dt_str = f"{date_val} {time_val}".strip()
        booking_str = f"బుక్ చేయబడింది ({dt_str})" if dt_str else "బుక్ చేయబడింది"
    else:
        booking_str = "ఇంకా బుక్ కాలేదు"

    if cb_state and cb_state.get("has_callback"):
        cb_time_val = cb_state.get("time") or ""
        cb_date_val = cb_state.get("date") or ""
        cb_dt_str = f"{cb_date_val} {cb_time_val}".strip() if cb_date_val else f"{cb_time_val}".strip()
        callback_str = f"షెడ్యూల్ చేయబడింది ({cb_dt_str})" if cb_dt_str else "షెడ్యూల్ చేయబడింది"
    else:
        callback_str = "లేదు"

    return f"మునుపటి సంభాషణ సారాంశం: కస్టమర్ అవసరం: {needs_str}, బడ్జెట్: {budget_str}, సైట్ విజిట్: {booking_str}, కాల్ బ్యాక్: {callback_str}."


def prune_chat_context(
    chat_ctx: llm.ChatContext,
    max_turns: int = 12,
    keep_turns: int = 8,
    tools_context: Optional[Any] = None,
) -> llm.ChatContext:
    """Prunes chat context beyond max_turns user turns, keeping:
    - Header system messages and initial configs before the first user turn
    - Running summary of earlier conversation turns
    - Any AgentConfigUpdate items across the whole conversation
    - The last keep_turns user turns along with their responses
    - Ensuring function calls and their function call outputs always stay together or are dropped together
    """
    user_indices = [
        idx for idx, item in enumerate(chat_ctx.items)
        if is_chat_message(item) and getattr(item, "role", None) == "user"
    ]
    if len(user_indices) <= max_turns:
        return chat_ctx

    first_user_idx = user_indices[0]
    cutoff_user_idx = user_indices[-keep_turns]

    header_items = list(chat_ctx.items[:first_user_idx])
    earlier_items = list(chat_ctx.items[first_user_idx:cutoff_user_idx])
    kept_items = list(chat_ctx.items[cutoff_user_idx:])

    # Preserve all AgentConfigUpdate items from earlier_items
    earlier_configs = [
        it for it in earlier_items
        if isinstance(it, llm.AgentConfigUpdate) or getattr(it, "type", None) == "agent_config_update"
    ]

    # Function call and function call output must stay together or be dropped together
    call_ids_with_call = {
        getattr(it, "call_id")
        for it in kept_items
        if (isinstance(it, llm.FunctionCall) or getattr(it, "type", None) == "function_call")
        and hasattr(it, "call_id") and getattr(it, "call_id")
    }
    call_ids_with_output = {
        getattr(it, "call_id")
        for it in kept_items
        if (isinstance(it, llm.FunctionCallOutput) or getattr(it, "type", None) == "function_call_output")
        and hasattr(it, "call_id") and getattr(it, "call_id")
    }

    missing_calls = call_ids_with_output - call_ids_with_call
    missing_outputs = call_ids_with_call - call_ids_with_output

    if missing_calls or missing_outputs:
        earlier_calls = {
            getattr(it, "call_id"): it
            for it in earlier_items
            if (isinstance(it, llm.FunctionCall) or getattr(it, "type", None) == "function_call")
            and hasattr(it, "call_id") and getattr(it, "call_id")
        }
        earlier_outputs = {
            getattr(it, "call_id"): it
            for it in earlier_items
            if (isinstance(it, llm.FunctionCallOutput) or getattr(it, "type", None) == "function_call_output")
            and hasattr(it, "call_id") and getattr(it, "call_id")
        }

        prepended_items = []
        for cid in list(missing_calls):
            if cid in earlier_calls:
                prepended_items.append(earlier_calls[cid])
                missing_calls.remove(cid)

        for cid in list(missing_outputs):
            if cid in earlier_outputs:
                prepended_items.append(earlier_outputs[cid])
                missing_outputs.remove(cid)

        # If any calls or outputs remain unpaired, drop them together
        if missing_calls:
            kept_items = [
                it for it in kept_items
                if not (
                    (isinstance(it, llm.FunctionCallOutput) or getattr(it, "type", None) == "function_call_output")
                    and getattr(it, "call_id", None) in missing_calls
                )
            ]
        if missing_outputs:
            kept_items = [
                it for it in kept_items
                if not (
                    (isinstance(it, llm.FunctionCall) or getattr(it, "type", None) == "function_call")
                    and getattr(it, "call_id", None) in missing_outputs
                )
            ]

        if prepended_items:
            kept_items = prepended_items + kept_items

    pruned_ctx = llm.ChatContext()
    for it in header_items:
        pruned_ctx.items.append(it)
    for it in earlier_configs:
        pruned_ctx.items.append(it)

    summary_text = build_conversation_summary(earlier_items, tools_context=tools_context)
    pruned_ctx.add_message(role="system", content=summary_text)

    for it in kept_items:
        pruned_ctx.items.append(it)

    return pruned_ctx


# Sentence ends: . ? ! । ॥ | and newlines, but never the point of a decimal ("1.2 crore" is one number)
SENTENCE_END_SPLIT = r"((?:(?<!\d)\.|\.(?!\d)|[?!|।॥\n])+)"


def enforce_max_two_sentences(text: str) -> str:
    """Enforces at most 2 sentences on text.
    If the text has a third sentence, drops it unless it is the only question in the reply.
    """
    pairs, _ = _split_sentences_with_delims(text, include_tail=True)
    sentences = [f"{s}{d}".strip() for s, d in pairs]

    if len(sentences) <= 2:
        return text

    s1, s2 = sentences[0], sentences[1]
    has_q = is_question_sentence(s1) or is_question_sentence(s2)
    s3 = sentences[2]

    if is_question_sentence(s3) and not has_q and not is_forbidden_closing(s3):
        return " ".join(sentences[:3])

    logger.info("[Style Enforcement] Dropped sentence_count=%d before TTS", len(sentences) - 2)
    return " ".join([s1, s2])


_OPENER = re.compile(r"^\s*([^,.!?।]{1,24}[,.!?।])")


def _opener_key(text: str) -> str:
    """The reply's short opening reaction ("సరే అండి," -> "సరేఅండి"), or "" when it opens with more than 3 words."""
    m = _OPENER.match(text or "")
    if not m or len(m.group(1).split()) > 3:
        return ""
    return re.sub(r"[\s,.!?।]", "", m.group(1))


async def retry_empty_turn(generate, is_current, language, question=""):
    """Retry a completed empty stream once. Never replay tools, speech or a cancelled turn."""
    for _ in range(2):
        if not is_current():
            return
        responded = False
        async for chunk in generate():
            if not is_current():
                return
            delta = getattr(chunk, "delta", None)
            text = chunk if isinstance(chunk, str) else getattr(delta, "content", None)
            if (text and text.strip()) or getattr(delta, "tool_calls", None):
                responded = True
            if responded or text is None:
                yield chunk
        if responded:
            return
    if is_current():
        # An unanswered farewell is not a request for more project details.
        farewell = re.search(r"ఇప్పటికి ఇంతే|ఇంతే అండి|that['’]s all|goodbye|\bbye\b", question, re.I)
        closing = {
            "te": "సరే అండి, మాట్లాడినందుకు ధన్యవాదాలు. మీకు మంచి రోజు కావాలి.",
            "en": "Thank you for your time. Have a good day.",
        }.get((language or "")[:2])
        yield closing if farewell and closing else unknown_line("", language=language)


async def drop_repeated_opener(
    chunks: AsyncIterable[Any], previous_reply: str
) -> AsyncGenerator[Any, None]:
    """Drops the reply's opening reaction ("సరే అండి,") when the previous reply opened with the same one, so the
    caller never hears it twice in a row. Only the LLM's own words are removed, never replaced, and only when
    more of the reply follows it. Text is held until the opener is complete (a few tokens)."""
    previous = _opener_key(previous_reply)
    buf = ""
    deciding = bool(previous)

    def _decide(final: bool) -> Optional[str]:
        m = _OPENER.match(buf)
        if not m:
            return buf if final or len(buf) >= 40 else None  # no opener: pass the text on unchanged
        rest = buf[m.end():]
        if not rest.strip():
            return buf if final else None  # wait for what follows the opener
        if _opener_key(buf) == previous:
            logger.info("[Opener] dropped repeated opener")
            return rest.lstrip()
        return buf

    async for chunk in chunks:
        if not deciding:
            yield chunk
            continue
        delta = getattr(chunk, "delta", None)
        text = chunk if isinstance(chunk, str) else (getattr(delta, "content", None) if delta is not None else None)
        if text and not (delta is not None and getattr(delta, "tool_calls", None)):
            buf += text
            out = _decide(final=False)
            if out is not None:
                deciding = False
                if out:
                    yield out
            continue
        if buf:  # a tool call or usage chunk: the text so far goes out unchanged first
            deciding = False
            yield buf
            buf = ""
        yield chunk
    if deciding and buf:
        out = _decide(final=True)
        if out:
            yield out


async def filter_tts_chunks(
    initial_chunk: str,
    text_iter: AsyncIterable[str],
    allow_exception: bool = False,
) -> AsyncGenerator[str, None]:
    """Streams text chunks to TTS while enforcing closing question filtering.
    - Strips repetitive closing questions unless allowed by 1-time booking exception.
    - If removal leaves an empty reply, the LLM's own first stripped sentence is spoken (never a fixed line).
    """
    global _closing_questions_stripped_count
    buffer = initial_chunk
    exception_available = allow_exception
    yielded_count = 0
    stripped: list[str] = []
    held_ack = ""

    def extract_sentences(buf: str, drain: bool = False) -> tuple[list[str], str]:
        hold = ""
        if not drain:
            # "1." may be the start of "1.2": keep it until the next characters arrive
            m = re.search(r"\d+\.$", buf)
            if m:
                buf, hold = buf[: m.start()], buf[m.start():]
        pairs, rem = _split_sentences_with_delims(buf, include_tail=drain)
        sents = [f"{s}{d}".strip() for s, d in pairs]
        return sents, (rem + hold) if not drain else ""

    def should_process_sentence(s: str) -> bool:
        nonlocal exception_available
        if is_forbidden_closing(s):
            if exception_available:
                exception_available = False
                return True
            else:
                global _closing_questions_stripped_count
                _closing_questions_stripped_count += 1
                logger.info("closing_question_stripped count=%d", _closing_questions_stripped_count)
                stripped.append(s)
                return False
        return True

    def release(sentence: str, final: bool = False) -> Optional[str]:
        """Hold a bare acknowledgement until the next sentence so the voice does not stop between them.
        A second acknowledgement in the same reply is dropped."""
        nonlocal held_ack
        sentence = smooth_spoken_text(sentence)
        if not sentence:
            return None
        if is_acknowledgement_only(sentence):
            if held_ack:
                return None
            if not final:
                held_ack = sentence
                return None
        if held_ack:
            sentence = smooth_spoken_text(f"{held_ack} {sentence}")
            held_ack = ""
        return sentence

    # Process initial buffer
    new_sents, buffer = extract_sentences(buffer, False)
    for s in new_sents:
        if not should_process_sentence(s):
            continue
        spoken = release(s)
        if not spoken:
            continue
        yielded_count += 1
        yield spoken + " "

    # A fact that opens with a comma ("ఓ, మంచిదండి, మా దగ్గర...") can start now. A bare
    # acknowledgement stays in the buffer until the sentence it belongs to is written.
    if (
        not new_sents
        and not held_ack
        and len(buffer.strip()) >= 8
        and re.search(r"[,;:—]\s*$", buffer)
        and not is_acknowledgement_only(buffer)
    ):
        yielded_count += 1
        yield buffer.strip() + " "
        buffer = ""

    async for chunk in text_iter:
        buffer += chunk
        new_sents, buffer = extract_sentences(buffer, False)
        for s in new_sents:
            if not should_process_sentence(s):
                continue
            spoken = release(s)
            if not spoken:
                continue
            yielded_count += 1
            yield spoken + " "

    # Drain remaining buffer at end of stream
    new_sents, buffer = extract_sentences(buffer, True)
    for s in new_sents:
        if not should_process_sentence(s):
            continue
        spoken = release(s, final=True)
        if not spoken:
            continue
        yielded_count += 1
        yield spoken

    if held_ack:
        yielded_count += 1
        yield held_ack

    if yielded_count == 0 and stripped:
        yield stripped[0]


async def merge_tts_chunks(
    chunk_stream: AsyncIterable[str],
    min_length: int = 40,
    is_first_chunk_already_sent: bool = False,
) -> AsyncGenerator[str, None]:
    """Buffers and merges short clauses so that each voice request after the first has at least min_length characters.

    The first chunk (if not already sent via cached ack) is yielded immediately for fast TTFB.
    Subsequent chunks are accumulated until they reach min_length characters, or stream terminates.
    """
    first_emitted = is_first_chunk_already_sent
    buffer = ""

    async for chunk in chunk_stream:
        clean = chunk.strip()
        if not clean:
            continue

        if not first_emitted:
            first_emitted = True
            yield clean
        else:
            if buffer:
                buffer += " " + clean
            else:
                buffer = clean

            if len(buffer) >= min_length:
                yield buffer
                buffer = ""

    if buffer:
        yield buffer


def split_greeting_text(greeting: str, context: dict) -> tuple[str, Optional[str]]:
    """Splits an outbound greeting into (opener_question, intro_purpose) if lead name verification is needed.

    If lead_name is present and the outbound greeting asks to verify the lead's identity:
    - opener: e.g. "నమస్తే అండి, {lead_name} గారేనా అండి?"
    - intro: e.g. "నేను {company_name} నుంచి {agent_name} మాట్లాడుతున్నాను. మీరు {project_name} గురించి..."
    This allows the voicebot to pause naturally after asking who it is speaking to,
    waiting for the caller's confirmation ("హా, అవునండి" / "Yes speaking") before introducing itself.

    For inbound calls, callbacks, or calls with generic/empty lead names, returns (greeting, None).
    """
    if not greeting:
        return greeting, None

    direction = (context.get("direction") or "").lower()
    source = (context.get("lead_source") or "").lower()
    call_type = (context.get("call_type") or "").lower()

    if "inbound" in source or direction == "inbound" or "callback" in source or call_type == "callback":
        return greeting, None

    # Manual-entry and bulk outbound calls introduce the company & services directly on pickup.
    if call_type in ("manual_entry", "bulk_call") or (
        not call_type and any(k in source for k in ("manual", "bulk", "excel", "csv"))
    ):
        return greeting, None

    raw_lead_name = (context.get("lead_name") or "").strip()
    generic_names = ("customer", "కస్టమర్", "ಗ್ರಾಹಕರು", "ग्राहक", "வாடிக்கையாளர்", "unknown", "lead", "none", "")
    if not raw_lead_name or raw_lead_name.lower() in generic_names:
        return greeting, None

    # Check if greeting has an initial question ending with '?' before the AI disclosure
    q_idx = greeting.find("?")
    if q_idx == -1:
        return greeting, None

    opener = greeting[:q_idx + 1].strip()
    remainder = greeting[q_idx + 1:].strip()

    # The remainder must contain the introduction / AI disclosure keywords
    disclosure_markers = ("అసిస్టెంట్", "ಅಸಿಸ್ಟೆಂಟ್", "असिस्टेंट", "assistant", "உதவியாளர்", "నేను", "ನಾನು", "मैं", "I am", "This is", "I'm", "நான்")
    if not remainder or not any(marker in remainder for marker in disclosure_markers):
        return greeting, None

    return opener, remainder


def is_wrong_number_phrase(text: str) -> bool:
    """Checks if caller indicated a wrong number or wrong person."""
    t = text.lower()
    wrong_patterns = [
        "రాంగ్ నెంబర్", "రాంగ్ నంబర్", "రాంగ్", "తప్పు నంబర్", "తప్పు నెంబర్",
        "నేను కాదు", "ఆయన లేరు", "ఆమె లేదు", "వేరే నంబర్", "వేరే వాళ్ళు",
        "రాంగ్ కాల్", "తప్పు కాల్",
        "ರಾಂಗ್ ನಂಬರ್", "ತಪ್ಪು ನಂಬರ್", "ರಾಂಗ್", "ತಪ್ಪು", "ನಾನಲ್ಲ", "ಅವರಿಲ್ಲ", "ಬೇರೆ ನಂಬರ್",
        "रॉन्ग नंबर", "गलत नंबर", "रॉन्ग", "गलत", "मैं नहीं हूँ", "वो नहीं हैं", "दूसरा नंबर",
        "wrong number", "not me", "not him", "not her", "wrong person", "wrong call", "mistake",
        "ராங் நம்பர்", "தவறான எண்", "நான் இல்லை"
    ]
    return any(p in t for p in wrong_patterns)


def is_asking_identity_phrase(text: str) -> bool:
    """Checks if caller asked who is calling before confirming their identity."""
    t = text.lower()
    who_patterns = [
        "ఎవరు మీరు", "మీరు ఎవరు", "ఎవరు మాట్లాడేది", "ఎవరు అండి", "ఎవరు",
        "ఎక్కడి నుంచి", "ఎక్కడ్నుంచి", "ఎవరు కావాలి", "ఎవరికి కావాలి",
        "యಾರು ನೀವು", "ಯಾರು", "ಯಾರು ಮಾತಾಡೋದು", "ಎಲ್ಲಿಂದ", "ಯಾರು ಬೇಕು",
        "कौन बोल रहा", "आप कौन", "कौन बोल रहे", "किसने कॉल किया", "कौन", "कहाँ से",
        "who is this", "who's calling", "who are you", "who is speaking", "where are you calling from", "who do you want",
        "யார் பேசுறது", "நீங்க யார்", "யார்"
    ]
    return any(p in t for p in who_patterns)


class TeluguVoiceAgent(Agent):
    """Telugu Voice Agent with EchoGuard, instant audio caching, and strong barge-in filtering."""

    def __init__(
        self,
        instructions: str,
        call_id: str,
        api_client: ApiClient,
        echo_guard: EchoGuard,
        tracker: TurnMetricsTracker,
        safety_manager: CallSafetyManager,
        session_ref: Any,
        tools: Optional[Any] = None,
        context: Optional[dict] = None,
    ):
        super().__init__(instructions=instructions)
        self.call_id = call_id
        self.api_client = api_client
        self.echo_guard = echo_guard
        self.tracker = tracker
        self.safety_manager = safety_manager
        self.session_ref = session_ref
        self._call_tools = tools
        self.tools_context = getattr(tools, "context", tools)
        self._active_stt_stream: Any = None
        self._stt_reconnect_requested: bool = False
        self._last_stt_confidence: float = 0.0
        self.caller_started_while_agent_speaking: bool = False
        self.consecutive_ignored_turns: int = 0
        self._unfinished_holds: int = 0
        self._continue_token: int = 0
        self._pending_fragment: str = ""
        self._last_caller_text: str = ""
        self._business_figures: set[str] = set()
        self._uncertain_figure = ""
        self._last_flat_type = ""
        self._last_turn_was_grounded_blocked: bool = False
        self._call_context: dict = dict(context or {})
        self._training_spec = parse_training_spec(self._call_context or (instructions or ""))
        self._is_real_estate: bool = is_real_estate_vertical(
            self._training_spec.raw_facts,
            self._training_spec.industry,
        )
        # None until the greeting has finished. A "tell me" that starts before then continues once.
        self.greeting_playout_finished_at: Optional[float] = None
        self._closing_question_exception_used: bool = False
        primary_lang = (
            self._training_spec.voice_language
            or str(self._call_context.get("language_mode") or "")
            or "te-IN"
        )
        self.language_controller = LanguageController(primary_language=primary_lang)
        self.language_mode: str = self.language_controller.active_language
        self.telugu_voice: Optional[str] = None  # the tenant's voice; applies to Telugu speech only
        self.speech_language: Optional[dict] = None  # {"lang": ...} shared with the normalizer for this call
        self.conversation_memory = ConversationMemory(
            call_id=call_id or "",
            tenant_id=self._training_spec.organization_id,
            project_id=self._training_spec.crm_project_id,
            training_version=self._training_spec.training_version,
            current_language=self.language_controller.active_language,
        )
        self.stage_controller = ConversationStageController(self._training_spec)
        self.call_state_machine = CallStateMachine(call_id=call_id or "")

    def current_language(self) -> str:
        """The language the agent is speaking now: follows an in-call switch, else the call's language."""
        try:
            session = self.session_ref() if self.session_ref else None
            opts = getattr(getattr(session, "tts", None), "_opts", None)
            code = getattr(opts, "target_language_code", None)
            if not code:
                lang_obj = getattr(opts, "language", None)
                code = getattr(lang_obj, "language", None) or lang_obj
        except Exception:  # noqa: BLE001
            code = None
        if isinstance(code, str) and code:
            return str(code)
        return self.language_mode or "te-IN"

    def _can_use_closing_question_exception(self) -> bool:
        """Allows at most 1 closing question sentence per call, only in the turn after a successful booking."""
        booking_state = getattr(self.tools_context, "booking_state", {})
        has_booked = booking_state.get("has_booked", False)
        if has_booked and not self._closing_question_exception_used:
            self._closing_question_exception_used = True
            return True
        return False

    def request_stt_reconnect(self) -> None:
        """Signal active stt_node stream to recycle so updated STT language options apply."""
        self._stt_reconnect_requested = True
        stream = self._active_stt_stream
        if stream is None:
            return
        try:
            end_fn = getattr(stream, "end_input", None)
            if callable(end_fn):
                end_fn()
        except Exception as err:
            logger.debug("[STT] request_stt_reconnect end_input error (non-fatal): %s", err)

    def flush_stt(self) -> None:
        """Ask Sarvam for the words said so far. stream.flush() ends the socket, and the transcript is then lost."""
        stream = self._active_stt_stream
        if not stream:
            return
        try:
            ws = getattr(stream, "__dict__", {}).get("_ws")
            ws_closed = getattr(ws, "closed", None) if ws is not None else None
            if ws is not None and isinstance(ws_closed, bool) and not ws_closed:
                payload = json.dumps({"type": "flush"})
                asyncio.get_running_loop().create_task(ws.send_str(payload))
                logger.debug("[STT] Asked for the transcript without closing the stream")
                return
            if isinstance(getattr(stream, "_should_flush", None), bool):
                stream._should_flush = True
                return
            stream.flush()
        except Exception as e:
            logger.debug("[STT] STT flush error (non-fatal): %s", e)

    async def stt_node(
        self, audio: AsyncIterable[rtc.AudioFrame], model_settings: Any
    ) -> AsyncGenerator[stt.SpeechEvent, None]:
        """STT node tracking active stream to allow immediate flush upon VAD end-of-speech
        with automatic reconnection if the STT connection drops or times out."""
        activity = self._get_activity_or_raise()
        assert activity.stt is not None, "stt_node called but no STT node is available"

        wrapped_stt = activity.stt
        temporary_adapter: stt.StreamAdapter | None = None

        if not activity.stt.capabilities.streaming:
            if not activity.vad:
                raise RuntimeError(
                    f"The STT ({activity.stt.label}) does not support streaming, add a VAD to enable streaming"
                )
            temporary_adapter = stt.StreamAdapter(stt=wrapped_stt, vad=activity.vad)
            wrapped_stt = temporary_adapter

        # Persistent audio reader queue to ensure continuous audio flow during reconnects
        frame_queue: asyncio.Queue[rtc.AudioFrame | None] = asyncio.Queue(maxsize=300)
        audio_exhausted = asyncio.Event()

        async def _read_audio_stream() -> None:
            try:
                async for frame in audio:
                    if frame_queue.full():
                        try:
                            frame_queue.get_nowait()
                        except asyncio.QueueEmpty:
                            pass
                    await frame_queue.put(frame)
            except Exception as read_err:
                logger.debug("[STT] Audio stream reader finished: %s", read_err)
            finally:
                audio_exhausted.set()
                await frame_queue.put(None)

        audio_read_task = asyncio.create_task(_read_audio_stream())

        try:
            conn_options = activity.session.conn_options.stt_conn_options
            _audio_input_started_at: float = (
                activity._audio_recognition._input_started_at
                if activity._audio_recognition is not None
                and activity._audio_recognition._input_started_at is not None
                else (
                    activity.session._recorder_io.recording_started_at
                    if activity.session._recorder_io and activity.session._recorder_io.recording_started_at
                    else activity.session._started_at
                    if activity.session._started_at
                    else time.time()
                )
            )

            while not audio_exhausted.is_set():
                try:
                    async with wrapped_stt.stream(conn_options=conn_options) as stream:
                        self._active_stt_stream = stream
                        stream.start_time_offset = time.time() - _audio_input_started_at

                        async def _forward_frames_to_stream(stt_stream: Any) -> None:
                            while not audio_exhausted.is_set():
                                try:
                                    frame = await asyncio.wait_for(frame_queue.get(), timeout=0.5)
                                except asyncio.TimeoutError:
                                    continue
                                if frame is None:
                                    break
                                stt_stream.push_frame(frame)
                                frame_queue.task_done()

                        forward_task = asyncio.create_task(_forward_frames_to_stream(stream))
                        try:
                            self._stt_reconnect_requested = False
                            async for event in stream:
                                try:
                                    ev_type = str(getattr(event, "type", "")).lower()
                                    alts = getattr(event, "alternatives", None) or []
                                    if alts and ("final" in ev_type or "speech" in ev_type):
                                        conf = float(getattr(alts[0], "confidence", 0.0) or 0.0)
                                        if conf > 0.0:
                                            self._last_stt_confidence = conf
                                except Exception:
                                    pass
                                yield event
                                if getattr(self, "_stt_reconnect_requested", False):
                                    logger.info("[STT] Reconnecting STT stream for updated language options")
                                    break
                        finally:
                            await utils.aio.cancel_and_wait(forward_task)
                except asyncio.CancelledError:
                    break
                except Exception as stream_err:
                    if audio_exhausted.is_set():
                        break
                    logger.warning(
                        "[STT] STT stream closed or failed ('%s'). Automatically reconnecting...",
                        stream_err,
                    )
                    await asyncio.sleep(0.1)
        finally:
            await utils.aio.cancel_and_wait(audio_read_task)
            self._active_stt_stream = None
            if temporary_adapter is not None:
                await temporary_adapter.aclose()

    async def tts_node(self, text: AsyncIterable[str], model_settings: Any) -> AsyncGenerator[rtc.AudioFrame, None]:
        """TTS node supporting instant zero-latency playback of cached opening acknowledgements."""
        activity = self._get_activity_or_raise()
        if activity.tts is None:
            raise RuntimeError("`tts_node` called but no TTS node is available.")

        expressive_active = activity._resolve_expressive_options() is not None
        wrapped_tts = activity.tts
        temporary_adapter: tts.StreamAdapter | None = None

        if not activity.tts.capabilities.streaming:
            temporary_adapter = tts.StreamAdapter(
                tts=wrapped_tts,
                sentence_tokenizer=tokenize.blingfire.SentenceTokenizer(
                    retain_format=True,
                    xml_aware=expressive_active,
                ),
            )
            wrapped_tts = temporary_adapter

        try:
            activity.tts._set_expressive(expressive_active)
            conn_options = activity.session.conn_options.tts_conn_options

            text_iter = text.__aiter__()
            try:
                first_chunk = await text_iter.__anext__()
            except StopAsyncIteration:
                return

            self.tracker.on_llm_first_sentence_ready()
            turn_id = self.call_state_machine.active_turn_id
            self.call_state_machine.transition(CallState.RESPONSE_VALIDATING, f"turn_{turn_id}")

            spec_or_facts = (
                self._training_spec
                if (getattr(self, "_training_spec", None) and training_facts(self._training_spec))
                else extract_prompt_facts(getattr(self, "instructions", "") or "")
            )
            call_lang = (
                self.language_controller.active_language
                if hasattr(self, "language_controller")
                else (
                    getattr(self, "_caller_language", None)
                    or getattr(self, "language_mode", None)
                    or (getattr(self, "speech_language", None) or {}).get("lang")
                )
            )
            first_was_grounded_fallback = False
            grounded_iter = stream_grounded_text(
                first_chunk,
                text_iter,
                spec_or_facts,
                language=call_lang,
                business_figures=set(self._business_figures),
                caller_text=self._last_caller_text,
                active_offering=getattr(self.conversation_memory, "active_offering", "") or self._last_flat_type,
                atomic_turn=True,
            )
            try:
                first_chunk, first_was_grounded_fallback = await grounded_iter.__anext__()
            except StopAsyncIteration:
                return
            if not self.call_state_machine.is_turn_current(turn_id):
                logger.info("[TTS Node] Dropping stale turn_id=%d before audio", turn_id)
                return
            if first_was_grounded_fallback:
                self._last_turn_was_grounded_blocked = True
                logger.warning(
                    "[Training] call=%s reply replaced because it stated ungrounded details not in this project's Training Room",
                    self.call_id,
                )
            if self.conversation_memory.is_unnecessary_repetition(first_chunk):
                logger.info("[Repetition] Detected semantically similar response in turn_id=%d", turn_id)

            spoken_turn_buffer: list[str] = []

            async def _grounded_text_only():
                async for chunk_txt, was_blocked in grounded_iter:
                    if not self.call_state_machine.is_turn_current(turn_id):
                        logger.info("[TTS Node] Aborting stale turn_id=%d mid-stream", turn_id)
                        return
                    if was_blocked:
                        self._last_turn_was_grounded_blocked = True
                        logger.warning(
                            "[Training] call=%s reply replaced because it stated ungrounded details not in this project's Training Room",
                            self.call_id,
                        )
                    yield chunk_txt

            text_iter = _grounded_text_only()

            # Follow LanguageController state cleanly; only synchronize TTS language if out of sync
            active_target_lang = (
                self.language_controller.active_language
                if hasattr(self, "language_controller")
                else (getattr(self, "_caller_language", None) or call_lang or "te-IN")
            )
            fallback_lang = active_target_lang or "te-IN"
            detected_lang = detect_text_language(first_chunk, default="") or (
                call_lang if first_was_grounded_fallback else None
            ) or fallback_lang
            # Keep active language locked to explicit controller unless native Indic script requires matching TTS
            desired_tts_lang = active_target_lang if active_target_lang else detected_lang
            if detected_lang not in ("en-IN",) and active_target_lang == "en-IN" and not self.language_controller.allow_code_switching:
                desired_tts_lang = "en-IN"
            active_tts = activity.tts
            opts = getattr(active_tts, "_opts", None)
            code = getattr(opts, "target_language_code", None)
            if not code:
                lang_obj = getattr(opts, "language", None)
                code = getattr(lang_obj, "language", None) or lang_obj
            current_lang = str(code or "")
            if opts is not None and current_lang[:2] != desired_tts_lang[:2]:
                if switch_tts_language(active_tts, desired_tts_lang, telugu_voice=self.telugu_voice):
                    if self.speech_language is not None:
                        self.speech_language["lang"] = desired_tts_lang
                    logger.info(
                        "[TTS Language Switch] Synced TTS to active language: %s -> %s (model=%s)",
                        current_lang,
                        desired_tts_lang,
                        getattr(getattr(active_tts, "_opts", None), "model", ""),
                    )

            allow_exception = self._can_use_closing_question_exception()

            # Every reply is the LLM's text voiced live: no pre-recorded clips
            self.call_state_machine.transition(CallState.TTS_GENERATING, f"turn_{turn_id}")
            self.tracker.on_first_tts_chunk(first_chunk)
            async with wrapped_tts.stream(conn_options=conn_options) as stream:

                async def _forward_standard(tts_stream: Any) -> None:
                    try:
                        chunk_gen = filter_tts_chunks(
                            first_chunk,
                            text_iter,
                            allow_exception=allow_exception,
                        )
                        async for chunk in merge_tts_chunks(chunk_gen, min_length=40, is_first_chunk_already_sent=False):
                            if not self.call_state_machine.is_turn_current(turn_id):
                                logger.info("[TTS Node] Stopping push for invalidated turn_id=%d", turn_id)
                                break
                            clean_chunk = chunk.strip()
                            if clean_chunk:
                                normalized_chunk = normalize_speech(clean_chunk, language=desired_tts_lang) or clean_chunk
                                spoken_turn_buffer.append(clean_chunk)
                                self.tracker.on_live_tts(clean_chunk)
                                stream_session = getattr(self, "stream_session", None)
                                if stream_session is not None:
                                    stream_session.note_agent_speech(clean_chunk)
                                logger.debug("[TTS Voice Chunk] length=%d, cached_ack=False", len(clean_chunk))
                                text_to_push = (
                                    convert_loanwords_to_latin(normalized_chunk)
                                    if is_latin_english_words_enabled()
                                    else normalized_chunk
                                )
                                tts_stream.push_text(text_to_push + " ")
                    except Exception as err:
                        logger.error("[TTS Node] Standard forwarding error: %s", err)
                    finally:
                        tts_stream.end_input()

                forward_task = asyncio.create_task(_forward_standard(stream))
                first_frame_recorded = False
                try:
                    async for ev in stream:
                        if not self.call_state_machine.is_turn_current(turn_id):
                            break
                        if not first_frame_recorded:
                            self.call_state_machine.transition(CallState.AGENT_SPEAKING, f"turn_{turn_id}")
                            self.tracker.on_tts_first_audio_byte()
                            first_frame_recorded = True
                        yield ev.frame
                finally:
                    await utils.aio.cancel_and_wait(forward_task)
                    full_spoken = " ".join(spoken_turn_buffer).strip()
                    if full_spoken:
                        completed = self.call_state_machine.is_turn_current(turn_id)
                        self.conversation_memory.record_agent_response(full_spoken, completed=completed)
                        if not completed:
                            self.conversation_memory.mark_interrupted(full_spoken)
        finally:
            if temporary_adapter is not None:
                await temporary_adapter.aclose()

    async def llm_node(
        self,
        chat_ctx: llm.ChatContext,
        tools: list[llm.Tool],
        model_settings: ModelSettings,
    ) -> AsyncGenerator[llm.ChatChunk | str | FlushSentinel, None]:
        """LLM node suppressing empty caller turns, pruning conversation history beyond 12 turns,
        and failing gracefully with fallback on errors.
        """
        has_yielded = False
        try:
            # Item 3: Empty-turn gate: find the latest USER message correctly even when tool calls or config items come after it.
            last_user = None
            for item in reversed(chat_ctx.items):
                if is_chat_message(item) and getattr(item, "role", None) == "user":
                    last_user = item
                    break

            # A system instruction at the end (generate_reply: greeting, silence check, goodbye) asks the LLM to
            # speak without a caller turn; every word the caller hears comes from the LLM, no fixed lines.
            messages = [item for item in chat_ctx.items if is_chat_message(item)]
            system_turn = len(messages) > 1 and getattr(messages[-1], "role", None) == "system"

            if not system_turn and (
                not last_user or not getattr(last_user, "text_content", "") or self.echo_guard.is_truly_empty(last_user.text_content)
            ):
                logger.warning("[LLM Node] Suppressing generation: empty caller turn")
                return

            turn_id = self.call_state_machine.begin_turn()
            self.call_state_machine.transition(CallState.LLM_GENERATING, f"turn_{turn_id}")

            # LanguageController maintains active language strictly: English code-switched terms inside Telugu
            # conversation must NEVER auto-flip language without an explicit switch request.
            self.language_mode = self.language_controller.active_language
            self.conversation_memory.current_language = self.language_controller.active_language

            # Answer the *current* successful callback tool output directly. A second
            # model round trip can fail or invent a different slot after a correction.
            saved = getattr(self.tools_context, "callback_state", {}) or {}
            last = chat_ctx.items[-1] if chat_ctx.items else None
            lang = self.language_mode.lower()
            if (lang.startswith(("te", "en")) and saved.get("confirmation")
                    and getattr(last, "type", "") == "function_call_output"
                    and getattr(last, "name", "") in ("request_callback", "schedule_auto_retry")
                    and not last.is_error and last.output == saved.get("result")
                    and saved.get("turn") == self.tools_context.current_turn_number):
                has_yielded = True
                yield saved["confirmation"]
                return

            # Item 2: History pruning beyond 12 user turns
            user_indices = [
                idx for idx, item in enumerate(chat_ctx.items)
                if is_chat_message(item) and getattr(item, "role", None) == "user"
            ]
            target_chat_ctx = chat_ctx
            if len(user_indices) > 12:
                tools_ctx = getattr(tools, "context", None) or getattr(self, "tools_context", None)
                target_chat_ctx = prune_chat_context(chat_ctx, max_turns=12, keep_turns=8, tools_context=tools_ctx)
                logger.info(
                    "[Context Pruning] Pruned chat context: original_turns=%d, kept_turns=8",
                    len(user_indices),
                )

            runtime_notes: list[str] = []

            # What the caller already said: from the whole call, pruned turns included
            note = known_facts_note(
                (
                    getattr(item, "text_content", "") or ""
                    for item in chat_ctx.items
                    if is_chat_message(item) and getattr(item, "role", None) == "user"
                ),
                is_real_estate=getattr(self, "_is_real_estate", True),
            )
            if note:
                runtime_notes.append(note)

            if getattr(self, "_last_turn_was_grounded_blocked", False):
                self._last_turn_was_grounded_blocked = False
                runtime_notes.append(
                    "GROUNDING CORRECTION: Your previous draft reply mentioned an unsupported number, "
                    "contact, URL, demo name, or forbidden claim outside FACTS and was blocked before audio. "
                    "Strictly use only facts present in FACTS or the configured Unknown Question Response Strategy."
                )

            active_lang = self.current_language()
            facts = training_facts(self._training_spec) or extract_prompt_facts(getattr(self, "instructions", "") or "")
            question = getattr(last_user, "text_content", "") if last_user else ""
            lookup, focus = question, ""
            if last is last_user and last_user:
                lookup, focus = self.conversation_memory.training_focus(question, self._training_spec)
                if focus:
                    runtime_notes.append(focus)
            if not system_turn and (flats := flat_types(question)):
                self._last_flat_type = f"{next(iter(flats))} BHK" if len(flats) == 1 else ""
            # Only route a fresh user question. Tool results and system turns
            # must finish through LiveKit, even when the last user asked a price.
            if not self._is_real_estate and last is last_user and last_user:
                active = self.conversation_memory.active_offering
                details = next((o.searchable_text() for o in self._training_spec.offerings
                                if o.name.strip() == active), "")
                prior = next((m.text_content or "" for m in reversed(messages)
                              if getattr(m, "role", None) == "assistant"), "")
                if (self._uncertain_figure and question == self._uncertain_figure
                        and self.language_mode.lower().startswith(("te", "en"))):
                    verified = ("మొత్తం సరిగ్గా వినిపించలేదు. మళ్లీ చెప్తారా అండి?"
                                if self.language_mode.lower().startswith("te")
                                else "I didn't catch the amount. Could you repeat it, please?")
                else:
                    verified = finance_answer(
                        question, facts, self.language_mode, active_service=active, service_details=details,
                        previous_reply=prior, requirement=self.conversation_memory.customer_info.get("funding_need", ""),
                    )
                if verified and self.call_state_machine.is_turn_current(turn_id):
                    has_yielded = True
                    yield verified
                    return
                runtime_notes.append(
                    "Never infer a caller's business from an unclear fragment. Ask for clarification. "
                    "Explain only the services asked about."
                )
                if "invoice financing" in facts.lower():
                    runtime_notes.append(
                        "A funding requirement is not a price question. Treat the amount only as a request. "
                        "Never use the caller's amount as a payout example or imply that it was approved. "
                        "Underwriting time is never a payout deadline. Explain tranches as funding in stages "
                        "and oversight as monitoring progress. Use only terms relevant to the selected service."
                    )
            if self._is_real_estate and chat_ctx.items and chat_ctx.items[-1] is last_user:
                verified = project_fact_answer(question, facts, self.language_mode, self._last_flat_type)
                if verified and self.call_state_machine.is_turn_current(turn_id):
                    has_yielded = True
                    yield verified
                    return
            if facts and question and not system_turn:
                retrieved = retrieve(facts, lookup, language=active_lang)
                localized_unknown = unknown_line(facts, language=active_lang)
                custom_unknown = getattr(getattr(self, "_training_spec", None), "unknown_strategy", "") or ""
                unknown_rule = (
                    f"- If the caller asks a business detail (price, offer, address, hours, policy, contact) NOT in this text, "
                    f"convey the configured strategy naturally in {language_name(active_lang)}: {custom_unknown}"
                    if custom_unknown and "senior specialist shares the exact verified information" not in custom_unknown.lower()
                    else f"- Only if the caller asks a specific business detail/price/policy NOT in this text, reply naturally: {localized_unknown}"
                )
                runtime_notes.append(
                    "RETRIEVED TRAINING ROOM for this turn.\n"
                    "- Answer business facts (prices, discounts, hours, address, services, contacts, policies) ONLY when this text contains them.\n"
                    f"{unknown_rule}\n"
                    "- If the caller asks an UNRELATED/OFF-TOPIC question (e.g. weather, personal chat, jokes) or says they didn't enquire / asks why you called, DO NOT use the unknown-detail line — answer warmly like a human in 1 short sentence and gently pivot back (or apologize & clarify).\n"
                    f"{retrieved}"
                )

            if not system_turn:
                runtime_notes.append(self.language_controller.system_directive())
                stage_directive = self.stage_controller.build_stage_directive(self.conversation_memory)
                if stage_directive:
                    runtime_notes.append(stage_directive)
                if self._is_real_estate:
                    runtime_notes.append(ANSWER_POLICY)
                if last is last_user and last_user:
                    runtime_notes.append(
                        "Answer the current question first in everyday language. Use the project's descriptions, "
                        "features, FAQ and restrictions. Explain the process and what it means to this caller. "
                        "Preserve qualifications. Never turn a condition into a promise. "
                        "Use simple words in the caller's language for technical terms. Do not volunteer "
                        "pricing, eligibility, other products or next steps when explaining a service. "
                        "Keep simple turns to one or two short sentences. Ask at most one relevant question, "
                        "never a compound question. Vary your openings. Avoid routine honorifics and filler. "
                        "In Telugu prefer conversational phrasing like 'మీరు ఏ వ్యాపారం చేస్తున్నారు?' "
                        "Use 'పెట్టుబడి', 'విడతలుగా', 'పని ఎలా సాగుతోందో చూస్తారు' instead of financial jargon. "
                        "If the caller asks to explain each option, briefly distinguish them before asking for a choice. "
                        "only if needed. Do not repeat the service list or ask again for a stated amount. "
                        "If unclear, ask for only the missing detail. Tool and safety rules still apply."
                    )

            if runtime_notes:
                target_chat_ctx = target_chat_ctx.copy()
                last_user_pos = next(
                    (
                        i
                        for i in range(len(target_chat_ctx.items) - 1, -1, -1)
                        if is_chat_message(target_chat_ctx.items[i]) and getattr(target_chat_ctx.items[i], "role", None) == "user"
                    ),
                    None,
                )
                if system_turn or last_user_pos is None:
                    for rn in runtime_notes:
                        target_chat_ctx.add_message(role="system", content=rn)
                else:
                    prefix = list(target_chat_ctx.items[:last_user_pos])
                    tail = list(target_chat_ctx.items[last_user_pos:])
                    temp_sys = llm.ChatContext()
                    for rn in runtime_notes:
                        temp_sys.add_message(role="system", content=rn)
                    target_chat_ctx = llm.ChatContext(items=[*prefix, *temp_sys.items, *tail])

            previous_reply = next(
                (
                    getattr(item, "text_content", "") or ""
                    for item in reversed(chat_ctx.items)
                    if is_chat_message(item) and getattr(item, "role", None) == "assistant"
                ),
                "",
            )
            def generate():
                return Agent.default.llm_node(self, target_chat_ctx, tools, model_settings)

            source = generate() if system_turn else retry_empty_turn(
                generate, lambda: self.call_state_machine.is_turn_current(turn_id), self.language_mode, question
            )
            async for chunk in drop_repeated_opener(source, previous_reply):
                if not self.call_state_machine.is_turn_current(turn_id):
                    logger.info("[LLM Node] Stopping superseded generation turn_id=%d", turn_id)
                    return
                has_yielded = True
                yield chunk

        except Exception as e:
            logger.exception("[LLM Node] Error in custom llm_node; falling back to default llm_node: %s", e)
            try:
                if not has_yielded:
                    fallback_ctx = locals().get("target_chat_ctx") or chat_ctx
                    async for chunk in Agent.default.llm_node(self, fallback_ctx, tools, model_settings):
                        has_yielded = True
                        yield chunk
            except Exception as fallback_err:
                logger.exception("[LLM Node] Default llm_node also failed: %s", fallback_err)

    async def on_user_turn_completed(self, turn_ctx: llm.ChatContext, new_message: llm.ChatMessage) -> None:
        raw_text = new_message.text_content or ""
        # 0. Evaluate explicit language switch BEFORE keep_call_script removes non-active Indic scripts
        lang_decision = self.language_controller.process_caller_turn(raw_text)
        if lang_decision.switched:
            new_lang = lang_decision.active_language
            self._caller_language = new_lang
            self.language_mode = new_lang
            self.conversation_memory.current_language = new_lang
            if self.speech_language is not None:
                self.speech_language["lang"] = new_lang
            try:
                activity = self._get_activity_or_raise()
                if switch_stt_language(getattr(activity, "stt", None), self.language_controller.stt_language):
                    self.request_stt_reconnect()
                switch_tts_language(getattr(activity, "tts", None), self.language_controller.tts_language, telugu_voice=self.telugu_voice)
            except Exception as err:
                logger.debug("[LanguageSwitch] runtime STT/TTS switch update skipped: %s", err)
            logger.info("[LanguageSwitch] %s -> %s", lang_decision.previous_language, new_lang)

        clean_text = keep_call_script(raw_text, self.language_mode or "te-IN").strip()
        if not clean_text and lang_decision.switched:
            clean_text = raw_text.strip()
        vocab_terms = self._training_spec.vocabulary_terms() if getattr(self, "_training_spec", None) else []
        if vocab_terms:
            clean_text = apply_project_vocabulary(clean_text, vocab_terms)
        if clean_text != raw_text.strip():
            new_message.content = [clean_text]
        clean_text = await handle_transcript_script_check(clean_text, self.call_id, self.api_client)
        word_count = len(clean_text.split())
        speech_duration = self.tracker.get_current_user_speech_duration()
        caller_start_time = self.tracker.t_user_speech_start

        stt_conf = getattr(self, "_last_stt_confidence", 0.0)
        self._last_stt_confidence = 0.0
        uncertain = is_low_confidence_critical_turn(clean_text, stt_conf)
        if uncertain:
            turn_ctx.add_message(
                role="system",
                content=(
                    "LOW-CONFIDENCE TRANSCRIPTION ALERT: The caller stated a critical number, amount, phone, or email "
                    "that was heard indistinctly. Politely ask them to confirm or repeat that specific detail cleanly."
                ),
            )

        session = self.session_ref()
        # Item 1: Track agent speaking directly from LiveKit session agent state, not custom flags
        agent_is_currently_speaking = bool(session and str(session.agent_state).lower() == "speaking")

        # Item 2: Interruption decision is based on whether agent was speaking when caller STARTED speaking
        was_interruption = bool(
            self.caller_started_while_agent_speaking
            or getattr(new_message, "interrupted", False)
        )
        if was_interruption:
            barge_kind = classify_interruption_utterance(clean_text)
            if barge_kind == "interruption":
                self.call_state_machine.invalidate_turn("genuine_caller_interruption")
                last_agent = self.tracker.get_last_agent_text() if hasattr(self.tracker, "get_last_agent_text") else ""
                self.conversation_memory.mark_interrupted(last_agent or "")

        # Item 3: Safety net - if 2 caller turns in a row were ignored, stop ignoring and answer the next one
        if self.consecutive_ignored_turns >= 2 and not self.echo_guard.is_truly_empty(clean_text):
            logger.warning(
                "[SafetyNet] %d caller turns in a row were ignored. Stopping ignore filter and answering: '%s'",
                self.consecutive_ignored_turns,
                clean_text,
            )
            self.consecutive_ignored_turns = 0
            self.caller_started_while_agent_speaking = False
            self.safety_manager.on_caller_speech()
            await super().on_user_turn_completed(turn_ctx, new_message)
            return

        # 1. Truly empty or punctuation-only transcripts are ALWAYS ignored
        if self.echo_guard.is_truly_empty(clean_text):
            self.consecutive_ignored_turns += 1
            logger.info(
                "[EchoGuard] Discarding empty/punctuation turn: '%s' (agent_speaking=%s, duration=%.2fs, words=%d)",
                clean_text,
                agent_is_currently_speaking,
                speech_duration,
                word_count,
            )
            self.tracker.log_ignored_turn(
                clean_text,
                "empty",
                agent_speaking=agent_is_currently_speaking,
                speech_duration=speech_duration,
                word_count=word_count,
            )
            await self.api_client.log_call_event(
                self.call_id,
                "turn_ignored: empty",
                {
                    "reason": "empty_or_punctuation_only",
                    "caller_transcript": clean_text,
                    "agent_speaking": agent_is_currently_speaking,
                    "speech_duration": speech_duration,
                    "word_count": word_count,
                },
            )
            raise StopResponse()

        # A network hold message is not the caller. Ignore it and keep the call open.
        from agent.safety import is_carrier_hold, is_voicemail_or_machine
        if is_carrier_hold(clean_text):
            logger.info("[STT] Ignoring a network hold line")
            raise StopResponse()

        # Check Voicemail / Answering machine on first caller turn
        if self.tracker.turn_count == 0 and is_voicemail_or_machine(clean_text):
            logger.warning("[Voicemail] Answering machine or voicemail detected in first caller turn")
            await self.api_client.log_call_event(
                self.call_id,
                "voicemail_detected",
                {"caller_transcript": clean_text}
            )
            asyncio.create_task(self.safety_manager.end_call_fnc("voicemail"))
            raise StopResponse()

        # 2. A single filler ("okay", "హా") said over the agent: the agent has already stopped for it, so it
        # goes to the LLM, which carries on from where it was cut off (prompt rule) instead of going silent.
        is_filler, filler_word = self.echo_guard.is_single_filler(clean_text)
        if is_filler and was_interruption:
            logger.info(
                "[EchoGuard] Backchannel while agent speaking: '%s' (%s); agent continues its point",
                clean_text,
                filler_word,
            )

        # 3. Compare caller transcript with recent agent speech (Echo Guard)
        is_echo, ratio, details = self.echo_guard.check_echo(
            clean_text,
            caller_speech_start_time=caller_start_time,
            is_agent_speaking=was_interruption,
        )
        if is_echo:
            self.consecutive_ignored_turns += 1
            logger.warning(
                "[EchoGuard] Detected echo in caller transcript: '%s' (overlap=%.2f >= %.2f, run=%d, agent_speaking=%s, duration=%.2fs, words=%d)",
                clean_text,
                ratio,
                self.echo_guard.similarity_threshold,
                details.get("max_consecutive_run", 0),
                agent_is_currently_speaking,
                speech_duration,
                word_count,
            )
            self.tracker.log_ignored_turn(
                clean_text,
                "echo",
                agent_speaking=agent_is_currently_speaking,
                speech_duration=speech_duration,
                word_count=word_count,
            )
            await self.api_client.log_call_event(
                self.call_id,
                "turn_ignored: echo",
                {
                    "reason": "echo",
                    "caller_transcript": clean_text,
                    "overlap_ratio": ratio,
                    "threshold": self.echo_guard.similarity_threshold,
                    "details": details,
                    "agent_speaking": agent_is_currently_speaking,
                    "speech_duration": speech_duration,
                    "word_count": word_count,
                },
            )
            raise StopResponse()

        # Merge related utterances if caller added speech while earlier turn was generating
        clean_text = self.call_state_machine.append_utterance_and_merge_if_generating(clean_text) or clean_text

        # "నా బిజినెస్" then "clothing store" is one answer. The model hears both parts together.
        if self._pending_fragment and self._pending_fragment not in clean_text:
            clean_text = f"{self._pending_fragment} {clean_text}".strip()
        self._pending_fragment = ""
        new_message.content = [clean_text]
        self._last_caller_text = clean_text
        asked = self.tracker.get_last_agent_text() if hasattr(self.tracker, "get_last_agent_text") else ""
        self._uncertain_figure = clean_text if uncertain and funding_requirement(clean_text) else ""
        if not uncertain:
            self._business_figures |= business_figures_from_caller(clean_text, asked or "")
        if not uncertain and not self._is_real_estate and "invoice financing" in training_facts(self._training_spec).lower():
            need = funding_requirement(clean_text)
            if need:
                old = self.conversation_memory.customer_info.get("funding_need")
                if old:
                    self._business_figures.discard(old)
                self.conversation_memory.customer_info["funding_need"] = need
                self._business_figures.add(need)
        # A new caller turn cancels a pending "please continue".
        self._continue_token += 1

        turn_signals = self.conversation_memory.record_caller_turn(
            clean_text,
            spec=self._training_spec,
            is_interruption=was_interruption,
        )
        self.stage_controller.advance_if_ready(self.conversation_memory, turn_signals)
        if turn_signals.get("is_hold"):
            self.safety_manager.enter_customer_hold()
            self.call_state_machine.enter_customer_hold()
            turn_ctx.add_message(
                role="system",
                content=(
                    "CALLER REQUESTED HOLD/WAIT: Acknowledge very briefly in 2-4 words (e.g. 'Sure, take your time.' / "
                    "'సరే అండి.') and STOP speaking completely until they return."
                ),
            )
        else:
            if self.call_state_machine.customer_hold_active:
                self.safety_manager.exit_customer_hold()
                self.call_state_machine.exit_customer_hold()
            if turn_signals.get("wants_human"):
                if self._training_spec.human_transfer_enabled:
                    self.call_state_machine.transition(CallState.HUMAN_TRANSFER_PENDING, "caller_requested_human")
                else:
                    turn_ctx.add_message(
                        role="system",
                        content=(
                            "HUMAN REPRESENTATIVE REQUESTED: Live warm transfer is NOT enabled for this project. "
                            "Honestly tell the caller you cannot transfer live right now, and offer to schedule a callback "
                            "if callback scheduling is authorized. NEVER claim you transferred or notified someone unless a tool succeeded."
                        ),
                    )

        # "ఆ చెప్పండి" before the greeting ends: one continuation, not a second copy of the question
        # and not silence. A question or "stop" during the greeting gets no such note and is answered.
        greeting_done = self.greeting_playout_finished_at
        said_before_greeting_ended = greeting_done is None or (
            caller_start_time is not None and caller_start_time < greeting_done
        )
        note = greeting_turn_note(clean_text, said_before_greeting_ended)
        if note:
            logger.info("[Turn] Greeting 'go ahead' continues once")
            turn_ctx.add_message(role="system", content=note)

        if caller_intent(clean_text) == "callback_requested":
            turn_ctx.add_message(
                role="system",
                content=(
                    "The caller asked for a callback. Stop the current pitch now. Acknowledge once and ask only "
                    "for a usable callback day and time; if they already gave one, call request_callback and "
                    "confirm only after it succeeds. Do not repeat this question after they answer."
                ),
            )
        if is_dnc_or_complaint_turn(clean_text):
            turn_ctx.add_message(
                role="system",
                content=(
                    "The caller is upset, complaining, refusing, or asking not to be contacted. Respond calmly to "
                    "their actual words and stop the sales pitch. Rudeness or a complaint alone is not a do-not-call "
                    "request: call add_to_dnc only if they explicitly ask us not to call again. Mark not interested "
                    "only for a clear sales refusal. If they ask to end the call, give one brief goodbye and end it."
                ),
            )

        # "నా బిజినెస్." is the start of the answer. Speaking now asks the question again.
        # If they are still silent after 1.5s, ask once for the rest.
        if caller_turn_should_wait(clean_text):
            self._unfinished_holds += 1
            self._pending_fragment = clean_text
            self._continue_token += 1
            token = self._continue_token
            logger.info("[Turn] Unfinished caller line; asking once after %.1fs", CONTINUE_AFTER_SECONDS)

            async def _ask() -> None:
                session = self.session_ref() if self.session_ref else None
                if session is not None:
                    await session.generate_reply(instructions=UNFINISHED_CONTINUE_NOTE)

            asyncio.create_task(
                ask_once_if_still_waiting(token, lambda: self._continue_token, _ask, CONTINUE_AFTER_SECONDS)
            )
            raise StopResponse()
        self._unfinished_holds = 0

        # 4. Speech over the agent: LiveKit has already stopped the agent for it (it pauses on the caller's voice and
        # stops on their words), so it is always answered. Discarding it as a "weak interruption" left the call silent
        # until the caller spoke again. Echo of the agent's own voice is filtered above.
        if was_interruption:
            logger.info("[Barge-in] Caller spoke over the agent (%.2fs); answering", speech_duration)

        # Valid user turn: reset counters, notify safety manager and allow LLM generation
        self.consecutive_ignored_turns = 0
        self.caller_started_while_agent_speaking = False
        self.safety_manager.on_caller_speech()

        await super().on_user_turn_completed(turn_ctx, new_message)


# The agent introduces itself by name and company, without calling itself an AI assistant (owner's
# decision, 2026-10-31); asked directly, it answers honestly (prompt rule). Greeting templates saved
# in the agents table before that still carry the old wording, so it is rewritten when they are used.
_AI_LABEL_REWRITES = (
    (re.compile(r",\s*ఏఐ అసిస్టెంట్ని\s*\."), " మాట్లాడుతున్నాను."),
    (re.compile(r",\s*ಎಐ ಅಸಿಸ್ಟೆಂಟ್\s*\."), " ಮಾತನಾಡುತ್ತಿದ್ದೇನೆ."),
    (re.compile(r",\s*एआई असिस्टेंट बोल रही हूँ\s*।"), " बोल रही हूँ।"),
    (re.compile(r",\s*ஏஐ உதவியாளர்\s*\."), " பேசுகிறேன்."),
    (re.compile(r",\s*an AI assistant from ", re.IGNORECASE), " from "),
)


def strip_ai_label(text: str) -> str:
    """Removes the old 'AI assistant' self-label from a greeting or introduction."""
    for pattern, replacement in _AI_LABEL_REWRITES:
        text = pattern.sub(replacement, text)
    return text


_STOCK_WELCOME_RE = re.compile(
    r"calling\s+regarding\s+your\s+recent\s+inquiry|how\s+can\s+i\s+help\s+you\s+today",
    re.IGNORECASE,
)


def _infer_call_type(context: dict) -> str:
    explicit = (context.get("call_type") or "").strip().lower()
    if explicit in ("form_submission", "manual_entry", "bulk_call", "callback", "inbound"):
        return explicit
    source = (context.get("lead_source") or "").lower()
    direction = (context.get("direction") or "").lower()
    if "inbound" in source or direction == "inbound":
        return "inbound"
    if "callback" in source:
        return "callback"
    if any(k in source for k in ("bulk", "excel", "csv")):
        return "bulk_call"
    if any(k in source for k in ("manual", "dialer")):
        return "manual_entry"
    return "form_submission"



def _is_platform_brand(name: Optional[str]) -> bool:
    """True for labels that must not be spoken as the client company or project."""
    raw = (name or "").strip()
    if not raw:
        return True
    folded = re.sub(r"[\s_\-—–]+", "", raw).lower()
    if folded in {"enquiry", "enquir", "default", "mainproject"}:
        return True
    if folded.endswith("mainproject") or folded.endswith("workspace"):
        return True
    if folded in {
        "healthcare",
        "healthcareclinics",
        "healthcareandclinics",
        "realestate",
        "realestatebuilders",
    }:
        return True
    return False


def _tidy_spoken_name(name: str) -> str:
    """Drop a trailing 's that makes 'Manipal hospital's' sound like a label, not a hospital."""
    return re.sub(r"['’]s$", "", (name or "").strip()).strip()


def _label_from_facts(facts: str, *labels: str) -> str:
    for label in labels:
        match = re.search(rf"^{re.escape(label)}:\s*(.+)$", facts or "", re.MULTILINE | re.IGNORECASE)
        if match:
            value = match.group(1).strip()
            if value and not _is_platform_brand(value):
                return value
    return ""


def _spoken_price(raw: str) -> str:
    """A price the opening may say. A training note such as 'do not quote a rate' is not a price."""
    text = re.sub(r"\s+", " ", (raw or "").strip())
    if not text or len(text) > 48:
        return ""
    if re.search(r"\b(do not|don't|never|must not|avoid)\b", text, re.IGNORECASE):
        return ""
    if not re.search(r"\d|₹|\brs\b|lakh|crore|లక్ష|కోటి", text, re.IGNORECASE):
        return ""
    return text


def _first_offer(facts: str) -> str:
    """First Training Room offering, with a short price when one is written."""
    lines = (facts or "").splitlines()
    for index, line in enumerate(lines):
        match = re.match(r"Offering\s+\d+:\s*(.+)", line.strip(), re.IGNORECASE)
        if not match:
            continue
        name = match.group(1).strip()
        if not name or _is_platform_brand(name):
            continue
        price = ""
        for extra in lines[index + 1 : index + 6]:
            price_match = re.match(r"-\s*Price:\s*(.+)", extra.strip(), re.IGNORECASE)
            if not price_match:
                continue
            price = _spoken_price(price_match.group(1))
            break
        return f"{name}, {price}" if price else name
    return ""


def _pickup_intro(lang: str, lead: str, agent: str, company: str, project: str, offer: str) -> str:
    """Short line spoken the moment a manual or bulk call is answered. No model round-trip."""
    topic = (project or "").strip()
    detail = (offer or "").strip()
    if not topic or topic.lower() == (company or "").strip().lower() or _is_platform_brand(topic):
        topic = ""
    if detail.lower() == topic.lower() or _is_platform_brand(detail):
        detail = ""
    code = (lang or "te").lower()
    if (code.startswith(("te", "en")) and detail.lower() == "invoice financing"
            and (not topic or topic.casefold().rstrip("y") == company.casefold().rstrip("y"))):
        if code.startswith("en"):
            return f"Hello {lead}, this is {agent} from {company}. May I explain how invoice financing works?"
        return (f"నమస్తే {lead} గారు. నేను {company} నుంచి {agent} మాట్లాడుతున్నాను. "
                "Invoice Financing ఎలా పనిచేస్తుందో చెప్పనా?")
    if code.startswith("kn"):
        if topic:
            middle = f"ನಾವು {topic} ಸೇವೆಗಳನ್ನು ನೀಡುತ್ತಿದ್ದೇವೆ." + (f" {detail}." if detail else "")
            ask = "ನಿಮಗೆ ಇದರ ಬಗ್ಗೆ ವಿವರಗಳು ಬೇಕೇ?"
        elif detail:
            middle = f"ನಾವು {detail} ಸೇವೆಗಳನ್ನು ನೀಡುತ್ತಿದ್ದೇವೆ."
            ask = "ನಿಮಗೆ ಇದರ ಬಗ್ಗೆ ವಿವರಗಳು ಬೇಕೇ?"
        else:
            middle = ""
            ask = "ನಮ್ಮ ಸೇವೆಗಳ ವಿವರ ಬೇಕೇ?"
        return f"ನಮಸ್ಕಾರ {lead} ಅವರೇ, ನಾನು {agent}, {company} ಇಂದ ಕರೆ ಮಾಡುತ್ತಿದ್ದೇನೆ. {middle} {ask}".strip()
    if code.startswith("hi"):
        if topic:
            middle = f"हम {topic} की सेवाएं देते हैं।" + (f" {detail}." if detail else "")
            ask = "क्या आपको इसकी जानकारी चाहिए?"
        elif detail:
            middle = f"हम {detail} की सेवाएं देते हैं।"
            ask = "क्या आपको इसकी जानकारी चाहिए?"
        else:
            middle = ""
            ask = "क्या आपको हमारी सेवाओं का विवरण चाहिए?"
        return f"नमस्ते {lead} जी, मैं {agent}, {company} से कॉल कर रही हूँ। {middle} {ask}".strip()
    if code.startswith("ta"):
        if topic:
            middle = f"நாங்கள் {topic} சேவைகளை வழங்குகிறோம்." + (f" {detail}." if detail else "")
            ask = "உங்களுக்கு இதுபற்றி விவரங்கள் வேண்டுமா?"
        elif detail:
            middle = f"நாங்கள் {detail} சேவைகளை வழங்குகிறோம்."
            ask = "உங்களுக்கு இதுபற்றி விவரங்கள் வேண்டுமா?"
        else:
            middle = ""
            ask = "எங்கள் சேவைகளின் விவரங்கள் வேண்டுமா?"
        return f"வணக்கம் {lead}, நான் {agent}, {company}-லிருந்து பேசுகிறேன். {middle} {ask}".strip()
    if code.startswith("en") or not code.startswith("te"):
        if topic:
            middle = f"We provide {topic} services." + (f" {detail}." if detail else "")
            ask = "Would you like details on this?"
        elif detail:
            middle = f"We provide {detail} services."
            ask = "Would you like details on this?"
        else:
            middle = ""
            ask = "Would you like the details of our services?"
        return f"Hello {lead}, I am {agent} from {company}. {middle} {ask}".strip()
    if topic:
        middle = f"మేము {topic} సేవలు అందిస్తున్నాము." + (f" {detail}." if detail else "")
        ask = "మీకు దీని గురించి వివరాలు కావాలా?"
    elif detail:
        middle = f"మేము {detail} సేవలు అందిస్తున్నాము."
        ask = "మీకు దీని గురించి వివరాలు కావాలా?"
    else:
        middle = ""
        ask = "మీకు మా సేవల వివరాలు కావాలా?"
    return (
        f"నమస్తే {lead} గారు, నేను {agent}, {company} నుంచి కాల్ చేస్తున్నాను. {middle} {ask}"
    ).strip()


def caller_intent(text: str) -> str:
    """What the caller asked for, from their own words. Empty when the call did not decide a next step."""
    raw = (text or "").lower()
    if not raw.strip():
        return ""
    later = any(
        phrase in raw
        for phrase in (
            "ఇప్పుడు వద్దు",
            "ఇప్పుడు కాదు",
            "తర్వాత కాల్",
            "మళ్ళీ కాల్",
            "మళ్లీ కాల్",
            "కాల్ బ్యాక్",
            "call back",
            "callback",
            "call me later",
            "బిజీ",
            "i am busy",
            "i'm busy",
            "not now",
        )
    )
    rejected = any(
        phrase in raw
        for phrase in (
            "not interested",
            "don't call",
            "do not call",
            "stop calling",
            "never call",
            "remove my number",
            "అవసరం లేదు",
            "ఇష్టం లేదు",
            "కాల్ చేయకండి",
            "ఫోన్ చేయకండి",
            "వద్దండి",
            "మాట్లాడకండి",
        )
    )
    if rejected and not later:
        return "not_interested"
    agreed = any(
        phrase in raw
        for phrase in (
            "వస్తాను",
            "వస్తాం",
            "book చేయండి",
            "బుక్ చేయండి",
            "appointment",
            "అపాయింట్",
            "రేపు వస్త",
            "checkup book",
            "confirm చేయండి",
            "కన్ఫర్మ్ చేయండి",
            "book the appointment",
            "book an appointment",
            "site visit",
            "సైట్ విజిట్",
            "నేను వస్తా",
        )
    )
    booked_slot = bool(
        re.search(r"(రేపు|ఎల్లుండి|tomorrow|day after tomorrow)", raw)
        and re.search(
            r"(\d{1,2}\s*[:.]\s*\d{2}|\d{1,2}\s*(గంట|am|pm)|ఉదయం|పొద్దున|సాయంత్రం|మధ్యాహ్నం|morning|evening|afternoon)",
            raw,
        )
    )
    if (agreed or booked_slot) and not rejected:
        return "appointment_booked"
    if later or any(
        phrase in raw
        for phrase in (
            "interested",
            "ఆసక్తి ఉంది",
            "వివరాలు పంప",
            "send the details",
            "send details",
            "whatsapp",
            "ఆలోచిస్త",
            "too costly",
            "too expensive",
            "price is high",
            "ధర ఎక్కువ",
            "బడ్జెట్",
            "రావడం కుదరదు",
            "రాలేను",
            "can't come",
            "cannot come",
            "not coming",
        )
    ):
        return "callback_requested"
    return ""


_CALLER_REACTIONS = """

CALLER REACTIONS (live on every call — calm voice, one or two warm sentences, never sharp, never angry, never a one-word cutoff):

1. NOT INTERESTED — they clearly refuse the offer or say they are not interested.
   Speak softly and stop. Telugu: "సరే గారు, మీ సమయానికి ధన్యవాదాలు. మిమ్మల్ని మళ్ళీ disturb చేయను."
   English: "Of course. Thank you for your time. I won't call again."
   Then call mark_not_interested. Call add_to_dnc only if they explicitly ask us not to call again. Being upset or rude is not by itself a DNC request.
   Do not argue, do not offer a visit, and do not sound cold.

2. FOLLOW UP — busy, not now, call me later, the price feels high, or they cannot visit, and they never name a day and a time.
   This rule also applies when they interrupt you or say they are busy and ask you to call later. Stop the current pitch immediately; do not finish it, repeat it, or ask about their business, need, or funding.
   Acknowledge once and ask only when our team should call back (for example, morning or evening). If they give a day and time, call request_callback with that slot and confirm it. If they only say "later", ask one short question to get a usable day and time before calling request_callback.
   Never claim that a callback is scheduled until request_callback succeeds. Do not ask the callback-time question again after they answer it.

3. APPOINTMENT — they agree to come, or they lock a day and a time. Tomorrow at 10, tomorrow morning, the day after, a site visit, a clinic visit, or a checkup are all appointments.
   Repeat that day and time once, call book_site_visit, and say it is confirmed.
   A time booked for tomorrow is an appointment. Do not call request_callback after they name the day and the time.
   Healthcare says "appointment". A property project may say "site visit".

4. SOMETHING ELSE — they talk about another topic, or the words are unclear.
   One calm sentence, then bring them back to the company. Telugu: "సరే గారు, అర్థమైంది. మనం మా సేవ గురించి కొనసాగిద్దాం."
   Do not mark them not interested unless they refused. Do not book a time they did not ask for.

5. TELL ME THE SERVICES — they answer the opening with చెప్పండి, tell me, yes, or go ahead.
   Say the services. Two short sentences from the written facts. No question in that turn.
   Only use a department or a product if it is written in the facts.

6. STOP — they say cut the call, hang up, కాల్ కట్, don't send WhatsApp, or why are you calling.
   If they ask why you called, one sentence: you called to tell them about the company's services.
   If they say do not send WhatsApp, agree and do not offer it again.
   If they say cut the call, one goodbye and call end_call. Do not ask morning or evening. Do not ask if the voice is clear.

7. UPSET OR RUDE — they complain, use insults, or speak angrily.
   Stay calm and respectful; never argue, insult them back, or continue the pitch. Acknowledge the specific concern and apologize briefly when appropriate. Ask at most once whether they want help with the concern or want to end the call. If they ask to end it, say one short goodbye and call end_call. Rudeness or a complaint alone does not mean they want DNC; call add_to_dnc only after an explicit request not to be called again.
"""


def is_clinical_business(facts: str) -> bool:
    """Healthcare, clinics and diagnostics. These calls book an appointment, not a site visit."""
    industry = ""
    match = re.search(r"^Industry:\s*(.+)$", facts or "", re.MULTILINE | re.IGNORECASE)
    if match:
        industry = match.group(1).strip().lower()
    head = industry or "\n".join((facts or "").splitlines()[:30]).lower()
    markers = (
        "health", "clinic", "hospital", "medical", "diagnostic", "pharma", "doctor",
        "వైద్య", "హాస్పిటల్", "క్లినిక్", "హెల్త్", "డాక్టర్",
    )
    return any(marker in head for marker in markers)


def prefer_training_names(company: str, project: str, facts: str) -> tuple[str, str]:
    """Training Room company and project win over a placeholder CRM account label."""
    fact_company = _label_from_facts(facts, "Company Name", "Business Name")
    fact_project = _label_from_facts(facts, "Project Name")
    if not fact_project:
        offering = re.search(r"^Offering\s+\d+:\s*(.+)$", facts or "", re.MULTILINE | re.IGNORECASE)
        if offering and not _is_platform_brand(offering.group(1)):
            fact_project = offering.group(1).strip()
    spoken_company = fact_company or company
    if fact_project:
        spoken_project = fact_project
    elif _is_platform_brand(project) and fact_company:
        spoken_project = fact_company
    else:
        spoken_project = project
    return spoken_company, spoken_project or spoken_company


def get_greeting_text(context: dict) -> str:
    """Picks greeting template from call context based on call_type, lead source, language and interpolates variables.

    Templates are stored in the agents table in the database so they can be cached.
    """
    templates = context.get("greeting_templates") or {}
    source = (context.get("lead_source") or "").lower()
    direction = (context.get("direction") or "").lower()
    call_type = _infer_call_type(context)
    lang = (context.get("language_mode") or context.get("language") or "te-IN").lower()

    # Determine template key from call_type + lead source
    template_key = "default"
    if call_type == "inbound" or "inbound" in source or direction == "inbound":
        template_key = "inbound"
    elif call_type == "callback" or "callback" in source:
        template_key = "callback"
    elif call_type in ("manual_entry", "bulk_call"):
        template_key = call_type
    elif any(k in source for k in ("web", "site", "form")):
        template_key = "website"
    elif any(k in source for k in ("fb", "face", "insta", "meta", "social", "ad")):
        template_key = "social_ad"
    elif any(k in source for k in ("portal", "99acres", "magic", "housing")):
        template_key = "property_portal"

    template = templates.get(template_key) or (
        templates.get("manual_entry") if template_key == "bulk_call" else None
    ) or templates.get("default")
    training_welcome = (templates.get("training_welcome") or "").strip()
    is_stock_form_welcome = bool(training_welcome and _STOCK_WELCOME_RE.search(training_welcome))
    # Only use training_welcome verbatim when:
    # 1. It's NOT a direct manual/bulk call using a form-enquiry welcome, AND
    # 2. For the stock English template, the call itself is actually in English.
    welcome_mentions_enquiry = bool(
        training_welcome and re.search(r"enquir|inquir|submitted|form|ఎంక్వయిరీ|ఎంక్వైరీ", training_welcome, re.IGNORECASE)
    )
    allow_training_welcome = bool(training_welcome) and not (
        call_type in ("manual_entry", "bulk_call") and (is_stock_form_welcome or welcome_mentions_enquiry)
    ) and not (is_stock_form_welcome and not lang.startswith("en"))
    if allow_training_welcome:
        # Step 2 welcome is the opening, in whatever script it was saved.
        template = training_welcome
    else:
        # If template is missing or mismatched with selected language (e.g. legacy Telugu template for Kannada/Hindi/English call):
        has_telugu = bool(template and re.search(r"[\u0c00-\u0c7f]", template))
        is_mismatched = bool(template and ((has_telugu and not lang.startswith("te")) or (lang.startswith("te") and not has_telugu and not any(k in template for k in ("నమస్తే", "నమస్కారం")))))

        if not template or is_mismatched:
            if lang.startswith("kn"):
                if template_key == "inbound":
                    template = "ನಮಸ್ಕಾರ, ನಾನು {company_name} ಇಂದ {agent_name} ಮಾತನಾಡುತ್ತಿದ್ದೇನೆ. ನೀವು {project_name} ಬಗ್ಗೆ ಮಾಹಿತಿ ತಿಳಿಯಲು ಕರೆ ಮಾಡಿದ್ದೀರಾ?"
                elif template_key == "callback":
                    template = "ನಮಸ್ಕಾರ, ನಾನು {company_name} ಇಂದ {agent_name} ಮಾತನಾಡುತ್ತಿದ್ದೇನೆ. ನೀವು ಕರೆ ಮಾಡಲು ತಿಳಿಸಿದ್ದೀರಿ, ಈಗ ಮಾತನಾಡಬಹುದೇ?"
                elif template_key in ("manual_entry", "bulk_call"):
                    template = "ನಮಸ್ಕಾರ {lead_name} ಅವರೇ, ನಾನು {company_name} ಇಂದ {agent_name} ಮಾತನಾಡುತ್ತಿದ್ದೇನೆ. ನಾವು {project_name} ಸೇವೆಗಳನ್ನು ನೀಡುತ್ತಿದ್ದೇವೆ, ನಿಮಗೆ ಇದರ ಬಗ್ಗೆ ಮಾಹಿತಿ ಬೇಕಾ ಅಥವಾ ಏನಾದರೂ ಸಂದೇಹಗಳಿವೆಯಾ?"
                elif template_key == "social_ad":
                    template = "ನಮಸ್ಕಾರ, {lead_name} ಅವರೇ? ನಾನು {company_name} ಇಂದ {agent_name} ಮಾತನಾಡುತ್ತಿದ್ದೇನೆ. ನೀವು {project_name} ಜಾಹೀರಾತು ನೋಡಿ ಆಸಕ್ತಿ ತೋರಿಸಿದ್ದೀರಲ್ಲ, ಎರಡು ನಿಮಿಷ ಮಾತನಾಡಬಹುದೇ?"
                else:
                    template = "ನಮಸ್ಕಾರ, {lead_name} ಅವರೇ? ನಾನು {company_name} ಇಂದ {agent_name} ಮಾತನಾಡುತ್ತಿದ್ದೇನೆ. ನೀವು {project_name} ವಿವರಗಳಿಗಾಗಿ ವಿಚಾರಿಸಿದ್ದೀರಲ್ಲ, ಎರಡು ನಿಮಿಷ ಮಾತನಾಡಬಹುದೇ?"
            elif lang.startswith("hi"):
                if template_key == "inbound":
                    template = "नमस्ते, मैं {company_name} से {agent_name} बोल रही हूँ। क्या आपने {project_name} की जानकारी के लिए कॉल किया है?"
                elif template_key == "callback":
                    template = "नमस्ते, मैं {company_name} से {agent_name} बोल रही हूँ। आपने कॉल करने का अनुरोध किया था, क्या अभी बात हो सकती है?"
                elif template_key in ("manual_entry", "bulk_call"):
                    template = "नमस्ते {lead_name} जी, मैं {company_name} से {agent_name} बोल रही हूँ। हम {project_name} की सेवाएं देते हैं — क्या आपको इस बारे में कोई जानकारी चाहिए या कोई सवाल है?"
                elif template_key == "social_ad":
                    template = "नमस्ते, क्या मैं {lead_name} जी से बात कर रही हूँ? मैं {company_name} से {agent_name} बोल रही हूँ। आपने {project_name} का विज्ञापन देखा था, क्या दो मिनट बात हो सकती है?"
                else:
                    template = "नमस्ते, क्या मैं {lead_name} जी से बात कर रही हूँ? मैं {company_name} से {agent_name} बोल रही हूँ। आपने {project_name} के विवरण के लिए संपर्क किया था, क्या दो मिनट बात हो सकती है?"
            elif lang.startswith("ta"):
                if template_key == "inbound":
                    template = "வணக்கம், நான் {company_name}-லிருந்து {agent_name} பேசுகிறேன். நீங்கள் {project_name} பற்றி தெரிந்துகொள்ள அழைத்தீர்களா?"
                elif template_key == "callback":
                    template = "வணக்கம், நான் {company_name}-லிருந்து {agent_name} பேசுகிறேன். நீங்கள் திரும்ப அழைக்கக் கோரியிருந்தீர்கள், இப்போது பேசலாமா?"
                elif template_key in ("manual_entry", "bulk_call"):
                    template = "வணக்கம் {lead_name}, நான் {company_name}-லிருந்து {agent_name} பேசுகிறேன். நாங்கள் {project_name} சேவைகளை வழங்குகிறோம் — உங்களுக்கு இதுபற்றி விவரங்கள் வேண்டுமா அல்லது ஏதேனும் சந்தேகங்கள் உள்ளதா?"
                elif template_key == "social_ad":
                    template = "வணக்கம், {lead_name} அவர்களா? நான் {company_name}-லிருந்து {agent_name} பேசுகிறேன். நீங்கள் {project_name} விளம்பரத்தைப் பார்த்திருந்தீர்கள், இரண்டு நிமிடம் பேசலாமா?"
                else:
                    template = "வணக்கம், {lead_name} அவர்களா? நான் {company_name}-லிருந்து {agent_name} பேசுகிறேன். நீங்கள் {project_name} விவரங்களுக்கு விசாரித்திருந்தீர்கள், இரண்டு நிமிடம் பேசலாமா?"
            elif lang.startswith("en") or not lang.startswith("te"):
                # English also for languages without their own greetings yet, not Telugu
                if template_key == "inbound":
                    template = "Hello, I am {agent_name} from {company_name}. Are you calling to know more about {project_name}?"
                elif template_key == "callback":
                    template = "Hello, I am {agent_name} from {company_name}. You requested a callback, can we talk now?"
                elif template_key in ("manual_entry", "bulk_call"):
                    template = "Hello {lead_name}, I am {agent_name} calling from {company_name}. We provide {project_name} services — are you looking for any details, or do you have any questions for me?"
                elif template_key == "social_ad":
                    template = "Hello, is this {lead_name}? I am {agent_name} from {company_name}. You showed interest in our {project_name} ad, could we speak for two minutes?"
                else:
                    template = "Hello, is this {lead_name}? I am {agent_name} from {company_name}. You enquired regarding {project_name}, could we speak for two minutes?"
            else:
                if template_key == "inbound":
                    template = (
                        "నమస్తే అండి, నేను {company_name} నుంచి {agent_name} మాట్లాడుతున్నాను. "
                        "మీరు {project_name} గురించి అడగడానికి కాల్ చేశారా అండి?"
                    )
                elif template_key == "callback":
                    template = (
                        "నమస్కారం అండి, నేను {company_name} నుంచి {agent_name} మాట్లాడుతున్నాను. "
                        "మీరు ఈ సమయానికి కాల్ చేయమని అడిగారు, ఇప్పుడు మాట్లాడొచ్చా అండి?"
                    )
                elif template_key in ("manual_entry", "bulk_call"):
                    template = (
                        "నమస్తే {lead_name} గారు, నేను {company_name} నుంచి {agent_name} మాట్లాడుతున్నాను. "
                        "మేము {project_name} సేవలు అందిస్తున్నాము, మీకు దీని గురించి ఏమైనా వివరాలు కావాలా లేక ఏమైనా doubts ఉన్నాయా?"
                    )
                else:
                    template = (
                        "నమస్తే అండి, {lead_name} గారేనా? నేను {company_name} నుంచి {agent_name} మాట్లాడుతున్నాను. "
                        "మీరు {project_name} గురించి వెబ్సైట్లో ఎంక్వైరీ చేశారు కదా, రెండు నిమిషాలు మాట్లాడొచ్చా అండి?"
                    )

    default_lead_name = "Customer" if lang.startswith("en") else "కస్టమర్" if lang.startswith("te") else "ಗ್ರಾಹಕರು" if lang.startswith("kn") else "ग्राहक"
    raw_lead_name = context.get("lead_name") or default_lead_name
    lead_name = transliterate_name_to_language(raw_lead_name, lang)
    fallback_company = context.get("company_name") or ""
    fallback_project = context.get("project") or fallback_company
    company_name, project_name = prefer_training_names(
        fallback_company,
        fallback_project,
        context.get("project_facts") or "",
    )
    if not company_name:
        company_name = "our company" if lang.startswith("en") else "మా సంస్థ" if lang.startswith("te") else "हमारी कंपनी" if lang.startswith("hi") else "ನಮ್ಮ ಸಂಸ್ಥೆ" if lang.startswith("kn") else "our company"
    if not project_name:
        project_name = company_name
    company_name = _tidy_spoken_name(company_name)
    project_name = _tidy_spoken_name(project_name)
    spoken_project = "" if _is_platform_brand(project_name) or project_name.lower() == company_name.lower() else project_name
    agent_name = context.get("agent_name") or ("Maya" if lang.startswith("en") else "ಮಾಯಾ" if lang.startswith("kn") else "మాయ")
    if "(" in agent_name:
        agent_name = agent_name.split("(")[0].strip()

    template = strip_ai_label(template)
    # Training Room UI uses square-bracket placeholders alongside Python {var} placeholders.
    bracket_replacements = (
        (r"\[\s*Business\s+Name\s*\]", company_name),
        (r"\[\s*Company\s+Name\s*\]", company_name),
        (r"\[\s*Customer\s+Name\s*\]", lead_name),
        (r"\[\s*Lead\s+Name\s*\]", lead_name),
        (r"\[\s*Agent\s+Name\s*\]", agent_name),
        (r"\[\s*Project\s+Name\s*\]", project_name),
    )
    for pattern, value in bracket_replacements:
        template = re.sub(pattern, lambda _m, v=value: v, template, flags=re.IGNORECASE)
    try:
        spoken = template.format(
            lead_name=lead_name,
            company_name=company_name,
            agent_name=agent_name,
            project_name=project_name,
        )
        if call_type in ("manual_entry", "bulk_call"):
            spoken = _pickup_intro(
                lang,
                lead_name,
                agent_name,
                company_name,
                spoken_project,
                _first_offer(context.get("project_facts") or ""),
            )
        return spoken
    except Exception as err:
        logger.warning("[Greeting] Error formatting template: %s. Using default fallback.", err)
        if lang.startswith("kn"):
            return f"ನಮಸ್ಕಾರ, {lead_name} ಅವರೇ? ನಾನು {company_name} ಇಂದ {agent_name} ಮಾತನಾಡುತ್ತಿದ್ದೇನೆ. ನೀವು {project_name} ವಿವರಗಳಿಗಾಗಿ ವಿಚಾರಿಸಿದ್ದೀರಲ್ಲ, ಎರಡು ನಿಮಿಷ ಮಾತನಾಡಬಹುದೇ?"
        elif lang.startswith("hi"):
            return f"नमस्ते, क्या मैं {lead_name} जी से बात कर रही हूँ? मैं {company_name} से {agent_name} बोल रही हूँ। क्या दो मिनट बात हो सकती है?"
        elif lang.startswith("en"):
            return f"Hello, is this {lead_name}? I am {agent_name} from {company_name}. Could we speak for two minutes?"
        return (
            f"నమస్తే అండి, {lead_name} గారేనా? నేను {company_name} నుంచి {agent_name} మాట్లాడుతున్నాను. "
            f"మీరు {project_name} గురించి వెబ్సైట్లో ఎంక్వైరీ చేశారు కదా, రెండు నిమిషాలు మాట్లాడొచ్చా అండి?"
        )


def get_noise_cancellation_processor(is_phone_call: bool = False):
    """Returns the LiveKit NoiseCancellationOptions based on call type and NOISE_CANCELLATION env.

    - If is_phone_call is True: automatically selects BVCTelephony() for SIP telephony.
    - Otherwise, falls back to NOISE_CANCELLATION env:
      * "telephony" / "bvc_telephony" / "sip": BVCTelephony()
      * "bvc" / "browser" / "default": BVC()
      * "none" / "off": Disabled
    """
    if is_phone_call:
        logger.info("[Worker] Auto-selected BVCTelephony noise cancellation for SIP phone call")
        return noise_cancellation.BVCTelephony()

    nc_mode = os.environ.get("NOISE_CANCELLATION", "bvc").strip().lower()
    if nc_mode in ("telephony", "bvc_telephony", "sip", "phone"):
        logger.info("[Worker] Enabling BVCTelephony noise cancellation for telephony/SIP audio")
        return noise_cancellation.BVCTelephony()
    elif nc_mode in ("bvc", "browser", "true", "enabled", "on"):
        logger.info("[Worker] Enabling BVC noise cancellation for browser audio")
        return noise_cancellation.BVC()
    elif nc_mode in ("none", "false", "disabled", "off"):
        logger.info("[Worker] Noise cancellation disabled via NOISE_CANCELLATION=%s", nc_mode)
        return None
    else:
        logger.warning("[Worker] Unknown NOISE_CANCELLATION mode '%s'. Defaulting to BVC.", nc_mode)
        return noise_cancellation.BVC()



def format_system_prompt(context: dict, now: Optional[datetime] = None) -> str:
    """Formats the system prompt template using call context and optional clock.

    Args:
        context: Call context dict containing system_prompt, project_facts, etc.
        now: Optional datetime (defaults to current Asia/Kolkata time).
    """
    raw_lead_name = context.get("lead_name", "కస్టమర్")
    # In the call's script: an English or Hindi call must not address "రాజేష్ గారు"
    lead_name = transliterate_name_to_language(raw_lead_name, context.get("language_mode") or "te-IN")
    lead_source = context.get("lead_source", "website")
    system_prompt_template = context.get("system_prompt")
    if not system_prompt_template:
        logger.error("[Worker] Call has no system_prompt in context!")
        raise ValueError("system_prompt not found in database context")

    company_name, project_name = prefer_training_names(
        context.get("company_name") or "",
        context.get("project") or "",
        context.get("project_facts") or "",
    )
    if not company_name and (
        "{company_name}" in system_prompt_template
        or "{project}" in system_prompt_template
        or "{project_facts}" in system_prompt_template
    ):
        raise ValueError("company_name is missing in call context; refusing hardcoded demo fallback")
    if not project_name and company_name:
        project_name = company_name
    raw_company = company_name
    company_name = _tidy_spoken_name(company_name) if company_name else ""
    project_name = _tidy_spoken_name(project_name) if project_name else ""
    if project_name and (_is_platform_brand(project_name) or project_name.lower() == company_name.lower()):
        project_name = company_name
    agent_name = context.get("agent_name", "మాయ")
    if "(" in agent_name:
        agent_name = agent_name.split("(")[0].strip()

    project_facts = context.get("project_facts", "") or ""
    if raw_company and raw_company != company_name:
        project_facts = project_facts.replace(raw_company, company_name)
    project_facts = re.sub(
        r"(?im)^(Project Name:\s*)(.+)$",
        lambda match: match.group(1) + (company_name if _is_platform_brand(match.group(2)) else match.group(2).strip()),
        project_facts,
    )

    # Real dates: current date, weekday and current time in Asia/Kolkata
    tz = ZoneInfo("Asia/Kolkata")
    if now is None:
        now_ist = datetime.now(tz)
    elif now.tzinfo is None:
        now_ist = now.replace(tzinfo=tz)
    else:
        now_ist = now.astimezone(tz)

    today_str = now_ist.strftime("%Y-%m-%d")
    weekday_en = now_ist.strftime("%A")
    weekdays_telugu = {
        "Monday": "సోమవారం",
        "Tuesday": "మంగళవారం",
        "Wednesday": "బుధవారం",
        "Thursday": "గురువారం",
        "Friday": "శుక్రవారం",
        "Saturday": "శనివారం",
        "Sunday": "ఆదివారం",
    }
    weekday_te = weekdays_telugu.get(weekday_en, weekday_en)
    current_time_str = now_ist.strftime("%H:%M")
    current_datetime_header = (
        f"CURRENT DATE & TIME (Asia/Kolkata):\n"
        f"- Today's Date: {today_str}\n"
        f"- Weekday: {weekday_en} ({weekday_te})\n"
        f"- Current Time: {current_time_str} IST"
    )

    # Format the prompt using DB values as single source of truth
    # Dynamic values are placed at the END so the static rules & project facts
    # prefix remains byte-identical across calls for LLM prompt caching.
    try:
        formatted_prompt = system_prompt_template.format(
            lead_name=lead_name,
            lead_source=lead_source,
            project_name=project_name,
            company_name=company_name,
            agent_name=agent_name,
            project_facts=project_facts,
            current_datetime_header=current_datetime_header,
            current_date=today_str,
            current_weekday=f"{weekday_en} ({weekday_te})",
            current_time=current_time_str,
        )
    except Exception as e:
        logger.warning("[Worker] Prompt template format error: %s. Using raw template.", e)
        formatted_prompt = system_prompt_template

    # Ensure dynamic call context is strictly appended at the END for prompt caching
    if "CURRENT DATE & TIME" not in formatted_prompt:
        formatted_prompt = f"{formatted_prompt}\n\n{current_datetime_header}"
    if "Lead Name:" not in formatted_prompt and lead_name:
        formatted_prompt = f"{formatted_prompt}\n- Lead Name: {lead_name}"
    if "Lead Source:" not in formatted_prompt and lead_source:
        formatted_prompt = f"{formatted_prompt}\n- Lead Source: {lead_source}"
    call_type = _infer_call_type(context)
    if "Call Type:" not in formatted_prompt:
        formatted_prompt = f"{formatted_prompt}\n- Call Type: {call_type}"
    if call_type in ("manual_entry", "bulk_call") and "CALL MODE:" not in formatted_prompt:
        formatted_prompt = (
            f"{formatted_prompt}\n\n"
            "CALL MODE: DIRECT OUTBOUND INTRODUCTION — CUSTOMER DID NOT SUBMIT A FORM.\n"
            "- The opening line already said your name and the company, and it offered to explain the services. Do not repeat that introduction.\n"
            "- If they say tell me, చెప్పండి, yes, అవును, or go ahead, explain those services in two short sentences taken only from the written facts. Do not ask what they want in that turn.\n"
            "- Do not invent departments, treatments, or products that are not written.\n"
            "- Use their exact words. If they say life insurance, say life insurance. Do not change it to a different product.\n"
            "- After the services have been said, one short answer, then one question. Do not ask for a budget they did not mention, and do not offer WhatsApp until they ask for something to be sent.\n"
            "- If they say do not send WhatsApp, or cut the call, stop. One goodbye. Do not ask another question.\n"
            "- NEVER say 'you enquired' or 'regarding your recent inquiry'."
        )
    if is_clinical_business(project_facts) and "VISIT WORDING" not in formatted_prompt:
        formatted_prompt = (
            f"{formatted_prompt}\n\n"
            "VISIT WORDING (this business is healthcare, not real estate):\n"
            "- NEVER say site visit, సైట్ విజిట్, experience center, flat, BHK, or plot.\n"
            "- Invite the caller to book an appointment, a checkup, or a clinic visit.\n"
            "- When a time is confirmed, say the appointment is confirmed."
        )
    if "SPOKEN NAME" not in formatted_prompt:
        formatted_prompt += (
            "\n\nSPOKEN NAME: Say the company name. Never say Main Project, Workspace, or the industry "
            "(Healthcare, Healthcare & Clinics) as the thing you are calling about. "
            "If no service name is written, talk about the company's services."
        )
    if "CALLER REACTIONS" not in formatted_prompt:
        formatted_prompt += _CALLER_REACTIONS
    if "CALLER SAFETY OVERRIDE" not in formatted_prompt:
        formatted_prompt += (
            "\n\nCALLER SAFETY OVERRIDE: If the caller is rude, angry, or complains, stay calm, address their actual "
            "concern briefly, and stop the sales pitch. Never argue or insult them. Do not mark them not interested "
            "or add them to DNC because of anger or rudeness alone. Use mark_not_interested only for clear refusal "
            "of the offer, and add_to_dnc only for an explicit request not to be called again. If they ask to end "
            "the call, give one short goodbye and end it."
        )

    preferred_language = context.get("language_mode", "te-IN")
    multilingual_instruction = (
        f"- Primary Configured Language: {preferred_language}\n"
        f"- Multilingual In-Call Rule: Start in {preferred_language}. If the caller speaks or switches to another language "
        f"(English, Hindi, Telugu, Kannada, Tamil, Malayalam, Marathi, Bengali, Gujarati, Punjabi, Odia), "
        f"immediately adapt and reply in that language for the rest of the conversation."
    )
    if "Multilingual In-Call Rule" not in formatted_prompt:
        formatted_prompt = f"{formatted_prompt}\n{multilingual_instruction}"

    if "TURN PACING" not in formatted_prompt:
        formatted_prompt += (
            "\n\nTURN PACING: Say one reply, then wait. Never ask again for a business, amount, or time the caller "
            "just gave. When they name a business and an amount, repeat both in a few words and only then ask the "
            "next question. Use అండి at most once in a reply. Do not stack two acknowledgements "
            "(\"ఆహా, సరే అండి. సరే అండి\" is wrong; say the acknowledgement once)."
        )

    if "VOICE-READY WRITING OVERRIDE" not in formatted_prompt:
        formatted_prompt += (
            "\n\nVOICE-READY WRITING OVERRIDE (use this when older prompt rules conflict): Everything you write is "
            "spoken aloud on a phone call. Use everyday spoken Telugu, "
            "not bookish Telugu. Write Telugu words and common English loanwords in Telugu script (సైట్ విజిట్, "
            "బడ్జెట్, లొకేషన్). Write numbers, currency, dates, and times in conventional written form for TTS "
            "normalization (for example ₹1,25,00,000, 8.05%, 4:30 PM, 98765 43210); never alter their values. "
            "Write బీహెచ్కే and స్క్వేర్ ఫీట్ in Telugu script. Do not use markdown, lists, or emojis. Keep each turn "
            "to one or two short sentences."
        )

    caller_mem = context.get("caller_memory") or {}
    prev_summary = caller_mem.get("previous_summary") or context.get("previous_summary")
    extracted_data = caller_mem.get("extracted_data") or context.get("extracted_data")
    last_outcome = caller_mem.get("last_outcome") or context.get("last_outcome")
    if (prev_summary or extracted_data) and "CALLER RECENT MEMORY" not in formatted_prompt:
        memory_block = (
            f"\n\n<<<CALLER RECENT MEMORY / PREVIOUS INTERACTIONS:\n"
            f"- Previous Summary: {prev_summary or 'None'}\n"
            f"- Prior Known Details: {extracted_data or {}}\n"
            f"- Last Outcome: {last_outcome or 'None'}\n"
            f"Rule: Acknowledge prior context naturally, and NEVER re-ask questions that are already answered above.>>>"
        )
        formatted_prompt = f"{formatted_prompt}{memory_block}"

    return formatted_prompt


def create_call_safety_manager(
    call_id: str,
    say_fnc: Callable[[str], Any],
    end_call_fnc: Callable[[str], Any],
    timing_config: Optional[TimingConfig] = None,
) -> CallSafetyManager:
    """Shared CallSafetyManager factory ensuring split telephony timers on all paths."""
    return CallSafetyManager(
        call_id=call_id,
        say_fnc=say_fnc,
        end_call_fnc=end_call_fnc,
        timing_config=timing_config or TimingConfig.from_env(),
    )


def build_voice_agent(
    context: dict[str, Any],
    *,
    call_id: str,
    api_client: ApiClient,
    echo_guard: EchoGuard,
    tracker: TurnMetricsTracker,
    safety_manager: CallSafetyManager,
    session_ref: Any,
    tools: Optional[Any] = None,
    recorded: bool = True,
    name_spellings: Optional[dict[str, str]] = None,
    voice: Optional[str] = None,
    speech_language: Optional[dict[str, Any]] = None,
    bind_language_ctx: bool = True,
) -> TeluguVoiceAgent:
    """Shared TeluguVoiceAgent factory used by both Vobiz CallStreamSession and LiveKit entrypoint."""
    greeting_text = get_greeting_text(context)
    _opener, intro = split_greeting_text(greeting_text, context)
    formatted_prompt = format_system_prompt(context)
    if name_spellings:
        formatted_prompt += name_spelling_note(name_spellings)
    if intro:
        formatted_prompt += opening_note(intro, recorded=recorded)

    agent = TeluguVoiceAgent(
        instructions=formatted_prompt,
        call_id=call_id,
        api_client=api_client,
        echo_guard=echo_guard,
        tracker=tracker,
        safety_manager=safety_manager,
        session_ref=session_ref,
        tools=tools,
        context=context,
    )
    resolved_voice = voice or str(context.get("voice") or os.environ.get("TTS_VOICE", "kavitha_te_conversation"))
    agent.telugu_voice = resolved_voice
    lang_holder = (
        speech_language
        if speech_language is not None
        else {"lang": normalize_tts_language(agent.language_controller.active_language)}
    )
    agent.speech_language = lang_holder
    if bind_language_ctx:
        bind_speech_language(lang_holder)
    return agent


def build_turn_handling_options(
    min_endpointing_default: str = "0.3",
    max_endpointing_default: str = "1.2",
) -> tuple[TurnHandlingOptions, int, float]:
    """Builds LiveKit turn-handling options from environment settings (shared by browser and stream paths)."""
    min_endpointing = float((os.environ.get("MIN_ENDPOINTING_DELAY") or "").strip() or min_endpointing_default)
    max_endpointing = float((os.environ.get("MAX_ENDPOINTING_DELAY") or "").strip() or max_endpointing_default)
    # While the agent is speaking it pauses as soon as the caller talks for MIN_INTERRUPTION_DURATION
    # seconds (default 0.4; set to 0.6 in .env). MIN_INTERRUPTION_WORDS above 0 makes it wait for transcribed words.
    min_interruption_words = int((os.environ.get("MIN_INTERRUPTION_WORDS") or "").strip() or "0")
    min_interruption_dur = float((os.environ.get("MIN_INTERRUPTION_DURATION") or "").strip() or "0.5")
    false_interruption_timeout = float((os.environ.get("FALSE_INTERRUPTION_TIMEOUT") or "").strip() or "0.8")
    preemptive_enabled = os.environ.get("PREEMPTIVE_GENERATION", "false").strip().lower() in ("1", "true", "yes")

    # Without an explicit value LiveKit uses its cloud TurnDetector, which does not support Telugu and
    # holds every turn for max_delay. "vad" ends the turn min_delay after the caller stops speaking.
    turn_handling = TurnHandlingOptions(
        turn_detection=os.environ.get("TURN_DETECTION", "vad"),
        endpointing=EndpointingOptions(
            min_delay=min_endpointing,
            max_delay=max_endpointing,
        ),
        interruption=InterruptionOptions(
            enabled=True,
            mode="vad",
            min_duration=min_interruption_dur,
            min_words=min_interruption_words,
            resume_false_interruption=True,
            false_interruption_timeout=false_interruption_timeout,
        ),
        preemptive_generation=PreemptiveGenerationOptions(
            enabled=preemptive_enabled,
        ),
    )
    return turn_handling, min_interruption_words, min_interruption_dur


def attach_session_event_handlers(
    session: AgentSession,
    *,
    safety_manager: CallSafetyManager,
    tracker: TurnMetricsTracker,
    echo_guard: EchoGuard,
    get_tools: Callable[[], Any],
    get_agent: Callable[[], Optional[TeluguVoiceAgent]],
    is_greeting_playing: Callable[[], bool],
    on_transcript_turn: Optional[Callable[[str, str, Any], None]] = None,
    on_agent_listening: Optional[Callable[[], None]] = None,
    on_user_turn_ended: Optional[Callable[[], None]] = None,
    on_user_item: Optional[Callable[[], None]] = None,
    format_customer_transcript: Optional[Callable[[str], str]] = None,
    resolve_assistant_text: Optional[Callable[[str], str]] = None,
) -> None:
    """Attaches standard LiveKit AgentSession listeners for metrics, transcripts, safety, and echo guard."""

    @session.on("metrics_collected")
    def _on_metrics_collected(ev: Any) -> None:
        m = getattr(ev, "metrics", ev)
        if isinstance(m, EOUMetrics):
            tracker.on_eou_metrics(m)
        elif isinstance(m, LLMMetrics):
            tracker.on_llm_metrics(m)
        elif isinstance(m, TTSMetrics):
            tracker.on_tts_metrics(m)
        elif isinstance(m, InterruptionMetrics):
            asyncio.create_task(tracker.on_interruption_stopped())

    @session.on("user_input_transcribed")
    def _on_user_transcribed(ev: Any) -> None:
        if is_greeting_playing():
            return
        transcript = getattr(ev, "transcript", "")
        is_final = getattr(ev, "is_final", True)
        if transcript and is_final:
            safety_manager.on_transcript_received()
            safety_manager.on_turn_processing_started()
            tracker.on_stt_final_transcript(transcript)
            tools_obj = get_tools()
            if tools_obj:
                tools_obj.reset_turn(transcript)

    @session.on("conversation_item_added")
    def _on_conversation_item(ev: Any) -> None:
        item = getattr(ev, "item", None)
        if not item:
            return
        role = getattr(item, "role", "")
        content = getattr(item, "content", "")
        if role == "user":
            if on_user_item:
                on_user_item()
            if not is_greeting_playing():
                safety_manager.on_transcript_received()
                safety_manager.on_turn_processing_started()
                if content:
                    clean_caller = clean_plain_text(content)
                    tools_obj = get_tools()
                    if tools_obj:
                        tools_obj.reset_turn(clean_caller)
                    tracker.on_stt_final_transcript(clean_caller)
            if content and on_transcript_turn:
                clean_text = clean_plain_text(content)
                shown = format_customer_transcript(clean_text) if format_customer_transcript else clean_text
                if shown:
                    on_transcript_turn("customer", shown, item)
        elif role == "assistant" and content:
            raw_str = clean_plain_text(content)
            normalized_str = (
                resolve_assistant_text(raw_str) if resolve_assistant_text else normalize_telugu_speech(raw_str)
            )
            tracker.on_tts_text(normalized_str)
            echo_guard.record_agent_speech(normalized_str)
            tracker.spawn_complete_turn()
            if on_transcript_turn:
                on_transcript_turn("agent", normalized_str, item)

    @session.on("agent_state_changed")
    def _on_agent_state(ev: Any) -> None:
        new_state = getattr(ev, "new_state", None) or getattr(ev, "state", None) or str(ev)
        state_str = str(new_state).lower()
        logger.debug("[Agent State Changed] new_state=%s", state_str)
        if state_str == "speaking":
            safety_manager.on_turn_processing_finished()
            safety_manager.on_agent_speech_started()
            echo_guard.on_agent_speech_started()
            tracker.on_agent_speaking_started()
        elif state_str in ("listening", "idle", "thinking"):
            if on_agent_listening:
                on_agent_listening()
            safety_manager.on_agent_speech_finished()
            safety_manager.on_turn_processing_finished()
            echo_guard.on_agent_speech_stopped()

    @session.on("user_state_changed")
    def _on_user_state(ev: Any) -> None:
        new_state = getattr(ev, "new_state", None) or getattr(ev, "state", None) or str(ev)
        state_str = str(new_state).lower()
        logger.debug("[User State Changed] new_state=%s", state_str)
        if state_str == "speaking":
            if not is_greeting_playing():
                safety_manager.on_caller_speech_started()
                agent_speaking_now = bool(session and str(session.agent_state).lower() == "speaking")
                agent_obj = get_agent()
                if agent_obj:
                    agent_obj.caller_started_while_agent_speaking = agent_speaking_now
                    # Phone calls register this same listener (call_stream/session.py).
                    # Bump at speech start so a 1.5s "please continue" does not talk over them.
                    agent_obj._continue_token += 1
                tracker.on_user_speech_started(agent_speaking=agent_speaking_now)
                if agent_speaking_now:
                    tracker.on_interruption_started()
        elif state_str in ("listening", "idle"):
            safety_manager.on_caller_speech_ended()
            tracker.on_user_speech_ended()
            agent_obj = get_agent()
            if agent_obj:
                agent_obj.flush_stt()
            if on_user_turn_ended:
                on_user_turn_ended()


async def entrypoint(ctx: JobContext) -> None:
    """LiveKit agent worker entrypoint invoked when a room is dispatched."""
    # Suppress room session transport closed teardown noise after call finishes
    loop = asyncio.get_running_loop()
    orig_handler = loop.get_exception_handler()

    def _suppress_teardown_noise(loop_param: asyncio.AbstractEventLoop, ctx_exc: dict[str, Any]) -> None:
        exc = ctx_exc.get("exception")
        if exc and "room session transport is closed" in str(exc):
            return
        if orig_handler:
            orig_handler(loop_param, ctx_exc)
        else:
            loop_param.default_exception_handler(ctx_exc)

    loop.set_exception_handler(_suppress_teardown_noise)

    logger.info("[Worker] Connecting to room: %s", ctx.room.name)
    await ctx.connect()

    # 1. Extract call_id from room metadata or room name
    call_id = None
    if ctx.room.metadata:
        try:
            metadata = json.loads(ctx.room.metadata)
            call_id = metadata.get("call_id")
        except Exception:
            logger.debug("[Worker] Room metadata is not JSON: %s", ctx.room.metadata)

    if not call_id:
        call_id = ctx.room.name.replace("room-", "")

    logger.info("[Worker] Dispatched call_id: %s (room: %s)", call_id, ctx.room.name)

    api_client = ApiClient()
    tracker: Any = None
    safety_manager: Any = None

    # 2. Fetch call context from /internal/calls/:id/context
    try:
        context = await api_client.get_call_context(call_id)
        # Move call status to answered when agent joins
        await api_client.update_call_status(call_id, "answered")
    except Exception as e:
        logger.error("[Worker] Could not fetch call context for %s: %s", call_id, e)
        context = {}

    context = local_speaker_context(context)
    voice = call_voice(context, context.get("voice") or os.environ.get("TTS_VOICE", "kavitha_te_conversation"))
    language_mode = context.get("language_mode", "te-IN")

    formatted_prompt = format_system_prompt(context)
    opener, intro = split_greeting_text(get_greeting_text(context), context)
    if intro:
        formatted_prompt += opening_note(intro, recorded=True)

    # 3. Configure providers (STT, LLM, TTS, VAD)
    is_phone_call = (
        context.get("channel") == "telephony"
        or (ctx.room.metadata and "telephony" in ctx.room.metadata)
        or any(getattr(p, "identity", "").startswith("sip-") for p in ctx.room.remote_participants.values())
    )

    if is_phone_call:
        sample_rate = 8000
        stt_sample_rate = 8000
        output_audio_codec = os.environ.get("TTS_OUTPUT_AUDIO_CODEC", "linear16")
        logger.info("[Worker] Telephony SIP call detected: using sample_rate=8000, codec=%s for TTS and STT with telephony noise cancellation", output_audio_codec)
    else:
        sample_rate = int(os.environ.get("TTS_SAMPLE_RATE", "24000"))
        stt_sample_rate = 8000 if sample_rate == 8000 else 16000
        output_audio_codec = os.environ.get("TTS_OUTPUT_AUDIO_CODEC", "linear16")
        logger.info("[Worker] Browser call detected: using sample_rate=%d, stt_sample_rate=%d, codec=%s", sample_rate, stt_sample_rate, output_audio_codec)

    tts_pace = call_pace(language_mode, 0.98)
    validate_tts_pace(tts_pace)
    tts_temperature = float(os.environ.get("TTS_TEMPERATURE", "0.65"))

    stt_provider = SarvamSTTProvider()
    llm_provider = SarvamLLMProvider()
    tts_provider = get_tts_provider(language=language_mode)

    # The call's chosen language (STT_LANGUAGE overrides it), as on phone calls
    stt_lang = os.environ.get("STT_LANGUAGE") or normalize_tts_language(language_mode)
    stt_instance = stt_provider.create_stt(language=stt_lang, sample_rate=stt_sample_rate)
    primary_llm = llm_provider.create_llm()
    fallback_llm = llm_provider.create_fallback_llm()

    if fallback_llm:
        timeout_sec = float(os.environ.get("LLM_TIMEOUT_MS", "2500")) / 1000.0
        llm_instance = FallbackAdapter([primary_llm, fallback_llm], attempt_timeout=timeout_sec)
    else:
        llm_instance = primary_llm

    tts_instance = tts_provider.create_tts(
        voice=voice,
        sample_rate=sample_rate,
        output_audio_codec=output_audio_codec,
        pace=tts_pace,
        temperature=tts_temperature,
        language=language_mode,
    )
    vad_instance = silero.VAD.load(min_silence_duration=float(os.environ.get("VAD_MIN_SILENCE_DURATION", "0.3")))

    # 4. Set up telemetry and metrics tracker with model and voice settings
    llm_model_name = os.environ.get("LLM_MODEL", "sarvam-105b-conversations")
    llm_fallback_name = os.environ.get("LLM_FALLBACK_MODEL")
    stt_info = f"sarvam:saaras:fast:{language_mode}"
    tracker = TurnMetricsTracker(
        call_id,
        api_client,
        stt_info=stt_info,
        llm_model=llm_model_name,
        tts_voice=voice,
        tts_pace=tts_pace,
        is_telephony=is_phone_call,
    )

    # Log the model actually used in each call's events
    await api_client.log_call_event(
        call_id,
        "model_used",
        {
            "llm_model": llm_model_name,
            "llm_fallback_model": llm_fallback_name,
            "stt_mode": stt_info,
            "tts_voice": voice,
            "tts_pace": tts_pace,
            "tts_sample_rate": sample_rate,
        },
    )

    # 5. Handle call termination requests from tools or safety watchdogs
    call_ended = asyncio.Event()
    call_finalized = asyncio.Event()
    tools: Optional[Any] = None

    async def finalize_with_profile(outcome: str) -> None:
        if tracker.is_finalized:
            return
        duration_seconds = max(1, int(time.time() - tracker.start_time))
        profile_payload = None
        if tools is not None:
            ctx_profile = getattr(tools.context, "lead_profile", {})
            b_state = getattr(tools.context, "booking_state", {})
            c_state = getattr(tools.context, "callback_state", {})
            marked_ni = getattr(tools.context, "marked_not_interested", False)
            added_dnc = getattr(tools.context, "added_to_dnc", False)
            score, score_reasons = compute_lead_score(
                profile=ctx_profile,
                has_booked=b_state.get("has_booked", False),
                marked_not_interested=marked_ni,
                added_to_dnc=added_dnc,
                outcome=outcome,
                duration_seconds=duration_seconds,
            )
            summary = build_sales_lead_summary(
                name=context.get("lead_name"),
                score=score,
                profile=ctx_profile,
                booking_state=b_state,
                callback_state=c_state,
                duration_seconds=duration_seconds,
                outcome=outcome,
            )
            profile_payload = {
                "profile": ctx_profile,
                "score": score,
                "score_reasons": score_reasons,
                "last_summary": summary,
            }
            try:
                await api_client.save_lead_profile(call_id, profile_payload)
            except Exception as e:
                logger.error("[Worker] Error saving lead profile for call %s (%s)", call_id, type(e).__name__)

        if not tracker.is_finalized:
            await tracker.finalize_call(outcome, profile_data=profile_payload)

    async def end_call_handler(outcome: str) -> None:
        if call_finalized.is_set():
            return

        # Ensure the agent has said goodbye before disconnecting: the LLM says it (no fixed line)
        if not has_said_goodbye(tracker.get_last_agent_text()):
            logger.info("[Worker] Asking the LLM for a goodbye before ending the call")
            try:
                speech = session.generate_reply(instructions=GOODBYE_INSTRUCTION, allow_interruptions=False)
                await speech.wait_for_playout()
            except Exception as e:
                logger.warning("[Worker] Error playing closing line: %s", e)
        else:
            await asyncio.sleep(1.5)

        call_finalized.set()
        safety_manager.stop()
        await finalize_with_profile(outcome)
        await tracker.drain_pending_tasks(timeout=3.0)
        call_ended.set()
        await asyncio.sleep(0.5)
        try:
            await session.aclose()
        except Exception:
            pass
        try:
            await ctx.room.disconnect()
        except Exception:
            pass

    def sync_end_call_trigger(reason: str) -> None:
        asyncio.create_task(end_call_handler(reason))

    # 6. Instantiate function tools (no fixed 'one moment' line: every word comes from the LLM)
    async def on_tool_started_callback(tool_name: str) -> None:
        tracker.on_tool_called()

    vh_cfg = context.get("visit_hours", {}) if isinstance(context.get("visit_hours"), dict) else {}
    start_vh = vh_cfg.get("start", os.environ.get("SITE_VISIT_START_HOUR", "10:00"))
    end_vh = vh_cfg.get("end", os.environ.get("SITE_VISIT_END_HOUR", "18:00"))

    tools = create_call_tools(
        call_id=call_id,
        api_client=api_client,
        on_end_call_requested=sync_end_call_trigger,
        on_tool_started=on_tool_started_callback,
        visit_hours=(start_vh, end_vh),
        language_fn=lambda: agent.current_language(),
        project_context=context,
    )

    # 7. Create AgentSession with LiveKit 1.x pipeline, preemptive generation & echo guard
    turn_handling, min_interruption_words, min_interruption_dur = build_turn_handling_options()

    echo_guard = EchoGuard(
        min_interruption_words=min_interruption_words,
        min_interruption_duration=min_interruption_dur,
    )

    session = AgentSession(
        stt=stt_instance,
        llm=llm_instance,
        tts=tts_instance,
        vad=vad_instance,
        tools=tools,
        turn_handling=turn_handling,
        tts_text_transforms=["filter_markdown", "filter_emoji", live_speech_transform],
    )

    # 8. Set up Call Safety Manager (8s silence, 360s hard limit)
    async def say_callback(instruction: str) -> None:
        # The LLM says it, in the call's language and its own words (no fixed line)
        await session.generate_reply(instructions=instruction)

    safety_manager = create_call_safety_manager(
        call_id=call_id,
        say_fnc=say_callback,
        end_call_fnc=end_call_handler,
    )

    # State tracking to protect non-interruptible greeting
    is_greeting_playing = True
    agent: Optional[TeluguVoiceAgent] = None

    def _on_user_item() -> None:
        if agent is not None and not agent.call_state_machine.greeting_triggered:
            agent.call_state_machine.caller_spoke_before_greeting = True

    # 9. Register event listeners for metrics, transcripts, and barge-in
    attach_session_event_handlers(
        session,
        safety_manager=safety_manager,
        tracker=tracker,
        echo_guard=echo_guard,
        get_tools=lambda: tools,
        get_agent=lambda: agent,
        is_greeting_playing=lambda: is_greeting_playing,
        on_user_item=_on_user_item,
        format_customer_transcript=lambda txt: (txt or "").strip(),
    )

    # Room disconnection listeners to guarantee transcript and outcome are always saved
    @ctx.room.on("disconnected")
    def _on_room_disconnected(*args: Any, **kwargs: Any) -> None:
        logger.info("[Worker] Room disconnected event received.")
        if not call_ended.is_set():
            asyncio.create_task(end_call_handler("completed"))

    @ctx.room.on("participant_disconnected")
    def _on_participant_disconnected(participant: Any) -> None:
        identity = getattr(participant, "identity", "caller")
        logger.info("[Worker] Participant %s disconnected.", identity)
        if not call_ended.is_set():
            asyncio.create_task(end_call_handler("caller_hung_up"))

    # 10. Instantiate TeluguVoiceAgent via shared runtime factory with structured context & LanguageController
    agent = build_voice_agent(
        context,
        call_id=call_id,
        api_client=api_client,
        echo_guard=echo_guard,
        tracker=tracker,
        safety_manager=safety_manager,
        session_ref=lambda: session,
        tools=tools,
        recorded=True,
        voice=voice,
    )

    nc_opts = get_noise_cancellation_processor(is_phone_call=is_phone_call)
    room_input_opts = room_io.RoomInputOptions(noise_cancellation=nc_opts) if nc_opts else None

    logger.info(
        "[Worker] Starting agent session (channel=%s) with voice: %s, sample_rate: %d, noise_cancellation: %s",
        "telephony" if is_phone_call else "browser",
        voice,
        sample_rate,
        "BVCTelephony" if is_phone_call else os.environ.get("NOISE_CANCELLATION", "bvc"),
    )
    if room_input_opts:
        await session.start(room=ctx.room, agent=agent, room_input_options=room_input_opts)
    else:
        await session.start(room=ctx.room, agent=agent)

    # R5 Answer gating: Wait until callee has answered before speaking greeting
    sip_ring_timeout = float(os.environ.get("SIP_RING_TIMEOUT_SECONDS", "45"))
    t_answered = time.time()

    if is_phone_call:
        logger.info(
            "[Answer Gating] Telephony SIP call detected. Waiting up to %.1fs for answer (SIP_RING_TIMEOUT_SECONDS)...",
            sip_ring_timeout,
        )
        has_remote = len(ctx.room.remote_participants) > 0
        if not has_remote:
            try:
                participant = await asyncio.wait_for(
                    ctx.wait_for_participant(),
                    timeout=sip_ring_timeout,
                )
                t_answered = time.time()
                logger.info(
                    "[Answer Gating] Call answered by participant: %s",
                    getattr(participant, "identity", "unknown"),
                )
            except asyncio.TimeoutError:
                logger.warning(
                    "[Answer Gating] Call not answered within %.1fs timeout. Setting status to 'no-answer' and aborting greeting.",
                    sip_ring_timeout,
                )
                try:
                    await api_client.update_call_status(call_id, "no-answer")
                    await api_client.log_call_event(
                        call_id,
                        "sip_call_ring_timeout",
                        {
                            "timeout_seconds": sip_ring_timeout,
                            "outcome": "no-answer",
                        },
                    )
                except Exception as api_err:
                    logger.warning("[Answer Gating] Error reporting no-answer status: %s", api_err)
                call_finalized.set()
                call_ended.set()
                try:
                    await session.aclose()
                except Exception:
                    pass
                try:
                    await ctx.room.disconnect()
                except Exception:
                    pass
                return
        else:
            t_answered = time.time()
            logger.info("[Answer Gating] Remote participant already connected in room upon worker start.")

    # 11. Initial greeting, written by the LLM from the greeting template (no fixed line, no clip)
    lead_source = context.get("lead_source", "website")
    logger.info("[Worker] Asking the LLM for the opening (source: %s)", lead_source)

    try:
        safety_manager.on_agent_speech_started()
        echo_guard.on_agent_speech_started()
        speech_handle = session.generate_reply(
            instructions=greeting_instruction(opener, asks_for_lead=bool(intro), recorded=True, language=language_mode),
            allow_interruptions=False,
        )

        # Log delay between answer detection and the greeting request (R5.5)
        answer_to_greeting_delay_ms = round((time.time() - t_answered) * 1000)
        logger.info(
            "[Answer Gating] Interval between answer detection and first greeting audio frame: %d ms",
            answer_to_greeting_delay_ms,
        )
        await api_client.log_call_event(
            call_id,
            "answer_to_greeting_delay",
            {
                "answer_to_greeting_delay_ms": answer_to_greeting_delay_ms,
                "answered_at": t_answered,
            },
        )

        await speech_handle.wait_for_playout()
        is_greeting_playing = False
        safety_manager.on_agent_speech_finished()
        echo_guard.on_agent_speech_stopped()
    except Exception as err:
        is_greeting_playing = False
        safety_manager.on_agent_speech_finished()
        echo_guard.on_agent_speech_stopped()
        logger.warning("[Worker] Greeting playout interrupted or encountered error: %s", err)
    finally:
        if agent is not None and agent.greeting_playout_finished_at is None:
            agent.greeting_playout_finished_at = time.time()

    # Start safety timers (will tick after agent has finished speaking)
    safety_manager.start()

    # Register LiveKit shutdown callback to guarantee call outcome is saved on process/job termination
    async def _on_shutdown(reason: str = "shutdown") -> None:
        logger.info("[Worker] Job shutdown callback invoked (reason: %s)", reason)
        safety_manager.stop()
        if not call_finalized.is_set():
            await finalize_with_profile("completed")
            call_finalized.set()
            call_ended.set()

    ctx.add_shutdown_callback(_on_shutdown)

    # Keep worker alive until call ends or room disconnects
    try:
        await call_ended.wait()
        # Ensure finalize_call finishes sending HTTP request before we close api_client
        if not call_finalized.is_set():
            try:
                await asyncio.wait_for(call_finalized.wait(), timeout=3.0)
            except asyncio.TimeoutError:
                pass
    finally:
        if safety_manager:
            safety_manager.stop()
        if tracker and not tracker.is_finalized:
            await finalize_with_profile("completed")
        if tracker:
            await tracker.drain_pending_tasks(timeout=3.0)
        await api_client.close()
        logger.info("[Worker] Call %s finished gracefully.", call_id)


def main():
    """Main CLI entrypoint for LiveKit agents."""
    # 1. Startup validation: ensure LLM_MODEL and TTS_PACE are valid
    validate_model_configuration()
    tts_pace = float(os.environ.get("TTS_PACE", "1.0"))
    validate_tts_pace(tts_pace)

    # 2. Check and log environment status (never print secret values)
    logger.info("[Config Check] LIVEKIT_URL: %s", "SET" if os.environ.get("LIVEKIT_URL") else "NOT SET")
    logger.info("[Config Check] LIVEKIT_API_KEY: %s", "SET" if os.environ.get("LIVEKIT_API_KEY") else "NOT SET")
    logger.info("[Config Check] LIVEKIT_API_SECRET: %s", "SET" if os.environ.get("LIVEKIT_API_SECRET") else "NOT SET")
    logger.info("[Config Check] SARVAM_API_KEY: %s", "SET" if os.environ.get("SARVAM_API_KEY") else "NOT SET")
    logger.info("[Config Check] INTERNAL_API_TOKEN: %s", "SET" if os.environ.get("INTERNAL_API_TOKEN") else "NOT SET")
    logger.info("[Config Check] LLM_MODEL: %s", os.environ.get("LLM_MODEL", "sarvam-105b-conversations"))
    logger.info("[Config Check] TTS_VOICE: %s", os.environ.get("TTS_VOICE", "kavitha_te_conversation"))
    logger.info("[Config Check] TTS_PACE: %.2f", tts_pace)
    logger.info("[Config Check] NOISE_CANCELLATION: %s", os.environ.get("NOISE_CANCELLATION", "bvc"))
    logger.info("[Config Check] ECHO_SIMILARITY_THRESHOLD: %s", os.environ.get("ECHO_SIMILARITY_THRESHOLD", "0.6"))
    logger.info("[Config Check] MIN_INTERRUPTION_WORDS: %s", os.environ.get("MIN_INTERRUPTION_WORDS", "0"))
    logger.info("[Config Check] MIN_INTERRUPTION_DURATION: %s", os.environ.get("MIN_INTERRUPTION_DURATION", "0.4"))
    logger.info("[Config Check] SIP_RING_TIMEOUT_SECONDS: %s", os.environ.get("SIP_RING_TIMEOUT_SECONDS", "45"))
    logger.info("[Config Check] TELEPHONY_RATE_PER_MINUTE: %s", os.environ.get("TELEPHONY_RATE_PER_MINUTE", "NOT SET"))

    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint))


if __name__ == "__main__":
    main()
