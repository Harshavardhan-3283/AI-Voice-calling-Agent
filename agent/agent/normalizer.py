"""Phonetic and script normalizer for Telugu AI voice agent.

Converts all English real-estate terms, BHK configurations, prices (lakhs & crores),
times, square footage, percentages, measurements, and numerals into natural spoken Telugu script.
Unknown words are preserved. This normalizer does not translate arbitrary sentences.
Also provides streaming sentence/clause chunking for smooth Bulbul v3 speech synthesis.
"""

import logging
import os
import re
import unicodedata
from collections.abc import AsyncIterable
from contextvars import ContextVar
from typing import Dict, List, Optional, Tuple

try:
    from agent.speech_normalizer import (
        clean_price_punctuation,
        normalize_indian_speech,
        sanitize_for_tts,
    )
    from agent.speech_normalizer import (
        currency_to_words as currency_to_words,
    )
    from agent.speech_normalizer import (
        indian_integer_to_words as indian_integer_to_words,
    )
except ImportError:
    from speech_normalizer import (
        clean_price_punctuation,
        normalize_indian_speech,
        sanitize_for_tts,
    )
    from speech_normalizer import (
        currency_to_words as currency_to_words,
    )
    from speech_normalizer import (
        indian_integer_to_words as indian_integer_to_words,
    )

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
    ("west facing", "వెస్ట్ ఫేసింగ్"),
    ("west-facing", "వెస్ట్ ఫేసింగ్"),
    ("south facing", "సౌత్ ఫేసింగ్"),
    ("south-facing", "సౌత్ ఫేసింగ్"),
    ("gated community", "గేటెడ్ కమ్యూనిటీ"),
    ("ready to move", "రెడీ టు మూవ్"),
    ("ready-to-move", "రెడీ టు మూవ్"),
    ("under construction", "అండర్ కన్‌స్ట్రక్షన్"),
    ("free pickup", "ఉచిత పికప్"),
    ("sales team", "సేల్స్ టీమ్"),
    ("brochure details", "బ్రోచర్ డీటెయిల్స్"),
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
    ("details", "డీటెయిల్స్"),
    ("properties", "ప్రాపర్టీస్"),
    ("property", "ప్రాపర్టీ"),
    ("villas", "విల్లాస్"),
    ("villa", "విల్లా"),
    ("plots", "ప్లాట్లు"),
    ("plot", "ప్లాట్"),
    ("prices", "ప్రైస్"),
    ("price", "ప్రైస్"),
    ("investment", "ఇన్వెస్ట్‌మెంట్"),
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
    ("projects", "ప్రాజెక్ట్స్"),
    ("project", "ప్రాజెక్ట్"),
    ("exit", "ఎగ్జిట్"),
    ("road", "రోడ్డు"),
    ("acres", "ఎకరాలు"),
    ("acre", "ఎకరం"),
    ("advance", "అడ్వాన్స్"),
]

# English medical, healthcare & diagnostics words to Telugu phonetic script
MEDICAL_DICTIONARY: List[Tuple[str, str]] = [
    # Multi-word phrases first
    ("master health checkup", "మాస్టర్ హెల్త్ చెకప్"),
    ("master checkup", "మాస్టర్ చెకప్"),
    ("health checkup", "హెల్త్ చెకప్"),
    ("senior citizen package", "సీనియర్ సిటిజన్ ప్యాకేజ్"),
    ("senior citizen", "సీనియర్ సిటిజన్"),
    ("preventive health", "ప్రివెంటివ్ హెల్త్"),
    ("blood test", "బ్లడ్ టెస్ట్"),
    ("blood tests", "బ్లడ్ టెస్టులు"),
    ("blood sugar", "బ్లడ్ షుగర్"),
    ("fasting blood sugar", "ఫాస్టింగ్ బ్లడ్ షుగర్"),
    ("fasting sugar", "ఫాస్టింగ్ షుగర్"),
    ("urine test", "యూరిన్ టెస్ట్"),
    ("urine examination", "యూరిన్ ఎగ్జామినేషన్"),
    ("complete blood picture", "కంప్లీట్ బ్లడ్ పిక్చర్"),
    ("lipid profile", "లిపిడ్ ప్రొఫైల్"),
    ("thyroid profile", "థైరాయిడ్ ప్రొఫైల్"),
    ("liver function test", "లివర్ ఫంక్షన్ టెస్ట్"),
    ("kidney function test", "కిడ్నీ ఫంక్షన్ టెస్ట్"),
    ("home sample collection", "హోమ్ శాంపిల్ కలెక్షన్"),
    ("home blood collection", "హోమ్ బ్లడ్ కలెక్షన్"),
    ("home collection", "హోమ్ కలెక్షన్"),
    ("sample collection", "శాంపిల్ కలెక్షన్"),
    ("doctor consultation", "డాక్టర్ కన్సల్టేషన్"),
    ("doctor consultations", "డాక్టర్ కన్సల్టేషన్స్"),
    ("doctor appointments", "డాక్టర్ అపాయింట్‌మెంట్స్"),
    ("doctor appointment", "డాక్టర్ అపాయింట్‌మెంట్"),
    ("general physician", "జనరల్ ఫిజిషియన్"),
    ("tele consultation", "టెలికన్సల్టేషన్"),
    ("teleconsultation", "టెలికన్సల్టేషన్"),
    ("digital reports", "డిజిటల్ రిపోర్ట్స్"),
    ("lab reports", "ల్యాబ్ రిపోర్ట్స్"),
    ("lab report", "ల్యాబ్ రిపోర్ట్"),
    ("medical emergency", "మెడికల్ ఎమర్జెన్సీ"),
    ("emergency room", "ఎమర్జెన్సీ రూమ్"),
    ("super specialty", "సూపర్ స్పెషాలిటీ"),
    ("health care", "హెల్త్‌కేర్"),
    ("healthcare", "హెల్త్‌కేర్"),
    ("diagnostics", "డయాగ్నోస్టిక్స్"),
    ("diagnostic", "డయాగ్నోస్టిక్"),
    ("medicare", "మెడికేర్"),
    ("lab technician", "ల్యాబ్ టెక్నీషియన్"),
    ("senior doctor", "సీనియర్ డాక్టర్"),
    ("free senior", "ఉచిత సీనియర్"),
    ("final price", "ఫైనల్ ప్రైస్"),
    ("final", "ఫైనల్"),
    ("discount", "డిస్కౌంట్"),
    ("schedule", "షెడ్యూల్"),
    ("scheduled", "షెడ్యూల్"),
    ("technician", "టెక్నీషియన్"),
    ("free", "ఉచిత"),
    ("maya", "మాయ"),
    ("time", "టైమ్"),
    ("date", "డేట్"),
    ("vitamin d3", "విటమిన్ డి త్రీ"),
    ("vitamin b12", "విటమిన్ బి ట్వెల్వ్"),
    ("vitamin d", "విటమిన్ డి"),
    ("vitamin b", "విటమిన్ బి"),
    ("ct scan", "సిటి స్కాన్"),
    ("ct-scan", "సిటి స్కాన్"),
    ("hba1c", "హెచ్‌బిఎ1సి"),
    ("hb a1c", "హెచ్‌బి ఎ1సి"),
    ("nabl certified", "ఎన్ఎబిఎల్ సర్టిఫైడ్"),
    ("nabl", "ఎన్ఎబిఎల్"),
    ("ecg", "ఈసిజి"),
    ("mri", "ఎంఆర్ఐ"),
    ("opd", "ఓపిడి"),
    ("icu", "ఐసియు"),
    ("cbp", "సిబిపి"),
    ("lft", "ఎల్ఎఫ్టి"),
    ("kft", "కెఎఫ్టి"),
    ("tsh", "టిఎస్హెచ్"),
    ("bp", "బిపి"),
    ("er", "ఈఆర్"),
    # Single medical terms
    ("checkups", "చెకప్స్"),
    ("checkup", "చెకప్"),
    ("packages", "ప్యాకేజీలు"),
    ("package", "ప్యాకేజ్"),
    ("doctors", "డాక్టర్లు"),
    ("doctor", "డాక్టర్"),
    ("physicians", "ఫిజిషియన్లు"),
    ("physician", "ఫిజిషియన్"),
    ("cardiologist", "కార్డియాలజిస్ట్"),
    ("orthopedic", "ఆర్థోపెడిక్"),
    ("gynecologist", "గైనకాలజిస్ట్"),
    ("pediatrician", "పీడియాట్రిషియన్"),
    ("specialist", "స్పెషలిస్ట్"),
    ("specialists", "స్పెషలిస్ట్లు"),
    ("phlebotomist", "ఫ్లెబోటమిస్ట్"),
    ("hospital", "హాస్పిటల్"),
    ("hospitals", "హాస్పిటల్స్"),
    ("clinic", "క్లినిక్"),
    ("clinics", "క్లినిక్స్"),
    ("appointment", "అపాయింట్‌మెంట్"),
    ("appointments", "అపాయింట్‌మెంట్స్"),
    ("consultation", "కన్సల్టేషన్"),
    ("consultations", "కన్సల్టేషన్స్"),
    ("sugar", "షుగర్"),
    ("fasting", "ఫాస్టింగ్"),
    ("cholesterol", "కొలెస్ట్రాల్"),
    ("thyroid", "థైరాయిడ్"),
    ("diabetic", "డయాబెటిక్"),
    ("diabetes", "డయాబెటిస్"),
    ("cardiac", "కార్డియాక్"),
    ("vitamin", "విటమిన్"),
    ("vitamins", "విటమిన్లు"),
    ("sample", "శాంపిల్"),
    ("samples", "శాంపిల్స్"),
    ("blood", "బ్లడ్"),
    ("urine", "యూరిన్"),
    ("tests", "టెస్టులు"),
    ("test", "టెస్ట్"),
    ("reports", "రిపోర్ట్స్"),
    ("report", "రిపోర్ట్"),
    ("patient", "పేషెంట్"),
    ("patients", "పేషెంట్లు"),
    ("prescription", "ప్రిస్క్రిప్షన్"),
    ("emergency", "ఎమర్జెన్సీ"),
    ("ambulance", "అంబులెన్స్"),
    ("wellness", "వెల్‌నెస్"),
]


# Multi-lingual conversational phrase idiom scrubber
# Applied BEFORE word-level replacements to replace robotic literal translations with natural spoken expressions
PHRASE_IDIOM_SCRUBBER: List[Tuple[str, str]] = [
    # Telugu (te-IN)
    ("నేను మీకు ఎలా సహాయపడగలను", "చెప్పండి సార్, మీకు ఎలా హెల్ప్ చేయమంటారు"),
    ("నేను మీకు ఏ విధంగా సహాయపడగలను", "చెప్పండి సార్, మీకు ఎలా హెల్ప్ చేయమంటారు"),
    ("మీకు ఎలా సహాయం చేయగలను", "చెప్పండి అండి, ఏం డీటెయిల్స్ కావాలి"),
    ("దయచేసి వేచి ఉండండి", "ఒక్క నిమిషం ఉండండి సార్"),
    ("దయచేసి లైన్ లో ఉండండి", "ఒక్క నిమిషం ఉండండి సార్"),
    ("మీ సమాచారం కోసం ధన్యవాదాలు", "డీటెయిల్స్ చెప్పినందుకు థాంక్స్ అండి"),
    ("ఇది సరైన సమయమేనా", "ఇప్పుడు మాట్లాడొచ్చా అండి, ఫ్రీయేనా"),
    ("ఇది మాట్లాడటానికి సరైన సమయమేనా", "ఇప్పుడు మాట్లాడొచ్చా అండి, ఫ్రీయేనా"),
    ("శుభ దినం", "హలో అండి, నమస్తే"),
    ("శుభోదయం", "హలో అండి, నమస్తే"),
    ("శుభ సాయంత్రం", "గుడ్ ఈవెనింగ్ అండి"),

    # Hindi (hi-IN)
    ("मैं आपकी क्या सहायता कर सकता हूँ", "बताइए सर, मैं आपकी कैसे help कर सकती हूँ"),
    ("मैं आपकी क्या सहायता कर सकती हूँ", "बताइए सर, मैं आपकी कैसे help कर सकती हूँ"),
    ("मैं आपकी कैसे सहायता कर सकता हूँ", "बताइए सर, मैं आपकी कैसे help कर सकती हूँ"),
    ("मैं आपकी कैसे सहायता कर सकती हूँ", "बताइए सर, मैं आपकी कैसे help कर सकती हूँ"),
    ("कृपया प्रतीक्षा करें", "बस एक second रुकिए जी"),
    ("कृपया लाइन पर बने रहें", "बस एक second रुकिए जी"),
    ("क्या यह बात करने का सही समय है", "क्या अभी दो minute बात हो सकती है?"),
    ("क्या यह आपसे बात करने का सही समय है", "क्या अभी दो minute बात हो सकती है?"),

    # Tamil (ta-IN)
    ("நான் உங்களுக்கு எப்படி உதவ முடியும்", "சொல்லுங்க சார், உங்களுக்கு என்ன details வேணும்"),
    ("நான் உங்களுக்கு எப்படி உதவலாம்", "சொல்லுங்க சார், உங்களுக்கு என்ன details வேணும்"),
    ("தயவுசெய்து காத்திருக்கவும்", "ஒரு நிமிஷம் இருங்க சார்"),
    ("தயவுசெய்து லைனில் இருங்கள்", "ஒரு நிமிஷம் இருங்க சார்"),

    # Kannada (kn-IN)
    ("ನಾನು ನಿಮಗೆ ಹೇಗೆ ಸಹಾಯ ಮಾಡಬಹುದು", "ಹೇಳಿ ಸರ್, ನಿಮಗೆ ಯಾವ details ಬೇಕು"),
    ("ದಯವಿಟ್ಟು ಕಾಯಿರಿ", "ಒಂದು ನಿಮಿಷ ಇರಿ ಸರ್"),
    ("ದಯವಿಟ್ಟು ನಿರೀಕ್ಷಿಸಿ", "ಒಂದು ನಿಮಿಷ ಇರಿ ಸರ್"),
]

# BFSI & Loan terms to spoken Telugu phonetic script
BFSI_DICTIONARY: List[Tuple[str, str]] = [
    ("interest rate", "ఇంట్రెస్ట్ రేట్"),
    ("loan amount", "లోన్ అమౌంట్"),
    ("home loan", "హోమ్ లోన్"),
    ("personal loan", "పర్సనల్ లోన్"),
    ("business loan", "బిజినెస్ లోన్"),
    ("car loan", "కార్ లోన్"),
    ("gold loan", "గోల్డ్ లోన్"),
    ("education loan", "ఎడ్యుకేషన్ లోన్"),
    ("cibil score", "సిబిల్ స్కోర్"),
    ("cibil", "సిబిల్"),
    ("credit score", "క్రెడిట్ స్కోర్"),
    ("credit card", "క్రెడిట్ కార్డ్"),
    ("net salary", "నెట్ శాలరీ"),
    ("monthly salary", "మంత్లీ శాలరీ"),
    ("salary slip", "శాలరీ స్లిప్"),
    ("bank statement", "బ్యాంక్ స్టేట్‌మెంట్"),
    ("turnover", "టర్నోవర్"),
    ("disbursal", "డిస్‌బర్సల్"),
    ("processing fee", "ప్రాసెసింగ్ ఫీజు"),
    ("repayment", "రీపేమెంట్"),
    ("tenure", "టెన్యూర్"),
    ("kyc document", "కెవైసి డాక్యుమెంట్"),
    ("kyc verification", "కెవైసి వెరిఫికేషన్"),
    ("kyc link", "కెవైసి లింక్"),
    ("kyc", "కెవైసి"),
    ("nach", "నాచ్"),
    ("pre approved", "ప్రీ అప్రూవ్డ్"),
    ("pre-approved", "ప్రీ అప్రూవ్డ్"),
    ("foreclosure", "ఫోర్‌క్లోజర్"),
]

# Education & Coaching terms to spoken Telugu phonetic script
EDTECH_DICTIONARY: List[Tuple[str, str]] = [
    ("demo class", "డెమో క్లాస్"),
    ("demo session", "డెమో సెషన్"),
    ("counseling session", "కౌన్సిలింగ్ సెషన్"),
    ("course fees", "కోర్స్ ఫీజు"),
    ("fee structure", "ఫీ స్ట్రక్చర్"),
    ("batch timing", "బ్యాచ్ టైమింగ్"),
    ("weekend batch", "వీకెండ్ బ్యాచ్"),
    ("study abroad", "స్టడీ అబ్రాడ్"),
    ("scholarship", "స్కాలర్షిప్"),
    ("admission", "అడ్మిషన్"),
    ("admissions", "అడ్మిషన్స్"),
    ("target exam", "టార్గెట్ ఎగ్జామ్"),
    ("neet coaching", "నీట్ కోచింగ్"),
    ("neet", "నీట్"),
    ("jee mains", "జేఈఈ మెయిన్స్"),
    ("jee advanced", "జేఈఈ అడ్వాన్స్‌డ్"),
    ("jee", "జేఈఈ"),
    ("upsc coaching", "యుపిఎస్సి కోచింగ్"),
    ("upsc", "యుపిఎస్సి"),
    ("gre", "జిఆర్ఈ"),
    ("ielts", "ఐఈఎల్టిఎస్"),
    ("toefl", "టోఫెల్"),
    ("syllabus", "సిలబస్"),
    ("curriculum", "కరికులం"),
    ("faculty", "ఫ్యాకల్టీ"),
    ("placement assistance", "ప్లేస్‌మెంట్ అసిస్టెన్స్"),
    ("mock tests", "మాక్ టెస్టులు"),
    ("mock test", "మాక్ టెస్ట్"),
]

# Automotive & EV terms to spoken Telugu phonetic script
AUTO_DICTIONARY: List[Tuple[str, str]] = [
    ("test drive", "టెస్ట్ డ్రైవ్"),
    ("on-road price", "ఆన్ రోడ్ ప్రైస్"),
    ("on road price", "ఆన్ రోడ్ ప్రైస్"),
    ("ex-showroom price", "ఎక్స్ షోరూమ్ ప్రైస్"),
    ("ex showroom price", "ఎక్స్ షోరూమ్ ప్రైస్"),
    ("ex-showroom", "ఎక్స్ షోరూమ్"),
    ("ex showroom", "ఎక్స్ షోరూమ్"),
    ("down payment", "డౌన్ పేమెంట్"),
    ("exchange value", "ఎక్స్ఛేంజ్ వాల్యూ"),
    ("exchange bonus", "ఎక్స్ఛేంజ్ బోనస్"),
    ("old car exchange", "ఓల్డ్ కార్ ఎక్స్ఛేంజ్"),
    ("fuel type", "ఫ్యూయల్ టైప్"),
    ("petrol variant", "పెట్రోల్ వేరియంట్"),
    ("diesel variant", "డీజిల్ వేరియంట్"),
    ("petrol", "పెట్రోల్"),
    ("diesel", "డీజిల్"),
    ("electric vehicle", "ఎలక్ట్రిక్ వెహికల్"),
    ("ev charger", "ఈవి ఛార్జర్"),
    ("ev", "ఈవి"),
    ("manual transmission", "మాన్యువల్ ట్రాన్స్‌మిషన్"),
    ("automatic transmission", "ఆటోమేటిక్ ట్రాన్స్‌మిషన్"),
    ("manual", "మాన్యువల్"),
    ("automatic", "ఆటోమేటిక్"),
    ("sunroof", "సన్‌రూఫ్"),
    ("panoramic sunroof", "పనోరమిక్ సన్‌రూఫ్"),
    ("mileage", "మైలేజ్"),
    ("waiting period", "వెయిటింగ్ పీరియడ్"),
    ("dealership", "డీలర్‌షిప్"),
    ("showroom visit", "షోరూమ్ విజిట్"),
    ("showroom", "షోరూమ్"),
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
            if lakhs == 1
            else f"{number_to_telugu(lakhs)} {'లక్షల' if rem else 'లక్షలు'}"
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


# Pre-compiled phrase idiom patterns sorted by length descending
PHRASE_IDIOM_PATTERNS: List[Tuple[re.Pattern, str]] = [
    (
        re.compile(
            r"(?:^|(?<=[\s,;.!?।॥\(\)\[\]{}\"']))"
            + re.escape(idiom)
            + r"(?:$|(?=[\s,;.!?।॥\(\)\[\]{}\"']))",
            re.IGNORECASE | re.UNICODE,
        ),
        natural_spoken,
    )
    for idiom, natural_spoken in sorted(PHRASE_IDIOM_SCRUBBER, key=lambda p: len(p[0]), reverse=True)
]


def normalize_phrase_idioms(text: str) -> str:
    """Scrubs robotic literal translation phrases across Telugu, Hindi, Tamil, and Kannada into natural spoken expressions."""
    if not text:
        return ""
    result = text
    for pattern, spoken in PHRASE_IDIOM_PATTERNS:
        result = pattern.sub(spoken, result)
    return result


def normalize_standalone_numbers_and_currency(text: str, lang: str = "te-IN") -> str:
    """Normalizes raw numbers, currency (₹ 25,000, Rs. 12,500), and scores (CIBIL 750) into natural spoken words.

    Protects 10-digit phone numbers, 6-digit pincodes, and 4-digit years from inappropriate lakhs/crores conversion.
    """
    if not text:
        return ""
    text = clean_price_punctuation(text, language=lang or "te-IN")

    # 1. Score patterns (e.g. CIBIL 750, cibil score 720, సిబిల్ 750)
    def _replace_score(m: re.Match) -> str:
        prefix = m.group(1)
        val = int(m.group(2))
        tel_prefix = "సిబిల్" if "cibil" in prefix.lower() or "సిబిల్" in prefix else prefix
        return f"{tel_prefix} {number_to_telugu(val)}"

    text = re.sub(
        r"\b(cibil(?:\s*score)?|సిబిల్(?:\s*స్కోర్)?)\s*(\d{3})\b",
        _replace_score,
        text,
        flags=re.IGNORECASE,
    )

    # 2. Currency expressions: ₹ 25,000, Rs. 12,500, INR 50,000
    def _replace_currency(m: re.Match) -> str:
        num_str = m.group(1).replace(",", "")
        try:
            val = int(float(num_str))
            if val < 100:
                return f"{number_to_telugu(val)} రూపాయలు"
            if val < 100000:
                # E.g. 25000 -> "ఇరవై ఐదు వేల రూపాయలు"
                if val % 1000 == 0:
                    k = val // 1000
                    return f"{number_to_telugu(k)} వేల రూపాయలు"
                return f"{number_to_telugu(val)} రూపాయలు"
            # Over 1 lakh: normalize using lakhs/crores
            lakhs = val / 100000.0
            if lakhs == int(lakhs):
                return f"{number_to_telugu(int(lakhs))} లక్షల రూపాయలు"
            return f"{number_to_telugu(val)} రూపాయలు"
        except Exception:
            return m.group(0)

    curr_pattern = re.compile(r"(?:₹|rs\.?|inr)\s*(\d{1,3}(?:,\d{2,3})*(?:\.\d+)?)", re.IGNORECASE)
    text = curr_pattern.sub(_replace_currency, text)

    # 3. Read a six-digit value as a pincode only when the caller labels it as one.
    def _replace_pincode(m: re.Match) -> str:
        prefix = m.group(1)
        pin = m.group(3)
        digits_tel = " ".join(TELUGU_UNITS[int(d)] for d in pin)
        return f"{prefix.rstrip()} {digits_tel}"

    # Six digits are ambiguous: only read them digit by digit when explicitly labelled as a pincode.
    text = re.sub(
        r"(?i)(\b(?:pincode|pin\s*code)\b|పిన్\s*కోడ్)(\s*[:#-]?\s*)([1-8]\d{5})(?!\d)",
        _replace_pincode,
        text,
    )

    # 4. Standalone integers with commas: 25,000 -> ఇరవై ఐదు వేలు
    def _replace_comma_int(m: re.Match) -> str:
        raw = m.group(0).replace(",", "")
        if not raw.isdigit():
            return m.group(0)
        val = int(raw)
        # Protect 4-digit calendar years
        if 1990 <= val <= 2099:
            return m.group(0)
        # Protect phone numbers (>= 10 digits)
        if len(raw) >= 10:
            return m.group(0)
        if 100 <= val <= 9999999:
            return number_to_telugu(val)
        return m.group(0)

    text = re.sub(r"(?<![A-Za-z0-9])\d{1,3}(?:,\d{2,3})+(?![A-Za-z0-9])", _replace_comma_int, text)
    return text


def normalize_bhk(text: str) -> str:
    """Normalizes 1BHK, 2BHK, 3BHK, 4BHK (any case, spacing, hyphens, or Telugu words) into natural spoken Telugu script."""
    bhk_map = {
        "1": "వన్ బీహెచ్కే",
        "one": "వన్ బీహెచ్కే",
        "1.5": "వన్ అండ్ హాఫ్ బీహెచ్కే",
        "2": "టూ బీహెచ్కే",
        "two": "టూ బీహెచ్కే",
        "2.5": "టూ అండ్ హాఫ్ బీహెచ్కే",
        "3": "త్రీ బీహెచ్కే",
        "three": "త్రీ బీహెచ్కే",
        "3.5": "త్రీ అండ్ హాఫ్ బీహెచ్కే",
        "4": "ఫోర్ బీహెచ్కే",
        "four": "ఫోర్ బీహెచ్కే",
        "4.5": "ఫోర్ అండ్ హాఫ్ బీహెచ్కే",
        "5": "ఫైవ్ బీహెచ్కే",
        "five": "ఫైవ్ బీహెచ్కే",
        "మూడు": "త్రీ బీహెచ్కే",
        "రెండు": "టూ బీహెచ్కే",
        "ఒకటి": "వన్ బీహెచ్కే",
        "ఒక": "వన్ బీహెచ్కే",
        "నాలుగు": "ఫోర్ బీహెచ్కే",
        "ఐదు": "ఫైవ్ బీహెచ్కే",
    }

    def _replace_bhk(m: re.Match) -> str:
        num = m.group(1).lower()
        suffix = m.group(2) or ""
        base = bhk_map.get(num, f"{num} బీహెచ్కే")
        return f"{base}{suffix}"

    pattern = re.compile(
        r"(?<![A-Za-z0-9\u0C00-\u0C7F])(1\.5|2\.5|3\.5|4\.5|1|2|3|4|5|one|two|three|four|five|మూడు|రెండు|ఒకటి|ఒక|నాలుగు|ఐదు)\s*[-]?\s*(?:bhk|బీహెచ్కే|బిహెచ్కే|బీహెచ్\u200cకే|బిహెచ్\u200cకే)(కి|కు|లో|ల|లు|లకి|లతో|లని|లలో)?(?![A-Za-z0-9\u0C00-\u0C7F])",
        re.IGNORECASE | re.UNICODE,
    )
    res = pattern.sub(_replace_bhk, text)
    # Standalone BHK with optional suffix (including spelling variations)
    res = re.sub(
        r"(?<![A-Za-z0-9\u0C00-\u0C7F])(?:bhk|బిహెచ్కే|బిహెచ్\u200cకే|బీహెచ్\u200cకే)(కి|కు|లో|ల|లు|లకి|లతో|లని|లలో)?(?![A-Za-z0-9\u0C00-\u0C7F])",
        r"బీహెచ్కే\1",
        res,
        flags=re.IGNORECASE,
    )
    return res


def normalize_real_estate_abbreviations(text: str) -> str:
    """Normalizes common real estate acronyms and abbreviations into clean phonetic Telugu."""
    abbreviations = [
        (r"\bO\.?R\.?R\.?\b", "ఓఆర్ఆర్"),
        (r"\bD\.?P\.?S\.?\b", "డిపిఎస్"),
        (r"\bTS\s*[-]?\s*RERA\b", "టిఎస్ రెరా"),
        (r"\bH\.?M\.?D\.?A\.?\b", "హెచ్ఎండిఏ"),
        (r"\bSBI\b", "ఎస్బిఐ"),
        (r"\bHDFC\b", "హెచ్డిఎఫ్సి"),
        (r"\bICICI\b", "ఐసిఐసిఐ"),
        (r"\bCCTV\b", "సీసీటీవీ"),
    ]
    for pattern, tel in abbreviations:
        text = re.sub(pattern, tel, text, flags=re.IGNORECASE)
    return text


def normalize_medical_terms(text: str) -> str:
    """Normalizes medical abbreviations, tests, and clinical terms into spoken Telugu phonetic script."""
    medical_abbrs = [
        (r"\bE\.?C\.?G\.?\b", "ఈసిజి"),
        (r"\bM\.?R\.?I\.?\b", "ఎంఆర్ఐ"),
        (r"\bC\.?T\.?\s*(?:Scan|స్కాన్|స్కానింగ్)?\b", "సిటి స్కాన్"),
        (r"\bC\.?B\.?P\.?\b", "సిబిపి"),
        (r"\bL\.?F\.?T\.?\b", "ఎల్ఎఫ్టి"),
        (r"\bK\.?F\.?T\.?\b", "కెఎఫ్టి"),
        (r"\bO\.?P\.?D\.?\b", "ఓపిడి"),
        (r"\bB\.?P\.?\b", "బిపి"),
        (r"\bT\.?S\.?H\.?\b", "టిఎస్హెచ్"),
        (r"\bN\.?A\.?B\.?L\.?\b", "ఎన్ఎబిఎల్"),
        (r"\bI\.?C\.?U\.?\b", "ఐసియు"),
        (r"\bE\.?R\.?\b", "ఈఆర్"),
        (r"\bHb\s*A1c\b", "హెచ్‌బిఎ1సి"),
        (r"\bHBA1C\b", "హెచ్‌బిఎ1సి"),
        (r"\bVitamin\s*D\s*3\b", "విటమిన్ డి త్రీ"),
        (r"\bVitamin\s*B\s*12\b", "విటమిన్ బి ట్వెల్వ్"),
    ]
    for pattern, tel in medical_abbrs:
        text = re.sub(pattern, tel, text, flags=re.IGNORECASE)
    return text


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

    def _format_telugu_time(
        preceding_period: Optional[str],
        period: str,
        hour_12: int,
        minute: int,
        connector: Optional[str],
    ) -> str:
        period_prefix = f"{preceding_period} " if preceding_period else f"{period} "
        h_word = time_word_map.get(hour_12, number_to_telugu(hour_12))
        suffix = "గంటల" if connector else "గంటలకు"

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
            res = f"{h_word} గంటల {m_word} నిమిషాలకు"

        out = f"{period_prefix}{res}".strip()
        return f"{out} {connector}" if connector else out

    def _replace_time_ampm(m: re.Match) -> str:
        preceding_period = m.group(1)
        hour = int(m.group(2))
        minute_str = m.group(3)
        minute = int(minute_str) if minute_str else 0
        ampm = m.group(4).upper().replace(".", "")
        connector = m.group(6)

        # Period of day
        if ampm == "AM":
            period = "రాత్రి" if (hour == 12 or hour < 5) else "ఉదయం"
        else:  # PM
            if hour == 12 or hour <= 3:
                period = "మధ్యాహ్నం"
            elif 4 <= hour <= 7:
                period = "సాయంత్రం"
            else:
                period = "రాత్రి"

        return _format_telugu_time(preceding_period, period, hour, minute, connector)

    pattern_ampm = re.compile(
        r"(?:(ఉదయం|మధ్యాహ్నం|సాయంత్రం|రాత్రి)\s+)?\b(\d{1,2})(?::(\d{2}))?\s*(AM|PM|am|pm|A\.M\.|P\.M\.)(?:\s*(కి|కు))?(?:\s*(నుంచి|నుండి|వరకు|మధ్య))?",
        re.UNICODE,
    )
    text = pattern_ampm.sub(_replace_time_ampm, text)

    # 1b. Normalize spoken Telugu time ranges like "ఉదయం 10 నుంచి సాయంత్రం 6 వరకు"
    # Also fix 24-hour hours paired with a period/gantala (e.g. "రాత్రి 18 గంటల మధ్యలో" -> "సాయంత్రం ఆరు గంటల మధ్యలో")
    def _period_for_hour24(h: int) -> Tuple[str, int]:
        if h == 0:
            return "రాత్రి", 12
        if h < 5:
            return "రాత్రి", h
        if 5 <= h < 12:
            return "ఉదయం", h
        if h == 12:
            return "మధ్యాహ్నం", 12
        if 13 <= h <= 15:
            return "మధ్యాహ్నం", h - 12
        if 16 <= h <= 19:
            return "సాయంత్రం", h - 12
        return "రాత్రి", h - 12

    def _replace_period_hour(m: re.Match) -> str:
        raw_hour = int(m.group(2))
        if raw_hour > 12 or raw_hour == 0:
            true_period, hour_12 = _period_for_hour24(raw_hour % 24)
            return _format_telugu_time(None, true_period, hour_12, 0, m.group(3))
        return _format_telugu_time(None, m.group(1), raw_hour, 0, m.group(3))

    pattern_period_hour = re.compile(
        r"\b(ఉదయం|మధ్యాహ్నం|సాయంత్రం|రాత్రి)\s+(\d{1,2})(?:\s*(?:గంటల(?:కు|కి)?|(?:కి|కు)))?(?:\s*(నుంచి|నుండి|వరకు|మధ్యలో|మధ్య))(?![A-Za-z0-9\u0C00-\u0C7F])",
        re.UNICODE,
    )
    text = pattern_period_hour.sub(_replace_period_hour, text)

    # 1c. Fix standalone 24-hour "13..23 గంటల..." (e.g. "18 గంటల మధ్యలో") or "రాత్రి పద్దెనిమిది గంటల"
    def _replace_24h_gantala(m: re.Match) -> str:
        raw_h = int(m.group(1))
        period, h12 = _period_for_hour24(raw_h)
        return _format_telugu_time(None, period, h12, 0, m.group(2))

    text = re.sub(
        r"(?:(?:ఉదయం|మధ్యాహ్నం|సాయంత్రం|రాత్రి)\s+)?\b(1[3-9]|2[0-3])\s+గంటల(?:కు|కి)?(?:\s+(నుంచి|నుండి|వరకు|మధ్యలో|మధ్య))?",
        _replace_24h_gantala,
        text,
        flags=re.UNICODE,
    )
    _SPOKEN_24H_WORDS = {
        "పదమూడు": 13, "పద్నాలుగు": 14, "పదిహేను": 15, "పదహారు": 16,
        "పదిహేడు": 17, "పద్దెనిమిది": 18, "పంతొమ్మిది": 19, "ఇరవై": 20,
        "ఇరవై ఒకటి": 21, "ఇరవై రెండు": 22, "ఇరవై మూడు": 23,
    }
    _spoken_24_pat = "|".join(re.escape(k) for k in sorted(_SPOKEN_24H_WORDS, key=len, reverse=True))
    text = re.sub(
        rf"(?:(?:ఉదయం|మధ్యాహ్నం|సాయంత్రం|రాత్రి)\s+)?({_spoken_24_pat})\s+గంటల(?:కు|కి)?(?:\s+(నుంచి|నుండి|వరకు|మధ్యలో|మధ్య))?",
        lambda m: _format_telugu_time(
            None,
            *_period_for_hour24(_SPOKEN_24H_WORDS[m.group(1)]),
            0,
            m.group(2),
        ),
        text,
        flags=re.UNICODE,
    )

    # 2. Normalize 24-hr or standalone time expressions like "10:00", "18:00", "10:30"
    def _replace_time_24h(m: re.Match) -> str:
        preceding_period = m.group(1)
        hour = int(m.group(2))
        minute = int(m.group(3))
        connector = m.group(5)

        period, hour_12 = _period_for_hour24(hour)
        # Never preserve wrong period (e.g. "రాత్రి 18:00") when 24h hour is outside 1..12
        effective_preceding = None if (hour > 12 or hour == 0) else preceding_period
        return _format_telugu_time(effective_preceding, period, hour_12, minute, connector)

    pattern_24h = re.compile(
        r"(?:(ఉదయం|మధ్యాహ్నం|సాయంత్రం|రాత్రి)\s+)?\b([01]?\d|2[0-3]):([0-5]\d)\b(?:\s*(కి|కు))?(?:\s*(నుంచి|నుండి|వరకు|మధ్యలో|మధ్య))?",
        re.UNICODE,
    )
    return pattern_24h.sub(_replace_time_24h, text)


def normalize_prices(text: str) -> str:
    """Normalizes price expressions in lakhs and crores (both English and Telugu script) into Telugu words."""

    # Pattern: X crore(s) Y lakh(s)
    def _replace_crore_lakh(m: re.Match) -> str:
        cr_val = int(m.group(1))
        lakh_val = int(m.group(2))
        cr_str = "ఒక కోటి" if cr_val == 1 else f"{number_to_telugu(cr_val)} కోట్లు"
        lakh_str = f"{number_to_telugu(lakh_val)} లక్షలు"
        return f"{cr_str} {lakh_str}"

    cr_lakh_pattern = re.compile(
        r"(?<![A-Za-z0-9\u0C00-\u0C7F])(\d+)\s*(?:crores?|cr|కోట్లు|కోట్ల|కోటి)\s*(\d+)\s*(?:lakhs?|lacs?|lac|L|లక్షలు|లక్షల|లక్ష)(?![A-Za-z0-9\u0C00-\u0C7F])",
        re.IGNORECASE | re.UNICODE,
    )
    text = cr_lakh_pattern.sub(_replace_crore_lakh, text)

    # Pattern: Decimal or integer crores (e.g. 1.3 crore, 1.05 crore, 1 crore, 1.3 కోట్లు, 1.30 కోట్ల)
    def _replace_crore(m: re.Match) -> str:
        raw_val = m.group(1)
        suffix = m.group(2) or ""
        val = float(raw_val)
        if "." in raw_val:
            cr_part = int(val)
            dec_str = raw_val.split(".")[1]
            if len(dec_str) == 1:
                remainder = int(dec_str) * 10
            else:
                remainder = round(float(f"0.{dec_str}") * 100)
            cr_str = "ఒక కోటి" if cr_part == 1 else (f"{number_to_telugu(cr_part)} కోట్లు" if cr_part > 0 else "")
            if remainder > 0:
                lakh_str = f"{number_to_telugu(remainder)} లక్షలు"
                res = f"{cr_str} {lakh_str}".strip()
            else:
                res = cr_str or "సున్నా కోట్లు"
        else:
            int_val = int(raw_val)
            if int_val == 1:
                res = "ఒక కోటి"
            else:
                res = f"{number_to_telugu(int_val)} కోట్లు"
        if suffix in ("కి", "కు"):
            res = f"{res}కి"
        elif suffix in ("లో", "నుంచి", "వరకు"):
            res = f"{res} {suffix}"
        return res

    crore_pattern = re.compile(
        r"(?<![A-Za-z0-9\u0C00-\u0C7F])(\d+(?:\.\d+)?)\s*(?:crores?|cr|కోట్లు|కోట్ల|కోటి)(?:\s*(కి|కు|లో|నుంచి|వరకు))?(?![A-Za-z0-9\u0C00-\u0C7F])",
        re.IGNORECASE | re.UNICODE,
    )
    text = crore_pattern.sub(_replace_crore, text)

    # Pattern: Lakhs (e.g. 95 lakhs, 95L, 5 lakh, 50 లక్షలు, 1.5 లక్షలు)
    def _replace_lakh(m: re.Match) -> str:
        raw_val = m.group(1)
        suffix = m.group(2) or ""
        if "." in raw_val:
            val = float(raw_val)
            int_part = int(val)
            if int_part > 0 and val - int_part == 0.5:
                res = f"{number_to_telugu(int_part)}న్నర లక్షలు"
            else:
                res = number_to_telugu(round(val * 100000))
        else:
            int_val = int(raw_val)
            res = "ఒక లక్ష" if int_val == 1 else f"{number_to_telugu(int_val)} లక్షలు"
        if suffix in ("కి", "కు"):
            res = f"{res}కి"
        elif suffix in ("లో", "నుంచి", "వరకు"):
            res = f"{res} {suffix}"
        return res

    lakh_pattern = re.compile(
        r"(?<![A-Za-z0-9\u0C00-\u0C7F])(\d+(?:\.\d+)?)\s*(?:lakhs?|lacs?|lac|L|లక్షలు|లక్షల|లక్ష)(?:\s*(కి|కు|లో|నుంచి|వరకు))?(?![A-Za-z0-9\u0C00-\u0C7F])",
        re.IGNORECASE | re.UNICODE,
    )
    text = lakh_pattern.sub(_replace_lakh, text)

    # Currency symbol with formatted number: ₹ 7,600 or Rs. 7,600
    def _replace_currency(m: re.Match) -> str:
        num_str = m.group(1).replace(",", "")
        if num_str.isdigit():
            return f"{number_to_telugu(int(num_str))} రూపాయలు"
        return m.group(0)

    curr_pattern = re.compile(r"(?:₹|rs\.?|inr)\s*(\d+(?:,\d+)*(?:\.\d+)?)", re.IGNORECASE)
    text = curr_pattern.sub(_replace_currency, text)

    return normalize_amount_units(text)


EN_DIGITS = "జీరో వన్ టూ త్రీ ఫోర్ ఫైవ్ సిక్స్ సెవెన్ ఎయిట్ నైన్".split()
PHONE = re.compile(r"(?<![\d,.₹])(?:\+?91[\s-]?|0[\s-]?)?([6-9](?:[\s-]?\d){9})(?![\s-]?\d|[.,]\d)")


def _say_group(group: str) -> str:
    """Speak an Indian mobile-number group using English digit names in Telugu script."""
    return " ".join(
        f"డబుల్ {EN_DIGITS[int(match[1])]}" if len(match[0]) == 2 else EN_DIGITS[int(match[1])]
        for match in re.finditer(r"(\d)\1?", group)
    )


def speak_phone_numbers(text: str) -> str:
    """Read Indian mobile numbers as five two-digit groups without affecting prices or pincodes."""
    def speak(match: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", match[1])
        return ", ".join(_say_group(digits[i:i + 2]) for i in range(0, len(digits), 2))

    return PHONE.sub(speak, text)


# English number words before an amount unit ("seven lakhs", "twenty five thousand"): turned into digits so
# normalize_prices speaks the whole amount in Telugu, never "ఏడు lakhs" or "seven లక్షలు".
_EN_ONES = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
_EN_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_EN_AMOUNT = re.compile(
    r"\b(?:(" + "|".join(_EN_TENS) + r")(?:[\s-]+(" + "|".join(k for k in _EN_ONES if _EN_ONES[k] < 10) + r"))?|("
    + "|".join(_EN_ONES) + r"))\s+(lakhs?|lacs?|crores?|thousand)\b",
    re.IGNORECASE,
)

_EN_NUM_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}

_WORDS_REGEX = r"(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)"
_SCALE_REGEX = r"(?:hundred|thousand|thousands)"
_TOKEN = rf"(?:{_WORDS_REGEX}|{_SCALE_REGEX}|and)"
_EN_PHRASE_PATTERN = re.compile(
    rf"\b(?:{_WORDS_REGEX}[\s-]+)*(?:{_SCALE_REGEX})(?:[\s-]+{_TOKEN})*\b",
    re.IGNORECASE,
)

def parse_english_number_phrase(phrase: str) -> int:
    tokens = re.split(r"[\s-]+", phrase.lower().strip())
    while tokens and tokens[-1] == "and":
        tokens.pop()
    total = 0
    current = 0
    for tok in tokens:
        if tok == "and":
            continue
        if tok in _EN_NUM_WORDS:
            current += _EN_NUM_WORDS[tok]
        elif tok == "hundred":
            current = (current if current != 0 else 1) * 100
        elif tok in ("thousand", "thousands"):
            current = (current if current != 0 else 1) * 1000
            total += current
            current = 0
        else:
            return -1
    return total + current


TELUGU_MONTHS = {
    1: "జనవరి", 2: "ఫిబ్రవరి", 3: "మార్చి", 4: "ఏప్రిల్", 5: "మే", 6: "జూన్", 7: "జూలై", 8: "ఆగస్టు",
    9: "సెప్టెంబర్", 10: "అక్టోబర్", 11: "నవంబర్", 12: "డిసెంబర్",
}
_ISO_DATE = re.compile(r"\b(20\d\d)-(0?[1-9]|1[0-2])-(0?[1-9]|[12]\d|3[01])\b")


def english_amounts_to_digits(text: str) -> str:
    # First convert compound phrases with hundred/thousand (e.g. "nine hundred and ninety nine" -> 999)
    def _sub_phrase(m: re.Match) -> str:
        val = parse_english_number_phrase(m.group(0))
        return str(val) if val != -1 else m.group(0)

    text = _EN_PHRASE_PATTERN.sub(_sub_phrase, text)

    # Next convert "twenty five thousand" or "seven lakhs"
    def _sub(m: re.Match) -> str:
        n = _EN_TENS[m.group(1).lower()] + _EN_ONES[m.group(2).lower()] if m.group(1) and m.group(2) else (
            _EN_TENS[m.group(1).lower()] if m.group(1) else _EN_ONES[m.group(3).lower()]
        )
        return f"{n} {m.group(4)}"

    return _EN_AMOUNT.sub(_sub, text)


_TELUGU_DIGIT_MAP = {
    "ఒకటి": 1, "ఒక": 1, "రెండు": 2, "మూడు": 3, "నాలుగు": 4,
    "ఐదు": 5, "ఆరు": 6, "ఏడు": 7, "ఎనిమిది": 8, "తొమ్మిది": 9, "పది": 10,
}


def normalize_hybrid_telugu_amounts(text: str) -> str:
    """Fixes hybrid Telugu number outputs from LLMs, such as:
    - 'ఒకటి వేలు 999' -> '1999'
    - 'నాలుగు వేలు 500' -> '4500'
    - 'ఒకటి వేలు' -> 'వెయ్యి'
    """
    def _comb(m: re.Match) -> str:
        word = m.group(1)
        rem = int(m.group(2))
        multiplier = _TELUGU_DIGIT_MAP.get(word, 1)
        return str(multiplier * 1000 + rem)

    text = re.sub(
        r"(?<![\u0C00-\u0C7F])(ఒకటి|ఒక|రెండు|మూడు|నాలుగు|ఐదు|ఆరు|ఏడు|ఎనిమిది|తొమ్మిది)\s+(?:వేలు|వేల)\s*(\d{1,3})(?![\u0C00-\u0C7F])",
        _comb,
        text,
    )
    text = re.sub(r"(?<![\u0C00-\u0C7F])ఒకటి\s+(?:వేలు|వేల)(?![\u0C00-\u0C7F])", "వెయ్యి", text)
    return text


# An English unit left after a Telugu number word ("ఏడు lakhs", "యాభై thousand", "రెండు crores") becomes Telugu,
# and an amount before రూపాయలు takes its joined form ("నలభై ఐదు వేల రూపాయలు").
_UNIT_WORDS: List[Tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?<![A-Za-z])(?:lakhs?|lacs?)(?![A-Za-z])", re.IGNORECASE), "లక్షలు"),
    (re.compile(r"(?<![A-Za-z])crores?(?![A-Za-z])", re.IGNORECASE), "కోట్లు"),
    (re.compile(r"(?<![A-Za-z])thousands?(?![A-Za-z])", re.IGNORECASE), "వేలు"),
    (re.compile(r"(?<![A-Za-z])(?:rupees|rs\.?)(?![A-Za-z])", re.IGNORECASE), "రూపాయలు"),
]


def normalize_amount_units(text: str) -> str:
    for pattern, telugu in _UNIT_WORDS:
        text = pattern.sub(telugu, text)
    text = re.sub(r"ఒక(?:టి)?\s+లక్షలు", "ఒక లక్ష", text)
    text = re.sub(r"ఒక(?:టి)?\s+కోట్లు", "ఒక కోటి", text)
    text = re.sub(r"(లక్ష|కోట్)లు\s*లో(?![\u0C00-\u0C7F])", r"\1ల్లో", text)  # "లక్షలు లో" -> "లక్షల్లో"
    # Joined form before రూపాయలు and postpositions: "ఏడు లక్షల వరకు", "నలభై ఐదు వేల రూపాయలు"
    return re.sub(r"(వే|వంద|లక్ష|కోట్)లు\s+(రూపాయలు|వరకు|లోపు|లోపల|పైన|పైనే|నుంచి|నుండి|దాకా)", r"\1ల \2", text)


def number_to_telugu_area(n: int) -> str:
    """Converts square footage number into natural spoken Telugu adjectival words."""
    if n == 1500:
        return "పదిహేను వందల"
    if n == 1200:
        return "పన్నెండు వందల"
    if n == 1300:
        return "పదమూడు వందల"
    if n == 1400:
        return "పద్నాలుగు వందల"
    if n == 1600:
        return "పదహారు వందల"
    if n == 1700:
        return "పదిహేడు వందల"
    if n == 1800:
        return "పద్దెనిమిది వందల"
    if n == 1900:
        return "పంతొమ్మిది వందల"
    words = number_to_telugu(n)
    if words.endswith("వందలు"):
        return words[:-5] + "వందల"
    if words.endswith("వేలు"):
        return words[:-4] + "వేల"
    return words


_LATIN_SQFT = r"(?:sq\.?\s*ft\.?|sqft|sft|square\s+feet|square\s+foot)"
_TELUGU_SQFT = r"చ\.?\s*అ\.?"
_SQFT_EN = "స్క్వేర్ ఫీట్"  # what people say on the phone; "చదరపు అడుగులు" only where the text wrote చ.అ.


def normalize_square_feet(text: str) -> str:
    """Square feet as people say it: "1500 sqft" -> "పదిహేను వందల స్క్వేర్ ఫీట్". The Telugu abbreviation చ.అ.
    stays Telugu: "1500 చ.అ." -> "పదిహేను వందల చదరపు అడుగులు"."""
    # "per sq ft", "sqft కి" -> "స్క్వేర్ ఫీట్‌కి"; "చ.అ.కి" -> "చదరపు అడుగుకి"
    text = re.sub(rf"\bper\s+{_LATIN_SQFT}\b", f"{_SQFT_EN}\u200cకి", text, flags=re.IGNORECASE)
    text = re.sub(rf"(?<![A-Za-z0-9\u0C00-\u0C7F]){_TELUGU_SQFT}\s*(?:కి|కు)(?![A-Za-z0-9\u0C00-\u0C7F])", "చదరపు అడుగుకి", text)
    text = re.sub(rf"\b{_LATIN_SQFT}\s*(?:కి|కు)\b", f"{_SQFT_EN}\u200cకి", text, flags=re.IGNORECASE)
    text = re.sub(rf"\b{_LATIN_SQFT}\s*లో\b", f"{_SQFT_EN}\u200cలో", text, flags=re.IGNORECASE)

    # Numbers / ranges preceding square feet (e.g. 1500 sqft, 1245-1340 sqft, 1500 చ.అ.)
    def _replace_sqft_num(m: re.Match) -> str:
        raw_num = m.group(1).strip()
        suffix = m.group(3) or ""
        if m.group(2).startswith("చ"):
            unit = "చదరపు అడుగులకి" if suffix in ("కి", "కు") else ("చదరపు అడుగుల్లో" if suffix == "లో" else "చదరపు అడుగులు")
        else:
            unit = f"{_SQFT_EN}\u200cకి" if suffix in ("కి", "కు") else (f"{_SQFT_EN}\u200cలో" if suffix == "లో" else _SQFT_EN)
        if re.search(r"\s*(?:నుంచి|నుండి|-|–)\s*", raw_num):
            parts = re.split(r"\s*(?:నుంచి|నుండి|-|–)\s*", raw_num)
            return f"{number_to_telugu_area(int(parts[0]))} నుంచి {number_to_telugu_area(int(parts[1]))} {unit}"
        return f"{number_to_telugu_area(int(raw_num))} {unit}"

    num_pattern = re.compile(
        rf"(\d+(?:\s*(?:నుంచి|నుండి|-|–)\s*\d+)?)\s*({_LATIN_SQFT}|{_TELUGU_SQFT})(?:\s*(కి|కు|లో))?(?![A-Za-z0-9\u0C00-\u0C7F])",
        re.IGNORECASE | re.UNICODE,
    )
    text = num_pattern.sub(_replace_sqft_num, text)

    # Standalone abbreviations "చ.అ." or "చ.అ" -> "చదరపు అడుగులు"
    text = re.sub(rf"(?<![A-Za-z0-9\u0C00-\u0C7F]){_TELUGU_SQFT}(?![A-Za-z0-9\u0C00-\u0C7F])", "చదరపు అడుగులు", text)
    # Standalone "sq ft", "sqft", "sft", "square feet" -> "స్క్వేర్ ఫీట్"
    text = re.sub(rf"\b{_LATIN_SQFT}\b", _SQFT_EN, text, flags=re.IGNORECASE)
    return text


def normalize_measurements_and_percentages(text: str) -> str:
    """Normalizes percentages (80%), kilometers (4 km), minutes (10 mins), and floors (20 floors) into Telugu words."""

    # Percentages: 80% -> ఎనభై శాతం, 75.5% -> డెబ్బై ఐదున్నర శాతం
    def _replace_percent(m: re.Match) -> str:
        raw_val = m.group(1)
        if "." in raw_val:
            parts = raw_val.split(".")
            int_p = int(parts[0])
            if parts[1] == "5":
                return f"{number_to_telugu(int_p)}న్నర శాతం"
            return f"{number_to_telugu(int_p)} పాయింట్ {number_to_telugu(int(parts[1]))} శాతం"
        val = int(raw_val)
        return f"{number_to_telugu(val)} శాతం"

    text = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:%|percent\b)", _replace_percent, text, flags=re.IGNORECASE)

    # Kilometers: 10 km -> పది కిలోమీటర్లు, 4.5 km -> నాలుగున్నర కిలోమీటర్లు, కి.మీ.కి -> కిలోమీటర్లకి
    def _format_decimal_unit(raw_val: str, unit_phrase: str, half_words: dict[str, str]) -> str:
        if raw_val in half_words:
            return f"{half_words[raw_val]} {unit_phrase}"
        if "." in raw_val:
            whole, frac = raw_val.split(".", 1)
            return f"{number_to_telugu(int(whole))} పాయింట్ {number_to_telugu(int(frac))} {unit_phrase}"
        return f"{number_to_telugu(int(raw_val))} {unit_phrase}"

    _km_halves = {"4.5": "నాలుగున్నర", "2.5": "రెండున్నర", "1.5": "ఒకటిన్నర"}

    def _replace_km(m: re.Match) -> str:
        suffix = m.group(2) or ""
        suffix_str = "కిలోమీటర్లకి" if suffix in ("కి", "కు") else "కిలోమీటర్లు"
        return _format_decimal_unit(m.group(1), suffix_str, _km_halves)

    text = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:km|kms|kilometers?|కి\.మీ\.)(?:\s*(కి|కు))?(?!\w)", _replace_km, text, flags=re.IGNORECASE)
    # Standalone కి.మీ.కి -> కిలోమీటర్లకి, కి.మీ. -> కిలోమీటర్లు (require dots to avoid corrupting Telugu words ending in కి followed by pronoun మీ)
    text = re.sub(r"(?<![\u0C00-\u0C7F])కి\.మీ\.\s*(?:కి|కు)\b", "కిలోమీటర్లకి", text)
    text = re.sub(r"(?<![\u0C00-\u0C7F])కి\.మీ\.(?![\u0C00-\u0C7F])", "కిలోమీటర్లు", text)

    # Minutes: 10 mins, 20 minutes, 10 mins ki -> పది నిమిషాలకి
    def _replace_mins(m: re.Match) -> str:
        val = int(m.group(1))
        suffix = m.group(2) or ""
        if suffix in ("కి", "కు"):
            return f"{number_to_telugu(val)} నిమిషాలకి"
        if suffix == "లో":
            return f"{number_to_telugu(val)} నిమిషాల్లో"
        return f"{number_to_telugu(val)} నిమిషాలు"

    text = re.sub(
        r"\b(\d+)\s*(?:mins?|minutes?)(?:\s*(కి|కు|లో))?(?![A-Za-z0-9\u0C00-\u0C7F])",
        _replace_mins,
        text,
        flags=re.IGNORECASE,
    )

    # Floors: G+20 అంతస్తులు -> జీ ప్లస్ ఇరవై అంతస్తులు, 20 floors -> ఇరవై ఫ్లోర్లు, 12th floor -> పన్నెండవ ఫ్లోర్
    def _replace_g_plus(m: re.Match) -> str:
        val = int(m.group(1))
        return f"జీ ప్లస్ {number_to_telugu(val)}"

    text = re.sub(r"\bG\s*\+\s*(\d+)\b", _replace_g_plus, text, flags=re.IGNORECASE)

    def _replace_floor_count(m: re.Match) -> str:
        val = int(m.group(1))
        return f"{number_to_telugu(val)} ఫ్లోర్లు"

    text = re.sub(r"\b(\d+)\s*floors?\b", _replace_floor_count, text, flags=re.IGNORECASE)

    def _replace_ordinal_floor(m: re.Match) -> str:
        val = int(m.group(1))
        return f"{number_to_telugu(val)}వ ఫ్లోర్"

    text = re.sub(r"\b(\d+)(?:st|nd|rd|th)\s*floor\b", _replace_ordinal_floor, text, flags=re.IGNORECASE)

    _acre_halves = {**_km_halves, "3.5": "మూడున్నర"}

    # Acres: 4.5 acres -> నాలుగున్నర ఎకరాలు
    def _replace_acres(m: re.Match) -> str:
        return _format_decimal_unit(m.group(1), "ఎకరాలు", _acre_halves)

    text = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:acres?)\b", _replace_acres, text, flags=re.IGNORECASE)

    return text


def normalize_dictionary_words(text: str) -> str:
    """Replaces English real-estate, medical, BFSI, EdTech, and Auto terms with Telugu script."""
    names = _CALL_NAMES.get() or {}
    all_dicts = [
        *sorted(names.items(), key=lambda kv: -len(kv[0])),
        *BFSI_DICTIONARY,
        *EDTECH_DICTIONARY,
        *AUTO_DICTIONARY,
        *MEDICAL_DICTIONARY,
        *REAL_ESTATE_DICTIONARY,
    ]
    for eng, tel in sorted(all_dicts, key=lambda kv: -len(kv[0])):
        # Bounded by Latin letters/digits only, so "Vijayawadaలో" (a Telugu suffix glued on) matches too.
        pattern = re.compile(rf"(?<![A-Za-z0-9]){re.escape(eng)}(?![A-Za-z0-9])", re.IGNORECASE)
        text = pattern.sub(tel, text)
    return text


def normalize_plain_numbers(text: str) -> str:
    """Converts remaining standalone numbers (like flat numbers, years, counts) to Telugu words."""

    def _replace_num(m: re.Match) -> str:
        raw = m.group(0)
        digits = raw.replace(",", "")
        if "," not in raw and (len(digits) >= 10 or (len(digits) > 1 and digits.startswith("0"))):
            return " ".join(TELUGU_UNITS[int(d)] for d in digits)
        val = int(digits)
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
    time_ampm_present = bool(re.search(r"\b\d{1,2}(?::\d{2})?\s*(?:am|pm)\b", text, re.IGNORECASE))
    filtered_words = [w for w in words if not (time_ampm_present and w in ("am", "pm"))]
    eng_matches = sum(1 for w in filtered_words if w in ENGLISH_STOPWORDS)
    if eng_matches >= 2 or (len(filtered_words) >= 1 and eng_matches / len(filtered_words) >= 0.4):
        return "en-IN"

    return default


# The language the agent is speaking in this call ({"lang": "te-IN"}), bound once per call in the call's task
# context (all of its tasks share the same dict; an in-call language switch updates it).
_SPEECH_LANGUAGE: ContextVar[Optional[dict]] = ContextVar("speech_language", default=None)


def bind_speech_language(holder: dict) -> None:
    _SPEECH_LANGUAGE.set(holder)


# This call's names in Telugu script ({"Demo Builders": "డెమో బిల్డర్స్"}), bound like the speech language. Filled
# once the transliteration arrives; until then the dict is empty.
_CALL_NAMES: ContextVar[Optional[dict]] = ContextVar("call_names", default=None)


def bind_call_names(names: dict) -> None:
    _CALL_NAMES.set(names)


def _call_language() -> Optional[str]:
    holder = _SPEECH_LANGUAGE.get()
    return str(holder.get("lang") or "") if holder else None


_AMOUNT_CUE = re.compile(
    r"₹\s*\d|\b(?:rs\.?|inr)\s*\d|\b(?:lakhs?|lacs?|crores?|rupees?|thousand|million)\b"
    r"|\d\s*(?:lakhs?|lacs?|crores?|cr|rupees?|thousand|million)\b"
    r"|^(?:the price is|budget is around)\s+\d",
    re.IGNORECASE,
)


def _telugu_speech_boundaries(text: str) -> str:
    """Restore lost word breaks in mixed-script speech without splitting numbers or URLs."""
    text = re.sub(r"(?<=[,\u0964])(?=[A-Za-z\u0c00-\u0c7f])", " ", text)
    text = re.sub(r"(?<=[\u0c00-\u0c7f])(?=[a-zA-Z])|(?<=[a-zA-Z])(?=చే|అవు|ఉంటు|ఇస్త)", " ", text)
    text = re.sub(r"\bjointventures?\b", lambda m: m[0][:5] + " " + m[0][5:], text, flags=re.I)
    text = re.sub(r"(కన్ఫర్మ్|షేర్|కాల్|రిలీజ్|మానిటర్)(?=చే|అవు)", r"\1 ", text)
    text = text.replace("వాయిస్విని", "వాయిస్ విని").replace("ప్రాజెక్ట్లో", "ప్రాజెక్ట్ లో")
    text = re.sub(r"(అవుతుంది|చేస్తాము|ఉంటుంది)\s*అలాగే", r"\1. అలాగే", text)
    return text


def normalize_text(text: str, *, language: Optional[str] = None) -> str:
    """Master normalization function.

    If text is detected as Telugu (te-IN), converts English words, BHKs, prices,
    times, square feet, percentages, and digits into natural spoken Telugu script.
    If text is detected as non-Telugu (Hindi, Kannada, Tamil, English, etc.), cleans
    extraneous whitespace while preserving native script and vocabulary cleanly.
    """
    if not text:
        return ""

    # 0. Sanitize markdown / JSON / raw artifacts and scrub literal translation idioms
    text = sanitize_for_tts(text)
    text = speak_phone_numbers(text)
    text = normalize_phrase_idioms(text)

    lang = detect_text_language(text, default="te-IN")
    call_lang = language or _call_language()
    # Keep complete English replies (including names) intact. Amounts and short
    # fragments in a Telugu turn need Telugu pronunciation regardless of chunking.
    if lang == "en-IN" and call_lang and call_lang.lower().startswith("te"):
        if _AMOUNT_CUE.search(text) or len(re.findall(r"[A-Za-z]+", text)) < 4:
            lang = "te-IN"
    elif call_lang and not call_lang.lower().startswith("te") and not re.search(r"[\u0C00-\u0C7F]", text):
        lang = call_lang  # an English (or other) call: never turn its words into Telugu script
    if lang != "te-IN":
        if lang.lower().startswith(("en", "hi")):
            return normalize_indian_speech(text, lang)
        return re.sub(r"\s+", " ", text).strip()

    normalized = clean_price_punctuation(_telugu_speech_boundaries(text.strip()), language="te-IN")
    # Restrict spoken prefixes to numeric amounts, preserving qualifiers.
    normalized = re.sub(
        r"^the price is\s+(?=(?:₹\s*|Rs\.?\s*)?\d)", "ధర ", normalized, flags=re.IGNORECASE
    )
    normalized = re.sub(
        r"^budget is around\s+(?=(?:₹\s*|Rs\.?\s*)?\d)", "బడ్జెట్ దాదాపు ", normalized, flags=re.IGNORECASE
    )

    # 1. Normalize BHK configurations first
    normalized = normalize_bhk(normalized)

    # 1b. Normalize common real estate acronyms and abbreviations (ORR, HMDA, RERA, SBI, etc.)
    normalized = normalize_real_estate_abbreviations(normalized)

    # 1c. Normalize medical acronyms and clinical terms (ECG, MRI, CT scan, BP, CBP, LFT, KFT, OPD, etc.)
    normalized = normalize_medical_terms(normalized)

    # 2. Normalize times (4 PM, 11 AM, 4:30 PM)
    normalized = normalize_times(normalized)

    # 2b. A date as the booking tool writes it (2026-11-08) is said the way people say it: "నవంబర్ ఎనిమిది"
    normalized = _ISO_DATE.sub(lambda m: f"{TELUGU_MONTHS[int(m.group(2))]} {number_to_telugu(int(m.group(3)))}", normalized)

    # 3. Normalize prices (lakhs, crores, currency), English number words first. A range "85-95 lakhs" is said
    # "85 నుంచి 95" (a dash between numbers is read badly); dates like 2026-10-02 are left alone.
    normalized = english_amounts_to_digits(normalized)
    normalized = normalize_hybrid_telugu_amounts(normalized)
    normalized = re.sub(r"(?<![\d-])(\d{1,4}(?:\.\d+)?)\s*[-–]\s*(\d{1,4}(?:\.\d+)?)(?![\d-])", r"\1 నుంచి \2", normalized)
    normalized = normalize_prices(normalized)
    # Standalone numbers, scores (CIBIL 750), and raw currency (₹ 25,000)
    normalized = normalize_standalone_numbers_and_currency(normalized, lang="te-IN")
    # "వన్ కోటి" (the LLM echoing "1 crore") is said "ఒక కోటి"
    normalized = re.sub(r"(?<![\u0C00-\u0C7F])వన్\s+కోటి", "ఒక కోటి", normalized)

    # 4. Normalize square feet
    normalized = normalize_square_feet(normalized)

    # 5. Normalize percentages and distances
    normalized = normalize_measurements_and_percentages(normalized)

    # 6. Apply real-estate English words dictionary
    normalized = normalize_dictionary_words(normalized)

    # 7. Convert any remaining plain numbers
    normalized = normalize_plain_numbers(normalized)
    normalized = normalize_amount_units(normalized)

    # Clean up double spaces
    normalized = re.sub(r"\s+", " ", normalized).strip()

    # English words still in a Telugu reply make the voice switch accent. Keep logs content-free.
    leftover = re.findall(r"[A-Za-z][A-Za-z'-]*", normalized)
    if leftover:
        logger.info("[Leftover English] count=%d", len(leftover))

    return normalized


# Convenience aliases for speech normalization
normalize_telugu_speech = normalize_text


def normalize_speech(text: str, language: Optional[str] = None) -> str:
    """Normalize text for TTS in the specified language without altering underlying data."""
    if not text:
        return ""
    selected = (language or _call_language() or "").strip()
    lang = selected or "te-IN"
    cleaned_input = clean_price_punctuation(text, language=lang)
    if lang.lower().startswith("te"):
        return normalize_text(cleaned_input, language=selected or None)
    if lang.lower().startswith(("en", "hi")):
        return normalize_indian_speech(cleaned_input, lang)
    return sanitize_for_tts(cleaned_input)


TELUGU_COMBINING_MARKS = {
    chr(cp)
    for cp in range(0x0C00, 0x0C80)
    if unicodedata.category(chr(cp)) in ("Mn", "Mc", "Me") or chr(cp) == "\u0C4D"
}


def _safe_split_boundary(buffer: str, idx: int) -> int:
    """Ensures split index does not cut across a Telugu vowel mark, virama, or conjunct."""
    # Advance past any combining marks following idx
    while idx < len(buffer) and buffer[idx] in TELUGU_COMBINING_MARKS:
        idx += 1
    # If the character immediately before was a virama, advance past the next consonant/vowel
    while idx < len(buffer) and buffer[idx - 1] == "\u0C4D":
        idx += 1
        while idx < len(buffer) and buffer[idx] in TELUGU_COMBINING_MARKS:
            idx += 1
    return idx


def _sentence_end(buffer: str) -> int:
    """Index of the first sentence end, or -1. The point of a decimal ("1.2") is not one, and "1." at the very end
    of the buffer waits for the next characters (it may become "1.2")."""
    for i, ch in enumerate(buffer):
        if ch in "!?।॥":
            return i
        if ch == "." and not (i > 0 and buffer[i - 1].isdigit() and (i + 1 == len(buffer) or buffer[i + 1].isdigit())):
            return i
    return -1


def _clean_tts_chunk(text: str) -> str:
    """Pre-TTS safety cleanup.

    1. Applies phrase-level idiom scrubbing across Telugu, Hindi, Tamil, and Kannada.
    2. Replaces 'గంటలకి' with 'గంటలకు' to prevent Sarvam normalizer misinterpreting 'కి'
       after a time/hour number as the abbreviation 'కి.మీ.' ('కిలోమీటర్లు').
    3. Applies bookish-to-spoken colloquial scrubbing so formal literary Telugu words
       become natural spoken Tenglish before reaching TTS.
    4. Collapses any duplicate 'అండి అండి' created by dictionary/bookish substitution.
    """
    if not text:
        return ""
    cleaned = normalize_phrase_idioms(text)
    cleaned = re.sub(r"గంటలకి", "గంటలకు", cleaned)
    cleaned = normalize_bookish_to_spoken(cleaned)
    return re.sub(r"(అండి)(?:[\s,।!?]+\1)+", r"\1", cleaned)


async def live_speech_transform(text_stream: AsyncIterable[str]) -> AsyncIterable[str]:
    """LiveKit concatenates chunks verbatim. Restore the space stripped by clause cleanup."""
    first = True
    async for clause in normalizer_transform(text_stream):
        if clause:
            yield clause if first else " " + clause
            first = False


async def normalizer_transform(text_stream: AsyncIterable[str]) -> AsyncIterable[str]:
    """Buffers streaming token fragments into complete clauses/sentences before sending to TTS.

    Ensures opening acknowledgements and complete sentences are sent to TTS immediately
    the moment their punctuation arrives, preventing merging into subsequent long sentences.
    Applies pure Telugu script normalization to all emitted chunks while strictly preserving
    Telugu multi-byte grapheme clusters and combining vowel signs.
    """
    buffer = ""
    emitted_any = False
    clause_endings = {",", ";", "\n", "—"}

    async for chunk in text_stream:
        if not chunk:
            continue
        buffer += chunk

        # Immediately split and yield complete sentences as their own chunks
        while (earliest_idx := _sentence_end(buffer)) >= 0:
            split_idx = _safe_split_boundary(buffer, earliest_idx + 1)
            sentence = buffer[:split_idx]
            buffer = buffer[split_idx:]

            normalized = normalize_text(sentence)
            if normalized:
                emitted_any = True
                yield _clean_tts_chunk(normalized)

        # If buffer ends at a clause boundary (commas, semicolons, dashes)
        # Allows first phrase to emit from 8 chars (e.g. "సరే అండి,") so speech begins immediately
        if (
            len(buffer) >= (8 if not emitted_any else 35)
            and any(buffer.rstrip().endswith(p) for p in clause_endings)
            and not re.search(r"\d[\d\s,+-]*$", buffer)
        ):
            if not buffer or (buffer[-1] not in TELUGU_COMBINING_MARKS and buffer[-1] != "\u0C4D"):
                normalized = normalize_text(buffer)
                if normalized:
                    emitted_any = True
                    yield _clean_tts_chunk(normalized)
                buffer = ""
                continue

        # Check for conjunction boundary at the end of phrase (e.g. " ... మరియు ")
        if len(buffer) >= 15 and not emitted_any:
            conj_match = re.search(r"\s+(?:మరియు|కానీ|అలాగే|కాబట్టి|సో|और|लेकिन|किन्तु|மற்றும்|ஆனால்|ಮತ್ತು|ಆದರೆ)\s*$", buffer)
            if conj_match and (buffer[-1] not in TELUGU_COMBINING_MARKS and buffer[-1] != "\u0C4D"):
                normalized = normalize_text(buffer)
                if normalized:
                    emitted_any = True
                    yield _clean_tts_chunk(normalized)
                buffer = ""
                continue

        # If buffer gets long without punctuation (>= 35 chars for opening phrase, >= 75 for later phrases),
        # split at the last safe word boundary to avoid dead air
        threshold = 35 if not emitted_any else 75
        if len(buffer) >= threshold and " " in buffer and not re.search(r"\d[\d\s,+-]*$", buffer):
            last_space = buffer.rfind(" ")
            split_idx = _safe_split_boundary(buffer, last_space)
            clause = buffer[:split_idx]
            buffer = buffer[split_idx:].lstrip()
            normalized = normalize_text(clause)
            if normalized:
                emitted_any = True
                yield _clean_tts_chunk(normalized)

    # Flush any remaining buffer when stream finishes
    if buffer.strip():
        normalized = normalize_text(buffer)
        if normalized:
            yield _clean_tts_chunk(normalized)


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


# Bookish / formal Telugu words to spoken colloquial Tenglish.
# Used by normalize_bookish_to_spoken to keep voice natural for phone calls.
BOOKISH_TO_SPOKEN_MAP: List[Tuple[str, str]] = [
    # Multi-word and longer phrases first
    ("ఒక లక్ష యాభై వేల రూపాయలు", "1.5 Lakhs"),
    ("ఒక లక్ష యాభై వేలు", "1.5 Lakhs"),
    ("నిర్ణయించుకోకపోయినా", "డిసైడ్ అవ్వకపోయినా"),
    ("నిర్ణయించుకోలేదు", "డిసైడ్ అవ్వలేదు"),
    ("నివాస సముదాయం", "ప్రాజెక్ట్"),
    ("శుభ సాయంత్రం", "గుడ్ ఈవెనింగ్ అండి"),
    ("నిస్సందేహంగా", "డెఫినెట్ గా"),
    ("సంప్రదించండి", "కాల్ చేయండి"),
    ("నిర్ధారించండి", "కన్ఫర్మ్ చేయండి"),
    ("సందర్శించండి", "విజిట్ చేయండి"),
    ("అనుమతించండి", "చూడండి"),
    ("తెలియజేయండి", "చెప్పండి"),
    ("ధన్యవాదాలు", "థాంక్స్ అండి"),
    ("ముఖ్యమైన ఫీచర్స్", "కీ ఫీచర్స్"),
    ("ముఖ్యమైన ఫీచర్లు", "కీ ఫీచర్స్"),
    ("సదుపాయాలు", "ఎమినిటీస్"),
    ("అనుకూలమైన", "కన్వీనియంట్"),
    ("వివరములు", "డీటెయిల్స్"),
    ("శుభోదయం", "గుడ్ మార్నింగ్ అండి"),
    ("ఖచ్చితంగా", "షూర్ అండి"),
    ("అందువల్ల", "అందుకే"),
    ("సమాచారం", "ఇన్ఫర్మేషన్"),
    ("అవకాశం", "ఛాన్స్"),
    ("నిర్మాణం", "కన్స్ట్రక్షన్"),
    ("ప్రస్తుతం", "ఇప్పుడు"),
    ("పని భారం", "వర్క్‌లోడ్"),
    ("నమస్కారం", "హలో అండి"),
    ("వివరాలు", "డీటెయిల్స్"),
    ("కావున", "సో"),
    ("వ్యవస్థ", "సిస్టమ్"),
    ("వేతనం", "శాలరీ"),
    ("వేతనాలు", "శాలరీలు"),
    # Short roots with boundary protection
    ("స్థలం", "లొకేషన్"),
    ("ధర", "ప్రైస్"),
]

# Pre-compiled regex patterns sorted by length descending with boundary matching for safety
BOOKISH_PATTERNS: List[Tuple[re.Pattern, str]] = [
    (
        re.compile(
            r"(?:^|(?<=[\s,;.!?।॥\(\)\[\]{}\"']))"
            + re.escape(bookish)
            + r"(?:$|(?=[\s,;.!?।॥\(\)\[\]{}\"']))"
        ),
        spoken,
    )
    for bookish, spoken in sorted(BOOKISH_TO_SPOKEN_MAP, key=lambda p: len(p[0]), reverse=True)
]


def normalize_bookish_to_spoken(text: str) -> str:
    """Replaces formal/bookish Telugu words with colloquial spoken Tenglish equivalents.

    Enforces whitespace/punctuation boundary matching and length-descending order
    so longer phrases match before roots, and short roots (e.g. 'ధర', 'స్థలం')
    never corrupt compound words like 'ధరణి' or 'సాధారణంగా'.
    """
    if not text:
        return ""
    result = text
    for pattern, spoken in BOOKISH_PATTERNS:
        result = pattern.sub(spoken, result)
    return re.sub(r"(అండి)(?:[\s,।!?]+\1)+", r"\1", result)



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
