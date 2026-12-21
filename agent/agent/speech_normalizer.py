"""Deterministic speech normalization engine for Indian English, Hindi, and Telugu TTS.

Converts raw Indian currency (Rs / ₹ / INR in thousands, lakhs, crores, paise, ranges),
phone numbers, dates, times, percentages, durations, emails/URLs, Markdown, and technical
terms into natural spoken forms without mutating underlying business data.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

_EN_UNITS = (
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
    "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
    "seventeen", "eighteen", "nineteen",
)
_EN_TENS = ("", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")

_EN_DIGIT_WORDS = {
    "0": "zero", "1": "one", "2": "two", "3": "three", "4": "four",
    "5": "five", "6": "six", "7": "seven", "8": "eight", "9": "nine",
}

_HI_NUMBER_WORDS: Dict[int, str] = {
    0: "शून्य", 1: "एक", 2: "दो", 3: "तीन", 4: "चार", 5: "पांच", 6: "छह", 7: "सात", 8: "आठ", 9: "नौ",
    10: "दस", 11: "ग्यारह", 12: "बारह", 13: "तेरह", 14: "चौदह", 15: "पंद्रह", 16: "सोलह",
    17: "सत्रह", 18: "अठारह", 19: "उन्नीस", 20: "बीस", 21: "इक्कीस", 22: "बाईस", 23: "तेईस",
    24: "चौबीस", 25: "पच्चीस", 26: "छब्बीस", 27: "सत्ताईस", 28: "अट्ठाईस", 29: "उनतीस",
    30: "तीस", 31: "इकतीस", 32: "बत्तीस", 33: "तैंतीस", 34: "चौंतीस", 35: "पैंतीस",
    36: "छत्तीस", 37: "सैंतीस", 38: "अड़तीस", 39: "उनतालीस", 40: "चालीस", 41: "इकतालीस",
    42: "बयालीस", 43: "तैंतालीस", 44: "चवालीस", 45: "पैंतालीस", 46: "छियालीस",
    47: "सैंतालीस", 48: "अड़तालीस", 49: "उनचास", 50: "पचास", 51: "इक्यावन", 52: "बावन",
    53: "तिरपन", 54: "चौवन", 55: "पचपन", 56: "छप्पन", 57: "सत्तावन", 58: "अट्ठावन",
    59: "उनसठ", 60: "साठ", 61: "इकसठ", 62: "बासठ", 63: "तिरसठ", 64: "चौंसठ", 65: "पैंसठ",
    66: "छियासठ", 67: "सड़सठ", 68: "अड़सठ", 69: "उनहत्तर", 70: "सत्तर", 71: "इकहत्तर",
    72: "बहत्तर", 73: "तिहत्तर", 74: "चौहत्तर", 75: "पचहत्तर", 76: "छिहत्तर",
    77: "सतहत्तर", 78: "अठहत्तर", 79: "उन्यासी", 80: "अस्सी", 81: "इक्यासी", 82: "बयासी",
    83: "तिरासी", 84: "चौरासी", 85: "पचासी", 86: "छियासी", 87: "सत्तासी", 88: "अट्ठासी",
    89: "नवासी", 90: "नब्बे", 91: "इक्यानवे", 92: "बानवे", 93: "तिरानवे", 94: "चौरानवे",
    95: "पचानवे", 96: "छियानवे", 97: "सत्तानवे", 98: "अट्ठानवे", 99: "निन्यानवे",
}

_HI_DIGIT_WORDS = {
    "0": "शून्य", "1": "एक", "2": "दो", "3": "तीन", "4": "चार",
    "5": "पांच", "6": "छह", "7": "सात", "8": "आठ", "9": "नौ",
}

_TE_UNITS = (
    "సున్నా", "ఒకటి", "రెండు", "మూడు", "నాలుగు", "ఐదు", "ఆరు", "ఏడు", "ఎనిమిది", "తొమ్మిది",
    "పది", "పదకొండు", "పన్నెండు", "పదమూడు", "పద్నాలుగు", "పదిహేను", "పదహారు",
    "పదిహేడు", "పద్దెనిమిది", "పందొమ్మిది",
)
_TE_TENS = (
    "", "", "ఇరవై", "ముప్పై", "నలభై", "యాభై", "అరవై", "డెబ్భై", "ఎనభై", "తొంభై",
)
_TE_DIGIT_WORDS = {
    "0": "సున్నా", "1": "ఒకటి", "2": "రెండు", "3": "మూడు", "4": "నాలుగు",
    "5": "ఐదు", "6": "ఆరు", "7": "ఏడు", "8": "ఎనిమిది", "9": "తొమ్మిది",
}

_MONTHS_EN = (
    "", "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)
_MONTHS_HI = (
    "", "जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून",
    "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर",
)

# English technical pronunciation polish so Cartesia Sonic 3.6 never spells acronyms awkwardly
_EN_TECH_TERMS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bNode\.js\b", re.IGNORECASE), "Node J S"),
    (re.compile(r"\bNext\.js\b", re.IGNORECASE), "Next J S"),
    (re.compile(r"\bReact\.js\b", re.IGNORECASE), "React J S"),
    (re.compile(r"\bUI\s*/\s*UX\b", re.IGNORECASE), "U I and U X"),
    (re.compile(r"\be\.g\.\b", re.IGNORECASE), "for example"),
    (re.compile(r"\bi\.e\.\b", re.IGNORECASE), "that is"),
    (re.compile(r"\b&\b"), "and"),
)


def _two_digit_en(n: int) -> str:
    if n < 20:
        return _EN_UNITS[n]
    tens, rem = divmod(n, 10)
    return f"{_EN_TENS[tens]}-{_EN_UNITS[rem]}" if rem else _EN_TENS[tens]


def _three_digit_en(n: int) -> str:
    hundreds, rem = divmod(n, 100)
    parts: List[str] = []
    if hundreds:
        parts.append(f"{_EN_UNITS[hundreds]} hundred")
    if rem:
        parts.append(_two_digit_en(rem))
    return " ".join(parts) if parts else "zero"


def _two_digit_te(n: int) -> str:
    if n < 20:
        return _TE_UNITS[n]
    tens, rem = divmod(n, 10)
    return f"{_TE_TENS[tens]} {_TE_UNITS[rem]}" if rem else _TE_TENS[tens]


def _three_digit_te(n: int) -> str:
    hundreds, rem = divmod(n, 100)
    parts: List[str] = []
    if hundreds == 1:
        parts.append("వంద" if rem == 0 else "నూట")
    elif hundreds > 1:
        if rem == 0:
            parts.append(f"{_TE_UNITS[hundreds]} వందలు")
        else:
            parts.append(f"{_TE_UNITS[hundreds]} వందల")
    if rem:
        parts.append(_two_digit_te(rem))
    return " ".join(parts) if parts else "సున్నా"


def _two_digit_hi(n: int) -> str:
    return _HI_NUMBER_WORDS.get(n, str(n))


def _three_digit_hi(n: int) -> str:
    hundreds, rem = divmod(n, 100)
    parts: List[str] = []
    if hundreds:
        parts.append(f"{_HI_NUMBER_WORDS[hundreds]} सौ")
    if rem:
        parts.append(_two_digit_hi(rem))
    return " ".join(parts) if parts else "शून्य"


def indian_integer_to_words(value: int, language: str = "en-IN") -> str:
    """Convert an integer into spoken Indian numbering (thousands, lakhs, crores)."""
    if value < 0:
        prefix = {"hi": "माइनस ", "te": "మైనస్ "}.get((language or "en")[:2].lower(), "minus ")
        return prefix + indian_integer_to_words(-value, language)
    if value == 0:
        lang2 = (language or "en")[:2].lower()
        return {"hi": "शून्य", "te": "సున్నా"}.get(lang2, "zero")

    lang2 = (language or "en")[:2].lower()
    crore, rem = divmod(value, 10_000_000)
    lakh, rem = divmod(rem, 100_000)
    thousand, rem = divmod(rem, 1_000)
    parts: List[str] = []

    if lang2 == "te":
        if crore:
            parts.append(
                "ఒక కోటి" if crore == 1 else f"{indian_integer_to_words(crore, 'te')} కోట్ల" if (lakh or thousand or rem) else f"{indian_integer_to_words(crore, 'te')} కోట్లు"
            )
        if lakh:
            parts.append(
                "ఒక లక్ష" if lakh == 1 else (f"{_two_digit_te(lakh)} లక్షల" if (thousand or rem) else f"{_two_digit_te(lakh)} లక్షలు")
            )
        if thousand:
            has_tail = bool(rem)
            if thousand == 1:
                parts.append("వెయ్యి" if not has_tail else "ఒక వెయ్యి")
            else:
                parts.append(f"{_two_digit_te(thousand)} {'వేల' if has_tail else 'వేలు'}")
        if rem:
            parts.append(_three_digit_te(rem))
        return " ".join(parts)

    if lang2 == "hi":
        if crore:
            parts.append(f"{indian_integer_to_words(crore, 'hi')} करोड़")
        if lakh:
            parts.append(f"{_two_digit_hi(lakh)} लाख")
        if thousand:
            parts.append(f"{_two_digit_hi(thousand)} हज़ार")
        if rem:
            parts.append(_three_digit_hi(rem))
        return " ".join(parts)

    # en-IN default
    if crore:
        parts.append(f"{indian_integer_to_words(crore, 'en')} crore")
    if lakh:
        parts.append(f"{_two_digit_en(lakh)} lakh")
    if thousand:
        parts.append(f"{_two_digit_en(thousand)} thousand")
    if rem:
        parts.append(_three_digit_en(rem))
    return " ".join(parts)


def decimal_to_words(num_str: str, language: str = "en-IN") -> str:
    """Speak a numeric string (int or decimal) cleanly in English, Hindi, or Telugu."""
    clean = (num_str or "").replace(",", "").strip()
    if "." not in clean:
        return indian_integer_to_words(int(clean), language)
    whole_s, frac_s = clean.split(".", 1)
    whole_words = indian_integer_to_words(int(whole_s or "0"), language)
    frac_s = frac_s.rstrip("0") or "0"
    lang2 = (language or "en")[:2].lower()
    dmap = {"hi": _HI_DIGIT_WORDS, "te": _TE_DIGIT_WORDS}.get(lang2, _EN_DIGIT_WORDS)
    point = {"hi": "दशमलव", "te": "పాయింట్"}.get(lang2, "point")
    frac_words = " ".join(dmap.get(ch, ch) for ch in frac_s)
    return f"{whole_words} {point} {frac_words}"


def _scale_amount_rupees(num_str: str, unit: Optional[str]) -> float:
    val = float(num_str.replace(",", ""))
    u = (unit or "").strip().lower()
    if u in ("k", "thousand"):
        return val * 1_000
    if u in ("l", "lac", "lacs", "lakh", "lakhs"):
        return val * 100_000
    if u in ("cr", "crore", "crores"):
        return val * 10_000_000
    return val


def currency_to_words(num_str: str, language: str = "en-IN", unit: Optional[str] = None) -> str:
    """Convert raw Indian currency like '75,000', '1,50,000', '1.5L', '1250.50' into speech."""
    total_rupees = _scale_amount_rupees(num_str, unit)
    whole = int(total_rupees)
    paise = round((total_rupees - whole) * 100)
    if paise == 100:
        whole += 1
        paise = 0

    lang2 = (language or "en")[:2].lower()
    whole_words = indian_integer_to_words(whole, language)

    if lang2 == "te":
        rupee_word = "రూపాయి" if whole == 1 else "రూపాయలు"
        if whole >= 1000 and whole % 1000 == 0 and whole_words.endswith(("వేలు", "లక్షలు", "కోట్లు")):
            if whole_words.endswith("వేలు"):
                whole_words = whole_words[:-4] + "వేల"
            elif whole_words.endswith("లక్షలు"):
                whole_words = whole_words[:-6] + "లక్షల"
            elif whole_words.endswith("కోట్లు"):
                whole_words = whole_words[:-6] + "కోట్ల"
        out = f"{whole_words} {rupee_word}"
        if paise > 0:
            out += f" {_two_digit_te(paise)} పైసలు"
        return out

    if lang2 == "hi":
        rupee_word = "रुपया" if whole == 1 else "रुपये"
        out = f"{whole_words} {rupee_word}"
        if paise > 0:
            out += f" और {_two_digit_hi(paise)} पैसे"
        return out

    rupee_word = "rupee" if whole == 1 else "rupees"
    out = f"{whole_words} {rupee_word}"
    if paise > 0:
        paise_word = "paisa" if paise == 1 else "paise"
        out += f" and {_two_digit_en(paise)} {paise_word}"
    return out


_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)]+)\)")
_RAW_URL_RE = re.compile(r"https?://([^\s<>()]+)", re.IGNORECASE)
_EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+\-]+)@([A-Za-z0-9.\-]+\.[A-Za-z]{2,})\b")

_CURRENCY_RANGE_RE = re.compile(
    r"(?:₹|rs\.?|inr)\s*(?P<a>\d[\d,]*(?:\.\d+)?)\s*(?P<ua>k|l|lac|lacs|lakhs?|cr|crores?|thousand)?\s*"
    r"(?:-|–|to)\s*"
    r"(?:(?:₹|rs\.?|inr)\s*)?(?P<b>\d[\d,]*(?:\.\d+)?)\s*(?P<ub>k|l|lac|lacs|lakhs?|cr|crores?|thousand)?\b",
    re.IGNORECASE,
)
_CURRENCY_SINGLE_RE = re.compile(
    r"(?:₹|rs\.?|inr)\s*(?P<n>\d[\d,]*(?:\.\d+)?)(?:\s*(?P<u>k|l|lac|lacs|lakhs?|cr|crores?|thousand))?\b"
    r"|(?P<n2>\d[\d,]*(?:\.\d+)?)\s*(?P<u2>lakhs?|lacs?|crores?)(?:\s+(?:rupees?|only))?\b",
    re.IGNORECASE,
)
_PERCENT_RE = re.compile(r"(?P<n>\d+(?:\.\d+)?)\s*%")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+91[\s\-]?)?(?P<digits>[6-9](?:[\s\-]?\d){9})(?!\d)")
_DATE_ISO_RE = re.compile(r"\b(?P<y>20\d{2})[-/](?P<m>0?[1-9]|1[0-2])[-/](?P<d>0?[1-9]|[12]\d|3[01])\b")
_DATE_DMY_RE = re.compile(r"\b(?P<d>0?[1-9]|[12]\d|3[01])[-/](?P<m>0?[1-9]|1[0-2])[-/](?P<y>20\d{2})\b")
_TIME_RE = re.compile(r"\b(?P<h>[01]?\d|2[0-3]):(?P<m>[0-5]\d)\s*(?P<ampm>am|pm)?\b", re.IGNORECASE)
_DURATION_RE = re.compile(
    r"\b(?P<n>\d+(?:\.\d+)?)\s*(?P<u>hrs?|hours?|mins?|minutes?|secs?|seconds?|days?|weeks?|months?|years?)\b",
    re.IGNORECASE,
)
_STANDALONE_INT_RE = re.compile(r"\b(?P<n>\d{1,3}(?:,\d{2,3})+|\d+(?:\.\d+)?)\b")
_DOT_THOUSANDS_CURRENCY_RE = re.compile(
    r"(?P<prefix>(?:₹|rs\.?|inr)\s*)(?P<num>\d{1,3}(?:\.\d{3})+)(?!\d)",
    re.IGNORECASE,
)
_DOT_THOUSANDS_BARE_RE = re.compile(r"(?<!\d)(?P<num>\d{1,3}(?:\.000)+)(?!\d)")
_CURRENCY_SLASH_DASH_RE = re.compile(
    r"(?P<prefix>(?:₹|rs\.?|inr)\s*)(?P<num>\d[\d,]*(?:\.\d+)?)\s*/-(?=\s|$|[,.;:!?।॥\)\u0900-\u0CFF])",
    re.IGNORECASE,
)
_BARE_SLASH_DASH_RE = re.compile(
    r"(?<![A-Za-z0-9.])(?P<num>\d[\d,]*)\s*/-(?=\s|$|[,.;:!?।॥\)\u0900-\u0CFF])"
)


def clean_price_punctuation(text: str, language: str = "en-IN") -> str:
    """Normalize malformed dot-thousands (e.g. '25.000' -> '25000') and strip '/-' currency suffixes."""
    if not text:
        return ""
    lang2 = (language or "en")[:2].lower()
    rupee_word = {"te": "రూపాయలు", "hi": "रुपये"}.get(lang2, "rupees")
    out = _DOT_THOUSANDS_CURRENCY_RE.sub(
        lambda m: f"{m.group('prefix')}{m.group('num').replace('.', '')}", str(text)
    )
    out = _DOT_THOUSANDS_BARE_RE.sub(lambda m: m.group("num").replace(".", ""), out)
    out = _CURRENCY_SLASH_DASH_RE.sub(lambda m: f"{m.group('prefix')}{m.group('num')}", out)
    out = _BARE_SLASH_DASH_RE.sub(lambda m: f"{m.group('num')} {rupee_word}", out)
    # Ensure spacing after expanded currency word when directly followed by letters/Indic (not punctuation or digits)
    out = re.sub(r"(రూపాయలు|रुपये|rupees)(?=[A-Za-z\u0900-\u0CFF])", r"\1 ", out)
    return re.sub(r"\s+", " ", out).strip()


def sanitize_for_tts(text: str) -> str:
    """Strip Markdown, JSON braces, and convert URLs/emails into clean spoken form."""
    if not text:
        return ""
    cleaned = str(text)
    cleaned = _MD_LINK_RE.sub(r"\1", cleaned)
    # Remove markdown formatting markers
    cleaned = re.sub(r"```[\s\S]*?```", " ", cleaned)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"\*([^*]+)\*", r"\1", cleaned)
    cleaned = re.sub(r"^#{1,6}\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"^\s*[-*•]\s+", "", cleaned, flags=re.MULTILINE)
    # Strip raw JSON brackets
    cleaned = re.sub(r"[\{\}\[\]]", " ", cleaned)
    # Spoken emails
    cleaned = _EMAIL_RE.sub(
        lambda m: f"{m.group(1)} at {m.group(2).replace('.', ' dot ')}", cleaned
    )
    # Clean URLs down to spoken domain name without raw path/query noise
    cleaned = _RAW_URL_RE.sub(
        lambda m: m.group(1).split("/", 1)[0].replace(".", " dot "), cleaned
    )
    return re.sub(r"\s+", " ", cleaned).strip()


def _spoken_phone(digits: str, lang2: str) -> str:
    dmap = {"hi": _HI_DIGIT_WORDS, "te": _TE_DIGIT_WORDS}.get(lang2, _EN_DIGIT_WORDS)
    raw = re.sub(r"\D", "", digits)[-10:]
    if len(raw) != 10:
        return " ".join(dmap.get(c, c) for c in raw)
    first_half = " ".join(dmap[c] for c in raw[:5])
    second_half = " ".join(dmap[c] for c in raw[5:])
    return f"{first_half}, {second_half}"


def _spoken_time(hour: int, minute: int, ampm: Optional[str], lang2: str) -> str:
    suffix = ""
    if ampm:
        suffix = f" {ampm.upper()}"
    elif hour >= 12:
        suffix = " PM"
        if hour > 12:
            hour -= 12
    else:
        suffix = " AM"
        if hour == 0:
            hour = 12

    if lang2 == "hi":
        h_w = _two_digit_hi(hour)
        if minute == 0:
            return f"{h_w} बजे"
        return f"{h_w} बजकर {_two_digit_hi(minute)} मिनट"
    h_w = _two_digit_en(hour)
    if minute == 0:
        return f"{h_w} o'clock{suffix}"
    if minute < 10:
        return f"{h_w} oh {_EN_UNITS[minute]}{suffix}"
    return f"{h_w} {_two_digit_en(minute)}{suffix}"


def _unit_spoken_en(unit: str, singular: bool) -> str:
    u = unit.lower()
    if u in ("hr", "hrs", "hour", "hours"):
        return "hour" if singular else "hours"
    if u in ("min", "mins", "minute", "minutes"):
        return "minute" if singular else "minutes"
    if u in ("sec", "secs", "second", "seconds"):
        return "second" if singular else "seconds"
    if u in ("day", "days"):
        return "day" if singular else "days"
    if u in ("week", "weeks"):
        return "week" if singular else "weeks"
    if u in ("month", "months"):
        return "month" if singular else "months"
    if u in ("year", "years"):
        return "year" if singular else "years"
    return u


def _unit_spoken_hi(unit: str) -> str:
    u = unit.lower()
    if u in ("hr", "hrs", "hour", "hours"):
        return "घंटे"
    if u in ("min", "mins", "minute", "minutes"):
        return "मिनट"
    if u in ("sec", "secs", "second", "seconds"):
        return "सेकंड"
    if u in ("day", "days"):
        return "दिन"
    if u in ("week", "weeks"):
        return "हफ़्ते"
    if u in ("month", "months"):
        return "महीने"
    if u in ("year", "years"):
        return "साल"
    return u


def normalize_indian_speech(text: str, language: str = "en-IN") -> str:
    """Normalize currency, numbers, phones, dates, times, and terms for en-IN / hi-IN."""
    if not text:
        return ""
    lang2 = (language or "en-IN")[:2].lower()
    out = sanitize_for_tts(text)
    out = clean_price_punctuation(out, language=language)

    if lang2 == "en":
        for pat, rep in _EN_TECH_TERMS:
            out = pat.sub(rep, out)

    # 1. Currency ranges first: Rs 75,000 - Rs 1,50,000 -> seventy-five thousand to one lakh fifty thousand rupees
    def _rep_range(m: re.Match[str]) -> str:
        a = _scale_amount_rupees(m.group("a"), m.group("ua") or m.group("ub"))
        b = _scale_amount_rupees(m.group("b"), m.group("ub"))
        wa = indian_integer_to_words(int(a), language)
        wb = currency_to_words(str(int(b)), language)
        conn = "से" if lang2 == "hi" else ("నుంచి" if lang2 == "te" else "to")
        return f"{wa} {conn} {wb}"

    out = _CURRENCY_RANGE_RE.sub(_rep_range, out)

    # 2. Single currency amounts: Rs 1,50,000 -> one lakh fifty thousand rupees
    def _rep_currency(m: re.Match[str]) -> str:
        num = m.group("n") or m.group("n2")
        unit = m.group("u") or m.group("u2")
        return currency_to_words(num, language, unit=unit)

    out = _CURRENCY_SINGLE_RE.sub(_rep_currency, out)

    # 3. Phone numbers (10-digit Indian mobile numbers) before standalone numbers
    out = _PHONE_RE.sub(lambda m: _spoken_phone(m.group("digits"), lang2), out)

    # 4. Dates (ISO YYYY-MM-DD and DD/MM/YYYY)
    months = _MONTHS_HI if lang2 == "hi" else _MONTHS_EN
    out = _DATE_ISO_RE.sub(
        lambda m: f"{int(m.group('d'))} {months[int(m.group('m'))]} {m.group('y')}", out
    )
    out = _DATE_DMY_RE.sub(
        lambda m: f"{int(m.group('d'))} {months[int(m.group('m'))]} {m.group('y')}", out
    )

    # 5. Times
    out = _TIME_RE.sub(
        lambda m: _spoken_time(int(m.group("h")), int(m.group("m")), m.group("ampm"), lang2), out
    )

    # 6. Percentages
    pct_word = "प्रतिशत" if lang2 == "hi" else "percent"
    out = _PERCENT_RE.sub(lambda m: f"{decimal_to_words(m.group('n'), language)} {pct_word}", out)

    # 7. Durations
    def _rep_dur(m: re.Match[str]) -> str:
        num_s = m.group("n")
        words = decimal_to_words(num_s, language)
        singular = num_s in ("1", "1.0")
        unit = _unit_spoken_hi(m.group("u")) if lang2 == "hi" else _unit_spoken_en(m.group("u"), singular)
        return f"{words} {unit}"

    out = _DURATION_RE.sub(_rep_dur, out)

    # 8. Remaining numbers
    out = _STANDALONE_INT_RE.sub(lambda m: decimal_to_words(m.group("n"), language), out)
    out = re.sub(
        r"(?:\b(rupees?|paisa|paise|thousand|lakhs?|crores?|percent)|(रुपये|रुपया|पैसा|पैसे|हज़ार|लाख|करोड़|प्रतिशत))(?=[\u0900-\u0CFF])",
        lambda m: (m.group(1) or m.group(2)) + " ",
        out,
        flags=re.IGNORECASE,
    )

    return re.sub(r"\s+", " ", out).strip()
