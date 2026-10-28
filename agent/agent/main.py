"""LiveKit Voice Agent Worker for Telugu-first Real Estate Platform.

Orchestrates real-time conversational voice interaction:
- STT: Sarvam Saaras realtime streaming (te-IN with code switching)
- LLM: Sarvam-105b conversational (reasoning OFF) with timeout fallback
- TTS: Sarvam Bulbul v3 streaming with normalizer pass-through hook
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
from typing import Any, AsyncGenerator, AsyncIterable, Optional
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
    from agent.audio_cache import classify_acknowledgement_group, default_audio_cache
    from agent.echo_guard import EchoGuard, detect_non_telugu_indic_scripts
    from agent.lead_scoring import build_sales_lead_summary, compute_lead_score
    from agent.metrics_tracker import TurnMetricsTracker, clean_plain_text
    from agent.normalizer import (
        convert_loanwords_to_latin,
        detect_text_language,
        is_latin_english_words_enabled,
        normalize_telugu_speech,
        normalizer_transform,
    )
    from agent.providers.sarvam import (
        SarvamLLMProvider,
        SarvamSTTProvider,
        SarvamTTSProvider,
        get_language_appropriate_speaker,
        validate_model_configuration,
        validate_tts_pace,
    )
    from agent.safety import CallSafetyManager
    from agent.tools import create_call_tools
except ImportError:
    from api_client import ApiClient
    from audio_cache import classify_acknowledgement_group, default_audio_cache
    from echo_guard import EchoGuard, detect_non_telugu_indic_scripts
    from lead_scoring import build_sales_lead_summary, compute_lead_score
    from metrics_tracker import TurnMetricsTracker, clean_plain_text
    from normalizer import (
        convert_loanwords_to_latin,
        detect_text_language,
        is_latin_english_words_enabled,
        normalize_telugu_speech,
        normalizer_transform,
    )
    from providers.sarvam import (
        SarvamLLMProvider,
        SarvamSTTProvider,
        SarvamTTSProvider,
        get_language_appropriate_speaker,
        validate_model_configuration,
        validate_tts_pace,
    )
    from safety import CallSafetyManager
    from tools import create_call_tools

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
                await api_client.log_call_event(
                    call_id,
                    "transcript_script_mismatch",
                    {"scripts": scripts},
                )
    return text


_TRANSLITERATION_CACHE: dict[tuple[str, str], str] = {}
SARVAM_LANG_MAP = {
    "te": "te-IN",
    "kn": "kn-IN",
    "hi": "hi-IN",
    "ta": "ta-IN",
    "mr": "mr-IN",
    "bn": "bn-IN",
    "ml": "ml-IN",
    "gu": "gu-IN",
    "pa": "pa-IN",
    "or": "od-IN",
    "od": "od-IN",
    "en": "en-IN",
}


def transliterate_name_to_language(name: str, target_lang: str = "te-IN") -> str:
    """Transliterates English name to target language script using Sarvam API, fallback to first name."""
    if not name:
        return ""
    prefix = (target_lang or "te-IN").strip()[:2].lower()
    norm_lang = SARVAM_LANG_MAP.get(prefix, "te-IN")
    if norm_lang == "en-IN":
        return name.strip()

    # If no ASCII letters, already in native script
    if not any(c.isascii() and c.isalpha() for c in name):
        return name

    cache_key = (name.strip().lower(), norm_lang)
    if cache_key in _TRANSLITERATION_CACHE:
        return _TRANSLITERATION_CACHE[cache_key]

    api_key = os.environ.get("SARVAM_API_KEY", "")
    if not api_key:
        return name.split()[0]

    try:
        import httpx

        with httpx.Client(timeout=3.0) as client:
            resp = client.post(
                "https://api.sarvam.ai/transliterate",
                headers={"api-subscription-key": api_key, "Content-Type": "application/json"},
                json={
                    "input": name.strip(),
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

    return name.split()[0]


def transliterate_name_to_telugu(name: str) -> str:
    return transliterate_name_to_language(name, "te-IN")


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

    parts = re.split(r"([.?!|।॥\n]+)", reply)
    sentences_with_delims: list[tuple[str, str]] = []
    i = 0
    while i < len(parts) - 1:
        s = parts[i].strip()
        d = parts[i + 1]
        if s:
            sentences_with_delims.append((s, d))
        i += 2
    if parts[-1].strip():
        sentences_with_delims.append((parts[-1].strip(), ""))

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
        for it in items:
            if getattr(it, "type", None) == "function_call" and getattr(it, "name", None) == "book_site_visit":
                args = getattr(it, "arguments", {})
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except Exception:
                        args = {}
                if isinstance(args, dict):
                    b_date = args.get("date")
                    b_time = args.get("time_slot") or args.get("time")
                    if b_date or b_time:
                        b_state = {
                            "has_booked": True,
                            "date": b_date,
                            "time_slot": b_time,
                        }
                        break

    if not cb_state or not cb_state.get("has_callback"):
        for it in items:
            if getattr(it, "type", None) == "function_call" and getattr(it, "name", None) == "request_callback":
                args = getattr(it, "arguments", {})
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except Exception:
                        args = {}
                if isinstance(args, dict):
                    cb_time = args.get("time")
                    cb_date = args.get("date")
                    if cb_time or cb_date:
                        cb_state = {
                            "has_callback": True,
                            "time": cb_time,
                            "date": cb_date,
                        }
                        break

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


def enforce_max_two_sentences(text: str) -> str:
    """Enforces at most 2 sentences on text.
    If the text has a third sentence, drops it unless it is the only question in the reply.
    """
    parts = re.split(r"([.?!|।॥\n]+)", text)
    sentences = []
    i = 0
    while i < len(parts) - 1:
        s = (parts[i] + parts[i+1]).strip()
        if s:
            sentences.append(s)
        i += 2
    if parts[-1].strip():
        sentences.append(parts[-1].strip())

    if len(sentences) <= 2:
        return text

    s1, s2 = sentences[0], sentences[1]
    has_q = is_question_sentence(s1) or is_question_sentence(s2)
    s3 = sentences[2]

    if is_question_sentence(s3) and not has_q and not is_forbidden_closing(s3):
        return " ".join(sentences[:3])

    logger.info("[Style Enforcement] Dropped 3rd+ sentence(s) before TTS: '%s'", " ".join(sentences[2:]))
    return " ".join([s1, s2])


async def filter_tts_chunks(
    initial_chunk: str,
    text_iter: AsyncIterable[str],
    prior_sentences: list[str] | None = None,
    allow_exception: bool = False,
) -> AsyncGenerator[str, None]:
    """Streams text chunks to TTS while enforcing closing question filtering and at most 2 sentences.
    - Strips repetitive closing questions unless allowed by 1-time booking exception.
    - If removal leaves an empty reply, yields the fixed line 'చెప్పండి అండి.'.
    - Drops 3rd+ sentences unless 3rd is the only question in the reply.
    """
    global _closing_questions_stripped_count
    sentences = list(prior_sentences or [])
    buffer = initial_chunk
    exception_available = allow_exception
    yielded_count = 0

    def extract_sentences(buf: str, drain: bool = False) -> tuple[list[str], str]:
        parts = re.split(r"([.?!|।॥\n]+)", buf)
        sents = []
        i = 0
        while i < len(parts) - 1:
            s = (parts[i] + parts[i+1]).strip()
            if s:
                sents.append(s)
            i += 2
        rem = parts[-1] if not drain else ""
        if drain and parts[-1].strip():
            sents.append(parts[-1].strip())
            rem = ""
        return sents, rem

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
                return False
        return True

    # Process initial buffer
    new_sents, buffer = extract_sentences(buffer, False)
    for s in new_sents:
        if not should_process_sentence(s):
            continue
        sentences.append(s)
        yielded_count += 1
        yield s + " "

    async for chunk in text_iter:
        buffer += chunk
        new_sents, buffer = extract_sentences(buffer, False)
        for s in new_sents:
            if not should_process_sentence(s):
                continue
            sentences.append(s)
            yielded_count += 1
            yield s + " "

    # Drain remaining buffer at end of stream
    new_sents, buffer = extract_sentences(buffer, True)
    for s in new_sents:
        if not should_process_sentence(s):
            continue
        sentences.append(s)
        yielded_count += 1
        yield s

    if yielded_count == 0 and not prior_sentences:
        yield "చెప్పండి అండి."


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
    - intro: e.g. "నేను {company_name} నుంచి {agent_name}, ఏఐ అసిస్టెంట్ని. మీరు {project_name} గురించి..."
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
    disclosure_markers = ("అసిస్టెంట్", "ಅಸಿಸ್ಟೆಂಟ್", "असिस्टेंट", "assistant", "உதவியாளர்", "నేను", "ನಾನು", "मैं", "I am", "நான்")
    if not remainder or not any(marker in remainder for marker in disclosure_markers):
        return greeting, None

    return opener, remainder


def is_wrong_number_phrase(text: str, lang: str = "te-IN") -> bool:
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


def is_asking_identity_phrase(text: str, lang: str = "te-IN") -> bool:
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


def get_wrong_number_response(lang: str = "te-IN") -> str:
    """Polite apology and farewell when a wrong number is reached."""
    l = (lang or "te-IN").lower()
    if l.startswith("kn"):
        return "ಕ್ಷಮಿಸಿ, ತಪ್ಪಾಗಿ ಕರೆ ಬಂದಿದೆ ಅನ್ನಿಸುತ್ತೆ. ಧನ್ಯವಾದಗಳು."
    elif l.startswith("hi"):
        return "माफ़ कीजिए, शायद गलत नंबर लग गया। धन्यवाद।"
    elif l.startswith("ta"):
        return "மன்னிக்கவும், தவறான எண் என்று நினைக்கிறேன். நன்றி."
    elif l.startswith("en"):
        return "Sorry, it seems like a wrong number. Thank you."
    return "క్షమించండి అండి, తప్పు నంబర్ వచ్చినట్లుంది. ధన్యవాదాలు."


def get_identity_response(lang: str, company_name: str, agent_name: str, lead_name: str, has_recording: bool = True) -> str:
    """Agent introduces itself and clarifies who it wishes to speak with when caller asks 'who is this?'."""
    l = (lang or "te-IN").lower()
    if l.startswith("kn"):
        rec = " ಈ ಕರೆ ಗುಣಮಟ್ಟ ಪರಿಶೀಲನೆಗಾಗಿ ರೆಕಾರ್ಡ್ ಆಗುತ್ತಿದೆ." if has_recording else ""
        return f"ನಾನು {company_name} ಇಂದ {agent_name}, ಎಐ ಅಸಿಸ್ಟೆಂಟ್.{rec} {lead_name} ಅವರ ಜೊತೆ ಮಾತನಾಡಬಹುದೇ?"
    elif l.startswith("hi"):
        rec = " यह कॉल गुणवत्ता के लिए रिकॉर्ड की जा रही है।" if has_recording else ""
        return f"मैं {company_name} से {agent_name}, एआई असिस्टेंट बोल रही हूँ।{rec} क्या मैं {lead_name} जी से बात कर सकती हूँ?"
    elif l.startswith("ta"):
        rec = " இந்த அழைப்பு தரத்திற்காக பதிவு செய்யப்படுகிறது." if has_recording else ""
        return f"நான் {company_name}-லிருந்து {agent_name}, ஏஐ உதவியாளர்.{rec} {lead_name} அவர்களுடன் பேசலாமா?"
    elif l.startswith("en"):
        rec = " This call is being recorded for quality purposes." if has_recording else ""
        return f"I am {agent_name}, an AI assistant from {company_name}.{rec} May I speak with {lead_name}?"
    rec = " ఈ కాల్ నాణ్యత కోసం రికార్డ్ చేయబడుతుంది అండి." if has_recording else ""
    return f"నేను {company_name} నుంచి {agent_name}, ఏఐ అసిస్టెంట్ని.{rec} {lead_name} గారితో మాట్లాడొచ్చా అండి?"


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
        self.caller_started_while_agent_speaking: bool = False
        self.consecutive_ignored_turns: int = 0
        self.ack_on_turn_end: bool = os.environ.get("ACK_ON_TURN_END", "false").lower() in ("true", "1", "yes")
        self.ack_phrases: list[str] = ["సరే అండి.", "హా అండి."]
        self._ack_index: int = 0
        self.ack_played_for_current_turn: Optional[str] = None
        self._closing_question_exception_used: bool = False
        self.pending_identity_confirmation: bool = False
        self.pending_intro: Optional[str] = None
        self.pending_lead_name: str = ""
        self.pending_company_name: str = ""
        self.pending_agent_name: str = ""
        self.has_recording: bool = True
        self.language_mode: str = "te-IN"

    def set_pending_intro(
        self,
        intro: str,
        lead_name: str = "",
        company_name: str = "",
        agent_name: str = "",
        language_mode: str = "te-IN",
        has_recording: bool = True,
    ) -> None:
        """Sets the pending introduction to be spoken after caller confirms their identity on turn 1."""
        self.pending_identity_confirmation = True
        self.pending_intro = intro
        self.pending_lead_name = lead_name
        self.pending_company_name = company_name
        self.pending_agent_name = agent_name
        self.language_mode = language_mode
        self.has_recording = has_recording

    def _can_use_closing_question_exception(self) -> bool:
        """Allows at most 1 closing question sentence per call, only in the turn after a successful booking."""
        booking_state = getattr(self.tools_context, "booking_state", {})
        has_booked = booking_state.get("has_booked", False)
        if has_booked and not self._closing_question_exception_used:
            self._closing_question_exception_used = True
            return True
        return False

    def flush_stt(self) -> None:
        """Flushes the active STT stream to force immediate transcription finalization upon speech end."""
        if self._active_stt_stream:
            try:
                self._active_stt_stream.flush()
                logger.debug("[STT] Flushed active STT stream on VAD end of speech")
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
                            async for event in stream:
                                yield event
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

            # If an instant acknowledgement was already played on turn end, strip leading ack
            if self.ack_played_for_current_turn:
                first_chunk = strip_leading_acknowledgement(first_chunk)
                self.ack_played_for_current_turn = None

            # Multilingual dynamic switching: detect language of incoming response
            detected_lang = detect_text_language(first_chunk, default="te-IN")
            if hasattr(activity.tts, "_opts") and getattr(activity.tts._opts, "target_language_code", None) != detected_lang:
                logger.info(
                    "[TTS Language Switch] In-call switch: %s -> %s (turn text: '%s')",
                    getattr(activity.tts._opts, "target_language_code", "te-IN"),
                    detected_lang,
                    first_chunk[:40],
                )
                activity.tts._opts.target_language_code = detected_lang
                cur_spk = getattr(activity.tts._opts, "speaker", None)
                cur_model = getattr(activity.tts._opts, "model", "bulbul:v3")
                new_spk = get_language_appropriate_speaker(detected_lang, cur_spk, model=cur_model)
                if new_spk and new_spk != cur_spk:
                    logger.info("[TTS Speaker Switch] In-call speaker switch: %s -> %s", cur_spk, new_spk)
                    activity.tts._opts.speaker = new_spk

            allow_exception = self._can_use_closing_question_exception()

            match = default_audio_cache.get_acknowledgement_match(first_chunk)
            if match:
                matched_phrase, remainder, cached_frames = match
                logger.info(
                    "[TTS Voice Chunk] length=%d, cached_ack=True: '%s'",
                    len(matched_phrase),
                    matched_phrase,
                )
                logger.info(
                    "[AudioCache] Instant playback for acknowledgement '%s' (%d frames, 0ms TTFB)",
                    matched_phrase,
                    len(cached_frames),
                )
                self.tracker.on_cached_tts(matched_phrase)
                self.tracker.on_tts_first_audio_byte()
                self.tracker.on_first_tts_chunk(matched_phrase)
                self.tracker.on_cached_frame_pushed()

                # Play pre-rendered cached audio frames immediately!
                for frame in cached_frames:
                    yield frame

                # If remainder or subsequent text chunks exist, stream through TTS concurrently with max 2 sentence enforcement
                async def _forward_remainder(tts_stream: Any) -> None:
                    try:
                        chunk_gen = filter_tts_chunks(
                            remainder, text_iter, prior_sentences=[matched_phrase], allow_exception=allow_exception
                        )
                        async for chunk in merge_tts_chunks(chunk_gen, min_length=40, is_first_chunk_already_sent=True):
                            clean_chunk = chunk.strip()
                            if clean_chunk:
                                self.tracker.on_live_tts(clean_chunk)
                                logger.info(
                                    "[TTS Voice Chunk] length=%d, cached_ack=False: '%s'",
                                    len(clean_chunk),
                                    clean_chunk,
                                )
                                text_to_push = (
                                    convert_loanwords_to_latin(clean_chunk)
                                    if is_latin_english_words_enabled()
                                    else clean_chunk
                                )
                                tts_stream.push_text(text_to_push)
                    except Exception as err:
                        logger.error("[TTS Node] Remainder forwarding error: %s", err)
                    finally:
                        tts_stream.end_input()

                async with wrapped_tts.stream(conn_options=conn_options) as stream:
                    forward_task = asyncio.create_task(_forward_remainder(stream))
                    try:
                        async for ev in stream:
                            yield ev.frame
                    finally:
                        await utils.aio.cancel_and_wait(forward_task)
            else:
                self.tracker.on_first_tts_chunk(first_chunk)
                async with wrapped_tts.stream(conn_options=conn_options) as stream:

                    async def _forward_standard(tts_stream: Any) -> None:
                        try:
                            chunk_gen = filter_tts_chunks(
                                first_chunk, text_iter, prior_sentences=[], allow_exception=allow_exception
                            )
                            async for chunk in merge_tts_chunks(chunk_gen, min_length=40, is_first_chunk_already_sent=False):
                                clean_chunk = chunk.strip()
                                if clean_chunk:
                                    self.tracker.on_live_tts(clean_chunk)
                                    logger.info(
                                        "[TTS Voice Chunk] length=%d, cached_ack=False: '%s'",
                                        len(clean_chunk),
                                        clean_chunk,
                                    )
                                    text_to_push = (
                                        convert_loanwords_to_latin(clean_chunk)
                                        if is_latin_english_words_enabled()
                                        else clean_chunk
                                    )
                                    tts_stream.push_text(text_to_push)
                        except Exception as err:
                            logger.error("[TTS Node] Standard forwarding error: %s", err)
                        finally:
                            tts_stream.end_input()

                    forward_task = asyncio.create_task(_forward_standard(stream))
                    first_frame_recorded = False
                    try:
                        async for ev in stream:
                            if not first_frame_recorded:
                                self.tracker.on_tts_first_audio_byte()
                                first_frame_recorded = True
                            yield ev.frame
                    finally:
                        await utils.aio.cancel_and_wait(forward_task)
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

            if not last_user or not getattr(last_user, "text_content", "") or self.echo_guard.is_truly_empty(last_user.text_content):
                logger.warning("[LLM Node] Suppressing generation: empty caller turn")
                return

            # Outbound identity confirmation check:
            # If the agent opened with asking the lead's name ("నమస్తే అండి, {lead_name} గారేనా అండి?"),
            # handle caller's response (affirmation / wrong number / asking who is calling) before general LLM generation.
            if getattr(self, "pending_identity_confirmation", False):
                self.pending_identity_confirmation = False
                intro_text = getattr(self, "pending_intro", None)
                self.pending_intro = None
                lead_name = getattr(self, "pending_lead_name", "")
                company_name = getattr(self, "pending_company_name", "")
                agent_name = getattr(self, "pending_agent_name", "")
                lang = getattr(self, "language_mode", "te-IN").lower()
                clean_user_text = (getattr(last_user, "text_content", "") or "").strip().lower()

                # Case 1: Wrong number
                if is_wrong_number_phrase(clean_user_text, lang):
                    logger.info("[Identity Verification] Wrong number indicated by caller: '%s'", clean_user_text)
                    apology = get_wrong_number_response(lang)
                    if self.echo_guard:
                        self.echo_guard.record_agent_speech(apology)
                    yield apology
                    if self.safety_manager and hasattr(self.safety_manager, "end_call_fnc"):
                        asyncio.create_task(self.safety_manager.end_call_fnc("wrong_number"))
                    return

                # Case 2: Caller asks who is calling
                if is_asking_identity_phrase(clean_user_text, lang):
                    logger.info("[Identity Verification] Caller asked identity: '%s'", clean_user_text)
                    resp = get_identity_response(
                        lang, company_name, agent_name, lead_name, has_recording=getattr(self, "has_recording", True)
                    )
                    if self.echo_guard:
                        self.echo_guard.record_agent_speech(resp)
                    yield resp
                    return

                # Case 3: Identity confirmed / affirmative response
                if intro_text:
                    logger.info(
                        "[Identity Verification] Lead confirmed ('%s'). Playing introduction & disclosure: '%s'",
                        clean_user_text,
                        intro_text,
                    )
                    if self.echo_guard:
                        self.echo_guard.record_agent_speech(intro_text)
                    if hasattr(self, "exotel_stream_session"):
                        self.exotel_stream_session.recording_notice_played = True
                    if getattr(self, "has_recording", True) and self.call_id:
                        asyncio.create_task(self.api_client.log_call_event(self.call_id, "recording_notice_played", {}))
                    if self.call_id:
                        asyncio.create_task(
                            self.api_client.log_call_event(
                                self.call_id, "ai_disclosure_played", {"text": intro_text, "played_at": time.time()}
                            )
                        )
                    yield intro_text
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

            async for chunk in Agent.default.llm_node(self, target_chat_ctx, tools, model_settings):
                has_yielded = True
                yield chunk

        except Exception as e:
            logger.exception("[LLM Node] Error in custom llm_node; falling back to default llm_node: %s", e)
            try:
                if not has_yielded:
                    async for chunk in Agent.default.llm_node(self, chat_ctx, tools, model_settings):
                        has_yielded = True
                        yield chunk
                else:
                    yield "క్షమించండి, ఒక్కసారి మళ్ళీ చెప్తారా అండి?"
            except Exception as fallback_err:
                logger.exception("[LLM Node] Default llm_node also failed: %s", fallback_err)
                yield "క్షమించండి, ఒక్కసారి మళ్ళీ చెప్తారా అండి?"

    async def on_user_turn_completed(self, turn_ctx: llm.ChatContext, new_message: llm.ChatMessage) -> None:
        raw_text = new_message.text_content or ""
        clean_text = raw_text.strip()
        clean_text = await handle_transcript_script_check(clean_text, self.call_id, self.api_client)
        word_count = len(clean_text.split())
        speech_duration = self.tracker.get_current_user_speech_duration()
        caller_start_time = self.tracker.t_user_speech_start

        session = self.session_ref()
        # Item 1: Track agent speaking directly from LiveKit session agent state, not custom flags
        agent_is_currently_speaking = bool(session and str(session.agent_state).lower() == "speaking")

        # Item 2: Interruption decision is based on whether agent was speaking when caller STARTED speaking
        was_interruption = bool(
            self.caller_started_while_agent_speaking
            or getattr(new_message, "interrupted", False)
        )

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

        # Check Voicemail / Answering machine on first caller turn
        from agent.safety import is_voicemail_or_machine
        if self.tracker.turn_count == 0 and is_voicemail_or_machine(clean_text):
            logger.warning("[Voicemail] Answering machine or voicemail detected in first caller turn: '%s'", clean_text)
            await self.api_client.log_call_event(
                self.call_id,
                "voicemail_detected",
                {"caller_transcript": clean_text}
            )
            asyncio.create_task(self.safety_manager.end_call_fnc("voicemail"))
            raise StopResponse()

        # 2. While agent is speaking: a single filler is a backchannel -> ignore and do not interrupt
        # After agent finished speaking: a single filler is an answer -> send to LLM
        is_filler, filler_word = self.echo_guard.is_single_filler(clean_text)
        if is_filler and was_interruption:
            self.consecutive_ignored_turns += 1
            logger.info(
                "[EchoGuard] Discarding backchannel single-filler while agent speaking: '%s' (%s, agent_speaking=%s, duration=%.2fs, words=%d)",
                clean_text,
                filler_word,
                agent_is_currently_speaking,
                speech_duration,
                word_count,
            )
            self.tracker.log_ignored_turn(
                clean_text,
                "backchannel",
                agent_speaking=agent_is_currently_speaking,
                speech_duration=speech_duration,
                word_count=word_count,
            )
            await self.api_client.log_call_event(
                self.call_id,
                "turn_ignored: backchannel",
                {
                    "reason": f"backchannel_{filler_word}",
                    "caller_transcript": clean_text,
                    "agent_speaking": agent_is_currently_speaking,
                    "speech_duration": speech_duration,
                    "word_count": word_count,
                },
            )
            raise StopResponse()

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

        # 4. Interruption rule: A caller who starts after the agent has finished is NEVER an interruption!
        # Only require strong interruption signal (>= 2 words AND >= 0.6s) if caller started while agent was speaking.
        if was_interruption:
            valid, reason = self.echo_guard.is_valid_interruption(
                clean_text,
                speech_duration=speech_duration,
                is_agent_speaking=True,
                caller_speech_start_time=caller_start_time,
            )
            if not valid:
                self.consecutive_ignored_turns += 1
                logger.info(
                    "[EchoGuard] Discarding weak interruption while agent speaking: '%s' (%s, agent_speaking=%s, duration=%.2fs, words=%d)",
                    clean_text,
                    reason,
                    agent_is_currently_speaking,
                    speech_duration,
                    word_count,
                )
                self.tracker.log_ignored_turn(
                    clean_text,
                    "weak_interruption",
                    agent_speaking=agent_is_currently_speaking,
                    speech_duration=speech_duration,
                    word_count=word_count,
                )
                await self.api_client.log_call_event(
                    self.call_id,
                    "turn_ignored: weak_interruption",
                    {
                        "reason": reason,
                        "caller_transcript": clean_text,
                        "speech_duration": speech_duration,
                        "agent_speaking": agent_is_currently_speaking,
                        "word_count": word_count,
                    },
                )
                raise StopResponse()

        # Valid user turn: reset counters, notify safety manager and allow LLM generation
        self.consecutive_ignored_turns = 0
        self.caller_started_while_agent_speaking = False
        self.safety_manager.on_caller_speech()

        # Item 2: Instant acknowledgement on turn end (if enabled and not DNC / complaint)
        if self.ack_on_turn_end and not is_dnc_or_complaint_turn(clean_text):
            group = classify_acknowledgement_group(clean_text)
            clip_res = default_audio_cache.get_clip_for_group(group)
            if clip_res:
                ack_phrase, clip_id, _frames = clip_res
            else:
                ack_phrase = self.ack_phrases[self._ack_index % len(self.ack_phrases)]
                self._ack_index += 1
            self.ack_played_for_current_turn = ack_phrase
            self.tracker.on_instant_ack_played(ack_phrase)
            if session:
                asyncio.create_task(session.say(ack_phrase, allow_interruptions=True, add_to_chat_ctx=False))

        await super().on_user_turn_completed(turn_ctx, new_message)


def get_greeting_text(context: dict) -> str:
    """Picks greeting template from call context based on lead source, language and interpolates variables.

    The template must always contain the AI disclosure.
    Templates are stored in the agents table in the database so they can be cached.
    """
    templates = context.get("greeting_templates") or {}
    source = (context.get("lead_source") or "").lower()
    direction = (context.get("direction") or "").lower()
    lang = (context.get("language_mode") or context.get("language") or "te-IN").lower()

    # Determine template key from lead source (inbound, website form, social ad, property portal, callback, or neutral default)
    template_key = "default"
    if "inbound" in source or direction == "inbound":
        template_key = "inbound"
    elif "callback" in source or context.get("call_type") == "callback":
        template_key = "callback"
    elif any(k in source for k in ("web", "site", "form")):
        template_key = "website"
    elif any(k in source for k in ("fb", "face", "insta", "meta", "social", "ad")):
        template_key = "social_ad"
    elif any(k in source for k in ("portal", "99acres", "magic", "housing")):
        template_key = "property_portal"

    template = templates.get(template_key) or templates.get("default")

    # If template is missing or mismatched with selected language (e.g. legacy Telugu template for Kannada/Hindi/English call):
    has_telugu = bool(template and re.search(r"[\u0c00-\u0c7f]", template))
    is_mismatched = bool(template and ((has_telugu and not lang.startswith("te")) or (lang.startswith("te") and not has_telugu and not any(k in template for k in ("నమస్తే", "నమస్కారం")))))

    if not template or is_mismatched:
        if lang.startswith("kn"):
            if template_key == "inbound":
                template = "ನಮಸ್ಕಾರ, ನಾನು {company_name} ಇಂದ {agent_name}, ಎಐ ಅಸಿಸ್ಟೆಂಟ್. ನೀವು {project_name} ಬಗ್ಗೆ ಮಾಹಿತಿ ತಿಳಿಯಲು ಕರೆ ಮಾಡಿದ್ದೀರಾ?"
            elif template_key == "callback":
                template = "ನಮಸ್ಕಾರ, ನಾನು {company_name} ಇಂದ {agent_name}, ಎಐ ಅಸಿಸ್ಟೆಂಟ್. ನೀವು ಕರೆ ಮಾಡಲು ತಿಳಿಸಿದ್ದೀರಿ, ಈಗ ಮಾತನಾಡಬಹುದೇ?"
            elif template_key == "social_ad":
                template = "ನಮಸ್ಕಾರ, {lead_name} ಅವರೇ? ನಾನು {company_name} ಇಂದ {agent_name}, ಎಐ ಅಸಿಸ್ಟೆಂಟ್. ನೀವು {project_name} ಜಾಹೀರಾತು ನೋಡಿ ಆಸಕ್ತಿ ತೋರಿಸಿದ್ದೀರಲ್ಲ, ಎರಡು ನಿಮಿಷ ಮಾತನಾಡಬಹುದೇ?"
            else:
                template = "ನಮಸ್ಕಾರ, {lead_name} ಅವರೇ? ನಾನು {company_name} ಇಂದ {agent_name}, ಎಐ ಅಸಿಸ್ಟೆಂಟ್. ನೀವು {project_name} ವಿವರಗಳಿಗಾಗಿ ವಿಚಾರಿಸಿದ್ದೀರಲ್ಲ, ಎರಡು ನಿಮಿಷ ಮಾತನಾಡಬಹುದೇ?"
        elif lang.startswith("hi"):
            if template_key == "inbound":
                template = "नमस्ते, मैं {company_name} से {agent_name}, एआई असिस्टेंट बोल रही हूँ। क्या आपने {project_name} की जानकारी के लिए कॉल किया है?"
            elif template_key == "callback":
                template = "नमस्ते, मैं {company_name} से {agent_name}, एआई असिस्टेंट बोल रही हूँ। आपने कॉल करने का अनुरोध किया था, क्या अभी बात हो सकती है?"
            elif template_key == "social_ad":
                template = "नमस्ते, क्या मैं {lead_name} जी से बात कर रही हूँ? मैं {company_name} से {agent_name}, एआई असिस्टेंट बोल रही हूँ। आपने {project_name} का विज्ञापन देखा था, क्या दो मिनट बात हो सकती है?"
            else:
                template = "नमस्ते, क्या मैं {lead_name} जी से बात कर रही हूँ? मैं {company_name} से {agent_name}, एआई असिस्टेंट बोल रही हूँ। आपने {project_name} के विवरण के लिए संपर्क किया था, क्या दो मिनट बात हो सकती है?"
        elif lang.startswith("ta"):
            if template_key == "inbound":
                template = "வணக்கம், நான் {company_name}-லிருந்து {agent_name}, ஏஐ உதவியாளர். நீங்கள் {project_name} பற்றி தெரிந்துகொள்ள அழைத்தீர்களா?"
            elif template_key == "callback":
                template = "வணக்கம், நான் {company_name}-லிருந்து {agent_name}, ஏஐ உதவியாளர். நீங்கள் திரும்ப அழைக்கக் கோரியிருந்தீர்கள், இப்போது பேசலாமா?"
            elif template_key == "social_ad":
                template = "வணக்கம், {lead_name} அவர்களா? நான் {company_name}-லிருந்து {agent_name}, ஏஐ உதவியாளர். நீங்கள் {project_name} விளம்பரத்தைப் பார்த்திருந்தீர்கள், இரண்டு நிமிடம் பேசலாமா?"
            else:
                template = "வணக்கம், {lead_name} அவர்களா? நான் {company_name}-லிருந்து {agent_name}, ஏஐ உதவியாளர். நீங்கள் {project_name} விவரங்களுக்கு விசாரித்திருந்தீர்கள், இரண்டு நிமிடம் பேசலாமா?"
        elif lang.startswith("en"):
            if template_key == "inbound":
                template = "Hello, I am {agent_name}, an AI assistant from {company_name}. Are you calling to know more about {project_name}?"
            elif template_key == "callback":
                template = "Hello, I am {agent_name}, an AI assistant from {company_name}. You requested a callback, can we talk now?"
            elif template_key == "social_ad":
                template = "Hello, is this {lead_name}? I am {agent_name}, an AI assistant from {company_name}. You showed interest in our {project_name} ad, could we speak for two minutes?"
            else:
                template = "Hello, is this {lead_name}? I am {agent_name}, an AI assistant from {company_name}. You enquired regarding {project_name}, could we speak for two minutes?"
        else:
            if template_key == "inbound":
                template = (
                    "నమస్తే అండి, నేను {company_name} నుంచి {agent_name}, ఏఐ అసిస్టెంట్ని. "
                    "మీరు {project_name} గురించి అడగడానికి కాల్ చేశారా అండి?"
                )
            elif template_key == "callback":
                template = (
                    "నమస్కారం అండి, నేను {company_name} నుంచి {agent_name}, ఏఐ అసిస్టెంట్ని. "
                    "మీరు ఈ సమయానికి కాల్ చేయమని అడిగారు, ఇప్పుడు మాట్లాడొచ్చా అండి?"
                )
            else:
                template = (
                    "నమస్తే అండి, {lead_name} గారేనా? నేను {company_name} నుంచి {agent_name}, ఏఐ అసిస్టెంట్ని. "
                    "మీరు {project_name} గురించి వెబ్సైట్లో ఎంక్వైరీ చేశారు కదా, రెండు నిమిషాలు మాట్లాడొచ్చా అండి?"
                )

    default_lead_name = "Customer" if lang.startswith("en") else "కస్టమర్" if lang.startswith("te") else "ಗ್ರಾಹಕರು" if lang.startswith("kn") else "ग्राहक"
    raw_lead_name = context.get("lead_name") or default_lead_name
    lead_name = transliterate_name_to_language(raw_lead_name, lang)
    company_name = context.get("company_name") or ("Arunya Developers" if lang.startswith("en") else "ಆರುಣ್ಯ ಡೆವಲಪರ್ಸ್" if lang.startswith("kn") else "ఆరుణ్య డెవలపర్స్")
    agent_name = context.get("agent_name") or ("Maya" if lang.startswith("en") else "ಮಾಯಾ" if lang.startswith("kn") else "మాయ")
    if "(" in agent_name:
        agent_name = agent_name.split("(")[0].strip()
    project_name = context.get("project") or ("Vennela Heights" if lang.startswith("en") else "ವೆನ್ನೆಲ ಹೈಟ್ಸ್" if lang.startswith("kn") else "వెన్నెల హైట్స్")

    try:
        return template.format(
            lead_name=lead_name,
            company_name=company_name,
            agent_name=agent_name,
            project_name=project_name,
        )
    except Exception as err:
        logger.warning("[Greeting] Error formatting template: %s. Using default fallback.", err)
        if lang.startswith("kn"):
            return f"ನಮಸ್ಕಾರ, {lead_name} ಅವರೇ? ನಾನು {company_name} ಇಂದ {agent_name}, ಎಐ ಅಸಿಸ್ಟೆಂಟ್. ನೀವು {project_name} ವಿವರಗಳಿಗಾಗಿ ವಿಚಾರಿಸಿದ್ದೀರಲ್ಲ, ಎರಡು ನಿಮಿಷ ಮಾತನಾಡಬಹುದೇ?"
        elif lang.startswith("hi"):
            return f"नमस्ते, क्या मैं {lead_name} जी से बात कर रही हूँ? मैं {company_name} से {agent_name}, एआई असिस्टेंट बोल रही हूँ। क्या दो मिनट बात हो सकती है?"
        elif lang.startswith("en"):
            return f"Hello, is this {lead_name}? I am {agent_name}, an AI assistant from {company_name}. Could we speak for two minutes?"
        return (
            f"నమస్తే అండి, {lead_name} గారేనా? నేను {company_name} నుంచి {agent_name}, ఏఐ అసిస్టెంట్ని. "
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
    lead_name = transliterate_name_to_telugu(raw_lead_name)
    lead_source = context.get("lead_source", "website")
    project_name = context.get("project", "వెన్నెల హైట్స్")
    company_name = context.get("company_name", "ఆరుణ్య డెవలపర్స్")
    agent_name = context.get("agent_name", "మాయ")
    if "(" in agent_name:
        agent_name = "మాయ"

    system_prompt_template = context.get("system_prompt")
    if not system_prompt_template:
        logger.error("[Worker] Call has no system_prompt in context!")
        raise ValueError("system_prompt not found in database context")
    project_facts = context.get("project_facts", "")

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

    preferred_language = context.get("language_mode", "te-IN")
    multilingual_instruction = (
        f"- Primary Configured Language: {preferred_language}\n"
        f"- Multilingual In-Call Rule: Start in {preferred_language}. If the caller speaks or switches to another language "
        f"(English, Hindi, Telugu, Kannada, Tamil, Malayalam, Marathi, Bengali, Gujarati, Punjabi, Odia), "
        f"immediately adapt and reply in that language for the rest of the conversation."
    )
    if "Multilingual In-Call Rule" not in formatted_prompt:
        formatted_prompt = f"{formatted_prompt}\n{multilingual_instruction}"

    return formatted_prompt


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

    voice = context.get("voice", os.environ.get("TTS_VOICE", "roopa"))
    language_mode = context.get("language_mode", "te-IN")

    formatted_prompt = format_system_prompt(context)

    # 3. Configure providers (STT, LLM, TTS, VAD)
    is_phone_call = (
        context.get("channel") == "telephony"
        or (ctx.room.metadata and "telephony" in ctx.room.metadata)
        or any(getattr(p, "identity", "").startswith("sip-") for p in ctx.room.remote_participants.values())
    )

    if is_phone_call:
        sample_rate = 8000
        stt_sample_rate = 8000
        logger.info("[Worker] Telephony SIP call detected: using sample_rate=8000 for TTS and STT with telephony noise cancellation")
    else:
        sample_rate = int(os.environ.get("TTS_SAMPLE_RATE", "16000"))
        stt_sample_rate = 8000 if sample_rate == 8000 else 16000
        logger.info("[Worker] Browser call detected: using sample_rate=%d, stt_sample_rate=%d", sample_rate, stt_sample_rate)

    tts_pace = float(os.environ.get("TTS_PACE", "1.0"))
    validate_tts_pace(tts_pace)
    tts_temperature = float(os.environ.get("TTS_TEMPERATURE", "0.6"))

    # Pre-warm audio cache for this call's voice parameters
    default_audio_cache.ensure_cache(
        voice=voice,
        pace=tts_pace,
        sample_rate=sample_rate,
        temperature=tts_temperature,
    )

    stt_provider = SarvamSTTProvider()
    llm_provider = SarvamLLMProvider()
    tts_provider = SarvamTTSProvider()

    stt_lang = os.environ.get("STT_LANGUAGE", "auto")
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
        pace=tts_pace,
        temperature=tts_temperature,
        language=language_mode,
    )
    vad_instance = silero.VAD.load()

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
                logger.error("[Worker] Error saving lead profile for call %s: %s", call_id, e)

        if not tracker.is_finalized:
            await tracker.finalize_call(outcome, profile_data=profile_payload)

    async def end_call_handler(outcome: str) -> None:
        if call_finalized.is_set():
            return

        # Ensure the agent has spoken a goodbye line before disconnecting
        closing_line = "సరే అండి, ధన్యవాదాలు. మంచి రోజు గడపండి."
        last_speech = tracker.get_last_agent_text()
        farewell_keywords = ("ధన్యవాదాలు", "మంచి రోజు", "థాంక్యూ", "బై", "ఉంటానండి", "నమస్కారం")
        has_spoken_goodbye = any(kw in last_speech for kw in farewell_keywords)

        if not has_spoken_goodbye:
            logger.info("[Worker] Speaking fixed closing line before ending call: %s", closing_line)
            try:
                echo_guard.record_agent_speech(closing_line)
                speech = session.say(closing_line, allow_interruptions=False)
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

    # 6. Instantiate function tools with immediate feedback ('ఒక్క నిమిషం అండి.') only for booking/callback
    async def on_tool_started_callback(tool_name: str) -> None:
        tracker.on_tool_called()
        if tool_name in ("book_site_visit", "request_callback"):
            tool_ack = "ఒక్క నిమిషం అండి."
            echo_guard.record_agent_speech(tool_ack)
            session.say(tool_ack)

    vh_cfg = context.get("visit_hours", {}) if isinstance(context.get("visit_hours"), dict) else {}
    start_vh = vh_cfg.get("start", os.environ.get("SITE_VISIT_START_HOUR", "10:00"))
    end_vh = vh_cfg.get("end", os.environ.get("SITE_VISIT_END_HOUR", "18:00"))

    tools = create_call_tools(
        call_id=call_id,
        api_client=api_client,
        on_end_call_requested=sync_end_call_trigger,
        on_tool_started=on_tool_started_callback,
        visit_hours=(start_vh, end_vh),
    )

    # 7. Create AgentSession with LiveKit 1.x pipeline, preemptive generation & echo guard
    min_endpointing = float(os.environ.get("MIN_ENDPOINTING_DELAY", "0.7"))
    max_endpointing = float(os.environ.get("MAX_ENDPOINTING_DELAY", "1.5"))
    min_interruption_words = int(os.environ.get("MIN_INTERRUPTION_WORDS", "2"))
    min_interruption_dur = float(os.environ.get("MIN_INTERRUPTION_DURATION", "0.6"))

    turn_handling = TurnHandlingOptions(
        endpointing=EndpointingOptions(
            min_delay=min_endpointing,
            max_delay=max_endpointing,
        ),
        interruption=InterruptionOptions(
            enabled=True,
            min_duration=min_interruption_dur,
            min_words=min_interruption_words,
            resume_false_interruption=True,
        ),
        preemptive_generation=PreemptiveGenerationOptions(
            enabled=True,
        ),
    )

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
        tts_text_transforms=["filter_markdown", "filter_emoji", normalizer_transform],
    )

    # 8. Set up Call Safety Manager (8s silence, 360s hard limit)
    async def say_callback(text: str) -> None:
        echo_guard.record_agent_speech(text)
        await session.say(text)

    safety_manager = CallSafetyManager(
        call_id=call_id,
        say_fnc=say_callback,
        end_call_fnc=end_call_handler,
    )

    # State tracking to protect non-interruptible greeting
    is_greeting_playing = True

    # 9. Register event listeners for metrics, transcripts, and barge-in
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
        if is_greeting_playing:
            # Caller speech during greeting is ignored
            return
        transcript = getattr(ev, "transcript", "")
        is_final = getattr(ev, "is_final", True)
        if transcript and is_final:
            safety_manager.on_transcript_received()
            safety_manager.on_turn_processing_started()
            tracker.on_stt_final_transcript(transcript)
            tools.reset_turn(transcript)

    @session.on("conversation_item_added")
    def _on_conversation_item(ev: Any) -> None:
        item = getattr(ev, "item", None)
        if not item:
            return
        role = getattr(item, "role", "")
        content = getattr(item, "content", "")
        if role == "user":
            if not is_greeting_playing:
                safety_manager.on_transcript_received()
                safety_manager.on_turn_processing_started()
                if content:
                    clean_caller = clean_plain_text(content)
                    tools.reset_turn(clean_caller)
                    tracker.on_stt_final_transcript(clean_caller)
        elif role == "assistant" and content:
            raw_str = clean_plain_text(content)
            # Save clean normalized LLM reply, not audio-synchronized transcript
            normalized_str = normalize_telugu_speech(raw_str)
            tracker.on_tts_text(normalized_str)
            echo_guard.record_agent_speech(normalized_str)
            tracker.spawn_complete_turn()

    @session.on("agent_state_changed")
    def _on_agent_state(ev: Any) -> None:
        new_state = getattr(ev, "new_state", None) or getattr(ev, "state", None) or str(ev)
        state_str = str(new_state).lower()
        logger.debug("[Agent State Changed] new_state=%s", state_str)
        if state_str == "speaking":
            safety_manager.on_turn_processing_finished()
            tracker.on_agent_speaking_started()
            safety_manager.on_agent_speech_started()
            echo_guard.on_agent_speech_started()
        elif state_str in ("listening", "idle", "thinking"):
            safety_manager.on_agent_speech_finished()
            safety_manager.on_turn_processing_finished()
            echo_guard.on_agent_speech_stopped()

    @session.on("user_state_changed")
    def _on_user_state(ev: Any) -> None:
        new_state = getattr(ev, "new_state", None) or getattr(ev, "state", None) or str(ev)
        state_str = str(new_state).lower()
        logger.debug("[User State Changed] new_state=%s", state_str)
        if state_str == "speaking":
            if not is_greeting_playing:
                safety_manager.on_caller_speech_started()
                agent_speaking_now = bool(session and str(session.agent_state).lower() == "speaking")
                agent.caller_started_while_agent_speaking = agent_speaking_now
                tracker.on_user_speech_started(agent_speaking=agent_speaking_now)
                if agent_speaking_now:
                    tracker.on_interruption_started()
        elif state_str in ("listening", "idle"):
            safety_manager.on_caller_speech_ended()
            tracker.on_user_speech_ended()
            # Local VAD detected caller speech ended -> flush STT stream immediately
            agent.flush_stt()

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

    # 10. Instantiate TeluguVoiceAgent with echo guard & start agent session in room
    agent = TeluguVoiceAgent(
        instructions=formatted_prompt,
        call_id=call_id,
        api_client=api_client,
        echo_guard=echo_guard,
        tracker=tracker,
        safety_manager=safety_manager,
        session_ref=lambda: session,
        tools=tools,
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

    # 11. Initial Greeting: If outbound with lead name, split into opener question + intro so caller can confirm
    greeting_text = get_greeting_text(context)
    opener, intro = split_greeting_text(greeting_text, context)
    if intro:
        initial_greeting = opener
        if agent and hasattr(agent, "set_pending_intro"):
            agent.set_pending_intro(
                intro=intro,
                lead_name=context.get("lead_name", ""),
                company_name=context.get("company_name", ""),
                agent_name=context.get("agent_name", ""),
                language_mode=context.get("language_mode", "te-IN"),
                has_recording=True,
            )
    else:
        initial_greeting = greeting_text

    echo_guard.record_agent_speech(initial_greeting)
    tracker.record_initial_greeting(initial_greeting)
    lead_source = context.get("lead_source", "website")
    logger.info("[Worker] Speaking initial greeting (source: %s): %s", lead_source, initial_greeting)

    try:
        safety_manager.on_agent_speech_started()
        echo_guard.on_agent_speech_started()
        speech_handle = session.say(initial_greeting, allow_interruptions=False)

        # Log delay between answer detection and first greeting audio frame (R5.5)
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
        if not intro:
            logger.info("[Worker] Greeting playout completed. Logging ai_disclosure_played.")
            await api_client.log_call_event(
                call_id,
                "ai_disclosure_played",
                {
                    "greeting_text": initial_greeting,
                    "lead_source": lead_source,
                    "played_at": time.time(),
                },
            )
    except Exception as err:
        is_greeting_playing = False
        safety_manager.on_agent_speech_finished()
        echo_guard.on_agent_speech_stopped()
        logger.warning("[Worker] Greeting playout interrupted or encountered error: %s", err)
        await api_client.log_call_event(
            call_id,
            "ai_disclosure_played",
            {
                "greeting_text": greeting_text,
                "lead_source": lead_source,
                "interrupted": True,
                "played_at": time.time(),
            },
        )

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
    tts_voice = os.environ.get("TTS_VOICE", "roopa")
    sample_rate = int(os.environ.get("TTS_SAMPLE_RATE", "16000"))
    tts_temp = float(os.environ.get("TTS_TEMPERATURE", "0.3"))

    # 2. Pre-warm audio cache at startup
    try:
        default_audio_cache.ensure_cache(
            voice=tts_voice,
            pace=tts_pace,
            sample_rate=sample_rate,
            temperature=tts_temp,
        )
    except Exception as e:
        logger.warning("[Main] Startup audio cache warm-up error: %s", e)

    # 2. Check and log environment status (never print secret values)
    logger.info("[Config Check] LIVEKIT_URL: %s", "SET" if os.environ.get("LIVEKIT_URL") else "NOT SET")
    logger.info("[Config Check] LIVEKIT_API_KEY: %s", "SET" if os.environ.get("LIVEKIT_API_KEY") else "NOT SET")
    logger.info("[Config Check] LIVEKIT_API_SECRET: %s", "SET" if os.environ.get("LIVEKIT_API_SECRET") else "NOT SET")
    logger.info("[Config Check] SARVAM_API_KEY: %s", "SET" if os.environ.get("SARVAM_API_KEY") else "NOT SET")
    logger.info("[Config Check] INTERNAL_API_TOKEN: %s", "SET" if os.environ.get("INTERNAL_API_TOKEN") else "NOT SET")
    logger.info("[Config Check] LLM_MODEL: %s", os.environ.get("LLM_MODEL", "sarvam-105b-conversations"))
    logger.info("[Config Check] TTS_VOICE: %s", os.environ.get("TTS_VOICE", "roopa"))
    logger.info("[Config Check] TTS_PACE: %.2f", tts_pace)
    logger.info("[Config Check] NOISE_CANCELLATION: %s", os.environ.get("NOISE_CANCELLATION", "bvc"))
    logger.info("[Config Check] ECHO_SIMILARITY_THRESHOLD: %s", os.environ.get("ECHO_SIMILARITY_THRESHOLD", "0.6"))
    logger.info("[Config Check] MIN_INTERRUPTION_WORDS: %s", os.environ.get("MIN_INTERRUPTION_WORDS", "2"))
    logger.info("[Config Check] MIN_INTERRUPTION_DURATION: %s", os.environ.get("MIN_INTERRUPTION_DURATION", "0.6"))
    logger.info("[Config Check] SIP_RING_TIMEOUT_SECONDS: %s", os.environ.get("SIP_RING_TIMEOUT_SECONDS", "45"))
    logger.info("[Config Check] TELEPHONY_RATE_PER_MINUTE: %s", os.environ.get("TELEPHONY_RATE_PER_MINUTE", "NOT SET"))

    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint))


if __name__ == "__main__":
    main()
