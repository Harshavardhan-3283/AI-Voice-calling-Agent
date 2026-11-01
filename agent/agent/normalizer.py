"""Phonetic and script normalizer for Telugu AI voice agent.

Converts all English real-estate terms, BHK configurations, prices (lakhs & crores),
times, square footage, percentages, measurements, and numerals into natural spoken Telugu script.
Acts as a safety net ensuring that TTS receives pure Telugu script without Latin characters or digits.
Also provides streaming sentence/clause chunking for smooth Bulbul v3 speech synthesis.
"""

import logging
import os
import re
from collections.abc import AsyncIterable
from typing import Dict, List, Tuple

logger = logging.getLogger("voice_agent.normalizer")

# Digits to Telugu words
TELUGU_UNITS: Dict[int, str] = {
    0: "సున్నా",
    1: "ఒకటి",
    2: "రెండు",
    3: "మూడు",
    4: "నాలుగు",
    5: "ఐదు",
    6: "ఆరు",
    7: "ఏడు",
    8: "ఎనిమిది",
    9: "తొమ్మిది",
    10: "పది",
    11: "పదకొండు",
    12: "పన్నెండు",
    13: "పదమూడు",
    14: "పద్నాలుగు",
    15: "పదిహేను",
    16: "పదహారు",
    17: "పదిహేడు",
    18: "పద్దెనిమిది",
    19: "పంతొమ్మిది",
}

TELUGU_TENS: Dict[int, str] = {
    2: "ఇరవై",
    3: "ముప్పై",
    4: "నలభై",
    5: "యాభై",
    6: "అరవై",
    7: "డెబ్బై",
    8: "ఎనభై",
    9: "తొంభై",
}

# English real-estate words to Telugu phonetic script
REAL_ESTATE_DICTIONARY: List[Tuple[str, str]] = [
    # Multi-word phrases first
    ("site visit", "సైట్ విజిట్"),
    ("location pin", "లొకేషన్ పిన్"),
    ("home loan", "హోమ్ లోన్"),
    ("car parking", "కార్ పార్కింగ్"),
    ("club house", "క్లబ్ హౌస్"),
    ("clubhouse", "క్లబ్ హౌస్"),
    ("swimming pool", "స్విమ్మింగ్ పూల్"),
    ("play area", "ప్లే ఏరియా"),
    ("jogging track", "జాగింగ్ ట్రాక్"),
    ("party hall", "పార్టీ హాల్"),
    ("outer ring road", "ఔటర్ రింగ్ రోడ్డు"),
    ("main road", "మెయిన్ రోడ్డు"),
    ("financial district", "ఫైనాన్షియల్ డిస్ట్రిక్ట్"),
    ("railway station", "రైల్వే స్టేషన్"),
    ("power backup", "పవర్ బ్యాకప్"),
    ("model flat", "మోడల్ ఫ్లాట్"),
    ("open space", "ఓపెన్ స్పేస్"),
    ("east facing", "ఈస్ట్ ఫేసింగ్"),
    ("east-facing", "ఈస్ట్ ఫేసింగ్"),
    ("north facing", "నార్త్ ఫేసింగ్"),
    ("north-facing", "నార్త్ ఫేసింగ్"),
    ("free pickup", "ఉచిత పికప్"),
    ("sales team", "సేల్స్ టీమ్"),
    ("brochure details", "బ్రోచర్ వివరాలు"),
    ("booking amount", "బుకింగ్ మొత్తం"),
    ("indoor games", "ఇండోర్ గేమ్స్"),
    # Single words
    ("confirm", "కన్ఫర్మ్"),
    ("confirmed", "కన్ఫర్మ్"),
    ("confirmation", "కన్ఫర్మేషన్"),
    ("brochures", "బ్రోచర్లు"),
    ("brochure", "బ్రోచర్"),
    ("location", "లొకేషన్"),
    ("whatsapp", "వాట్సాప్"),
    ("whats app", "వాట్సాప్"),
    ("budget", "బడ్జెట్"),
    ("flats", "ఫ్లాట్లు"),
    ("flat", "ఫ్లాట్"),
    ("apartments", "అపార్ట్మెంట్లు"),
    ("apartment", "అపార్ట్మెంట్"),
    ("towers", "టవర్లు"),
    ("tower", "టవర్"),
    ("floors", "ఫ్లోర్లు"),
    ("floor", "ఫ్లోర్"),
    ("parking", "పార్కింగ్"),
    ("amenities", "ఎమినిటీస్"),
    ("possession", "పొసెషన్"),
    ("booking", "బుకింగ్"),
    ("booked", "బుక్ అయింది"),
    ("token", "టోకెన్"),
    ("emis", "ఈఎమ్ఐలు"),
    ("emi", "ఈఎమ్ఐ"),
    ("loans", "లోన్లు"),
    ("loan", "లోన్"),
    ("details", "వివరాలు"),
    ("pin", "పిన్"),
    ("done", "డన్"),
    ("okay", "ఓకే"),
    ("ok", "ఓకే"),
    ("tellapur", "తెల్లాపూర్"),
    ("gachibowli", "గచ్చిబౌలి"),
    # Localities and cities: the TTS reads Latin place names with English sounds.
    ("kokapet", "కోకాపేట్"),
    ("narsingi", "నార్సింగి"),
    ("kondapur", "కొండాపూర్"),
    ("madhapur", "మాదాపూర్"),
    ("manikonda", "మణికొండ"),
    ("puppalaguda", "పుప్పాలగూడ"),
    ("nanakramguda", "నానక్‌రామ్‌గూడ"),
    ("kukatpally", "కూకట్‌పల్లి"),
    ("miyapur", "మియాపూర్"),
    ("bachupally", "బాచుపల్లి"),
    ("kompally", "కొంపల్లి"),
    ("shamshabad", "శంషాబాద్"),
    ("secunderabad", "సికింద్రాబాద్"),
    ("hyderabad", "హైదరాబాద్"),
    ("vijayawada", "విజయవాడ"),
    ("visakhapatnam", "విశాఖపట్నం"),
    ("vizag", "వైజాగ్"),
    ("guntur", "గుంటూరు"),
    ("amaravati", "అమరావతి"),
    ("tirupati", "తిరుపతి"),
    ("warangal", "వరంగల్"),
    ("hitec city", "హైటెక్ సిటీ"),
    ("gym", "జిమ్"),
    ("cctv", "సీసీటీవీ"),
    ("lifts", "లిఫ్టులు"),
    ("lift", "లిఫ్ట్"),
    ("hmda", "హెచ్ఎండిఎ"),
    ("ts rera", "టిఎస్ రెరా"),
    ("rera", "రెరా"),
    ("sbi", "ఎస్బిఐ"),
    ("hdfc", "హెచ్డిఎఫ్సి"),
    ("icici", "ఐసిఐసిఐ"),
    ("banks", "బ్యాంకులు"),
    ("bank", "బ్యాంక్"),
    ("hospital", "హాస్పిటల్"),
    ("school", "స్కూల్"),
    ("vaastu", "వాస్తు"),
    ("vastu", "వాస్తు"),
    ("maintenance", "మెయింటెనెన్స్"),
    ("registration", "రిజిస్ట్రేషన్"),
    ("gst", "జిఎస్టి"),
    ("pickup", "పికప్"),
    ("call", "కాల్"),
    ("callback", "కాల్ బ్యాక్"),
    ("hi", "హలో"),
    ("hello", "హలో"),
    ("thanks", "ధన్యవాదాలు"),
    ("thank you", "ధన్యవాదాలు"),
    ("sir", "సార్"),
    ("madam", "మేడమ్"),
    ("customer", "కస్టమర్"),
    ("assistant", "అసిస్టెంట్"),
    ("ai", "ఏఐ"),
    ("project", "ప్రాజెక్ట్"),
    ("exit", "ఎగ్జిట్"),
    ("road", "రోడ్డు"),
    ("acres", "ఎకరాలు"),
    ("acre", "ఎకరం"),
    ("advance", "అడ్వాన్స్"),
]


def number_to_telugu(n: int) -> str:
    """Converts a non-negative integer into spoken Telugu words."""
    if n < 0:
        return "మైనస్ " + number_to_telugu(abs(n))
    if n < 20:
        return TELUGU_UNITS[n]
    if n < 100:
        tens = n // 10
        rem = n % 10
        tens_str = TELUGU_TENS[tens]
        if rem == 0:
            return tens_str
        return f"{tens_str} {TELUGU_UNITS[rem]}"
    if n < 1000:
        hundreds = n // 100
        rem = n % 100
        if hundreds == 1:
            h_str = "వంద" if rem == 0 else "నూట"
        else:
            h_str = f"{TELUGU_UNITS[hundreds]} వందల" if rem > 0 else f"{TELUGU_UNITS[hundreds]} వందలు"
        if rem == 0:
            return h_str
        return f"{h_str} {number_to_telugu(rem)}"
    if n < 100000:  # Thousands (< 1 lakh)
        thousands = n // 1000
        rem = n % 1000
        if thousands == 1:
            t_str = "వెయ్యి" if rem == 0 else "వెయ్యి"
        else:
            t_str = f"{number_to_telugu(thousands)} వేల" if rem > 0 else f"{number_to_telugu(thousands)} వేలు"
        if rem == 0:
            return t_str
        return f"{t_str} {number_to_telugu(rem)}"
    if n < 10000000:  # Lakhs (< 1 crore)
        lakhs = n // 100000
        rem = n % 100000
        l_str = (
            "ఒక లక్ష"
            if lakhs == 1 and rem == 0
            else f"{number_to_telugu(lakhs)} లక్షల"
            if rem > 0
            else f"{number_to_telugu(lakhs)} లక్షలు"
        )
        if rem == 0:
            return l_str
        return f"{l_str} {number_to_telugu(rem)}"
    # Crores
    crores = n // 10000000
    rem = n % 10000000
    c_str = "ఒక కోటి" if crores == 1 else f"{number_to_telugu(crores)} కోట్లు"
    if rem == 0:
        return c_str
    return f"{c_str} {number_to_telugu(rem)}"


def normalize_bhk(text: str) -> str:
    """Normalizes 1BHK, 2BHK, 3BHK, 4BHK (any case, spacing or hyphens) into Telugu script."""
    bhk_map = {
        "1": "వన్ బీహెచ్కే",
        "one": "వన్ బీహెచ్కే",
        "2": "టూ బీహెచ్కే",
        "two": "టూ బీహెచ్కే",
        "3": "త్రీ బీహెచ్కే",
        "three": "త్రీ బీహెచ్కే",
        "4": "ఫోర్ బీహెచ్కే",
        "four": "ఫోర్ బీహెచ్కే",
        "5": "ఫైవ్ బీహెచ్కే",
        "five": "ఫైవ్ బీహెచ్కే",
    }

    def _replace_bhk(m: re.Match) -> str:
        num = m.group(1).lower()
        return bhk_map.get(num, f"{num} బీహెచ్కే")

    pattern = re.compile(r"\b(1|2|3|4|5|one|two|three|four|five)\s*[-]?\s*bhk\b", re.IGNORECASE)
    res = pattern.sub(_replace_bhk, text)
    # Standalone BHK
    res = re.sub(r"\bbhk\b", "బీహెచ్కే", res, flags=re.IGNORECASE)
    return res


def normalize_times(text: str) -> str:
    """Normalizes English and 24-hr time expressions like '4 PM', '11 AM', '4:30 PM', '10:00', '18:00' into natural Telugu."""
    time_word_map = {
        1: "ఒంటి",
        2: "రెండు",
        3: "మూడు",
        4: "నాలుగు",
        5: "ఐదు",
        6: "ఆరు",
        7: "ఏడు",
        8: "ఎనిమిది",
        9: "తొమ్మిది",
        10: "పది",
        11: "పదకొండు",
        12: "పన్నెండు",
    }

    def _replace_time_ampm(m: re.Match) -> str:
        preceding_period = m.group(1)
        hour = int(m.group(2))
        minute_str = m.group(3)
        minute = int(minute_str) if minute_str else 0
        ampm = m.group(4).upper().replace(".", "")

        # Period of day
        if ampm == "AM":
            if hour == 12 or hour < 5:
                period = "రాత్రి"
            else:
                period = "ఉదయం"
        else:  # PM
            if hour == 12 or hour <= 3:
                period = "మధ్యాహ్నం"
            elif 4 <= hour <= 7:
                period = "సాయంత్రం"
            else:
                period = "రాత్రి"

        period_prefix = f"{preceding_period} " if preceding_period else f"{period} "
        h_word = time_word_map.get(hour, number_to_telugu(hour))

        if minute == 0:
            res = f"{h_word} గంటలకి"
        elif minute == 30:
            if hour == 1:
                res = "ఒకటిన్నర గంటలకి"
            else:
                res = f"{h_word}న్నర గంటలకి"
        elif minute == 15:
            res = f"{h_word} పావు గంటలకి"
        elif minute == 45:
            next_h = 1 if hour == 12 else hour + 1
            next_h_word = time_word_map.get(next_h, number_to_telugu(next_h))
            res = f"పావు తక్కువ {next_h_word} గంటలకి"
        else:
            m_word = number_to_telugu(minute)
            res = f"{h_word} గంటల {m_word} నిమిషాలకి"

        return f"{period_prefix}{res}"

    pattern_ampm = re.compile(
        r"(?:(ఉదయం|మధ్యాహ్నం|సాయంత్రం|రాత్రి)\s+)?\b(\d{1,2})(?::(\d{2}))?\s*(AM|PM|am|pm|A\.M\.|P\.M\.)(?:\s+(?:కి|కు))?",
        re.UNICODE,
    )
    text = pattern_ampm.sub(_replace_time_ampm, text)

    # 2. Normalize 24-hr or standalone time expressions like "10:00", "18:00", "10:30"
    def _replace_time_24h(m: re.Match) -> str:
        preceding_period = m.group(1)
        hour = int(m.group(2))
        minute = int(m.group(3))
        has_ki = bool(m.group(4))
        connector = m.group(5)

        if hour == 0:
            period = "రాత్రి"
            hour_12 = 12
        elif hour < 5:
            period = "రాత్రి"
            hour_12 = hour
        elif 5 <= hour < 12:
            period = "ఉదయం"
            hour_12 = hour
        elif hour == 12:
            period = "మధ్యాహ్నం"
            hour_12 = 12
        elif 13 <= hour <= 15:
            period = "మధ్యాహ్నం"
            hour_12 = hour - 12
        elif 16 <= hour <= 19:
            period = "సాయంత్రం"
            hour_12 = hour - 12
        else:
            period = "రాత్రి"
            hour_12 = hour - 12

        period_prefix = f"{preceding_period} " if preceding_period else f"{period} "
        h_word = time_word_map.get(hour_12, number_to_telugu(hour_12))
        suffix = "గంటల" if connector else ("గంటలకి" if has_ki else "గంటలకి")

        if minute == 0:
            res = f"{h_word} {suffix}"
        elif minute == 30:
            res = f"ఒకటిన్నర {suffix}" if hour_12 == 1 else f"{h_word}న్నర {suffix}"
        elif minute == 15:
            res = f"{h_word} పావు {suffix}"
        elif minute == 45:
            next_h = 1 if hour_12 == 12 else hour_12 + 1
            next_h_word = time_word_map.get(next_h, number_to_telugu(next_h))
            res = f"పావు తక్కువ {next_h_word} {suffix}"
        else:
            m_word = number_to_telugu(minute)
            res = f"{h_word} గంటల {m_word} నిమిషాలకి"

        out = f"{period_prefix}{res}".strip()
        if connector:
            out = f"{out} {connector}"
        return out

    pattern_24h = re.compile(
        r"(?:(ఉదయం|మధ్యాహ్నం|సాయంత్రం|రాత్రి)\s+)?\b([01]?\d|2[0-3]):([0-5]\d)\b(?:\s*(కి|కు))?(?:\s*(నుంచి|నుండి|వరకు|మధ్య))?",
        re.UNICODE,
    )
    return pattern_24h.sub(_replace_time_24h, text)


def normalize_prices(text: str) -> str:
    """Normalizes price expressions in lakhs and crores into Telugu words."""

    # Pattern: X crore(s) Y lakh(s)
    def _replace_crore_lakh(m: re.Match) -> str:
        cr_val = int(m.group(1))
        lakh_val = int(m.group(2))
        cr_str = "ఒక కోటి" if cr_val == 1 else f"{number_to_telugu(cr_val)} కోట్లు"
        lakh_str = f"{number_to_telugu(lakh_val)} లక్షలు"
        return f"{cr_str} {lakh_str}"

    cr_lakh_pattern = re.compile(
        r"\b(\d+)\s*(?:crores?|cr)\s*(\d+)\s*(?:lakhs?|lacs?|lac|L)\b",
        re.IGNORECASE,
    )
    text = cr_lakh_pattern.sub(_replace_crore_lakh, text)

    # Pattern: Decimal or integer crores (e.g. 1.3 crore, 1.05 crore, 1 crore)
    def _replace_crore(m: re.Match) -> str:
        raw_val = m.group(1)
        val = float(raw_val)
        if "." in raw_val:
            cr_part = int(val)
            # Calculate remaining lakhs from decimal part
            remainder = round((val - cr_part) * 100)
            cr_str = "ఒక కోటి" if cr_part == 1 else (f"{number_to_telugu(cr_part)} కోట్లు" if cr_part > 0 else "")
            if remainder > 0:
                lakh_str = f"{number_to_telugu(remainder)} లక్షలు"
                return f"{cr_str} {lakh_str}".strip()
            return cr_str or "సున్నా కోట్లు"
        else:
            int_val = int(raw_val)
            if int_val == 1:
                return "ఒక కోటి"
            return f"{number_to_telugu(int_val)} కోట్లు"

    crore_pattern = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:crores?|cr)\b", re.IGNORECASE)
    text = crore_pattern.sub(_replace_crore, text)

    # Pattern: Lakhs (e.g. 95 lakhs, 95L, 5 lakh)
    def _replace_lakh(m: re.Match) -> str:
        raw_val = m.group(1)
        if "." in raw_val:
            val = float(raw_val)
            int_part = int(val)
            dec_part = int(round((val - int_part) * 10))
            if dec_part == 5:
                return f"{number_to_telugu(int_part)}న్నర లక్షలు"
            return f"{number_to_telugu(int_part)} పాయింట్ {number_to_telugu(dec_part)} లక్షలు"
        else:
            int_val = int(raw_val)
            return f"{number_to_telugu(int_val)} లక్షలు"

    lakh_pattern = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:lakhs?|lacs?|lac|L)\b", re.IGNORECASE)
    text = lakh_pattern.sub(_replace_lakh, text)

    # Currency symbol with formatted number: ₹ 7,600 or Rs. 7,600
    def _replace_currency(m: re.Match) -> str:
        num_str = m.group(1).replace(",", "")
        if num_str.isdigit():
            return f"{number_to_telugu(int(num_str))} రూపాయలు"
        return m.group(0)

    curr_pattern = re.compile(r"(?:₹|rs\.?|inr)\s*(\d+(?:,\d+)*(?:\.\d+)?)", re.IGNORECASE)
    text = curr_pattern.sub(_replace_currency, text)

    return text


def normalize_square_feet(text: str) -> str:
    """Normalizes square feet expressions into చదరపు అడుగులు."""
    # "per sq ft" -> "చదరపు అడుగుకి"
    text = re.sub(
        r"\bper\s+(?:sq\.?\s*ft\.?|sqft|square\s+feet|square\s+foot)\b",
        "చదరపు అడుగుకి",
        text,
        flags=re.IGNORECASE,
    )
    # Standalone "sq ft" -> "చదరపు అడుగులు"
    text = re.sub(
        r"\b(?:sq\.?\s*ft\.?|sqft|square\s+feet|square\s+foot)\b",
        "చదరపు అడుగులు",
        text,
        flags=re.IGNORECASE,
    )
    return text


def normalize_measurements_and_percentages(text: str) -> str:
    """Normalizes percentages (80%) and kilometers (4 km) into Telugu words."""

    # Percentages: 80% -> ఎనభై శాతం
    def _replace_percent(m: re.Match) -> str:
        val = int(m.group(1))
        return f"{number_to_telugu(val)} శాతం"

    text = re.sub(r"\b(\d+)\s*(?:%|percent\b)", _replace_percent, text, flags=re.IGNORECASE)

    # Kilometers: 10 km -> పది కిలోమీటర్లు
    def _replace_km(m: re.Match) -> str:
        val = int(m.group(1))
        return f"{number_to_telugu(val)} కిలోమీటర్లు"

    text = re.sub(r"\b(\d+)\s*(?:km|kms|kilometers?)\b", _replace_km, text, flags=re.IGNORECASE)

    # Acres: 4.5 acres -> నాలుగున్నర ఎకరాలు
    def _replace_acres(m: re.Match) -> str:
        raw_val = m.group(1)
        if raw_val == "4.5":
            return "నాలుగున్నర ఎకరాలు"
        if "." in raw_val:
            parts = raw_val.split(".")
            return f"{number_to_telugu(int(parts[0]))} పాయింట్ {number_to_telugu(int(parts[1]))} ఎకరాలు"
        return f"{number_to_telugu(int(raw_val))} ఎకరాలు"

    text = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:acres?)\b", _replace_acres, text, flags=re.IGNORECASE)

    return text


def normalize_dictionary_words(text: str) -> str:
    """Replaces English real-estate terms with phonetic Telugu equivalents."""
    for eng, tel in REAL_ESTATE_DICTIONARY:
        # Bounded by Latin letters/digits only, so "Vijayawadaలో" (a Telugu suffix glued on) matches too.
        pattern = re.compile(rf"(?<![A-Za-z0-9]){re.escape(eng)}(?![A-Za-z0-9])", re.IGNORECASE)
        text = pattern.sub(tel, text)
    return text


def normalize_plain_numbers(text: str) -> str:
    """Converts remaining standalone numbers (like flat numbers, years, counts) to Telugu words."""

    def _replace_num(m: re.Match) -> str:
        val = int(m.group(0).replace(",", ""))
        return number_to_telugu(val)

    # Match numbers with optional comma separators
    return re.sub(r"\b\d+(?:,\d+)*\b", _replace_num, text)


INDIC_SCRIPT_MAP = {
    "te-IN": (0x0C00, 0x0C7F),  # Telugu
    "kn-IN": (0x0C80, 0x0CFF),  # Kannada
    "ta-IN": (0x0B80, 0x0BFF),  # Tamil
    "ml-IN": (0x0D00, 0x0D7F),  # Malayalam
    "hi-IN": (0x0900, 0x097F),  # Devanagari (Hindi / Marathi)
    "bn-IN": (0x0980, 0x09FF),  # Bengali
    "gu-IN": (0x0A80, 0x0AFF),  # Gujarati
    "pa-IN": (0x0A00, 0x0A7F),  # Gurmukhi / Punjabi
    "od-IN": (0x0B00, 0x0B7F),  # Odia
}

ENGLISH_STOPWORDS = {
    "i", "you", "we", "they", "he", "she", "it", "my", "your", "our", "their",
    "am", "is", "are", "was", "were", "be", "been", "being",
    "do", "does", "did", "have", "has", "had",
    "can", "could", "will", "would", "shall", "should", "may", "might", "must",
    "the", "this", "that", "these", "those",
    "what", "which", "who", "whom", "whose", "when", "where", "why", "how",
    "hello", "hi", "hey", "yes", "no", "sure", "please", "thank", "thanks",
    "welcome", "morning", "afternoon", "evening", "call", "calling"
}


def detect_text_language(text: str, default: str = "te-IN") -> str:
    """Detects primary language code of text based on Unicode character counts and conversational structure.

    Returns te-IN, hi-IN, kn-IN, ta-IN, ml-IN, bn-IN, gu-IN, pa-IN, od-IN, or en-IN.
    """
    if not text:
        return default
    counts = {lang: 0 for lang in INDIC_SCRIPT_MAP}
    for char in text:
        code = ord(char)
        for lang, (start, end) in INDIC_SCRIPT_MAP.items():
            if start <= code <= end:
                counts[lang] += 1
                break

    max_indic_lang, max_indic_count = max(counts.items(), key=lambda x: x[1])
    if max_indic_count > 0:
        return max_indic_lang

    words = [w.lower() for w in re.findall(r"\b[a-zA-Z]+\b", text)]
    eng_matches = sum(1 for w in words if w in ENGLISH_STOPWORDS)
    if eng_matches >= 2 or (len(words) >= 1 and eng_matches / len(words) >= 0.4):
        return "en-IN"

    return default


def normalize_text(text: str) -> str:
    """Master normalization function.

    If text is detected as Telugu (te-IN), converts English words, BHKs, prices,
    times, square feet, percentages, and digits into natural spoken Telugu script.
    If text is detected as non-Telugu (Hindi, Kannada, Tamil, English, etc.), cleans
    extraneous whitespace while preserving native script and vocabulary cleanly.
    """
    if not text:
        return ""

    lang = detect_text_language(text, default="te-IN")
    if lang != "te-IN":
        # Non-Telugu: Clean up double spaces without corrupting words or numbers
        return re.sub(r"\s+", " ", text).strip()

    normalized = text.strip()

    # 1. Normalize BHK configurations first
    normalized = normalize_bhk(normalized)

    # 2. Normalize times (4 PM, 11 AM, 4:30 PM)
    normalized = normalize_times(normalized)

    # 3. Normalize prices (lakhs, crores, currency)
    normalized = normalize_prices(normalized)

    # 4. Normalize square feet
    normalized = normalize_square_feet(normalized)

    # 5. Normalize percentages and distances
    normalized = normalize_measurements_and_percentages(normalized)

    # 6. Apply real-estate English words dictionary
    normalized = normalize_dictionary_words(normalized)

    # 7. Convert any remaining plain numbers
    normalized = normalize_plain_numbers(normalized)

    # Clean up double spaces
    normalized = re.sub(r"\s+", " ", normalized).strip()

    return normalized


# Convenience alias for speech normalization
normalize_telugu_speech = normalize_text


async def normalizer_transform(text_stream: AsyncIterable[str]) -> AsyncIterable[str]:
    """Buffers streaming token fragments into complete clauses/sentences before sending to TTS.

    Ensures opening acknowledgements and complete sentences are sent to TTS immediately
    the moment their punctuation arrives, preventing merging into subsequent long sentences.
    Applies pure Telugu script normalization to all emitted chunks.
    """
    buffer = ""
    sentence_endings = {".", "!", "?", "।", "॥"}
    clause_endings = {",", ";", "\n", "—"}

    async for chunk in text_stream:
        if not chunk:
            continue
        buffer += chunk

        # Immediately split and yield complete sentences as their own chunks
        while any(punct in buffer for punct in sentence_endings):
            indices = [buffer.find(punct) for punct in sentence_endings if punct in buffer]
            earliest_idx = min(i for i in indices if i != -1)
            sentence = buffer[: earliest_idx + 1]
            buffer = buffer[earliest_idx + 1 :]

            normalized = normalize_text(sentence)
            if normalized:
                yield normalized

        # If buffer is long enough (>= 35 chars) and ends at a clause boundary
        if len(buffer) >= 35 and any(buffer.rstrip().endswith(p) for p in clause_endings):
            normalized = normalize_text(buffer)
            if normalized:
                yield normalized
            buffer = ""
            continue

        # If buffer gets very long (>= 75 chars) without punctuation, split at last word boundary
        if len(buffer) >= 75 and " " in buffer:
            last_space = buffer.rfind(" ")
            clause = buffer[:last_space]
            buffer = buffer[last_space + 1 :]
            normalized = normalize_text(clause)
            if normalized:
                yield normalized

    # Flush any remaining buffer when stream finishes
    if buffer.strip():
        normalized = normalize_text(buffer)
        if normalized:
            yield normalized


# Fixed list of loanwords for Latin script voice conversion experiment:
# WhatsApp, site visit, confirm, brochure, EMI
LATIN_LOANWORDS_MAP: List[Tuple[str, str]] = [
    ("వాట్సాప్", "WhatsApp"),
    ("సైట్ విజిట్", "site visit"),
    ("కన్ఫర్మ్", "confirm"),
    ("బ్రోచర్", "brochure"),
    ("ఈఎంఐ", "EMI"),
    ("ఈఎమ్ఐ", "EMI"),
]


def is_latin_english_words_enabled() -> bool:
    """Checks whether TTS_LATIN_ENGLISH_WORDS is enabled (default false)."""
    return os.environ.get("TTS_LATIN_ENGLISH_WORDS", "false").lower() in ("true", "1", "yes")


def convert_loanwords_to_latin(text: str) -> str:
    """Converts a fixed list of Telugu phonetic loanwords back to Latin letters for voice synthesis.

    Target loanwords:
      - వాట్సాప్ -> WhatsApp
      - సైట్ విజిట్ -> site visit
      - కన్ఫర్మ్ -> confirm
      - బ్రోచర్ -> brochure
      - ఈఎంఐ / ఈఎమ్ఐ -> EMI
    Numbers, times, prices, and all other text remain in Telugu script.
    """
    if not text:
        return ""
    result = text
    for tel_word, latin_word in LATIN_LOANWORDS_MAP:
        result = result.replace(tel_word, latin_word)
    return result
