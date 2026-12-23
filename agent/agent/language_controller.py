"""Persistent Language Controller separating primary language, code-switching, and explicit switches."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

_CANONICAL_LANGS = {
    "te": "te-IN",
    "te-in": "te-IN",
    "telugu": "te-IN",
    "en": "en-IN",
    "en-in": "en-IN",
    "en-us": "en-IN",
    "english": "en-IN",
    "hi": "hi-IN",
    "hi-in": "hi-IN",
    "hindi": "hi-IN",
    "ta": "ta-IN",
    "ta-in": "ta-IN",
    "tamil": "ta-IN",
    "kn": "kn-IN",
    "kn-in": "kn-IN",
    "kannada": "kn-IN",
    "ml": "ml-IN",
    "ml-in": "ml-IN",
    "malayalam": "ml-IN",
    "mr": "mr-IN",
    "mr-in": "mr-IN",
    "marathi": "mr-IN",
}

_LANG_DISPLAY = {
    "te-IN": "Telugu (with natural Telugu-English technical terminology)",
    "en-IN": "English (strictly English only, Indian context)",
    "hi-IN": "Hindi",
    "ta-IN": "Tamil",
    "kn-IN": "Kannada",
    "ml-IN": "Malayalam",
    "mr-IN": "Marathi",
}

# Explicit switch patterns across English, Romanized Telugu/Hindi, Telugu, and Devanagari scripts.
_SWITCH_PATTERNS: tuple[tuple[str, tuple[re.Pattern[str], ...]], ...] = (
    (
        "en-IN",
        (
            re.compile(
                r"\b(?:speak|talk|switch|continue|reply|respond|answer|explain|say)\s+(?:in|to)\s+english\b|"
                r"\bcan\s+(?:you|we)\s+(?:speak|talk)\s+(?:in\s+)?english\b|"
                r"\benglish\s+(?:please|only|preferred)\b",
                re.IGNORECASE,
            ),
            re.compile(r"\benglish\s*(?:lo|mein|me)\s*(?:matlad|chepp|bolo|baat|bata)", re.IGNORECASE),
            re.compile(r"ఇంగ్లీష్\s*లో\s*(?:మాట్లాడ|చెప్ప)", re.IGNORECASE),
            re.compile(r"ఇంగ్ల[ీి]ష్\s*ప్ల[ీి]జ్|(?:ఎక్స్\s*ప్లెయిన్|స్పీక్|టాక్)\s+ఇన్\s+ఇంగ్ల[ీి]ష్"),
            re.compile(r"अंग्रेजी\s*में\s*(?:बात|बोल|बता)", re.IGNORECASE),
        ),
    ),
    (
        "te-IN",
        (
            re.compile(
                r"\b(?:speak|talk|switch|continue|reply|respond|answer|explain|say)\s+(?:in|to)\s+telugu\b|"
                r"\bcan\s+(?:you|we)\s+(?:speak|talk)\s+(?:in\s+)?telugu\b|"
                r"\btelugu\s+(?:please|only|preferred)\b",
                re.IGNORECASE,
            ),
            re.compile(r"\btelugu\s*(?:lo|mein|me)\s*(?:matlad|chepp|bolo|baat|bata)", re.IGNORECASE),
            re.compile(r"తెలుగు\s*లో\s*(?:మాట్లాడ|చెప్ప)", re.IGNORECASE),
            re.compile(r"\btelugu\s*lo\s*(?:chep|matla)|\btelugu\s+(?:chep|matla)", re.IGNORECASE),
            re.compile(r"तेलुगु\s*में\s*(?:बात|बोल|बता)", re.IGNORECASE),
        ),
    ),
    (
        "hi-IN",
        (
            re.compile(
                r"\b(?:speak|talk|switch|continue|reply|respond|answer|explain|say)\s+(?:in|to)\s+hindi\b|"
                r"\bcan\s+(?:you|we)\s+(?:speak|talk)\s+(?:in\s+)?hindi\b|"
                r"\bhindi\s+(?:please|only|preferred)\b",
                re.IGNORECASE,
            ),
            re.compile(r"\bhindi\s*(?:lo|mein|me)\s*(?:matlad|chepp|bolo|baat|bata)", re.IGNORECASE),
            re.compile(r"హిందీ\s*లో\s*(?:మాట్లాడ|చెప్ప)", re.IGNORECASE),
            re.compile(r"हिंदी\s*में\s*(?:बात|बोल|बता)", re.IGNORECASE),
        ),
    ),
    (
        "ta-IN",
        (
            re.compile(r"\b(?:speak|talk|switch|continue|reply)\s+(?:in|to)\s+tamil\b", re.IGNORECASE),
            re.compile(r"தமிழ்|తమిళంలో", re.IGNORECASE),
        ),
    ),
    (
        "kn-IN",
        (
            re.compile(r"\b(?:speak|talk|switch|continue|reply)\s+(?:in|to)\s+kannada\b", re.IGNORECASE),
            re.compile(r"ಕನ್ನಡ|కన్నడంలో", re.IGNORECASE),
        ),
    ),
)


def canonicalize_language(lang: Optional[str], default: str = "te-IN") -> str:
    """Normalize language names and codes to a supported BCP-47 tag."""
    raw = (lang or "").strip().lower()
    if not raw or raw in ("auto", "unknown"):
        return default
    if raw in _CANONICAL_LANGS:
        return _CANONICAL_LANGS[raw]
    prefix = raw.split("-")[0]
    if prefix in _CANONICAL_LANGS:
        return _CANONICAL_LANGS[prefix]
    return default


def detect_explicit_language_switch(text: str) -> Optional[str]:
    """Return target BCP-47 language ONLY when caller explicitly asks to switch languages."""
    clean = (text or "").strip()
    if not clean:
        return None
    for target_lang, patterns in _SWITCH_PATTERNS:
        for pat in patterns:
            if pat.search(clean):
                return target_lang
    return None


@dataclass
class LanguageDecision:
    active_language: str
    switched: bool = False
    previous_language: str = ""
    reason: str = "unchanged"


@dataclass
class LanguageController:
    """Persistent per-call language state machine.

    Separates:
    1. Configured primary language from Training Room Step 2.
    2. Natural Telugu-English conversational code-switching (does NOT trigger switch).
    3. Explicit caller requests to switch languages (persisted for remainder of call).
    """

    primary_language: str = "te-IN"
    active_language: str = ""
    switch_history: list[tuple[str, str, str]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.primary_language = canonicalize_language(self.primary_language, "te-IN")
        self.active_language = canonicalize_language(
            self.active_language or self.primary_language, self.primary_language
        )

    @property
    def allow_code_switching(self) -> bool:
        """Telugu-English code-switching is natural only when Telugu is active."""
        return self.active_language == "te-IN"

    @property
    def stt_language(self) -> str:
        return self.active_language

    @property
    def tts_language(self) -> str:
        return self.active_language

    def process_caller_turn(self, text: str) -> LanguageDecision:
        """Inspect raw STT text BEFORE any script-filtering so switch requests are preserved."""
        explicit = detect_explicit_language_switch(text)
        if explicit and explicit != self.active_language:
            prev = self.active_language
            self.active_language = explicit
            self.switch_history.append((prev, explicit, (text or "")[:120]))
            return LanguageDecision(
                active_language=self.active_language,
                switched=True,
                previous_language=prev,
                reason="explicit_caller_request",
            )
        return LanguageDecision(
            active_language=self.active_language,
            switched=False,
            previous_language=self.active_language,
            reason="unchanged",
        )

    def preserve_after_interruption(self) -> str:
        """Language remains pinned across interruptions, silence, and STT reconnects."""
        return self.active_language

    def system_directive(self) -> str:
        """Short system instruction enforcing the active language without unwanted mixing."""
        if self.active_language == "en-IN":
            return (
                "LANGUAGE RULE: Speak strictly in natural Indian English only. "
                "Do NOT switch to or mix Telugu, Hindi, or any other language unless explicitly requested."
            )
        if self.active_language == "te-IN":
            return (
                "LANGUAGE RULE: Speak natural conversational Telugu. Keep familiar technical, business, and "
                "product terms (like web applications, mobile apps, CRM, API, React, budget) in natural English "
                "(Telugu-English code-switching) instead of stiff literal translations. Stay in Telugu unless the "
                "caller explicitly asks for another language."
            )
        if self.active_language == "hi-IN":
            return (
                "LANGUAGE RULE: Speak natural conversational Hindi using clear everyday words and familiar "
                "English technical terms where natural. Do NOT introduce Telugu or switch away from Hindi unless "
                "explicitly requested."
            )
        label = _LANG_DISPLAY.get(self.active_language, self.active_language)
        return f"LANGUAGE RULE: Respond in {label}. Do not randomly mix other languages."
