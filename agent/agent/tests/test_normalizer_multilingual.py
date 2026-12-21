"""Unit tests for Phase 0 multi-industry, phrase idioms, numbers, and currency normalization."""

import pytest
from agent.normalizer import (
    BFSI_DICTIONARY,
    EDTECH_DICTIONARY,
    AUTO_DICTIONARY,
    PHRASE_IDIOM_SCRUBBER,
    normalize_phrase_idioms,
    normalize_standalone_numbers_and_currency,
    normalize_dictionary_words,
    normalize_text,
    normalizer_transform,
)


def test_phrase_idiom_scrubber_telugu():
    # 1. Robotic translation phrase replacements in Telugu
    text1 = "నేను మీకు ఎలా సహాయపడగలను? వివరాలు చెప్పండి."
    norm1 = normalize_phrase_idioms(text1)
    assert "చెప్పండి సార్, మీకు ఎలా హెల్ప్ చేయమంటారు" in norm1
    assert "ఎలా సహాయపడగలను" not in norm1

    text2 = "దయచేసి వేచి ఉండండి, నేను చెక్ చేస్తాను."
    norm2 = normalize_phrase_idioms(text2)
    assert "ఒక్క నిమిషం ఉండండి సార్" in norm2

    text3 = "మీ సమాచారం కోసం ధన్యవాదాలు."
    norm3 = normalize_phrase_idioms(text3)
    assert "డీటెయిల్స్ చెప్పినందుకు థాంక్స్ అండి" in norm3

    text4 = "ఇది మాట్లాడటానికి సరైన సమయమేనా?"
    norm4 = normalize_phrase_idioms(text4)
    assert "ఇప్పుడు మాట్లాడొచ్చా అండి, ఫ్రీయేనా" in norm4


def test_phrase_idiom_scrubber_hindi_tamil_kannada():
    # Hindi phrases
    hi_text = "मैं आपकी क्या सहायता कर सकती हूँ? कृपया प्रतीक्षा करें।"
    hi_norm = normalize_phrase_idioms(hi_text)
    assert "बताइए सर, मैं आपकी कैसे help कर सकती हूँ" in hi_norm
    assert "बस एक second रुकिए जी" in hi_norm

    # Tamil phrases
    ta_text = "நான் உங்களுக்கு எப்படி உதவ முடியும்? தயவுசெய்து காத்திருக்கவும்."
    ta_norm = normalize_phrase_idioms(ta_text)
    assert "சொல்லுங்க சார், உங்களுக்கு என்ன details வேணும்" in ta_norm
    assert "ஒரு நிமிஷம் இருங்க சார்" in ta_norm

    # Kannada phrases
    kn_text = "ನಾನು ನಿಮಗೆ ಹೇಗೆ ಸಹಾಯ ಮಾಡಬಹುದು? ದಯವಿಟ್ಟು ಕಾಯಿರಿ."
    kn_norm = normalize_phrase_idioms(kn_text)
    assert "ಹೇಳಿ ಸರ್, ನಿಮಗೆ ಯಾವ details ಬೇಕು" in kn_norm
    assert "ಒಂದು ನಿಮಿಷ ಇರಿ ಸರ್" in kn_norm


def test_currency_and_standalone_numbers():
    # Raw currency amounts
    curr1 = normalize_standalone_numbers_and_currency("మీ నెలవారీ EMI ₹ 25,000 అవుతుంది.")
    assert "ఇరవై ఐదు వేల రూపాయలు" in curr1

    curr2 = normalize_standalone_numbers_and_currency("ఫీజు Rs. 12,500 మాత్రమే.")
    assert "రూపాయలు" in curr2
    assert "Rs." not in curr2

    curr3 = normalize_standalone_numbers_and_currency("ప్రాసెసింగ్ ఛార్జీ INR 5,000 అవుతుంది.")
    assert "ఐదు వేల రూపాయలు" in curr3

    # CIBIL and Credit scores
    score1 = normalize_standalone_numbers_and_currency("మీ CIBIL 750 ఉంటే లోన్ ఈజీగా వస్తుంది.")
    assert "సిబిల్ ఏడు వందల యాభై" in score1

    score2 = normalize_standalone_numbers_and_currency("సిబిల్ స్కోర్ 720 కన్నా ఎక్కువ ఉండాలి.")
    assert "సిబిల్ ఏడు వందల ఇరవై" in score2


def test_pincode_and_phone_protection():
    # A six-digit amount is not guessed to be a pincode without an explicit label.
    amount_text = normalize_standalone_numbers_and_currency("మా బడ్జెట్ 500081 రూపాయలు.")
    assert "ఐదు సున్నా సున్నా సున్నా ఎనిమిది ఒకటి" not in amount_text

    # Explicitly labelled pincodes are spoken digit by digit.
    pin_text = normalize_standalone_numbers_and_currency("మా ఆఫీస్ పిన్ కోడ్ 500081.")
    assert " ".join(pin_text.split()) == "మా ఆఫీస్ పిన్ కోడ్ ఐదు సున్నా సున్నా సున్నా ఎనిమిది ఒకటి."


def test_multi_industry_dictionaries():
    # BFSI terms
    bfsi_text = "మీకు interest rate 8.5% తో personal loan మరియు home loan వస్తుంది."
    bfsi_norm = normalize_dictionary_words(bfsi_text)
    assert "ఇంట్రెస్ట్ రేట్" in bfsi_norm
    assert "పర్సనల్ లోన్" in bfsi_norm
    assert "హోమ్ లోన్" in bfsi_norm

    # EdTech terms
    ed_text = "NEET coaching కోసం demo class మరియు fee structure వివరాలు ఇస్తాను."
    ed_norm = normalize_dictionary_words(ed_text)
    assert "నీట్" in ed_norm
    assert "డెమో క్లాస్" in ed_norm
    assert "ఫీ స్ట్రక్చర్" in ed_norm

    # Auto terms
    auto_text = "ఈ car model కి on-road price ఎంత మరియు test drive ఎప్పుడు కావాలి?"
    auto_norm = normalize_dictionary_words(auto_text)
    assert "ఆన్ రోడ్ ప్రైస్" in auto_norm
    assert "టెస్ట్ డ్రైవ్" in auto_norm


@pytest.mark.asyncio
async def test_fast_clause_level_streaming_split():
    # Streaming clause split on first turn
    async def stream_input():
        yield "సరే అండి,"
        yield " మీకు ఏ మోడల్ కావాలి?"

    chunks = [c async for c in normalizer_transform(stream_input())]
    assert len(chunks) >= 2
    assert "సరే అండి," in chunks[0]
