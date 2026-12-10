"""What the agent says on its own initiative (greeting, silence check, goodbye) is written by the LLM.

There are no fixed sentences and no pre-recorded audio (owner's decision, 2026-11-01): the system sends
the LLM an instruction (AgentSession.generate_reply) and the LLM says it in the call's language, in its
own words. This module holds those instructions and the checks that read what the LLM said.
"""

import asyncio
import re


GOODBYE_INSTRUCTION = (
    "The call is ending now. Say a short, respectful goodbye in the language of this call, in one sentence "
    "(e.g., 'ధన్యవాదాలు అండి, నమస్తే' in Telugu). Never say 'Have a great day!' or add English cheeriness. "
    "Do not ask anything."
)
SILENCE_CHECK_INSTRUCTION = (
    "The caller has been silent for a while. In the language of this call, ask once, in a few words, "
    "whether they can hear you."
)
SILENCE_GOODBYE_INSTRUCTION = (
    "The caller has not answered for a long time. In the language of this call, say in one short sentence "
    "that you are ending the call because you cannot hear them, and thank them."
)
TIME_UP_INSTRUCTION = (
    "The call has reached its time limit. In the language of this call, thank the caller and say in one short "
    "sentence that our team will get in touch with them. Do not promise WhatsApp messages."
)

# A call the platform cannot take (before any agent runs): the LLM writes one sentence in the caller's
# language, which is voiced and the call ends. Each ends with a goodbye.
REJECTION_INSTRUCTIONS: dict[str, str] = {
    "busy": "All our lines are busy right now. Apologise, ask the caller to call again a little later, and say goodbye.",
    "unknown_number": "This phone number is not in service at the moment. Apologise briefly and say goodbye.",
    "dnc": "This caller's number is on our do-not-call list, so we cannot continue this call. Apologise briefly and say goodbye.",
    "no_profile": "Our service is not available right now. Apologise, ask the caller to try again a little later, and say goodbye.",
}


def rejection_prompt(reason: str, language: str) -> str:
    """The instruction for one rejection, in the caller's language (a code such as te-IN)."""
    return (
        f"You answer a phone call for a business. {REJECTION_INSTRUCTIONS[reason]} Speak in the language with the "
        f"code {language}, in one or two short, polite sentences. Reply with exactly the words to say, nothing else."
    )


# Words that show the agent already said goodbye (then no closing goodbye is asked for)
FAREWELL_WORDS: tuple[str, ...] = (
    "ధన్యవాదాలు", "మంచి రోజు", "థాంక్యూ", "బై", "ఉంటానండి", "ఉంటాను", "నమస్కారం", "కలుద్దాం", "నమస్తే", "జాగ్రత్త", "శుభదినం",
    "thank you", "thanks", "bye", "good day", "take care", "have a great day",
    "धन्यवाद", "शुक्रिया", "ಧನ್ಯವಾದ", "நன்றி", "നന്ദി", "ধন্যবাদ", "આભાર", "ਧੰਨਵਾਦ", "ଧନ୍ୟବାଦ",
)

# "recorded" in each language: the recording notice is spoken by the LLM, so it is detected in its words
RECORDING_WORDS: tuple[str, ...] = (
    "రికార్డ్", "record", "रिकॉर्ड", "ರೆಕಾರ್ಡ್", "பதிவு", "റെക്കോർഡ്", "রেকর্ড", "રેકોર્ડ", "ਰਿਕਾਰਡ", "ରେକର୍ଡ",
)


def has_said_goodbye(text: str) -> bool:
    lower = (text or "").lower()
    return any(word in lower for word in FAREWELL_WORDS)


def mentions_recording_notice(text: str) -> bool:
    lower = (text or "").lower()
    return any(word in lower for word in RECORDING_WORDS)


LANGUAGE_NAMES = {
    "te": "Telugu", "hi": "Hindi", "kn": "Kannada", "ta": "Tamil", "ml": "Malayalam", "mr": "Marathi",
    "bn": "Bengali", "gu": "Gujarati", "pa": "Punjabi", "od": "Odia", "or": "Odia", "en": "Indian English",
}


def language_name(language: str) -> str:
    return LANGUAGE_NAMES.get((language or "te").strip().lower()[:2], "Telugu")


def greeting_instruction(opener: str, asks_for_lead: bool, recorded: bool, language: str = "te-IN") -> str:
    """The instruction for the first thing the agent says. The greeting template guides the content (it may be in
    another language, e.g. English for Malayalam); the LLM says it natively in the call's language."""
    lang = language_name(language)
    if asks_for_lead:
        return (
            f"The call has just been answered. Open the call now: in one short, relaxed sentence (under 10 words), in "
            f"natural spoken {lang} (in its own script), greet the caller and ask whether you are speaking with the "
            f"person named here: \"{opener}\". Say nothing else, then wait for their answer."
        )
    notice = " Also say that this call is recorded for quality." if recorded else ""
    return (
        f"The call has just been answered. Open the call now, in natural spoken {lang} (in its own script), in your "
        f"own words, like a person calling, not an announcement: at most two short sentences, under 20 words in all, "
        f"with this content: \"{opener}\".{notice}"
    )


# "ఆ చెప్పండి" during the greeting means continue once. A question or "stop" is a different turn.
_OPENING_CONTINUERS = {
    "ఆ", "ఆహా", "హా", "హాం", "అవును", "అవునండి", "సరే", "సరేండి", "ఓకే", "ఓకేండి", "ఓకేండి",
    "చెప్పండి", "చెప్పు", "చెప్తారా", "బోలండి", "హలో", "హలోండి",
    "hello", "hi", "hey", "yes", "yeah", "ok", "okay", "tell", "me", "go", "ahead", "andi", "అండి",
}
_STOP_WORDS = {"stop", "wait", "ఆపు", "ఆపండి", "చాలు", "ఉండండి", "వద్దు"}

CONTINUE_AFTER_SECONDS = 1.5
GREETING_CONTINUE_NOTE = (
    "The caller said to go ahead while the greeting was still playing. Continue once from where the "
    "greeting stopped. Do not repeat the greeting and do not ask that question again."
)
UNFINISHED_CONTINUE_NOTE = (
    "The caller started an answer and then stopped. Ask once, in a few words, for the rest of what "
    "they were saying. Do not repeat your previous question."
)

# The caller paused in the middle of an answer ("నా బిజినెస్."). Replying here makes the agent
# ask the same question again, then speak a second time when the rest of the sentence arrives.
_UNFINISHED_TAILS = (
    "బిజినెస్", "business", "వ్యాపారం", "కంపెనీ", "company", "షాప్", "shop",
    "చేస్తానండి", "చేస్తాను", "ఉన్నాను", "ఉన్నాము", "నాకు", "మాకు", "ఇంకా", "అయితే",
)
_COMPLETE_ANSWER = ("కావాలి", "కావాలండి", "క్రోర్", "క్రోర్స్", "కోటి", "కోట్లు", "లక్ష", "లక్షలు", "crore", "crores", "lakh", "lakhs", "store", "స్టోర్", "క్లాతింగ్", "clothing")

_ANDI_REPEAT = re.compile(r"(అండి)(?:[\s,।!?]+\1)+")
_ACK_ONLY = re.compile(
    r"^(?:ఆహా|ఓ|హా|సూపర్|సరే|ఓకే|okay|ok|అర్థమైంది|అర్థమైందండి|మంచిదండి|మంచిది|got it|sure)"
    r"(?:[\s,!.…]*"
    r"(?:అండి|andi|సరే|ఓకే|సూపర్|మంచిది|మంచిదండి|అర్థమైంది))*"
    r"[\s,!.…]*$",
    re.IGNORECASE,
)


def _caller_words(text: str) -> list[str]:
    return [w.strip(".,!?।\"'").lower() for w in (text or "").split() if w.strip(".,!?।\"'")]


def is_opening_continuer(text: str) -> bool:
    """True when the caller only said hello or "tell me", not an answer."""
    if is_greeting_question_or_stop(text):
        return False
    words = _caller_words(text)
    return bool(words) and len(words) <= 4 and all(w in _OPENING_CONTINUERS for w in words)


def is_greeting_question_or_stop(text: str) -> bool:
    """A question or a stop during the greeting is a real turn. It must not be treated as 'go ahead'."""
    raw = text or ""
    if "?" in raw or "？" in raw:
        return True
    return any(word in _STOP_WORDS for word in _caller_words(raw))


def greeting_turn_note(text: str, said_before_greeting_ended: bool) -> str | None:
    """One continuation after the greeting. None when this turn should be answered normally."""
    if not said_before_greeting_ended or not is_opening_continuer(text):
        return None
    return GREETING_CONTINUE_NOTE


async def ask_once_if_still_waiting(token: int, current_token, ask, delay: float = CONTINUE_AFTER_SECONDS) -> bool:
    """After the caller stops mid-answer, ask once for the rest unless they have already resumed."""
    await asyncio.sleep(delay)
    if current_token() != token:
        return False
    await ask()
    return True


def caller_turn_should_wait(text: str) -> bool:
    """True when this transcript is the start of an answer, not the answer."""
    raw = (text or "").strip()
    if not raw or any(ch.isdigit() for ch in raw):
        return False
    words = _caller_words(raw)
    if not words or len(words) > 6:
        return False
    folded = " ".join(words)
    if any(mark in folded for mark in _COMPLETE_ANSWER):
        return False
    return words[-1] in _UNFINISHED_TAILS or folded.endswith(" నా") or folded.endswith(" మా")


def is_acknowledgement_only(text: str) -> bool:
    """True for a reaction with no fact and no question ("ఆహా, సరే అండి.")."""
    raw = (text or "").strip()
    if not raw or "?" in raw or "అనుకుంట" in raw:
        return False
    return bool(_ACK_ONLY.match(raw))


def smooth_spoken_text(text: str) -> str:
    """One acknowledgement, and never "అండి అండి". The caller hears one continuous line."""
    raw = _ANDI_REPEAT.sub(r"\1", (text or "").strip())
    parts = [p.strip() for p in re.split(r"(?<=[.!?।])\s+", raw) if p.strip()]
    if len(parts) < 2:
        return raw
    kept: list[str] = []
    for part in parts:
        head, sep, tail = part.partition(",")
        if kept and is_acknowledgement_only(kept[-1]) and is_acknowledgement_only(head):
            if sep and tail.strip():
                kept.append(tail.strip())
            continue
        kept.append(part)
    return " ".join(kept).strip()


def opening_note(intro: str, recorded: bool) -> str:
    """Added to the system prompt of an outbound call that opens by asking for the lead: what to say once the
    caller confirms. It stays for the whole call (an instruction to generate_reply lasts one reply)."""
    notice = " Then say that this call is recorded for quality." if recorded else ""
    return (
        "\n\nCALL OPENING (this call): you opened by asking whether you are speaking with the lead. When the caller "
        f"confirms, introduce yourself in the caller's language in two short spoken sentences, with this content: "
        f"\"{intro}\"{notice} If they say it is a "
        "wrong number, apologise briefly and end the call. If they ask who is calling, introduce yourself and ask "
        "again for the lead."
    )
