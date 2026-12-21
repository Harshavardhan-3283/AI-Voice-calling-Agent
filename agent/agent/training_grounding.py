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
from typing import AsyncGenerator, AsyncIterable, Optional, Union

try:
    from agent.training_spec import (
        TrainingSpec,
        _EMAIL_RE,
        _PHONE_RE,
        _URL_RE,
        _extract_block,
        parse_training_spec,
    )
except ImportError:
    from training_spec import (
        TrainingSpec,
        _EMAIL_RE,
        _PHONE_RE,
        _URL_RE,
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


def _figure_key(number: str, unit: str) -> str:
    """'20' + 'crores' and '20' + 'కోట్లు' are the same stored figure."""
    canon = _UNIT_CANON.get(unit.lower(), unit.lower())
    return f"{number.replace(',', '')} {canon}"


def _money_numbers(text: str) -> set[str]:
    """Money mentions as 'number unit', supporting ranges and 50k/1.5L/2Cr shorthand."""
    stripped = _CLOCK_RE.sub(" ", text or "")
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


def _combined_facts_text(spec: TrainingSpec) -> str:
    """Build combined searchable authorized text from raw_facts + structured TrainingSpec fields."""
    parts = [spec.raw_facts or ""]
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
        facts = _combined_facts_text(spec)
    else:
        raw_facts = extract_facts(concept)
        spec = parse_training_spec(raw_facts)
        facts = _combined_facts_text(spec) or raw_facts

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

    if _OUR_CHARGE.search(spoken):
        missing_words = [
            word for word in number_words_in(spoken)
            if word.lower() not in facts.lower() and word not in facts
        ]
        invented = _money_numbers(spoken) - facts_nums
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
