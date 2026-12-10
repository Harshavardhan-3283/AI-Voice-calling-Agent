"""Ground a spoken reply in one project's Training Room text.

The call already carries that project's concept. This module picks the sections
that match the caller's question and replaces a reply that states a price,
discount, or money amount the concept does not contain.
"""
from __future__ import annotations

import logging
import re
from typing import AsyncGenerator, AsyncIterable, Optional

logger = logging.getLogger("voice_agent.training")

_FACTS_RE = re.compile(r"<<<FACTS\s*(.*?)\s*FACTS>>>", re.DOTALL)
_UNKNOWN_RE = re.compile(r"Unknown Question Response Strategy:\s*(.+)", re.IGNORECASE)
_SECTION_RE = re.compile(r"^(?:#{1,3}\s+.+|[A-Z][A-Z0-9 &/'\-]{3,}:?)\s*$", re.MULTILINE)
_PRICE_RE = re.compile(
    r"(?:₹|rs\.?|rupees?|inr)\s*\d[\d,]*(?:\.\d+)?"
    r"|\d[\d,]*(?:\.\d+)?\s*(?:lakh|lakhs|crore|crores|%|percent)\b",
    re.IGNORECASE,
)
_CLOCK_RE = re.compile(r"\b\d{1,2}:\d{2}\b|\b\d{1,2}\s*(?:am|pm)\b", re.IGNORECASE)
_NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
_SENTENCE_END_RE = re.compile(r"[.?!।\n]")

DEFAULT_UNKNOWN = "Our team will share the exact detail. I will not guess."

DEFAULT_UNKNOWN_BY_LANG: dict[str, str] = {
    "en": DEFAULT_UNKNOWN,
    "te": "సరైన వివరాలు మా టీమ్ మీకు షేర్ చేస్తారు. నేను ఊహించి చెప్పలేను.",
    "hi": "सही जानकारी हमारी टीम आपसे साझा करेगी। मैं अंदाज़े से नहीं बता सकता।",
    "ta": "சரியான விவரங்களை எங்கள் குழு உங்களுடன் பகிர்ந்து கொள்ளும். நான் யூகித்து சொல்ல மாட்டேன்.",
    "kn": "ಸರಿಯಾದ ವಿವರಗಳನ್ನು ನಮ್ಮ ತಂಡವು ನಿಮ್ಮೊಂದಿಗೆ ಹಂಚಿಕೊಳ್ಳುತ್ತದೆ. ನಾನು ಊಹಿಸಿ ಹೇಳುವುದಿಲ್ಲ.",
    "mr": "अचूक माहिती आमची टीम तुमच्याशी शेअर करेल. मी अंदाजाने सांगणार नाही.",
    "bn": "সঠিক তথ্য আমাদের টিম আপনার সাথে শেয়ার করবে। আমি অনুমান করে বলব না।",
    "gu": "ચોક્કસ માહિતી અમારી ટીમ તમારી સાથે શેર કરશે. હું અંદાજથી નહીં કહું.",
    "ml": "കൃത്യമായ വിവരങ്ങൾ ഞങ്ങളുടെ ടീം നിങ്ങളുമായി പങ്കിടും. ഞാൻ ഊഹിച്ച് പറയുകയില്ല.",
    "pa": "ਸਹੀ ਜਾਣਕਾਰੀ ਸਾਡੀ ਟੀਮ ਤੁਹਾਡੇ ਨਾਲ ਸਾਂਝੀ ਕਰੇਗੀ। ਮੈਂ ਅੰਦਾਜ਼ੇ ਨਾਲ ਨਹੀਂ ਦੱਸਾਂਗਾ।",
    "or": "ସଠିକ୍ ତଥ୍ୟ ଆମ ଟିମ୍ ଆପଣଙ୍କ ସହ ସେୟାର କରିବେ। ମୁଁ ଅନୁମାନ କରି କହିବି ନାହିଁ।",
}


def extract_facts(prompt_or_concept: str) -> str:
    text = prompt_or_concept or ""
    match = _FACTS_RE.search(text)
    return (match.group(1) if match else text).strip()


def extract_prompt_facts(prompt: str) -> str:
    """Extract <<<FACTS ... FACTS>>> only when tagged; returns '' for untagged prompts."""
    match = _FACTS_RE.search(prompt or "")
    return match.group(1).strip() if match else ""


def _lang_prefix(language: Optional[str]) -> str:
    return (language or "").strip().lower().split("-")[0].split("_")[0]


_STOCK_STIFF_UNKNOWN_RE = re.compile(
    r"senior\s+specialist\s+shares\s+the\s+exact\s+verified\s+information",
    re.IGNORECASE,
)


def unknown_line(concept: str, language: Optional[str] = None) -> str:
    match = _UNKNOWN_RE.search(concept or "")
    line = match.group(1).strip() if match else ""
    prefix = _lang_prefix(language)
    is_stiff_stock = bool(line and _STOCK_STIFF_UNKNOWN_RE.search(line))
    if prefix and prefix != "en":
        localized = DEFAULT_UNKNOWN_BY_LANG.get(prefix)
        if not line or is_stiff_stock:
            return localized or DEFAULT_UNKNOWN
        # If the concept only provided an English fallback line during a non-English call,
        # prefer the localized fallback so the call doesn't switch mid-reply to English.
        if line.isascii() and localized:
            return localized
        return line
    if is_stiff_stock:
        return DEFAULT_UNKNOWN
    return line or DEFAULT_UNKNOWN


def sections(concept: str) -> list[tuple[str, str]]:
    text = extract_facts(concept)
    if not text:
        return []
    found: list[tuple[str, str]] = []
    indexes = [(m.start(), m.group(0).strip()) for m in _SECTION_RE.finditer(text)]
    if not indexes:
        return [("Training Room", text)]
    for i, (start, title) in enumerate(indexes):
        end = indexes[i + 1][0] if i + 1 < len(indexes) else len(text)
        body = text[start:end].strip()
        if body:
            found.append((title, body))
    return found


def retrieve(concept: str, question: str, limit: int = 4, language: Optional[str] = None) -> str:
    """Sections of this project's concept that share words with the question."""
    parts = sections(concept)
    if not parts:
        return ""
    words = {w for w in re.findall(r"[^\W\d_]{3,}", (question or "").lower(), re.UNICODE)}
    ranked = []
    for title, body in parts:
        hay = f"{title}\n{body}".lower()
        score = sum(1 for word in words if word in hay)
        if "unknown question" in title.lower():
            score += 2
        ranked.append((score, title, body))
    ranked.sort(key=lambda item: item[0], reverse=True)
    chosen = [body for score, _title, body in ranked if score > 0][:limit]
    if not chosen:
        chosen = [body for _score, _title, body in ranked[:2]]
    unknown = unknown_line(concept, language=language)
    cleaned_chosen = []
    for block in chosen:
        if _STOCK_STIFF_UNKNOWN_RE.search(block):
            block = _UNKNOWN_RE.sub(f"Unknown Question Response Strategy: {unknown}", block)
        cleaned_chosen.append(block)
    if unknown not in "\n".join(cleaned_chosen):
        cleaned_chosen.append(f"Unknown Question Response Strategy:\n{unknown}")
    return "\n\n".join(cleaned_chosen)


def _money_numbers(text: str) -> set[str]:
    stripped = _CLOCK_RE.sub(" ", text or "")
    found: set[str] = set()
    for match in _PRICE_RE.finditer(stripped):
        for number in _NUMBER_RE.findall(match.group(0)):
            found.add(number.replace(",", ""))
    return found


def ground_reply(reply: str, concept: str, language: Optional[str] = None) -> tuple[str, bool]:
    """Return the reply, or the unknown-question line when it states money not in the concept."""
    facts = extract_facts(concept)
    spoken = (reply or "").strip()
    if not facts or not spoken:
        return spoken, False
    invented = _money_numbers(spoken) - _money_numbers(facts)
    if not invented:
        return spoken, False
    replacement = unknown_line(facts, language=language)
    logger.info(
        "[Training] unsupported amount %s is not in this project's Training Room",
        ",".join(sorted(invented)),
    )
    return replacement, True


async def stream_grounded_text(
    first_chunk: str,
    rest: AsyncIterable[str],
    facts: str,
    language: Optional[str] = None,
) -> AsyncGenerator[tuple[str, bool], None]:
    """Stream LLM text sentence-by-sentence, grounding each sentence without draining the full reply."""
    buf = first_chunk or ""

    async def _flush_completed_sentences() -> AsyncGenerator[tuple[str, bool], None]:
        nonlocal buf
        while True:
            match = _SENTENCE_END_RE.search(buf)
            if not match:
                break
            end_idx = match.end()
            sentence = buf[:end_idx]
            buf = buf[end_idx:]
            if sentence.strip():
                safe, blocked = ground_reply(sentence, facts, language=language)
                yield safe, blocked
                if blocked:
                    buf = ""
                    return

    async for item, blocked in _flush_completed_sentences():
        yield item, blocked
        if blocked:
            return

    async for chunk in rest:
        if not chunk:
            continue
        buf += chunk
        async for item, blocked in _flush_completed_sentences():
            yield item, blocked
            if blocked:
                return

    if buf.strip():
        safe, blocked = ground_reply(buf, facts, language=language)
        yield safe, blocked
