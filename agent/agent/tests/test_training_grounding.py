"""Training Room replies may state only amounts that are written in that project."""
import asyncio
from agent.training_grounding import (
    DEFAULT_UNKNOWN_BY_LANG,
    _money_numbers,
    business_figures_from_caller,
    extract_facts,
    extract_prompt_facts,
    ground_reply,
    retrieve,
    stream_grounded_text,
    unknown_line,
)

CONCEPT = """
### BUSINESS KNOWLEDGE
Working Hours: Monday - Saturday, 09:30 AM - 07:00 PM
Address / Locations: Madhapur, Hyderabad

KEY OFFERINGS & PRICING:
2 BHK at 95 lakhs. No festive discount.

Unknown Question Response Strategy:
I will ask our specialist to share the exact detail.
"""


def test_extracts_facts_block():
    assert "95 lakhs" in extract_facts("rules\n<<<FACTS\n95 lakhs\nFACTS>>>\n")


def test_known_price_is_kept():
    reply, blocked = ground_reply("The 2 BHK is 95 lakhs.", CONCEPT)
    assert blocked is False
    assert "95" in reply


ASKED = "మీ business ఏంటి, ఇంకా roughly ఎంత funding అవసరం అంటారు?"


def test_caller_amount_is_kept_and_an_unlisted_product_price_is_blocked():
    figures = business_figures_from_caller("clothing store, 20 crores", ASKED)
    kept, blocked = ground_reply(
        "సరే, clothing store, 20 crores.",
        CONCEPT,
        business_figures=figures,
    )
    assert blocked is False
    assert "20" in kept

    replaced, blocked_product = ground_reply(
        "Our funding fee is 2 crores.",
        CONCEPT,
        business_figures=figures,
    )
    assert blocked_product is True
    assert "2" not in replaced


def test_real_exchange_stores_a_bare_answer_and_the_repeat_is_allowed():
    assert business_figures_from_caller("clothing store, 20 crores") == set()
    figures = business_figures_from_caller("clothing store, 20 crores", ASKED)
    assert figures == {"20 crore"}
    reply, blocked = ground_reply("సరే, clothing store, 20 crores.", CONCEPT, business_figures=figures)
    assert blocked is False
    assert "20" in reply
    turnover, turnover_blocked = ground_reply(
        "అవును, మీ టర్నోవర్ 20 crores.",
        CONCEPT,
        business_figures=figures,
    )
    assert turnover_blocked is False
    assert "20" in turnover


def test_a_price_question_stores_nothing_and_the_echo_is_blocked():
    asked_price = "మా ధర ఎంత?"
    assert business_figures_from_caller("500 రూపాయలేనా?", ASKED) == set()
    assert business_figures_from_caller("500 రూపాయలేనా?", asked_price) == set()
    assert business_figures_from_caller("clothing store, 20 crores", asked_price) == set()
    reply, blocked = ground_reply(
        "500 రూపాయలే అన్నారు కదా, సరే.",
        CONCEPT,
        business_figures=set(),
    )
    assert blocked is True
    assert "500" not in reply


def test_digits_before_telugu_amount_words_are_amounts():
    assert _money_numbers("5 లక్షలు") == {"5 lakh"}
    assert _money_numbers("2 లక్ష") == {"2 lakh"}
    assert _money_numbers("3 కోట్లు") == {"3 crore"}
    assert _money_numbers("1 కోటి") == {"1 crore"}
    assert _money_numbers("10 వేలు") == {"10 thousand"}


def test_a_crore_figure_does_not_allow_lakhs_or_a_percentage():
    figures = business_figures_from_caller("నా టర్నోవర్ 20 crores.", "")
    assert figures == {"20 crore"}
    lakhs, lakhs_blocked = ground_reply("20 lakhs.", CONCEPT, business_figures=figures)
    assert lakhs_blocked is True
    assert "20" not in lakhs
    rate, rate_blocked = ground_reply("వడ్డీ 20%.", CONCEPT, business_figures=figures)
    assert rate_blocked is True
    assert "20" not in rate


def test_reply_may_say_the_callers_crores_as_telugu_kotlu():
    figures = business_figures_from_caller("20 crores", ASKED)
    assert figures == {"20 crore"}
    reply, blocked = ground_reply("20 కోట్లు.", CONCEPT, business_figures=figures)
    assert blocked is False
    assert reply == "20 కోట్లు."


def test_fee_price_and_charge_are_blocked_with_or_without_maa():
    figures = {"20 crore"}
    for sentence in ("మా ఫీజు 20 crores.", "ఫీజు 20 crores.", "ధర 20 crores.", "ఛార్జ్ 20 crores."):
        reply, blocked = ground_reply(sentence, CONCEPT, business_figures=figures)
        assert blocked is True, sentence
        assert "20" not in reply


def test_spelled_price_is_blocked_unless_those_words_are_in_the_facts():
    reply, blocked = ground_reply("ఫీజు ఐదు వందల రూపాయలు.", CONCEPT)
    assert blocked is True
    assert "ఐదు" not in reply

    english, english_blocked = ground_reply("The fee is five hundred rupees.", CONCEPT)
    assert english_blocked is True
    assert "five" not in english.lower()

    written = CONCEPT + "\nఫీజు ఐదు వందల రూపాయలు. The fee is five hundred rupees."
    kept, kept_blocked = ground_reply("ఫీజు ఐదు వందల రూపాయలు.", written)
    assert kept_blocked is False
    assert "ఐదు" in kept


def test_stored_figures_still_allow_a_later_turn():
    figures = business_figures_from_caller("నా టర్నోవర్ 20 crores.", "")
    assert figures == {"20 crore"}
    later, blocked = ground_reply("అవును, మీ టర్నోవర్ 20 crores.", CONCEPT, business_figures=figures)
    assert blocked is False
    assert "20" in later


def test_invented_price_uses_unknown_strategy():
    reply, blocked = ground_reply("We can do it for 80 lakhs today.", CONCEPT)
    assert blocked is True
    assert reply == unknown_line(CONCEPT)
    assert "80" not in reply


def test_clock_time_is_not_a_price():
    reply, blocked = ground_reply("We are open until 07:00 PM.", CONCEPT)
    assert blocked is False
    assert "07:00" in reply


def test_retrieve_prefers_the_matching_section():
    text = retrieve(CONCEPT, "what is the price of a 2 bhk")
    assert "95 lakhs" in text
    assert "specialist" in text


def test_extract_prompt_facts_ignores_untagged_prompts():
    assert extract_prompt_facts("Plain system prompt with no facts tags.") == ""
    assert "95 lakhs" in extract_prompt_facts("rules\n<<<FACTS\n95 lakhs\nFACTS>>>\n")


def test_localized_unknown_fallback_in_telugu_and_hindi():
    reply_te, blocked_te = ground_reply("We can do it for 80 lakhs today.", CONCEPT, language="te-IN")
    assert blocked_te is True
    assert reply_te == DEFAULT_UNKNOWN_BY_LANG["te"]

    reply_hi, blocked_hi = ground_reply("We can do it for 80 lakhs today.", CONCEPT, language="hi-IN")
    assert blocked_hi is True
    assert reply_hi == DEFAULT_UNKNOWN_BY_LANG["hi"]


def test_stream_grounded_text_streams_sentence_by_sentence():
    async def _rest():
        yield " Offer is 80 lakhs today."
        yield " Ignored tail."

    async def _collect(first: str, stream_fn):
        out = []
        async for piece, blocked in stream_grounded_text(first, stream_fn(), CONCEPT, language="te-IN"):
            out.append((piece, blocked))
        return out

    # Non-factual greeting streams immediately while unvalidated factual tail blocks before leak
    items = asyncio.run(_collect("Welcome to our project.", _rest))
    assert items[0] == ("Welcome to our project.", False)
    assert items[1] == (DEFAULT_UNKNOWN_BY_LANG["te"], True)
    assert len(items) == 2

    # Validated grounded pricing claim passes after full turn check
    async def _rest_valid():
        yield " 2 BHK is 95 lakhs."

    items_valid = asyncio.run(_collect("Welcome to our project.", _rest_valid))
    assert items_valid[0] == ("Welcome to our project.", False)
    assert items_valid[1] == ("2 BHK is 95 lakhs.", False)
