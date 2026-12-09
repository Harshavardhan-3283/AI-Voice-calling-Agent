"""Training Room replies may state only amounts that are written in that project."""
from agent.training_grounding import extract_facts, ground_reply, retrieve, unknown_line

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
