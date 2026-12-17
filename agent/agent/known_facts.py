"""What the caller already told the agent, as a short note for the LLM before each reply.

The note lists the caller's own words per topic so the next question skips what they
already answered. Topics respect the current business vertical and Training Room
`Information to Collect` fields.
"""

import re
from typing import Iterable, Optional

_REAL_ESTATE_ONLY_TOPICS = {"flat type", "plot size", "site visit"}

# Topic -> words that show the caller gave it (English, the 11 call languages, common STT spellings)
_TOPICS: list[tuple[str, re.Pattern[str]]] = [
    (
        "budget",
        re.compile(
            r"lakh|lac\b|crore|\bcr\b|\d+\s*l\b|లక్ష|కోటి|కూటి|కోట్ల|लाख|करोड़|करोड|कोटी|ಲಕ್ಷ|ಕೋಟಿ|லட்ச|கோடி|ലക്ഷ|കോടി|লাখ|কোটি|"
            r"લાખ|કરોડ|ਲੱਖ|ਕਰੋੜ|ଲକ୍ଷ|କୋଟି",
            re.IGNORECASE,
        ),
    ),
    (
        "flat type",
        re.compile(r"\d\s*-?\s*bhk|\bbhk\b|బీహెచ్కే|బిహెచ్కె|బీహెచ్‌కే|बीएचके|बी एच के|ಬಿಎಚ್‌ಕೆ|பிஎச்கே", re.IGNORECASE),
    ),
    (
        "where they live",
        re.compile(
            r"లో\s*ఉంట(?:ాను|ా|ున్నా)|\bi\s+(?:live|stay)\b|hyderabad|vijayawada|guntur|vizag|visakhapatnam|"
            r"warangal|tirupati|nellore|kakinada|rajahmundry|bangalore|bengaluru|chennai|హైదరాబా|విజయవాడ|గుంటూరు|"
            r"వైజాగ్|విశాఖ|వరంగల్|తిరుపతి|నెల్లూరు|కాకినాడ|రాజమండ్రి|బెంగళూరు|చెన్నై",
            re.IGNORECASE,
        ),
    ),
    (
        # A yes, a no, or "I'll decide later": any of them answers the visit question
        "site visit",
        re.compile(r"site\s*visit|\bvisit\b|\bdecide\b|విజిట్|వస్తా|రాలేను|రాను|ఆలోచించ", re.IGNORECASE),
    ),
    ("plot size", re.compile(r"sq\.?\s*(?:yards?|yds?)|square\s*yards?|గజ|गज|ಗಜ|கஜ", re.IGNORECASE)),
    (
        "when they plan to buy",
        re.compile(
            r"\b\d+\s*(?:months?|years?)\b|next\s+(?:month|year)|immediate|urgent|నెల|సంవత్సర|ఏడాది|ఇప్పుడే|"
            r"వెంటనే|త్వరగా|త్వరలో|ఇమ్మీడియట్|महीन|साल|वर्ष|"
            r"तुरंत|ತಿಂಗಳ|ವರ್ಷ|மாத|வருட|മാസ|വർഷ|মাস|বছর|મહિન|વર્ષ|ਮਹੀਨ|ਸਾਲ|ମାସ|ବର୍ଷ",
            re.IGNORECASE,
        ),
    ),
]

_MAX_QUOTE = 90


def known_facts(
    caller_texts: Iterable[str],
    *,
    is_real_estate: bool = True,
) -> dict[str, str]:
    """Topic -> the latest caller sentence that answers it."""
    found: dict[str, str] = {}
    for text in caller_texts:
        clean = " ".join((text or "").split())
        if not clean:
            continue
        for topic, pattern in _TOPICS:
            if not is_real_estate and topic in _REAL_ESTATE_ONLY_TOPICS:
                continue
            if pattern.search(clean):
                found[topic] = clean[:_MAX_QUOTE]
    return found


def known_facts_note(
    caller_texts: Iterable[str],
    *,
    is_real_estate: bool = True,
) -> Optional[str]:
    """The system note for the LLM, or None when the caller has not given any of these yet."""
    facts = known_facts(caller_texts, is_real_estate=is_real_estate)
    if not facts:
        return None
    lines = "\n".join(f'- {topic}: "{quote}"' for topic, quote in facts.items())
    return (
        "ALREADY KNOWN FROM THE CALLER (their own words). Do not ask for these again; use them, and ask only "
        f"about what is still unknown:\n{lines}"
    )
