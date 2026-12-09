"""Ground a spoken reply in one project's Training Room text.

The call already carries that project's concept. This module picks the sections
that match the caller's question and replaces a reply that states a price,
discount, or money amount the concept does not contain.
"""
from __future__ import annotations

import logging
import re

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

DEFAULT_UNKNOWN = "Our team will share the exact detail. I will not guess."


def extract_facts(prompt_or_concept: str) -> str:
    text = prompt_or_concept or ""
    match = _FACTS_RE.search(text)
    return (match.group(1) if match else text).strip()


def unknown_line(concept: str) -> str:
    match = _UNKNOWN_RE.search(concept or "")
    line = match.group(1).strip() if match else ""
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


def retrieve(concept: str, question: str, limit: int = 4) -> str:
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
    unknown = unknown_line(concept)
    if unknown not in "\n".join(chosen):
        chosen.append(f"Unknown Question Response Strategy:\n{unknown}")
    return "\n\n".join(chosen)


def _money_numbers(text: str) -> set[str]:
    stripped = _CLOCK_RE.sub(" ", text or "")
    found: set[str] = set()
    for match in _PRICE_RE.finditer(stripped):
        for number in _NUMBER_RE.findall(match.group(0)):
            found.add(number.replace(",", ""))
    return found


def ground_reply(reply: str, concept: str) -> tuple[str, bool]:
    """Return the reply, or the unknown-question line when it states money not in the concept."""
    facts = extract_facts(concept)
    spoken = (reply or "").strip()
    if not facts or not spoken:
        return spoken, False
    invented = _money_numbers(spoken) - _money_numbers(facts)
    if not invented:
        return spoken, False
    replacement = unknown_line(facts)
    logger.info(
        "[Training] unsupported amount %s is not in this project's Training Room",
        ",".join(sorted(invented)),
    )
    return replacement, True
