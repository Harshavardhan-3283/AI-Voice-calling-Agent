"""Training Room replies may state only amounts that are written in that project."""
import asyncio
from agent.training_grounding import (
    DEFAULT_UNKNOWN_BY_LANG,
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
        yield " 2 BHK is 95 lakhs."
        yield " Offer is 80 lakhs today."
        yield " Ignored tail."

    async def _collect():
        out = []
        async for piece, blocked in stream_grounded_text("Welcome to our project.", _rest(), CONCEPT, language="te-IN"):
            out.append((piece, blocked))
        return out

    items = asyncio.run(_collect())
    assert items[0] == ("Welcome to our project.", False)
    assert items[1] == ("2 BHK is 95 lakhs.", False)
    assert items[2] == (DEFAULT_UNKNOWN_BY_LANG["te"], True)
    assert len(items) == 3
