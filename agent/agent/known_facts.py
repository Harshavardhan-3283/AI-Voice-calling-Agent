"""What the caller already told the agent, as a short note for the LLM before each reply.

The LLM asked again for things the caller had said out of order ("2 years" said while it asked about the
flat type, then "when do you plan to buy?"). The note lists the caller's own words per topic, so the next
question skips them. Word matching only: instant, no extra LLM request.
"""

import re
from typing import Iterable, Optional

# Topic -> words that show the caller gave it (English, the 11 call languages, common STT spellings)
_TOPICS: list[tuple[str, re.Pattern[str]]] = [
    (
        "budget",
        re.compile(
            r"lakh|lac\b|crore|\bcr\b|\d+\s*l\b|లక్ష|కోటి|लाख|करोड़|करोड|कोटी|ಲಕ್ಷ|ಕೋಟಿ|லட்ச|கோடி|ലക്ഷ|കോടി|লাখ|কোটি|"
            r"લાખ|કરોડ|ਲੱਖ|ਕਰੋੜ|ଲକ୍ଷ|କୋଟି",
            re.IGNORECASE,
        ),
    ),
    (
        "flat type",
        re.compile(r"\d\s*-?\s*bhk|\bbhk\b|బీహెచ్కే|బిహెచ్కె|బీహెచ్‌కే|बीएचके|बी एच के|ಬಿಎಚ್‌ಕೆ|பிஎச்கே", re.IGNORECASE),
    ),
    ("plot size", re.compile(r"sq\.?\s*(?:yards?|yds?)|square\s*yards?|గజ|गज|ಗಜ|கஜ", re.IGNORECASE)),
    (
        "when they plan to buy",
        re.compile(
            r"\b\d+\s*(?:months?|years?)\b|next\s+(?:month|year)|immediately|నెల|సంవత్సర|ఏడాది|ఇప్పుడే|महीन|साल|वर्ष|"
            r"तुरंत|ತಿಂಗಳ|ವರ್ಷ|மாத|வருட|മാസ|വർഷ|মাস|বছর|મહિન|વર્ષ|ਮਹੀਨ|ਸਾਲ|ମାସ|ବର୍ଷ",
            re.IGNORECASE,
        ),
    ),
]

_MAX_QUOTE = 90


def known_facts(caller_texts: Iterable[str]) -> dict[str, str]:
    """Topic -> the latest caller sentence that answers it."""
    found: dict[str, str] = {}
    for text in caller_texts:
        clean = " ".join((text or "").split())
        if not clean:
            continue
        for topic, pattern in _TOPICS:
            if pattern.search(clean):
                found[topic] = clean[:_MAX_QUOTE]
    return found


def known_facts_note(caller_texts: Iterable[str]) -> Optional[str]:
    """The system note for the LLM, or None when the caller has not given any of these yet."""
    facts = known_facts(caller_texts)
    if not facts:
        return None
    lines = "\n".join(f'- {topic}: "{quote}"' for topic, quote in facts.items())
    return (
        "ALREADY KNOWN FROM THE CALLER (their own words). Do not ask for these again; use them, and ask only "
        f"about what is still unknown:\n{lines}"
    )
