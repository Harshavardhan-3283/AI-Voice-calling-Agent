"""Unit tests for the Telugu voice agent phonetic and script normalizer."""

import pytest
from agent.normalizer import (
    normalize_bhk,
    normalize_dictionary_words,
    normalize_measurements_and_percentages,
    normalize_medical_terms,
    normalize_prices,
    normalize_square_feet,
    normalize_text,
    normalize_times,
    normalizer_transform,
    number_to_telugu,
    speak_phone_numbers,
)


# 1-7: BHK normalization
def test_bhk_variants():
    assert "వన్ బీహెచ్కే" in normalize_bhk("1BHK")
    assert "వన్ బీహెచ్కే" in normalize_bhk("1 BHK")
    assert "టూ బీహెచ్కే" in normalize_bhk("2BHK")
    assert "టూ బీహెచ్కే" in normalize_bhk("2 BHK")
    assert "టూ బీహెచ్కే" in normalize_bhk("2-BHK")
    assert "త్రీ బీహెచ్కే" in normalize_bhk("3BHK")
    assert "త్రీ బీహెచ్కే" in normalize_bhk("3 BHK")
    assert "త్రీ బీహెచ్కే" in normalize_bhk("3 bhk")
    assert "త్రీ అండ్ హాఫ్ బీహెచ్కే" in normalize_bhk("3.5 BHK")
    assert "టూ అండ్ హాఫ్ బీహెచ్కే" in normalize_bhk("2.5 BHK")
    assert "ఫోర్ బీహెచ్కే" in normalize_bhk("4BHK")
    assert "బీహెచ్కే" in normalize_bhk("bhk")
    # Telugu number words before BHK or బీహెచ్కే ("3 BHK" issue fix)
    assert "త్రీ బీహెచ్కే" in normalize_bhk("మూడు BHK")
    assert "త్రీ బీహెచ్కే" in normalize_bhk("మూడు బీహెచ్కే")
    assert "త్రీ బీహెచ్కే" in normalize_bhk("మూడు బిహెచ్కే")
    assert "త్రీ బీహెచ్కే" in normalize_bhk("3 బీహెచ్కే")
    assert "త్రీ బీహెచ్కే" in normalize_bhk("3 బిహెచ్కే")
    assert "త్రీ బీహెచ్కే" in normalize_bhk("3 బిహెచ్\u200cకే")
    assert "టూ బీహెచ్కే" in normalize_bhk("రెండు బీహెచ్కే")
    # Suffix handling
    assert "త్రీ బీహెచ్కేకి" in normalize_bhk("3BHKకి")
    assert "త్రీ బీహెచ్కేలో" in normalize_bhk("3BHKలో")
    assert "త్రీ బీహెచ్కేలు" in normalize_bhk("3BHKలు")


# 8-15: Time normalization
def test_time_expressions():
    assert "సాయంత్రం నాలుగు గంటలకు" in normalize_times("4 PM")
    assert "ఉదయం పదకొండు గంటలకు" in normalize_times("11 AM")
    assert "సాయంత్రం నాలుగున్నర గంటలకు" in normalize_times("4:30 PM")
    assert "ఉదయం పదిన్నర గంటలకు" in normalize_times("10:30 AM")
    assert "మధ్యాహ్నం పన్నెండు గంటలకు" in normalize_times("12:00 PM")
    assert "మధ్యాహ్నం ఒంటి గంటలకు" in normalize_times("1 PM")
    assert "రాత్రి ఎనిమిది గంటలకు" in normalize_times("8:00 PM")
    # Preceding period deduplication & trailing suffix handling
    norm_prefixed = normalize_times("రేపు సాయంత్రం 4 PM కి")
    assert "సాయంత్రం సాయంత్రం" not in norm_prefixed
    assert "గంటలకు కి" not in norm_prefixed
    assert "సాయంత్రం నాలుగు గంటలకు" in norm_prefixed
    # 24h & standalone times (no AM/PM)
    norm_24h_range = normalize_times("10:00 నుంచి 18:00 వరకు")
    assert "ఉదయం పది గంటల నుంచి సాయంత్రం ఆరు గంటల వరకు" in norm_24h_range
    norm_24h_at = normalize_times("ఉదయం 10:00 కి")
    assert "ఉదయం పది గంటలకు" in norm_24h_at
    assert "ఉదయం ఉదయం" not in norm_24h_at
    # Spoken time ranges with AM/PM or Telugu period
    assert "ఉదయం పది గంటల నుంచి సాయంత్రం ఆరు గంటల వరకు" in normalize_times("10 AM నుంచి 6 PM వరకు")
    assert "ఉదయం పది గంటల నుంచి సాయంత్రం ఆరు గంటల వరకు" in normalize_times("ఉదయం 10 నుంచి సాయంత్రం 6 వరకు")


# 16-24: Price normalization (lakhs & crores)
def test_price_expressions():
    assert "తొంభై ఐదు లక్షలు" in normalize_prices("95 lakhs")
    assert "తొంభై ఐదు లక్షలు" in normalize_prices("95L")
    assert "ఐదు లక్షలు" in normalize_prices("5 lakhs")
    assert "ఒక కోటి ముప్పై లక్షలు" in normalize_prices("1.3 crore")
    assert "ఒక కోటి యాభై లక్షలు" in normalize_prices("1.5 crore")
    assert "ఒక కోటి ఐదు లక్షలు" in normalize_prices("1.05 crore")
    assert "ఒక కోటి ఐదు లక్షలు" in normalize_prices("1 crore 5 lakhs")
    assert "ఒక కోటి ముప్పై లక్షలు" in normalize_prices("1 crore 30 lakhs")
    assert "రెండు కోట్లు" in normalize_prices("2 crores")
    # Decimal lakh prices retain all fractional digits instead of rounding to tenths.
    assert normalize_prices("1.25 lakhs") == "ఒక లక్ష ఇరవై ఐదు వేలు"
    assert normalize_prices("1.75 lakhs") == "ఒక లక్ష డెబ్బై ఐదు వేలు"
    assert normalize_prices("2.95 lakhs") == "రెండు లక్షల తొంభై ఐదు వేలు"
    assert normalize_prices("1.5 lakhs") == "ఒకటిన్నర లక్షలు"
    # Telugu script price expressions with digits & ranges
    assert "యాభై లక్షలు" in normalize_prices("50 లక్షలు")
    assert "ఒక కోటి యాభై లక్షలు" in normalize_prices("1.5 కోట్లు")
    assert "ఒక కోటి ముప్పై లక్షల నుంచి ఒక కోటి యాభై ఐదు లక్షల వరకు" in normalize_prices("1.30 కోట్ల నుంచి 1.55 కోట్ల వరకు")


# 25-30: Number to Telugu words
def test_number_to_telugu():
    assert number_to_telugu(0) == "సున్నా"
    assert number_to_telugu(4) == "నాలుగు"
    assert number_to_telugu(10) == "పది"
    assert number_to_telugu(25) == "ఇరవై ఐదు"
    assert number_to_telugu(95) == "తొంభై ఐదు"
    assert number_to_telugu(560) == "ఐదు వందల అరవై"
    assert number_to_telugu(1245) == "వెయ్యి రెండు వందల నలభై ఐదు"
    assert number_to_telugu(1340) == "వెయ్యి మూడు వందల నలభై"
    assert number_to_telugu(1680) == "వెయ్యి ఆరు వందల ఎనభై"
    assert number_to_telugu(1950) == "వెయ్యి తొమ్మిది వందల యాభై"
    assert number_to_telugu(2028) == "రెండు వేల ఇరవై ఎనిమిది"
    assert number_to_telugu(7600) == "ఏడు వేల ఆరు వందలు"
    assert number_to_telugu(100000) == "ఒక లక్ష"
    assert number_to_telugu(125000) == "ఒక లక్ష ఇరవై ఐదు వేలు"


def test_phone_numbers_are_grouped_and_amounts_stay_numeric():
    expected = "నైన్ త్రీ, ఫోర్ సెవెన్, డబుల్ ఎయిట్, టూ ఫైవ్, వన్ ఫైవ్"
    assert speak_phone_numbers("9347882515") == expected
    assert speak_phone_numbers("+91 93478-82515") == expected
    assert normalize_text("నా ఫోన్ నంబర్ 9347882515") == f"నా ఫోన్ నంబర్ {expected}"
    assert speak_phone_numbers("8979549588") == (
        "ఎయిట్ నైన్, సెవెన్ నైన్, ఫైవ్ ఫోర్, నైన్ ఫైవ్, డబుల్ ఎయిట్"
    )
    assert speak_phone_numbers("0 80196-62340") == (
        "ఎయిట్ జీరో, వన్ నైన్, డబుల్ సిక్స్, టూ త్రీ, ఫోర్ జీరో"
    )
    assert speak_phone_numbers("+91 77021 45986") == (
        "డబుల్ సెవెన్, జీరో టూ, వన్ ఫోర్, ఫైవ్ నైన్, ఎయిట్ సిక్స్"
    )
    assert speak_phone_numbers("₹1,25,00,000") == "₹1,25,00,000"
    assert speak_phone_numbers("500081") == "500081"
    assert "ఒక లక్ష ఇరవై ఐదు వేల" in normalize_text("మా బడ్జెట్ 125000 రూపాయలు")


# 31-35: Square feet, percentages, and measurements
def test_measurements_and_square_feet():
    # English units are said the way people say them; the Telugu abbreviation చ.అ. stays Telugu
    assert normalize_square_feet("square feet") == "స్క్వేర్ ఫీట్"
    assert normalize_square_feet("sq ft") == "స్క్వేర్ ఫీట్"
    assert normalize_square_feet("sqft") == "స్క్వేర్ ఫీట్"
    assert normalize_square_feet("sft") == "స్క్వేర్ ఫీట్"
    assert normalize_square_feet("1500 sqft") == "పదిహేను వందల స్క్వేర్ ఫీట్"
    assert normalize_square_feet("1500 sft") == "పదిహేను వందల స్క్వేర్ ఫీట్"
    assert "వెయ్యి రెండు వందల నలభై ఐదు నుంచి వెయ్యి మూడు వందల నలభై స్క్వేర్ ఫీట్" in normalize_square_feet("1245-1340 sqft")
    assert "స్క్వేర్ ఫీట్\u200cకి" in normalize_square_feet("per sq ft")
    assert "చదరపు అడుగులు" in normalize_square_feet("1500 చ.అ.")
    assert "పదిహేను వందల చదరపు అడుగులు" in normalize_square_feet("1500 చ.అ.")
    assert "చదరపు అడుగుకి" in normalize_square_feet("చ.అ.కి 7600")
    assert "ఎనభై శాతం" in normalize_measurements_and_percentages("80%")
    assert "పది కిలోమీటర్లు" in normalize_measurements_and_percentages("10 km")
    assert "నాలుగున్నర కిలోమీటర్లు" in normalize_measurements_and_percentages("4.5 km")
    assert "పది నిమిషాలకి" in normalize_measurements_and_percentages("10 mins కి")
    assert "జీ ప్లస్ ఇరవై" in normalize_measurements_and_percentages("G+20")
    assert "నాలుగున్నర ఎకరాలు" in normalize_measurements_and_percentages("4.5 acres")


# 36-42: Real-estate English dictionary mapping
def test_real_estate_dictionary():
    assert "సైట్ విజిట్" in normalize_dictionary_words("site visit")
    assert "కన్ఫర్మ్" in normalize_dictionary_words("confirm")
    assert "బ్రోచర్" in normalize_dictionary_words("brochure")
    assert "లొకేషన్ పిన్" in normalize_dictionary_words("location pin")
    assert "వాట్సాప్" in normalize_dictionary_words("WhatsApp")
    assert "ఈఎమ్ఐ" in normalize_dictionary_words("EMI")
    assert "హోమ్ లోన్" in normalize_dictionary_words("home loan")
    assert "పార్కింగ్" in normalize_dictionary_words("parking")
    assert "ఎమినిటీస్" in normalize_dictionary_words("amenities")
    assert "పొసెషన్" in normalize_dictionary_words("possession")
    assert "బుకింగ్" in normalize_dictionary_words("booking")
    assert normalize_dictionary_words("gated community") == "గేటెడ్ కమ్యూనిటీ"
    assert normalize_dictionary_words("ready to move") == "రెడీ టు మూవ్"
    assert normalize_dictionary_words("under construction") == "అండర్ కన్‌స్ట్రక్షన్"
    assert normalize_dictionary_words("west facing villas") == "వెస్ట్ ఫేసింగ్ విల్లాస్"
    assert normalize_dictionary_words("property price details") == "ప్రాపర్టీ ప్రైస్ డీటెయిల్స్"
    assert normalize_dictionary_words("bank loan") == "బ్యాంక్ లోన్"
    assert normalize_dictionary_words("good investment plot") == "good ఇన్వెస్ట్‌మెంట్ ప్లాట్"


def test_loanwords_stay_english_in_english_calls():
    # Only Telugu text gets Telugu script; an English reply keeps its English words
    english = "Sure sir, the property price details are on WhatsApp. When can you come for a site visit?"
    assert normalize_text(english) == english
    assert normalize_text("మీ బడ్జెట్ ఎంత sir? property details WhatsApp లో పంపుతాను.") == (
        "మీ బడ్జెట్ ఎంత సార్? ప్రాపర్టీ డీటెయిల్స్ వాట్సాప్ లో పంపుతాను."
    )


# 43: Complete sentence normalization (User's browser feedback example)
def test_full_example_reply_normalization():
    raw_reply = (
        "Done అండి! మీ site visit రేపు సాయంత్రం 4 PM కి confirm అయిపోయింది. "
        "Location pin, brochure details అన్నీ మీ WhatsApp కి పంపిస్తాం."
    )
    normalized = normalize_text(raw_reply)
    # Must have no Latin letters
    assert not any("a" <= c <= "z" or "A" <= c <= "Z" for c in normalized)
    # Must have no ASCII digits
    assert not any("0" <= c <= "9" for c in normalized)
    # Must contain expected Telugu phrasing
    assert "డన్ అండి!" in normalized
    assert "సైట్ విజిట్" in normalized
    assert "సాయంత్రం నాలుగు గంటలకు" in normalized
    assert "కన్ఫర్మ్" in normalized
    assert "లొకేషన్ పిన్" in normalized
    assert "బ్రోచర్ డీటెయిల్స్" in normalized
    assert "వాట్సాప్" in normalized


# 44: Streaming clause chunker
@pytest.mark.asyncio
async def test_streaming_normalizer_transform_chunks():
    async def mock_token_stream():
        tokens = [
            "Done",
            " అండి",
            "!",
            " మీ",
            " site",
            " visit",
            " రేపు",
            " సాయంత్రం",
            " 4",
            " PM",
            " కి",
            " confirm",
            " అయిపోయింది",
            ".",
            " Location",
            " pin",
            " brochure",
            " details",
            " అన్నీ",
            " మీ",
            " WhatsApp",
            " కి",
            " పంపిస్తాం",
            ".",
        ]
        for t in tokens:
            yield t

    chunks = []
    async for chunk in normalizer_transform(mock_token_stream()):
        chunks.append(chunk)

    # Should yield 3 complete sentence chunks, never token fragments
    assert len(chunks) == 3
    assert "డన్ అండి!" in chunks[0]
    assert "సైట్ విజిట్" in chunks[1]
    assert "నాలుగు గంటలకు" in chunks[1]
    assert "వాట్సాప్" in chunks[2]
    for c in chunks:
        assert not any("a" <= ch <= "z" or "A" <= ch <= "Z" for ch in c)
        assert not any("0" <= ch <= "9" for ch in c)


@pytest.mark.asyncio
async def test_acknowledgement_split_without_merging():
    """Verifies that an opening acknowledgement is emitted immediately as its own chunk."""

    async def token_stream():
        yield "సరే "
        yield "అండి. "
        yield "మీకు "
        yield "టూ "
        yield "బీహెచ్కే "
        yield "ఫ్లాట్ "
        yield "కావాలా?"

    chunks = []
    async for chunk in normalizer_transform(token_stream()):
        chunks.append(chunk)

    assert len(chunks) == 2
    assert chunks[0] == "సరే అండి."
    assert chunks[1] == "మీకు టూ బీహెచ్కే ఫ్లాట్ కావాలా?"


def test_multilingual_language_detection():
    """Verifies that detect_text_language accurately identifies Indian languages and English."""
    from agent.normalizer import detect_text_language

    assert detect_text_language("నమస్కారం, మీరు ఎలా ఉన్నారు?") == "te-IN"
    assert detect_text_language("नमस्ते, आप कैसे हैं?") == "hi-IN"
    assert detect_text_language("ನಮಸ್ಕಾರ, ನೀವು ಹೇಗಿದ್ದೀರಿ?") == "kn-IN"
    assert detect_text_language("வணக்கம், நீங்கள் எப்படி இருக்கிறீர்கள்?") == "ta-IN"
    assert detect_text_language("Hello, how can I help you today?") == "en-IN"


def test_multilingual_normalization_preservation():
    """Verifies that non-Telugu languages are preserved without being converted into Telugu script."""
    # English text should stay English
    en_res = normalize_text("Sure, we have 2BHK and 3BHK flats available.")
    assert "2BHK" in en_res
    assert "flats" in en_res
    assert not any(0x0C00 <= ord(c) <= 0x0C7F for c in en_res)

    # Hindi text should stay Devanagari Hindi
    hi_res = normalize_text("हाँ जी, हमारे पास 2BHK फ्लैट 95 लाख में उपलब्ध हैं।")
    assert "हाँ जी" in hi_res
    assert not any(0x0C00 <= ord(c) <= 0x0C7F for c in hi_res)

    # Telugu text still gets full phonetic normalization
    te_res = normalize_text("మా వద్ద 2BHK ఫ్లాట్లు 95 lakhs లో ఉన్నాయి")
    assert "టూ బీహెచ్కే" in te_res
    assert "తొంభై ఐదు లక్షల్లో" in te_res  # "95 lakhs లో", said as people do


def test_place_names_are_spoken_in_telugu_script():
    """The TTS reads Latin place names with English sounds; they must reach it in Telugu script."""
    out = normalize_text("Kokapet లో ఉన్న మా ప్రాజెక్ట్, Hyderabad దగ్గర")
    assert "కోకాపేట్" in out and "హైదరాబాద్" in out
    assert "Kokapet" not in out and "Hyderabad" not in out
    # A Telugu suffix glued to the English name, as the agent writes it
    assert normalize_text("నేను Vijayawadaలో ఉంటానండి") == "నేను విజయవాడలో ఉంటానండి"
    # Not inside other English words
    assert "book" in normalize_text("book ఇవ్వండి")


@pytest.mark.parametrize(
    ("text", "spoken"),
    [
        ("మా బడ్జెట్ ఏడు lakhs అండి", "మా బడ్జెట్ ఏడు లక్షలు అండి"),
        ("సరే, seven lakhs వరకు ఉంటుంది", "సరే, ఏడు లక్షల వరకు ఉంటుంది"),
        ("1 lakh advance ఇవ్వాలి", "ఒక లక్ష అడ్వాన్స్ ఇవ్వాలి"),
        ("₹45,000 కట్టాలి", "నలభై ఐదు వేల రూపాయలు కట్టాలి"),
        ("రెండు crores వరకు", "రెండు కోట్ల వరకు"),
        ("75 lakhs లోపు ఉంటే చెప్పండి", "డెబ్బై ఐదు లక్షల లోపు ఉంటే చెప్పండి"),
        ("మా దగ్గర 85-95 lakhs లో ఫ్లాట్లు ఉన్నాయి", "మా దగ్గర ఎనభై ఐదు నుంచి తొంభై ఐదు లక్షల్లో ఫ్లాట్లు ఉన్నాయి"),
        ("మీ విజిట్ 2026-11-08 కి కన్ఫర్మ్ చేశాను", "మీ విజిట్ నవంబర్ ఎనిమిది కి కన్ఫర్మ్ చేశాను"),
    ],
)
def test_amounts_are_spoken_in_one_language(text, spoken):
    """Never "ఏడు lakhs" (a Telugu number with an English unit) or "seven లక్షలు"."""
    assert normalize_text(text) == spoken


def test_short_latin_piece_follows_the_call_language():
    import contextvars

    from agent.normalizer import bind_speech_language

    def in_call(language: str, text: str) -> str:
        ctx = contextvars.copy_context()

        def run() -> str:
            bind_speech_language({"lang": language})
            return normalize_text(text)

        return ctx.run(run)

    assert in_call("te-IN", "70 lakhs,") == "డెబ్బై లక్షలు,"
    assert in_call("te-IN", "The price is 85 lakhs.") == "ధర ఎనభై ఐదు లక్షలు."
    assert in_call("te-IN", "Budget is around 70 lakhs.") == "బడ్జెట్ దాదాపు డెబ్బై లక్షలు."
    assert in_call("te-IN", "The price is 1.5 crores.") == "ధర ఒక కోటి యాభై లక్షలు."
    assert in_call("en-IN", "70 lakhs,") == "seventy lakh rupees,"
    assert in_call("en-IN", "Budget is around 70 lakhs.") == "Budget is around seventy lakh rupees."


def test_explicit_language_overrides_call_without_changing_it():
    import contextvars

    from agent.normalizer import bind_speech_language, normalize_speech

    def run():
        bind_speech_language({"lang": "en-IN"})
        phrase = "The price is 85 lakhs."
        assert normalize_speech(phrase, "te-IN") == "ధర ఎనభై ఐదు లక్షలు."
        assert normalize_text(phrase) == "The price is eighty-five lakh rupees."
        assert normalize_speech("नमस्ते", "te-IN") == "नमस्ते"

    contextvars.copy_context().run(run)


@pytest.mark.asyncio
async def test_stream_follows_language_switch_between_sentences():
    from agent.normalizer import bind_speech_language, normalizer_transform

    holder = {"lang": "te-IN"}
    bind_speech_language(holder)

    async def chunks():
        yield "The price is "
        yield "85 lakhs. "
        holder["lang"] = "en-IN"
        yield "The price is 85 lakhs."

    assert [part async for part in normalizer_transform(chunks())] == [
        "ప్రైస్ ఎనభై ఐదు లక్షలు.",  # streaming applies the colloquial speech dictionary
        "The price is eighty-five lakh rupees.",
    ]


@pytest.mark.asyncio
async def test_first_phrase_is_released_at_the_first_comma():
    """The agent starts speaking at the first comma instead of waiting for the whole sentence."""

    async def tokens():
        for t in ["సరే అండి, ", "మా దగ్గర టూ బీహెచ్కే ", "ఫ్లాట్లు ఉన్నాయి."]:
            yield t

    chunks = [c async for c in normalizer_transform(tokens())]
    assert chunks[0] == "సరే అండి,"
    assert "ఫ్లాట్లు ఉన్నాయి." in chunks[-1]


@pytest.mark.asyncio
async def test_phone_number_is_not_split_at_a_streaming_length_boundary():
    async def tokens():
        for token in ["మా ఫోన్ నంబర్ స్పష్టంగా చెప్పాలంటే 93477 ", "88255 కదా అండి? "]:
            yield token

    chunks = [chunk async for chunk in normalizer_transform(tokens())]
    assert "నైన్ త్రీ, ఫోర్ సెవెన్, సెవెన్ ఎయిట్, ఎయిట్ టూ, డబుల్ ఫైవ్" in " ".join(chunks)


@pytest.mark.asyncio
async def test_a_decimal_point_never_ends_a_sentence():
    """'1.2 crore' was cut into '1.' and '2 crore', spoken as 'ఒకటి. రెండు కోట్లు'."""
    from agent.main import enforce_max_two_sentences

    assert enforce_max_two_sentences("సరే అండి, 1.2 crore budget కదా. మరి ఎప్పుడు కొంటారు?") == (
        "సరే అండి, 1.2 crore budget కదా. మరి ఎప్పుడు కొంటారు?"
    )

    async def streamed():
        for t in ["సరే అండి, మీ budget 1.", "2 crore కదా. ", "మరి ఎప్పుడు కొంటారు?"]:
            yield t

    chunks = [c async for c in normalizer_transform(streamed())]
    assert chunks[0] == "సరే అండి, మీ బడ్జెట్ ఒక కోటి ఇరవై లక్షలు కదా."


def test_one_crore_is_said_oka_koti():
    assert normalize_text("వన్ కోటి బడ్జెట్ అన్నారు.") == "ఒక కోటి బడ్జెట్ అన్నారు."
    assert "ఒక కోటి" in normalize_text("మీ బడ్జెట్ 1 crore అన్నారు కదా.")


def test_medical_normalization():
    # 1. Medical acronyms
    assert "ఈసిజి" in normalize_medical_terms("ECG")
    assert "ఈసిజి" in normalize_medical_terms("E.C.G.")
    assert "ఎంఆర్ఐ" in normalize_medical_terms("MRI")
    assert "సిటి స్కాన్" in normalize_medical_terms("CT scan")
    assert "సిబిపి" in normalize_medical_terms("CBP")
    assert "ఎల్ఎఫ్టి" in normalize_medical_terms("LFT")
    assert "కెఎఫ్టి" in normalize_medical_terms("KFT")
    assert "ఓపిడి" in normalize_medical_terms("OPD")
    assert "బిపి" in normalize_medical_terms("BP")
    assert "టిఎస్హెచ్" in normalize_medical_terms("TSH")
    assert "ఎన్ఎబిఎల్" in normalize_medical_terms("NABL")
    assert "హెచ్‌బిఎ1సి" in normalize_medical_terms("HbA1c")
    assert "విటమిన్ డి త్రీ" in normalize_medical_terms("Vitamin D3")
    assert "విటమిన్ బి ట్వెల్వ్" in normalize_medical_terms("Vitamin B12")

    # 2. End-to-end full sentence normalization for medical project
    res1 = normalize_text("మాస్టర్ హెల్త్ చెకప్ ₹1999 కి లభిస్తుంది, ఇందులో CBP, ECG మరియు LFT ఉన్నాయి.")
    assert "మాస్టర్ హెల్త్ చెకప్" in res1
    assert "వెయ్యి తొమ్మిది వందల తొంభై తొమ్మిది రూపాయలు" in res1
    assert "సిబిపి" in res1
    assert "ఈసిజి" in res1
    assert "ఎల్ఎఫ్టి" in res1

    res2 = normalize_text("సీనియర్ సిటిజన్ ప్యాకేజ్ ₹2499 కి లభిస్తుంది, ఉచిత హోమ్ శాంపిల్ కలెక్షన్ ఉంటుంది.")
    assert "సీనియర్ సిటిజన్ ప్యాకేజ్" in res2
    assert "రెండు వేల నాలుగు వందల తొంభై తొమ్మిది రూపాయలు" in res2
    assert "ఉచిత హోమ్ శాంపిల్ కలెక్షన్" in res2

    res3 = normalize_text("డాక్టర్ కన్సల్టేషన్ ఫీజు ₹500 మాత్రమే.")
    assert "డాక్టర్ కన్సల్టేషన్" in res3
    assert "ఐదు వందల రూపాయలు" in res3


def test_english_number_phrases_and_hybrid_telugu_amounts():
    # Bug fix: English number phrases spoken by LLM
    t1 = normalize_text("ఇది ఒకటి వేలు nine hundred and ninety nine రూపాయలు")
    assert "వెయ్యి తొమ్మిది వందల తొంభై తొమ్మిది రూపాయలు" in t1

    t2 = normalize_text("ఇది నాలుగు వేలు five hundred రూపాయలు")
    assert "నాలుగు వేల ఐదు వందల రూపాయలు" in t2

    t3 = normalize_text("రెండు వేల two thousand four hundred and ninety nine rupees")
    assert "రెండు వేల నాలుగు వందల తొంభై తొమ్మిది రూపాయలు" in t3

    # Medical loanwords and English dictionary additions
    t4 = normalize_text("lab technician రేపు వస్తారు, free senior సిటిజన్ కన్సల్టేషన్ ఉంటుంది.")
    assert "ల్యాబ్ టెక్నీషియన్" in t4
    assert "ఉచిత సీనియర్" in t4

    t5 = normalize_text("final price డిస్కౌంట్ తర్వాత ₹4500 మాత్రమే.")
    assert "ఫైనల్ ప్రైస్" in t5
    assert "నాలుగు వేల ఐదు వందల రూపాయలు" in t5


def test_telugu_pronoun_mee_not_corrupted_to_kilometers():
    # Bug fix: "చేసుకోవడానికి మీ" was getting corrupted into "చేసుకోవడానికిలోమీటర్లు"
    s = "సరే, మరి మీ business requirements అన్నీ అర్థం చేసుకోవడానికి మీ email address చెప్తారా అండి"
    out = normalize_text(s)
    assert "చేసుకోవడానికి మీ" in out
    assert "లోమీటర్లు" not in out

    # Kilometers with dots should still normalize properly
    km = normalize_text("మా సైట్ ఇక్కడి నుంచి 5 కి.మీ. దూరంలో ఉంది.")
    assert "ఐదు కిలోమీటర్లు దూరంలో" in km


def test_bookish_to_spoken_colloquial_normalizer():
    from agent.normalizer import normalize_bookish_to_spoken

    # Greetings and Politeness
    assert "థాంక్స్ అండి" in normalize_bookish_to_spoken("చాలా ధన్యవాదాలు.")
    assert "హలో అండి" in normalize_bookish_to_spoken("నమస్కారం అండి, ఎలా ఉన్నారు?")
    assert "గుడ్ మార్నింగ్ అండి" in normalize_bookish_to_spoken("శుభోదయం సార్.")
    assert "గుడ్ ఈవెనింగ్ అండి" in normalize_bookish_to_spoken("శుభ సాయంత్రం అండి.")

    # Verbs and Actions
    assert "చెప్పండి" in normalize_bookish_to_spoken("మీ వివరాలు తెలియజేయండి.")
    assert "కాల్ చేయండి" in normalize_bookish_to_spoken("దయచేసి మమ్మల్ని సంప్రదించండి.")
    assert "కన్ఫర్మ్ చేయండి" in normalize_bookish_to_spoken("మీ సమయాన్ని నిర్ధారించండి.")
    assert "విజిట్ చేయండి" in normalize_bookish_to_spoken("రేపు సైట్ సందర్శించండి.")
    assert "చూడండి" in normalize_bookish_to_spoken("ఒకసారి అనుమతించండి.")

    # Nouns & Connectors
    assert "ప్రాజెక్ట్" in normalize_bookish_to_spoken("మా నివాస సముదాయం తెల్లాపూర్‌లో ఉంది.")
    assert "డీటెయిల్స్" in normalize_bookish_to_spoken("అన్ని వివరములు మరియు వివరాలు ఇస్తాము.")
    assert "ఇన్ఫర్మేషన్" in normalize_bookish_to_spoken("మొత్తం సమాచారం వాట్సాప్‌లో పంపుతాము.")
    assert "షూర్ అండి" in normalize_bookish_to_spoken("ఖచ్చితంగా బుక్ చేస్తాము.")
    assert "డెఫినెట్ గా" in normalize_bookish_to_spoken("నిస్సందేహంగా మంచి ఎంపిక.")
    assert "ఎమినిటీస్" in normalize_bookish_to_spoken("అన్ని క్లబ్‌హౌస్ సదుపాయాలు ఉన్నాయి.")
    assert "కన్వీనియంట్" in normalize_bookish_to_spoken("ఇది మీకు అనుకూలమైన సమయం.")
    assert "కన్స్ట్రక్షన్" in normalize_bookish_to_spoken("ఇక్కడ నిర్మాణం వేగంగా జరుగుతోంది.")
    assert "ఇప్పుడు" in normalize_bookish_to_spoken("ప్రస్తుతం 12వ అంతస్తు స్లాబ్ పడింది.")
    assert "ఛాన్స్" in normalize_bookish_to_spoken("మంచి అవకాశం ఉంది.")
    assert "సో" in normalize_bookish_to_spoken("కావున మీరు రేపు రండి.")
    assert "అందుకే" in normalize_bookish_to_spoken("అందువల్ల మేము పికప్ ఇస్తున్నాము.")

    # Safeguards: boundary safety for short words (ధర and స్థలం)
    res_dhara = normalize_bookish_to_spoken("ఫ్లాట్ ధర ఎంత?")
    assert "ప్రైస్" in res_dhara

    # Critical boundary check: do NOT corrupt 'ధరణి' or 'సాధారణంగా'
    res_dharani = normalize_bookish_to_spoken("ధరణి పోర్టల్ ద్వారా రిజిస్ట్రేషన్ జరుగుతుంది.")
    assert "ధరణి" in res_dharani
    assert "ప్రైస్ణి" not in res_dharani

    res_sadharana = normalize_bookish_to_spoken("ఇది సాధారణంగా జరిగే విషయం.")
    assert "సాధారణంగా" in res_sadharana

    # Boundary check for స్థలం
    res_sthalam = normalize_bookish_to_spoken("ఆ స్థలం ఎక్కడ ఉంది?")
    assert "లొకేషన్" in res_sthalam


@pytest.mark.asyncio
async def test_streaming_normalizer_transform_applies_colloquial_scrubbing():
    from agent.normalizer import normalizer_transform

    async def token_stream():
        yield "మా నివాస "
        yield "సముదాయం చాలా "
        yield "మంచిది, "
        yield "వివరాలు తెలియజేయండి. "
        yield "ధన్యవాదాలు!"

    chunks = [c async for c in normalizer_transform(token_stream())]
    full_output = " ".join(chunks)
    assert "ప్రాజెక్ట్" in full_output
    assert "డీటెయిల్స్" in full_output
    assert "చెప్పండి" in full_output
    assert "థాంక్స్ అండి" in full_output
    assert "నివాస సముదాయం" not in full_output
    assert "ధన్యవాదాలు" not in full_output
