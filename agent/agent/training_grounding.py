"""Ground a spoken reply in one project's Training Room text.

The call carries that project's Training Room concept and structured TrainingSpec.
This module retrieves the matching sections (supporting cross-lingual queries)
and checks spoken replies before TTS playback for hallucinated amounts,
contact info, demo-brand leaks, or Never-Say violations.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import AsyncGenerator, AsyncIterable, Optional, Union

try:
    from agent.normalizer import english_amounts_to_digits, number_to_telugu
    from agent.training_spec import (
        _EMAIL_RE,
        _PHONE_RE,
        _URL_RE,
        TrainingSpec,
        _extract_block,
        parse_training_spec,
    )
except ImportError:
    from normalizer import english_amounts_to_digits, number_to_telugu
    from training_spec import (
        _EMAIL_RE,
        _PHONE_RE,
        _URL_RE,
        TrainingSpec,
        _extract_block,
        parse_training_spec,
    )

logger = logging.getLogger("voice_agent.training")

_FACTS_RE = re.compile(r"<<<FACTS\s*(.*?)\s*FACTS>>>", re.DOTALL)
_UNKNOWN_HEADER_RE = re.compile(r"Unknown Question Response Strategy:", re.IGNORECASE)
_SECTION_RE = re.compile(
    r"^(?:"
    r"#{1,3}\s+.+"
    r"|[A-Z][A-Z0-9 &/'\-]{3,}:?"
    r"|(?:Company Name|Project Name|Business Name|Industry|About|Address\s*/\s*Locations|"
    r"Working Hours|Offerings Type|AI Agent Name|Role|Welcome Greeting|Primary Calling Objective|"
    r"Key Questions AI Must Ask|Information to Collect|Rules to Follow|"
    r"Things AI Must NEVER Say or Do|Unknown Question Response Strategy|Objection Handling Strategy|"
    r"Opening Protocol|Conversation Stages|Closing Protocol|Call Actions|Reference Links|Knowledge Notes)"
    r"\s*:"
    r")\s*$",
    re.MULTILINE,
)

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
    "crore": "crore", "crores": "crore", "cr": "crore", "కోటి": "crore", "కోట్లు": "crore",
    "lakh": "lakh", "lakhs": "lakh", "lac": "lakh", "lacs": "lakh", "l": "lakh", "లక్ష": "lakh", "లక్షలు": "lakh",
    "k": "thousand", "thousand": "thousand", "వేలు": "thousand", "వేల": "thousand",
    "rupee": "rupee", "rupees": "rupee", "rs": "rupee", "inr": "rupee",
    "రూపాయి": "rupee", "రూపాయలు": "rupee", "రూపాయలే": "rupee",
    "percent": "percent", "%": "percent",
}
_AMOUNT_RE = re.compile(
    r"(?:₹|rs\.?|inr)\s*(?P<prefixed>\d[\d,]*(?:\.\d+)?)\s*(?P<pref_unit>(?:k|l|cr)(?![a-z])|lakhs?|crores?|thousand)?"
    r"|(?P<range_a>\d[\d,]*(?:\.\d+)?)\s*[-–]\s*(?P<range_b>\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<range_unit>lakhs?|crores?|lacs?|percent|rupees?|%|(?:cr|l|k)(?![a-z])|లక్షలు|లక్ష|కోట్లు|కోటి|వేలు|వేల|రూపాయలే|రూపాయలు|రూపాయి)"
    r"|(?P<number>\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<unit>lakhs?|crores?|lacs?|percent|rupees?|%|(?:cr|l|k)(?![a-z])|లక్షలు|లక్ష|కోట్లు|కోటి|వేలు|వేల|రూపాయలే|రూపాయలు|రూపాయి)",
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

_DISCOUNT_CLAIM_RE = re.compile(
    r"\b(?:\d{1,3}\s*%\s*(?:off|discount|cashback|waiver)|"
    r"discount|cashback|waiver|complimentary|free\s+(?:trial|setup|domain|hosting|consultation|maintenance))\b|"
    r"డిస్కౌంట్|తగ్గింపు|ఉచిత|छूट|मुफ़्त",
    re.IGNORECASE,
)
_GUARANTEE_CLAIM_RE = re.compile(
    r"\b(?:100%\s*(?:guarantee|assured|refund)|money[\-\s]*back|"
    r"guaranteed\s+(?:return|approval|roi|placement|delivery|profit)|"
    r"lifetime\s+warranty|no[\-\s]*risk\s+guarantee)\b|"
    r"గ్యారెంటీ|ఖచ్చితమైన\s+లాభం|गारंटी",
    re.IGNORECASE,
)
_EMI_CLAIM_RE = re.compile(
    r"\b(?:no[\-\s]*cost\s+emi|easy\s+emi|monthly\s+installments?|installments?|per\s+month\s+emi|"
    r"emi\s+(?:starts?|available|option|facility|plan)|monthly\s+emi)\b|\bemi\b|ఈఎంఐ|ईएमआई",
    re.IGNORECASE,
)
_OTHER_ONE_RE = re.compile(
    r"\b(?:other\s+one|second\s+one|another\s+one|the\s+other)\b|రెండోది|వేరేది|दूसरा\s+वाला",
    re.IGNORECASE,
)

# Cross-lingual intent concept groups so e.g. a Telugu question matches English Training Room headers
_CROSS_LINGUAL_GROUPS: tuple[tuple[str, ...], ...] = (
    (
        "price", "pricing", "fee", "fees", "cost", "rate", "charges", "amount", "rs", "inr",
        "ధర", "ధరలు", "ఫీజు", "రేట్", "రేటు", "ఖర్చు", "రూపాయలు", "लगता", "फीस", "कीमत", "दाम",
        "ಬೆಲೆ", "ಶುಲ್ಕ", "விலை", "கட்டணம்",
    ),
    (
        "address", "location", "where", "branch", "office", "directions", "map",
        "అడ్రస్", "లొకేషన్", "ఎక్కడ", "బ్రాంచ్", "ఆఫీస్", "చిరునామా", "पता", "लोकेशन", "कहाँ",
        "ವಿಳಾಸ", "ಎಲ್ಲಿ", "முகவரி", "எங்கே",
    ),
    (
        "timing", "timings", "hours", "open", "close", "schedule", "days", "when",
        "టైమింగ్", "సమయం", "సమయాలు", "రోజులు", "ఎప్పుడు", "తెరిచి", "समय", "कब", "खुला",
        "ಸಮಯ", "ಯಾವಾಗ", "நேரம்", "எப்போது",
    ),
    (
        "offering", "offerings", "service", "services", "product", "products", "course", "courses",
        "plan", "plans", "package", "packages", "features", "treatment", "loan",
        "సేవ", "సేవలు", "ప్యాకేజీ", "కోర్సు", "కోర్సులు", "వివరాలు", "ఫీచర్లు",
        "सेवा", "कोर्स", "प्लान", "पैकेज", "ಸೇವೆಗಳು", "சேவைகள்",
    ),
    (
        "discount", "offer", "offers", "benefit", "benefits", "policy", "terms", "refund", "warranty",
        "ఆఫర్", "ఆఫర్లు", "డిస్కౌంట్", "రాయితీ", "లాభాలు", "నిబంధనలు", "షరతులు", "రిఫండ్",
        "ऑफर", "छूट", "नियम", "शर्तें", "ರಿಯಾಯಿತಿ", "தள்ளுபடி",
    ),
    (
        "contact", "phone", "number", "email", "website", "link", "brochure", "whatsapp",
        "ఫోన్", "నంబర్", "ఈమెయిల్", "వెబ్‌సైట్", "వెబ్సైట్", "లింక్", "బ్రోచర్",
        "फ़ोन", "नंबर", "वेबसाइट", "लिंक", "ब्रोशर",
    ),
)

_ALWAYS_INCLUDE_KEYWORDS = (
    "business knowledge",
    "company name",
    "project name",
    "address",
    "working hours",
    "rules to follow",
    "never say",
    "unknown question",
)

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


def _extract_unknown_strategy_block(concept: str) -> str:
    """Extract only lines inside `Unknown Question Response Strategy:` without bleeding into next headers."""
    return _extract_block(extract_facts(concept), "Unknown Question Response Strategy")


def unknown_line(
    concept: str,
    language: Optional[str] = None,
    *,
    localized_override: Optional[str] = None,
) -> str:
    if localized_override and localized_override.strip():
        return localized_override.strip()
    raw_block = _extract_unknown_strategy_block(concept)
    line = " ".join(part.strip() for part in raw_block.splitlines() if part.strip())
    prefix = _lang_prefix(language)
    is_stiff_stock = bool(line and _STOCK_STIFF_UNKNOWN_RE.search(line))
    if prefix and prefix != "en":
        localized = DEFAULT_UNKNOWN_BY_LANG.get(prefix)
        if not line or is_stiff_stock:
            return localized or DEFAULT_UNKNOWN
        # Keep non-ASCII native-script custom strategies verbatim; if the configured strategy is
        # English-only and no session pre-translation was provided, speak in the call's language.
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
    # Split on markdown headings, ALL-CAPS headings, and Training Room Title-Case headers.
    # Group adjacent key:value identity lines at the top into one section when needed.
    indexes: list[tuple[int, str]] = []
    for m in _SECTION_RE.finditer(text):
        title = m.group(0).strip()
        if title:
            indexes.append((m.start(), title))
    # Also match `Heading:\nbody` when body is on the same or following lines for key Training Room headers
    key_block_re = re.compile(
        r"^(?:Key Offerings & Pricing|Frequently Asked Questions|Rules to Follow|"
        r"Things AI Must NEVER Say or Do|Unknown Question Response Strategy|Objection Handling Strategy|"
        r"Opening Protocol|Conversation Stages|Closing Protocol|Reference Links|Knowledge Notes|"
        r"Benefits to Customers|Terms & Conditions|Key Questions AI Must Ask)\s*:",
        re.IGNORECASE | re.MULTILINE,
    )
    seen_starts = {pos for pos, _ in indexes}
    for m in key_block_re.finditer(text):
        if m.start() not in seen_starts:
            indexes.append((m.start(), m.group(0).strip()))
            seen_starts.add(m.start())
    indexes.sort(key=lambda item: item[0])

    if not indexes:
        return [("Training Room", text)]
    if indexes[0][0] > 0:
        preamble = text[: indexes[0][0]].strip()
        if preamble:
            found.append(("BUSINESS IDENTITY", preamble))
    for i, (start, title) in enumerate(indexes):
        end = indexes[i + 1][0] if i + 1 < len(indexes) else len(text)
        body = text[start:end].strip()
        if body:
            found.append((title, body))
    return found


def _expanded_query_terms(question: str) -> set[str]:
    q_low = (question or "").lower()
    words = {w for w in re.findall(r"[^\W\d_]{2,}", q_low, re.UNICODE)}
    expanded = set(words)
    for group in _CROSS_LINGUAL_GROUPS:
        if any((term in q_low) for term in group):
            expanded.update(group)
    return expanded


def retrieve(
    concept: str,
    question: str,
    limit: int = 4,
    language: Optional[str] = None,
    *,
    localized_unknown: Optional[str] = None,
) -> str:
    """Select the sections of this project's concept relevant to the caller's question."""
    text = extract_facts(concept)
    if not text:
        return ""
    parts = sections(text)
    if not parts:
        return ""

    unknown = unknown_line(text, language=language, localized_override=localized_unknown)
    terms = _expanded_query_terms(question)

    # Small concepts fit cleanly in full without risking keyword truncation.
    if len(text) <= 4500:
        out_blocks = []
        for _title, body in parts:
            if _STOCK_STIFF_UNKNOWN_RE.search(body):
                body = f"Unknown Question Response Strategy:\n{unknown}"
            out_blocks.append(body)
        joined = "\n\n".join(out_blocks)
        if unknown not in joined:
            joined = f"{joined}\n\nUnknown Question Response Strategy:\n{unknown}"
        return joined

    always_blocks: list[str] = []
    optional_ranked: list[tuple[int, int, str]] = []
    for idx, (title, body) in enumerate(parts):
        title_low = title.lower()
        hay = f"{title}\n{body}".lower()
        is_mandatory = any(k in title_low for k in _ALWAYS_INCLUDE_KEYWORDS) or idx == 0
        if is_mandatory:
            if _STOCK_STIFF_UNKNOWN_RE.search(body):
                body = f"Unknown Question Response Strategy:\n{unknown}"
            always_blocks.append(body)
        else:
            score = sum(1 for term in terms if term in hay)
            optional_ranked.append((score, -idx, body))

    optional_ranked.sort(reverse=True)
    chosen_optional = [body for score, _neg_idx, body in optional_ranked if score > 0][:limit]
    if not chosen_optional and optional_ranked:
        chosen_optional = [body for _score, _neg_idx, body in optional_ranked[:2]]

    combined = always_blocks + chosen_optional
    joined = "\n\n".join(combined)
    if unknown not in joined:
        combined.append(f"Unknown Question Response Strategy:\n{unknown}")
        joined = "\n\n".join(combined)
    return joined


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
    """Amounts the caller states as turnover or a requirement. Questions about price store nothing."""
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
    """Telugu and English number words actually written in the text."""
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


_TELUGU_VALUES = {number_to_telugu(i): str(i) for i in range(1, 100)}
_TELUGU_VALUES.update({"ఒక": "1", "తొంబై": "90", "డెబ్భై": "70"})
_COUNT = "|".join(sorted(_TELUGU_VALUES, key=len, reverse=True))
_SPOKEN_COUNT = re.compile(
    rf"(?<![\u0c00-\u0c7f])({_COUNT})(?=\s+(?:లక్ష|కోట[ి్ల]|వేల))"
)
_COMPOUND = re.compile(r"(?<![\d.])(\d+)\s+(?:కోటి|crores?)\s+(\d{1,2})\s+(?:లక్ష(?:లు|ల)?|lakhs?)", re.I)


def _numeric_money(text: str) -> str:
    """Compare Telugu speech and written amounts without changing the audio text."""
    text = re.sub(r"క్రోర్(?:స్|లు)?", "crore", text)
    text = re.sub(r"(?<=\d)\s*(?:లాక్స్|లాఖ్స్|లాక్సు|లాక్స)(?![\u0c00-\u0c7f])", " lakh", text)
    if re.search(r"\b(?:lakhs?|crores?)\b", text, re.I):
        text = english_amounts_to_digits(text)
    text = _SPOKEN_COUNT.sub(lambda m: _TELUGU_VALUES[m[1]], text)
    text = re.sub(r"(?<!\d )(?<![\d\u0c00-\u0c7f])కోటి(?=\s+\d+\s+లక్ష)", "1 కోటి", text)
    text = _COMPOUND.sub(lambda m: f"{m[1]}.{m[2].zfill(2)} crore", text)
    return re.sub(r"(\d)\s*కోట్ల(?:ు)?", r"\1 crore", text)


def _figure_key(number: str, unit: str) -> str:
    """'20' + 'crores' and '20' + 'కోట్లు' are the same stored figure."""
    canon = _UNIT_CANON.get(unit.lower(), unit.lower())
    if canon == "crore" and "." in number:
        number = number.rstrip("0").rstrip(".")
    return f"{number.replace(',', '')} {canon}"


def _money_numbers(text: str) -> set[str]:
    """Money mentions as 'number unit', supporting ranges and 50k/1.5L/2Cr shorthand."""
    stripped = _CLOCK_RE.sub(" ", _numeric_money(text or ""))
    stripped = re.sub(
        r"(?i)((?:₹|rs\.?|inr)\s*)(\d{1,3}(?:\.\d{3})+)(?!\d)",
        lambda m: m.group(1) + m.group(2).replace(".", ""),
        stripped,
    )
    stripped = re.sub(r"(?<!\d)(\d{1,3}(?:\.000)+)(?!\d)", lambda m: m.group(1).replace(".", ""), stripped)
    found: set[str] = set()
    for match in _AMOUNT_RE.finditer(stripped):
        if match.group("prefixed"):
            unit = match.group("pref_unit") or "rupee"
            found.add(_figure_key(match.group("prefixed"), unit))
        elif match.group("range_a") and match.group("range_b"):
            unit = match.group("range_unit") or "rupee"
            found.add(_figure_key(match.group("range_a"), unit))
            found.add(_figure_key(match.group("range_b"), unit))
        elif match.group("number"):
            unit = match.group("unit") or "rupee"
            found.add(_figure_key(match.group("number"), unit))
    return found


def _is_rate_or_percent(text: str) -> bool:
    if _RATE_CLAIM.search(text or ""):
        return True
    return any(figure.endswith(" percent") for figure in _money_numbers(text))


def _ungrounded_contact_or_url(spoken: str, spec: TrainingSpec, caller_text: str) -> Optional[str]:
    caller_low = (caller_text or "").lower()
    caller_digits = {re.sub(r"\D", "", m.group(0))[-10:] for m in _PHONE_RE.finditer(caller_text or "")}

    for em in _EMAIL_RE.finditer(spoken):
        addr = em.group(0).lower()
        if addr not in spec.allowed_emails and addr not in caller_low:
            return f"email:{addr}"

    for url in _URL_RE.finditer(spoken):
        u = url.group(0).lower().rstrip(".,;)")
        if not any(u in allowed or allowed in u for allowed in spec.allowed_urls) and u not in caller_low:
            return f"url:{u}"

    stripped = _CLOCK_RE.sub(" ", spoken)
    for ph in _PHONE_RE.finditer(stripped):
        digits = re.sub(r"\D", "", ph.group(0))
        if len(digits) < 7:
            continue
        tail = digits[-10:]
        if (
            tail not in spec.allowed_phones
            and not any(tail in ap or ap in tail for ap in spec.allowed_phones)
            and tail not in caller_digits
        ):
            return f"phone:***{(tail[-4:] if len(tail) >= 4 else '****')}"

    return None


def _violates_demo_or_never_say(spoken: str, spec: TrainingSpec) -> Optional[str]:
    low = (spoken or "").lower()
    for term in spec.forbidden_demo_terms:
        if term.lower() in low:
            return f"demo_leak:{term}"
    for term in spec.forbidden_never_say_terms:
        if term in low:
            return f"never_say:{term}"
    return None


@dataclass
class ClaimValidationResult:
    approved: bool
    spoken: str
    blocked: bool
    reasons: list[str] = field(default_factory=list)


def training_facts(spec: TrainingSpec) -> str:
    """Build combined searchable authorized text from raw_facts + structured TrainingSpec fields."""
    parts = []
    if spec.company_name:
        parts.append(spec.company_name)
    if spec.project_name:
        parts.append(spec.project_name)
    if spec.description:
        parts.append(spec.description)
    if spec.address_locations:
        parts.append(spec.address_locations)
    if spec.working_hours:
        parts.append(spec.working_hours)
    if spec.benefits:
        parts.append(spec.benefits)
    if spec.terms_conditions:
        parts.append(spec.terms_conditions)
    for off in spec.offerings:
        parts.append(off.searchable_text())
    for faq in spec.faqs:
        parts.append(f"{faq.question} {faq.answer}")
    raw = spec.raw_facts or ""
    # Compiled prompts often already contain the structured entries. Avoid
    # repeating them while keeping structured-only projects searchable.
    if raw:
        return "\n".join([raw, *(p for p in parts if p and p not in raw)]).strip()
    return "\n".join(p for p in parts if p).strip()


_PRONOUN_REF_RE = re.compile(
    r"\b(?:it|that|this|its|their|they|one|package|plan|service)\b|దీని|దాని|ఇది|అది|इसकी|उसकी",
    re.IGNORECASE,
)


def _match_offerings_in_text(text: str, spec: TrainingSpec) -> list[tuple[str, set[str]]]:
    """Identify offerings referenced in text via exact name, paraphrased stems, or unique feature keywords."""
    clean_low = (text or "").lower()
    if not clean_low or not spec.offerings:
        return []

    items: list[tuple[str, set[str], set[str]]] = []
    for off in spec.offerings:
        figs = _money_numbers(f"{off.price} {off.description}")
        if figs:
            items.append((off.name.strip().lower(), figs, off.match_tokens()))

    # Count token uniqueness across offerings so shared words like 'system' don't trigger ambiguity
    token_freq: dict[str, int] = {}
    for _, _, toks in items:
        for t in toks:
            token_freq[t] = token_freq.get(t, 0) + 1

    # 1. Exact substring match takes precedence
    exact = [(name, figs) for name, figs, _ in items if name and name in clean_low]
    if exact:
        return exact

    # 2. Score unique keyword/paraphrase overlap per offering
    text_toks = set(re.findall(r"[a-z0-9]{2,}", clean_low))
    scored: list[tuple[int, str, set[str]]] = []
    for name, figs, toks in items:
        unique_toks = {t for t in toks if token_freq.get(t, 0) == 1}
        uniq_hits = sum(1 for t in unique_toks if t in text_toks)
        all_hits = sum(1 for t in toks if t in text_toks)
        if uniq_hits >= 1 or all_hits >= 2:
            scored.append((uniq_hits * 3 + all_hits, name, figs))
    if not scored:
        return []
    top_score = max(s for s, _, _ in scored)
    return [(name, figs) for s, name, figs in scored if s == top_score]


def _check_offering_price_association(
    spoken: str,
    spec: TrainingSpec,
    caller_text: str = "",
    active_offering: str = "",
) -> Optional[str]:
    """Ensure price figures mentioned alongside Offering A (or via pronoun/comparison/continuity) do not come exclusively from Offering B."""
    if len(spec.offerings) < 2:
        return None
    offering_amounts: list[tuple[str, set[str]]] = []
    for off in spec.offerings:
        figs = _money_numbers(f"{off.price} {off.description}")
        if figs:
            offering_amounts.append((off.name.strip().lower(), figs))
    if len(offering_amounts) < 2:
        return None

    caller_matches = _match_offerings_in_text(caller_text, spec) if caller_text else []
    if not caller_matches and active_offering:
        if caller_text and _OTHER_ONE_RE.search(caller_text):
            others = [(n, f) for n, f in offering_amounts if n != active_offering.strip().lower()]
            if len(others) == 1:
                caller_matches = others
        if not caller_matches:
            caller_matches = [(n, f) for n, f in offering_amounts if n == active_offering.strip().lower()]

    last_clause_offering: list[tuple[str, set[str]]] = []
    # Split on sentence boundaries, conjunctions, semicolons, and prose commas (NEVER commas inside Indian numbers like 1,50,000)
    clauses = re.split(
        r"[.?!।\n]+|(?<!\d),|,(?!\d)|;|\b(?:while|whereas|and|but)\b|మరియు|కానీ",
        spoken,
        flags=re.IGNORECASE,
    )
    for clause in clauses:
        s_clean = clause.strip()
        if not s_clean:
            continue
        clause_mentioned = _match_offerings_in_text(s_clean, spec)
        if len(clause_mentioned) == 1:
            last_clause_offering = clause_mentioned
        sent_figs = _money_numbers(s_clean)
        if not sent_figs:
            continue
        mentioned = clause_mentioned
        if not mentioned and len(last_clause_offering) == 1 and _PRONOUN_REF_RE.search(s_clean):
            mentioned = last_clause_offering
        elif not mentioned and len(caller_matches) == 1:
            mentioned = caller_matches
        elif not mentioned and len(last_clause_offering) == 1:
            mentioned = last_clause_offering
        if len(mentioned) != 1:
            continue
        target_name, target_figs = mentioned[0]
        other_figs: set[str] = set()
        for name, figs in offering_amounts:
            if name != target_name:
                other_figs.update(figs)
        # Disallow figures that exist ONLY on other offerings and NOT on the mentioned offering
        leaked_cross = (sent_figs - target_figs) & other_figs
        if leaked_cross:
            return f"offering_price_mismatch:{target_name}:{','.join(sorted(leaked_cross))}"
    return None


def _unsupported_discount_or_guarantee(spoken: str, facts_blob: str) -> Optional[str]:
    facts_low = (facts_blob or "").lower()
    if _DISCOUNT_CLAIM_RE.search(spoken):
        if not _DISCOUNT_CLAIM_RE.search(facts_low):
            return "unsupported_discount"
    if _GUARANTEE_CLAIM_RE.search(spoken):
        if not _GUARANTEE_CLAIM_RE.search(facts_low):
            return "unsupported_guarantee"
    if _EMI_CLAIM_RE.search(spoken):
        if not _EMI_CLAIM_RE.search(facts_low) and not _RATE_CLAIM.search(facts_low):
            return "unsupported_emi"
    return None


def has_factual_claims(text: str) -> bool:
    """Return True if text asserts prices, percentages, numbers, contacts, discounts, EMI, or guarantees."""
    spoken = (text or "").strip()
    if not spoken:
        return False
    if _money_numbers(spoken) or _OUR_CHARGE.search(spoken) or _is_rate_or_percent(spoken):
        return True
    if _EMAIL_RE.search(spoken) or _URL_RE.search(spoken) or _PHONE_RE.search(spoken):
        return True
    if _DISCOUNT_CLAIM_RE.search(spoken) or _GUARANTEE_CLAIM_RE.search(spoken) or _EMI_CLAIM_RE.search(spoken):
        return True
    return False


_PARKING = re.compile(r"parking|పార్కింగ్", re.I)
_INCLUSION = re.compile(r"includ|inclus|exclu|extra|ఇంక్లూ|ఇన్క్లూ|కలిపి|కలుపు|అదనం", re.I)
_BOOKING_FEE = re.compile(r"(?:booking|token)\s*(?:fee|amount)|(?:బుకింగ్|టోకెన్)\s*(?:అమౌంట్|మొత్తం)", re.I)
_BHK = re.compile(r"(?<![\d.])(టూ|త్రీ|two|three|[1-9])\s*(?:bhk|బీహెచ్కే|బిహెచ్కే|బీ హెచ్ కే)", re.I)
_BUDGET = re.compile(r"budget|బడ్జెట్", re.I)
_PRICE = re.compile(r"price|ప్రైస్|ధర|రేటు|రేటుకి|రేటుకు|starting rate", re.I)
_RANGE = re.compile(
    r"(?:ధర|price)\s*:?\s*(?:సుమారు|around|approx\.?)?\s*"
    r"(\d+(?:\.\d+)?)\s*(లక్షల|కోట్ల|lakhs?|crores?)\s*(?:నుంచి|to|-)\s*"
    r"(\d+(?:\.\d+)?)\s*(లక్షల|కోట్ల|lakhs?|crores?)", re.I
)


def flat_types(text: str) -> set[str]:
    words = {"టూ": "2", "త్రీ": "3", "two": "2", "three": "3"}
    return {words.get(key.lower(), key) for key in _BHK.findall(text)}


def _flat_range(facts: str, flat: str) -> tuple[str, str] | None:
    """Accept only a single explicit price range linked to one configuration."""
    matches = [m for line in facts.splitlines() if flat_types(line) == {flat} for m in _RANGE.finditer(line)]
    if len(matches) != 1:
        return None
    low, unit, high, end_unit = matches[0].groups()

    def amount(value, unit):
        return _figure_key(value, "crore" if unit.lower().startswith(("కోట", "cr")) else "lakh")

    return amount(low, unit), amount(high, end_unit)


def _price_reply(flat, bounds, language, question):
    low, high = bounds
    budget = _money_numbers(question)
    below = False
    if _BUDGET.search(question) and len(budget) == 1:
        value, unit = next(iter(budget)).split()
        minimum, base = low.split()
        scales = {"lakh": 100000, "crore": 10000000, "rupee": 1}
        if unit in scales:
            below = Decimal(value) * scales[unit] < Decimal(minimum) * scales[base]
    if language.startswith("en"):
        if below:
            return f"That is below the listed starting price of {low} for a {flat} BHK."
        return f"The approximate {flat} BHK range is {low} to {high}."
    if below:
        return f"మీ బడ్జెట్ కంటే ఎక్కువ అండి. {flat} BHK ధర సుమారు {low} నుంచి మొదలవుతుంది."
    return f"{flat} BHK ధర సుమారు {low} నుంచి {high} వరకు అండి."


_NO_BOOKING = re.compile(
    r"బుక్\s*చేయ(?:కండి|ొద్దు)|book\s*chey(?:akandi|oddu)|(?:do not|don't|don't want to)\s+book", re.I
)
_VISIT_PITCH = re.compile(
    r"(?:site visit|appointment|సైట్ విజిట్|అపాయింట్మెంట్|అపాయింట్‌మెంట్).{0,70}\?\s*$", re.I
)

_PARKING_UNKNOWN = {
    "en": "Our sales team needs to verify whether parking costs extra.",
    "te": "పార్కింగ్ ధరలో కలిపారా లేదా అన్నది మా టీమ్ కన్ఫర్మ్ చేయాలి అండి.",
}
_ACTION = re.compile(
    r"\b(?:call|callback|visit|transfer|stop|cancel|schedule|send|whatsapp|appointment|book|unsubscribe|remove)\b|"
    r"కాల్|విజిట్|ఆపండి|పంపండి|వద్దు|అపాయింట్|బుక్|వాట్సాప్|మాట్లాడను|తీసేయండి", re.I,
)


def _booking_fees(facts: str) -> set[str]:
    # A possession year in Telugu words can look like "two thousand".
    # Exclude only the labelled date, retaining alternative fees on the same line.
    clauses = (
        re.split(r"[,;]\s*(?:పొసెషన్|possession)\s*[:\-]?", line, maxsplit=1, flags=re.I)[0]
        for line in facts.splitlines() if _BOOKING_FEE.search(line)
    )
    return _money_numbers("\n".join(clause for clause in clauses if _BOOKING_FEE.search(clause)))


def _booking_info(facts: str, lang: str) -> str | None:
    fees = _booking_fees(facts)
    if len(fees) != 1:
        return None
    fee = next(iter(fees))
    if not fee.endswith((" lakh", " crore")):
        return None
    return {
        "te": f"సరే అండి, వివరాలు మాత్రమే చెప్తాను. బుకింగ్ అమౌంట్ {fee} అండి.",
        "en": f"Of course. Just for your information, the booking amount is {fee}.",
    }.get(lang)


def funding_requirement(text: str) -> str:
    """Recognise a stated requirement, never a quote, fee, percentage or approval."""
    raw = text.strip().lower().rstrip(" .!")
    amount = re.fullmatch(
        r"(?:(?:approximately|అప్రాక్సిమేట్లీ|around|about|దాదాపు|నాకు|మాకు|i need|we need|ఒక)\s+)*"
        r"(?P<amount>\d+(?:\.\d+)?\s*(?:lakhs?|lacs?|crores?|లక్షలు|లక్ష|లాక్స్|లాఖ్స్|కోట్లు|కోటి|క్రోర్స్))"
        r"(?:[., ]+\1)?(?:\s*(?:అండి|కావాలి|కావాలండి|please))?", raw)
    if not amount:
        return ""
    return next(iter(_money_numbers(amount["amount"])), "")


def finance_answer(question: str, facts: str, language: str, *, active_service: str = "",
                   service_details: str = "", previous_reply: str = "", requirement: str = "") -> str | None:
    """Handle short definition questions and amounts only with matching project facts."""
    q, data = question.lower().strip(), facts.lower()
    te = language.lower().startswith("te")
    if not language.lower().startswith(("te", "en")) or "invoice financing" not in data:
        return None
    details = service_details.lower()
    if re.fullmatch(r"(?:approximately|అప్రాక్సిమేట్లీ|దాదాపు)?\s*(?:[1-9]|two|రెండు)\s*"
                    r"(?:rupees?|రూపీస్|రూపాయలు)(?:[., ]+(?:i said|ఐ సే|అండి))?[. !]*", q):
        if re.search(r"మొత్తం మళ్లీ|repeat the full amount", previous_reply, re.I):
            return ("సరే అండి. మీరు చెప్పింది రూపాయల్లోనేనా?" if te else
                    "Just to check, did you mean rupees?")
        return ("మొత్తం మళ్లీ స్పష్టంగా చెప్తారా అండి?" if te else
                "Could you repeat the full amount, please?")
    amount = funding_requirement(q)
    if amount and requirement == amount:
        value, unit = amount.split()
        spoken = f"{value} " + (("లక్ష" if value == "1" else "లక్షలు") if unit == "lakh"
                                else ("కోటి" if value == "1" else "కోట్లు"))
        return (f"మీకు {spoken} కావాలని అర్థమైంది. ఈ డబ్బు దేనికి ఉపయోగించాలనుకుంటున్నారు?"
                if te else f"You need {value} {unit}. What would you use the funds for?")
    if requirement and re.fullmatch(r"(?:బిజినెస్\s*మిల్క్|milk business|dairy business|పాల వ్యాపారం)[. !]*", q):
        return ("మీ పాల వ్యాపారంలో ఏ అవసరానికి ఈ డబ్బు కావాలి అండి?" if te else
                "What would you use the funds for in your dairy business?")
    if (re.fullmatch(r"(?:ఆ\s*)?(?:చెప్పండి|చెప్పండండి|yes please|go ahead)[. !]*", q)
            and re.search(r"invoice financing|ఇన్వాయిస్ ఫైనాన్సింగ్", previous_reply, re.I)
            and "approved customer invoices into working capital" in data):
        return ("మీ కస్టమర్ బిల్లును ఆమోదించిన తర్వాత, ఆ బిల్లు ఆధారంగా మీ వ్యాపారానికి డబ్బు పొందవచ్చు. "
                "దీన్నే ఇన్వాయిస్ ఫైనాన్సింగ్ అంటారు." if te else
                "Invoice financing helps you get working capital against invoices your customers have approved.")
    rate_question = re.fullmatch(
        r"(?:(?:దాని|దీని|దానికి|దీనికి)\s*)?(?:వడ్డీ|రేటు|వడ్డీ రేటు)\s*(?:ఎంత|ఎంతండి)|"
        r"(?:(?:what is|what's)\s+)?(?:the\s+)?(?:interest\s+)?rate", q.rstrip("?. "))
    if rate_question and "invoice financing" in active_service.lower() and (
        "rate is confirmed by the funding team on the application" in details
        or "funding team confirms rates after review" in data
    ):
        return ("మీ దరఖాస్తు పరిశీలించిన తర్వాత మా ఫండింగ్ టీమ్ వడ్డీ రేటు చెప్తారు అండి."
                if te else "Our funding team confirms the interest rate after reviewing your application.")
    if _ACTION.search(q) or re.search(r"చేయక|కాదు|don't|not interested", q):
        return None
    if ("రేట్" in q and re.search(r"ఎక్స్?ప్లెయిన్|ఎక్స్ప్లెయిన్|వివరిం", q)
            and re.search(r"డిసైడ్|నిర్ణయ", q)):
        return ("మీరు ఒక్కో సేవ గురించి తెలుసుకోవాలనుకుంటున్నారా, లేక వడ్డీ రేటు గురించా?"
                if te else "Would you like me to explain each service or the interest rate?")
    if re.search(r"rate|fee|eligible|వడ్డీ|అర్హత", q):
        return None
    # When ASR kept a funding amount but lost the service, clarify instead of
    # guessing from the amount or reading the entire menu back to the caller.
    if (not active_service and "funding team" in data and "joint venture" in data
            and re.fullmatch(r"\d+(?:\.\d+)?\s*(?:లక్షలు|కోట్లు|lakhs?|crores?)\s*[.,]?\s*"
                             r"(?:[\u0c00-\u0c7f]+\s*){0,3}[. ]*", q)
            and not re.search(r"జాయింట్|వెంచర్|ఇన్వాయిస్|స్టార్టప్|ఎలా|ఏంటి|ఎంత|వస్తుందా|అవుతుందా", q)):
        return ("ఫండింగ్ మొత్తం విన్నాను అండి. ఏ సేవ కోసం అడుగుతున్నారో మరోసారి చెప్తారా?"
                if te else "I heard the amount. Could you repeat the service you need?")
    if re.fullmatch(r"(?:ఒకసారి\s*)?(?:placements?|ప్లేస్మెంట్స్|ప్లేస్‌మెంట్స్)\s*(?:ద్వారా)?[.?! ]*", q):
        return ("క్షమించండి, ఏ విషయం గురించి వివరించమంటారు?" if te
                else "Sorry, which service would you like me to explain?")
    # A short selection after a clarification is a request for that service.
    # Keep procedural and eligibility questions on the full Training Room path.
    selection = re.fullmatch(
        r"(?:(?:\d+(?:\.\d+)?\s*(?:లక్షలు|కోట్లు|lakhs?|crores?)|₹?\d{1,3}(?:,\d{2})*,\d{3})[. ,]*)?"
        r"(?:project\s+|ప్రాజెక్ట్\s+)?(?:joint\s*ventures?|జాయింట్\s*వెంచర్(?:స్|లు)?)"
        r"(?:\s*(?:అండి|కావాలి|please))?[. !?]*", q)
    process_question = re.fullmatch(
        r"(?:అది ఎలా (?:పనిచేస్తుంది|పని చేస్తుంది|జరుగుతుంది)|how does (?:that|it) work)[? .]*", q)
    if ((selection or process_question) and "joint venture" in active_service.lower()
            and all(term in details for term in ("one project", "tranches", "active oversight"))):
        if process_question:
            return ("ప్రాజెక్ట్ ఆమోదం పొందితే, పెట్టుబడి అంతా ఒకేసారి ఇవ్వరు. "
                    "పని తీరుని పర్యవేక్షిస్తూ విడతలుగా అందిస్తారు." if te else
                    "If the project is approved, capital is released in stages as the team monitors progress.")
        return ("జాయింట్ వెంచర్‌లో ఒకే ప్రాజెక్టుకి దశలవారీగా పెట్టుబడి అందిస్తారు. "
                "పని ఎలా సాగుతోందో కూడా పర్యవేక్షిస్తారు." if te else
                "A joint venture funds one project in stages. The team also monitors its progress.")
    if re.search(r"అంటే|వివరిం|ఐడియా లేదు|what (?:is|are)|explain|ఎలా పనిచే|how does", q):
        venture = re.search(r"joint ventures?|జాయింట్\s*వెంచ", q)
        invoice = re.search(r"invoice financ|ఇన్వా[యి]|ఇన్వాయిస్", q)
        # A garbled second question is a reason to clarify, never to pitch another product.
        unclear = venture and not invoice and q.count("అంటే") > 1
        lines = []
        if venture and "joint venture" in data and "one project" in data and "tranches" in data:
            lines.append("ప్రాజెక్ట్ జాయింట్ వెంచర్ అంటే, ఒకే ప్రాజెక్టుకి దశలవారీగా పెట్టుబడి అందించడం."
                         if te else "A project joint venture provides capital for one project in stages.")
        if invoice and "approved customer invoices into working capital" in data:
            lines.append("ఇన్వాయిస్ ఫైనాన్సింగ్ అంటే, మీ కస్టమర్ ఆమోదించిన బిల్లుల ఆధారంగా మీ వ్యాపారానికి వర్కింగ్ క్యాపిటల్ పొందడం."
                         if te else "Invoice financing turns invoices approved by your customers into working capital.")
        if lines and unclear:
            lines.append("మీరు అడిగిన రెండో విషయం ఇన్వాయిస్ ఫైనాన్సింగ్ గురించేనా?" if te
                         else "Was your second question about invoice financing?")
        return " ".join(lines) or None
    if (not active_service and "funding team" in data and business_figures_from_caller(q)
            and re.fullmatch(r"(?:నాకు|మాకు|i need|we need)\s*(?:ఒక\s*)?(\d+(?:\.\d+)?)\s*"
                             r"(?:క్రోర్స్|క్రోర్|కోట్లు|కోటి|crores?)\s*(?:కావాలండి|కావాలి)?[. ]*", q)):
        amount = re.search(r"\d+(?:\.\d+)?", q)[0]
        return (f"మీకు {amount} కోట్లు అవసరమని అర్థమైంది అండి. ఏ అవసరానికి ఈ ఫండింగ్ కావాలి?"
                if te else f"Understood, you need {amount} crore. What would you use the funding for?")
    return None


def project_fact_answer(question: str, facts: str, language: str, previous_flat: str = "") -> str | None:
    """Resolve single factual intents before generation. Leave actions to the tool-capable node."""
    lang = _lang_prefix(language)
    if lang not in _PARKING_UNKNOWN or not question or _ACTION.search(_NO_BOOKING.sub("", question)):
        return None
    if _PARKING.search(question) and (
        _INCLUSION.search(question) or re.search(r"ఇంక్లూ|ఇంక్లుడ|ప్రైస్|ధర|cost|price|fee", question, re.I)
    ):
        if not any(_PARKING.search(line) and _INCLUSION.search(line) for line in facts.splitlines()):
            return _PARKING_UNKNOWN[lang]
        return None
    if _BOOKING_FEE.search(question):
        if _NO_BOOKING.search(question) or re.search(r"how much|what is|ఎంత|entha", question, re.I):
            return _booking_info(facts, lang) or unknown_line(facts, language=language)
        return None
    if re.search(r"per\s*(sq|square)|discount|maintenance|emi\b|డిస్కౌంట్|మెయింటెనెన్స్|ఈఎంఐ|చదరపు", question, re.I):
        return None
    current = flat_types(question)
    if not (_PRICE.search(question) or (_BUDGET.search(question) and _money_numbers(question))):
        return None
    requested = current or flat_types(previous_flat)
    if len(requested) != 1:
        return None
    flat = next(iter(requested))
    bounds = _flat_range(facts, flat)
    if bounds:
        return _price_reply(flat, bounds, language, question)
    return None


ANSWER_POLICY = (
    "Answer the current question first in the requested language. Never treat a caller's budget as "
    "a quoted price. A parking allocation does not establish whether it costs extra. "
    "Do not pitch visits, appointments or callbacks during factual questions, after a refusal "
    "or on a budget mismatch. Only discuss scheduling when the caller asks."
)


def validate_response_claims(
    reply: str,
    concept: Union[str, TrainingSpec],
    language: Optional[str] = None,
    business_figures: Optional[set[str]] = None,
    caller_text: str = "",
    agent_asked: str = "",
    *,
    localized_unknown: Optional[str] = None,
    active_offering: str = "",
) -> ClaimValidationResult:
    """Claim-level validation gateway executed before any response reaches TTS."""
    if isinstance(concept, TrainingSpec):
        spec = concept
        facts = training_facts(spec)
    else:
        raw_facts = extract_facts(concept)
        spec = parse_training_spec(raw_facts)
        facts = training_facts(spec) or raw_facts

    spoken = (reply or "").strip()
    if not spoken:
        return ClaimValidationResult(approved=True, spoken=spoken, blocked=False)

    stored = set(business_figures) if business_figures is not None else business_figures_from_caller(
        caller_text, agent_asked
    )
    effective_override = localized_unknown
    if not effective_override and spec.unknown_strategy and not _STOCK_STIFF_UNKNOWN_RE.search(spec.unknown_strategy):
        strategy_lang = "en" if spec.unknown_strategy.isascii() else (
            "te" if re.search(r"[\u0C00-\u0C7F]", spec.unknown_strategy) else (
                "hi" if re.search(r"[\u0900-\u097F]", spec.unknown_strategy) else ""
            )
        )
        req_lang2 = (language or "")[:2].lower()
        if not req_lang2 or not strategy_lang or req_lang2 == strategy_lang:
            effective_override = spec.unknown_strategy
    replacement = unknown_line(spec.raw_facts or facts, language=language, localized_override=effective_override)
    reasons: list[str] = []
    if ("underwriting" in facts.lower() and "invoice financing" in facts.lower()
            and re.search(r"72|seventy.two|డెబ్బై రెండు", spoken, re.I)
            and re.search(r"working capital|funds?|disburs|డబ్బు|వస్తుంది|వస్తాయి|అందుత", spoken, re.I)
            and not re.search(r"underwriting|అండర్.?రైటింగ్", spoken, re.I)):
        reasons.append("unsupported_disbursement_time")
        return ClaimValidationResult(approved=False, spoken=replacement, blocked=True, reasons=reasons)
    if caller_text and re.search(
        r"price|ప్రైస్|ధర|budget|బడ్జెట్|parking|పార్కింగ్|బుక్ చేయకండి|book cheyakandi|do not book|don't book",
        caller_text, re.I,
    ) and not re.search(r"site visit|సైట్ విజిట్|appointment", caller_text, re.I):
        # Remove only a trailing sales question, never the substantive answer.
        sentences = re.split(r"(?<=[.!?।])\s+", spoken)
        if len(sentences) > 1 and _VISIT_PITCH.search(sentences[-1]):
            spoken = " ".join(sentences[:-1])

    if not facts:
        unsupported_amount = _money_numbers(spoken) - stored
        spelled_amount = bool(number_words_in(spoken) and _MONEY_UNIT_WORD.search(spoken))
        if _OUR_CHARGE.search(spoken) or _is_rate_or_percent(spoken) or unsupported_amount or spelled_amount:
            reasons.append("empty_training_room_claim")
            return ClaimValidationResult(approved=False, spoken=replacement, blocked=True, reasons=reasons)
        disc_or_guar = _unsupported_discount_or_guarantee(spoken, "")
        if disc_or_guar:
            reasons.append(disc_or_guar)
            return ClaimValidationResult(approved=False, spoken=replacement, blocked=True, reasons=reasons)
        return ClaimValidationResult(approved=True, spoken=spoken, blocked=False)

    leak = _violates_demo_or_never_say(spoken, spec)
    if leak:
        logger.warning("[Training] blocked reply reason=%s", leak.split(":", 1)[0])
        return ClaimValidationResult(approved=False, spoken=replacement, blocked=True, reasons=[leak])

    bad_contact = _ungrounded_contact_or_url(spoken, spec, caller_text)
    if bad_contact:
        logger.warning("[Training] ungrounded contact or URL blocked")
        return ClaimValidationResult(approved=False, spoken=replacement, blocked=True, reasons=[bad_contact])

    if spoken != _PARKING_UNKNOWN.get(_lang_prefix(language)) and (
        _PARKING.search(spoken) or _PARKING.search(caller_text)
    ) and _INCLUSION.search(spoken):
        if not any(_PARKING.search(line) and _INCLUSION.search(line) for line in facts.splitlines()):
            clarification = _PARKING_UNKNOWN.get(_lang_prefix(language), replacement)
            return ClaimValidationResult(False, clarification, True, ["parking_price_unknown"])

    # A valid project price cannot be reused as a deposit, or vice versa.
    if _BOOKING_FEE.search(spoken) or _BOOKING_FEE.search(caller_text):
        fees = _booking_fees(facts)
        if fees and _money_numbers(spoken) - fees:
            return ClaimValidationResult(False, replacement, True, ["booking_amount_mismatch"])
        if _BOOKING_FEE.search(caller_text) and _NO_BOOKING.search(caller_text):
            # Avoid echoing a refusal as a near-identical sounding affirmative.
            info = _booking_info(facts, _lang_prefix(language))
            if info and info != spoken:
                return ClaimValidationResult(False, info, True, ["information_only"])

    disc_or_guar = _unsupported_discount_or_guarantee(spoken, facts)
    if disc_or_guar:
        logger.warning("[Training] blocked unsupported claim reason=%s", disc_or_guar.split(":", 1)[0])
        return ClaimValidationResult(approved=False, spoken=replacement, blocked=True, reasons=[disc_or_guar])

    mismatch = _check_offering_price_association(
        spoken, spec, caller_text=caller_text, active_offering=active_offering
    )
    if mismatch:
        logger.warning("[Training] blocked cross-offering price mismatch")
        return ClaimValidationResult(approved=False, spoken=replacement, blocked=True, reasons=[mismatch])

    # A budget is never proof of availability. Reconstruct the range from
    # trusted bounds if the draft conflates it with the customer's figure.
    requested = flat_types(caller_text) or flat_types(active_offering or "") or flat_types(spoken)
    budget_question = _BUDGET.search(caller_text) and (_money_numbers(caller_text) or _PRICE.search(caller_text))
    if len(requested) == 1 and (_PRICE.search(caller_text) or budget_question) and not _BOOKING_FEE.search(caller_text):
        flat = next(iter(requested))
        bounds = _flat_range(spec.raw_facts, flat)
        if bounds and (language or "")[:2] in {"en", "te"} and not _PARKING.search(caller_text):
            amounts = _money_numbers(spoken)
            if budget_question or (amounts and not amounts <= set(bounds)):
                verified = _price_reply(flat, bounds, language, caller_text)
                if spoken == verified:
                    return ClaimValidationResult(True, spoken, False)
                return ClaimValidationResult(
                    False, verified, True, ["verified_price_range"]
                )

    # Interest, EMI, and percentages are never proved by the caller's turnover or requirement.
    facts_nums = _money_numbers(facts)
    if _is_rate_or_percent(spoken):
        invented = _money_numbers(spoken) - facts_nums
        if invented:
            logger.info("[Training] ungrounded rate or percentage blocked")
            return ClaimValidationResult(
                approved=False,
                spoken=replacement,
                blocked=True,
                reasons=[f"ungrounded_rate:{','.join(sorted(invented))}"],
            )
        return ClaimValidationResult(approved=True, spoken=spoken, blocked=False)

    if _OUR_CHARGE.search(spoken) or re.search(r"ప్రైస్|బుకింగ్ అమౌంట్|booking amount", spoken, re.I):
        # A clearly attributed budget echo is not a price claim. It must match
        # this caller's figure, never a figure extracted from project notes.
        def budget_echo(match: re.Match) -> str:
            amounts = _money_numbers(match[0])
            return "" if amounts and amounts <= _money_numbers(caller_text) else match[0]

        claim = re.sub(
            r"(?:మీ బడ్జెట్|your budget)(?: is| of)?\s+[\d,.]+\s*(?:లక్షలు|లక్షల|లక్ష|lakhs?)",
            budget_echo, _numeric_money(spoken), flags=re.I,
        )
        missing_words = [
            word for word in number_words_in(_AMOUNT_RE.sub(" ", claim))
            if word.lower() not in facts.lower() and word not in facts
        ]
        invented = _money_numbers(claim) - facts_nums
        if missing_words or invented:
            logger.info(
                "[Training] price sentence is not in this project's Training Room (words=%s amounts=%s)",
                ",".join(missing_words),
                ",".join(sorted(invented)),
            )
            return ClaimValidationResult(
                approved=False,
                spoken=replacement,
                blocked=True,
                reasons=[f"ungrounded_price:{','.join(sorted(invented))}"],
            )
        return ClaimValidationResult(approved=True, spoken=spoken, blocked=False)

    invented = _money_numbers(spoken) - facts_nums
    if not invented or invented <= stored:
        return ClaimValidationResult(approved=True, spoken=spoken, blocked=False)
    logger.info(
        "[Training] unsupported amount %s is not in this project's Training Room",
        ",".join(sorted(invented)),
    )
    return ClaimValidationResult(
        approved=False,
        spoken=replacement,
        blocked=True,
        reasons=[f"ungrounded_amount:{','.join(sorted(invented))}"],
    )


def ground_reply(
    reply: str,
    concept: Union[str, TrainingSpec],
    language: Optional[str] = None,
    business_figures: Optional[set[str]] = None,
    caller_text: str = "",
    agent_asked: str = "",
    *,
    localized_unknown: Optional[str] = None,
    active_offering: str = "",
) -> tuple[str, bool]:
    """Return the reply, or the unknown line when it states ungrounded claims."""
    result = validate_response_claims(
        reply,
        concept,
        language=language,
        business_figures=business_figures,
        caller_text=caller_text,
        agent_asked=agent_asked,
        localized_unknown=localized_unknown,
        active_offering=active_offering,
    )
    return result.spoken, result.blocked


async def stream_grounded_text(
    first_chunk: str,
    rest: AsyncIterable[str],
    facts: Union[str, TrainingSpec],
    language: Optional[str] = None,
    business_figures: Optional[set[str]] = None,
    *,
    localized_unknown: Optional[str] = None,
    caller_text: str = "",
    agent_asked: str = "",
    active_offering: str = "",
    atomic_turn: bool = False,
) -> AsyncGenerator[tuple[str, bool], None]:
    """Validate LLM text strictly before audio playback so unvalidated factual claims never stream.

    When atomic_turn=True (live runtime default), the complete turn response is validated as a
    single whole before any part reaches TTS so an intro sentence can never precede a blocked claim.
    """
    buf = first_chunk or ""
    yielded_any = False

    if atomic_turn:
        async for chunk in rest:
            if chunk:
                buf += chunk
        if buf.strip():
            result = validate_response_claims(
                buf,
                facts,
                language=language,
                business_figures=business_figures,
                caller_text=caller_text,
                agent_asked=agent_asked,
                localized_unknown=localized_unknown,
                active_offering=active_offering,
            )
            yield result.spoken, result.blocked
        return

    async def _flush_safe_sentences() -> AsyncGenerator[tuple[str, bool], None]:
        nonlocal buf, yielded_any
        while True:
            match = _SENTENCE_END_RE.search(buf)
            if not match:
                break
            end_idx = match.end()
            sentence = buf[:end_idx]
            rest_buf = buf[end_idx:]
            if not sentence.strip():
                buf = rest_buf
                continue
            # Never emit sentences containing factual claims before the full turn is validated;
            # holding here guarantees cross-offering checks and later sentences cannot contradict it.
            if has_factual_claims(sentence):
                return
            result = validate_response_claims(
                sentence,
                facts,
                language=language,
                business_figures=business_figures,
                caller_text=caller_text,
                agent_asked=agent_asked,
                localized_unknown=localized_unknown,
                active_offering=active_offering,
            )
            if result.blocked:
                buf = ""
                yielded_any = True
                yield result.spoken, True
                return
            buf = rest_buf
            yielded_any = True
            yield result.spoken, False

    async for item, blocked in _flush_safe_sentences():
        yield item, blocked
        if blocked:
            return

    async for chunk in rest:
        if not chunk:
            continue
        buf += chunk
        if not has_factual_claims(buf):
            async for item, blocked in _flush_safe_sentences():
                yield item, blocked
                if blocked:
                    return

    if buf.strip():
        result = validate_response_claims(
            buf,
            facts,
            language=language,
            business_figures=business_figures,
            caller_text=caller_text,
            agent_asked=agent_asked,
            localized_unknown=localized_unknown,
            active_offering=active_offering,
        )
        yield result.spoken, result.blocked
