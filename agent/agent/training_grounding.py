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
# A caller question about our price stores nothing. An answer to our turnover or
# amount question stores the figure even when the caller does not repeat those words.
_PRICE_QUESTION = re.compile(r"[?？]|రూపాయలేనా|(?:ఏనా|అవునా|ఉందా)\s*$")
_OWN_FIGURE = re.compile(r"టర్నోవర్|turnover|కావాలి|కావాలండి|\bneed\b", re.IGNORECASE)
_ASKS_FOR_FIGURE = re.compile(
    r"టర్నోవర్|turnover|అవసరం|funding|ఫండింగ్|కావాలి",
    re.IGNORECASE,
)
# Our fee, price, or charge. "మా" is not required.
_OUR_CHARGE = re.compile(r"ఫీజు|ధర|ఛార్జ్|\b(?:fee|pric(?:e|ing)|charge|cost)\b", re.IGNORECASE)
# A caller's turnover never authorizes an interest rate, EMI, or percentage.
_RATE_CLAIM = re.compile(r"వడ్డీ|వడ్డి|interest|\bemi\b|ఈఎంఐ|ఇఎంఐ", re.IGNORECASE)
_UNIT_CANON = {
    "crore": "crore", "crores": "crore", "కోటి": "crore", "కోట్లు": "crore",
    "lakh": "lakh", "lakhs": "lakh", "లక్ష": "lakh", "లక్షలు": "lakh",
    "వేలు": "thousand", "వేల": "thousand",
    "rupee": "rupee", "rupees": "rupee", "రూపాయి": "rupee", "రూపాయలు": "rupee", "రూపాయలే": "rupee",
    "percent": "percent", "%": "percent",
}
_AMOUNT_RE = re.compile(
    r"(?:₹|rs\.?|inr)\s*(?P<prefixed>\d[\d,]*(?:\.\d+)?)"
    r"|(?P<number>\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<unit>lakhs?|crores?|percent|rupees?|%|లక్షలు|లక్ష|కోట్లు|కోటి|వేలు|వేల|రూపాయలే|రూపాయలు|రూపాయి)",
    re.IGNORECASE,
)
_MONEY_UNIT_WORD = re.compile(
    r"లక్ష|కోటి|వేలు|రూపాయ|\b(?:lakhs?|crores?|thousand|rupees?)\b", re.IGNORECASE
)
_EN_NUMBER_WORDS = (
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
    "eighteen", "nineteen", "twenty", "thirty", "forty", "fifty", "sixty", "seventy",
    "eighty", "ninety", "hundred", "thousand",
)
_TE_NUMBER_WORDS = (
    "పదకొండు", "పన్నెండు", "పదమూడు", "పద్నాలుగు", "పదిహేను", "పదహారు", "పదిహేడు",
    "పద్దెనిమిది", "పందొమ్మిది", "ఇరవై", "ముప్పై", "నలభై", "యాభై", "అరవై", "డెబ్భై",
    "ఎనభై", "తొంభై", "ఎనిమిది", "తొమ్మిది", "నాలుగు", "మూడు", "రెండు", "ఒకటి", "ఒక్క",
    "ఐదు", "ఆరు", "ఏడు", "పది", "వందల", "వంద", "వేలు", "వేల", "వెయ్యి", "లక్షలు", "లక్ష",
    "కోట్లు", "కోటి",
)
_CLOCK_RE = re.compile(r"\b\d{1,2}:\d{2}\b|\b\d{1,2}\s*(?:am|pm)\b", re.IGNORECASE)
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
    unknown = unknown_line(concept, language=language)
    cleaned_chosen = []
    for block in chosen:
        if _STOCK_STIFF_UNKNOWN_RE.search(block):
            block = _UNKNOWN_RE.sub(f"Unknown Question Response Strategy: {unknown}", block)
        cleaned_chosen.append(block)
    if unknown not in "\n".join(cleaned_chosen):
        cleaned_chosen.append(f"Unknown Question Response Strategy:\n{unknown}")
    return "\n\n".join(cleaned_chosen)


def is_price_question(text: str) -> bool:
    """The caller is asking what we charge. That amount is not their business figure."""
    return bool(_PRICE_QUESTION.search(text or ""))


def agent_asked_for_business_figure(text: str) -> bool:
    """The agent asked for turnover or how much the caller needs, not for our price."""
    raw = text or ""
    if _OUR_CHARGE.search(raw):
        return False
    return bool(_ASKS_FOR_FIGURE.search(raw))


def business_figures_from_caller(text: str, agent_asked: str = "") -> set[str]:
    """Amounts the caller states as turnover or a requirement. Questions about price store nothing.

    A bare answer such as "clothing store, 20 crores" counts when it follows the agent's
    question about turnover or the amount they need.
    """
    raw = text or ""
    if is_price_question(raw):
        return set()
    amounts = _money_numbers(raw)
    if not amounts:
        return set()
    if _OWN_FIGURE.search(raw) or agent_asked_for_business_figure(agent_asked):
        return amounts
    return set()


def number_words_in(text: str) -> list[str]:
    """Telugu and English number words actually written in the text. Not a number parser."""
    raw = text or ""
    lower = raw.lower()
    found: list[str] = []
    for word in _EN_NUMBER_WORDS:
        if re.search(rf"\b{word}\b", lower):
            found.append(word)
    for word in _TE_NUMBER_WORDS:
        if word in raw:
            found.append(word)
    return found


def _figure_key(number: str, unit: str) -> str:
    """'20' + 'crores' and '20' + 'కోట్లు' are the same stored figure."""
    canon = _UNIT_CANON.get(unit.lower(), unit.lower())
    return f"{number.replace(',', '')} {canon}"


def _money_numbers(text: str) -> set[str]:
    """Money mentions as 'number unit', so 20 crores is not the same figure as 20 lakhs."""
    stripped = _CLOCK_RE.sub(" ", text or "")
    found: set[str] = set()
    for match in _AMOUNT_RE.finditer(stripped):
        number = match.group("prefixed") or match.group("number") or ""
        unit = match.group("unit") or "rupee"
        if number:
            found.add(_figure_key(number, unit))
    return found


def _is_rate_or_percent(text: str) -> bool:
    if _RATE_CLAIM.search(text or ""):
        return True
    return any(figure.endswith(" percent") for figure in _money_numbers(text))


def ground_reply(
    reply: str,
    concept: str,
    language: Optional[str] = None,
    business_figures: Optional[set[str]] = None,
    caller_text: str = "",
    agent_asked: str = "",
) -> tuple[str, bool]:
    """Return the reply, or the unknown line when it states money the Training Room does not contain.

    `business_figures` are 'number unit' amounts stored earlier in this call, such as '20 crore'.
    A repeat is allowed only when both the number and the unit match. A stored figure never
    authorizes our fee, price, charge, interest rate, EMI, or a percentage. Any other amount
    has to be written in the facts. A fee or price sentence that spells a number in Telugu or
    English is replaced unless that same word is in the facts.
    """
    facts = extract_facts(concept)
    spoken = (reply or "").strip()
    if not spoken:
        return spoken, False
    stored = set(business_figures) if business_figures is not None else business_figures_from_caller(
        caller_text, agent_asked
    )
    replacement = unknown_line(facts, language=language)
    if not facts:
        unsupported_amount = _money_numbers(spoken) - stored
        spelled_amount = bool(number_words_in(spoken) and _MONEY_UNIT_WORD.search(spoken))
        if _OUR_CHARGE.search(spoken) or _is_rate_or_percent(spoken) or unsupported_amount or spelled_amount:
            return replacement, True
        return spoken, False
    # Interest, EMI, and percentages are never proved by the caller's turnover or requirement.
    if _is_rate_or_percent(spoken):
        invented = _money_numbers(spoken) - _money_numbers(facts)
        if invented:
            logger.info(
                "[Training] rate or percentage %s is not in this project's Training Room",
                ",".join(sorted(invented)),
            )
            return replacement, True
        return spoken, False
    if _OUR_CHARGE.search(spoken):
        missing_words = [
            word for word in number_words_in(spoken)
            if word.lower() not in facts.lower() and word not in facts
        ]
        invented = _money_numbers(spoken) - _money_numbers(facts)
        if missing_words or invented:
            logger.info(
                "[Training] price sentence is not in this project's Training Room (words=%s amounts=%s)",
                ",".join(missing_words),
                ",".join(sorted(invented)),
            )
            return replacement, True
        return spoken, False
    invented = _money_numbers(spoken) - _money_numbers(facts)
    if not invented or invented <= stored:
        return spoken, False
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
    business_figures: Optional[set[str]] = None,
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
                safe, blocked = ground_reply(
                    sentence, facts, language=language, business_figures=business_figures
                )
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
        safe, blocked = ground_reply(buf, facts, language=language, business_figures=business_figures)
        yield safe, blocked
