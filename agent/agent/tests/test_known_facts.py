"""The 'already known' note: what the caller said, so the agent does not ask for it again."""

from agent.known_facts import known_facts, known_facts_note


def test_facts_said_out_of_order_are_found():
    facts = known_facts(["ఆ నేను 2 years లో కొనాలనుకుంటున్నానండి", "కళా మేం previous కే", "70 lakhs అండి"])
    assert facts == {"when they plan to buy": "ఆ నేను 2 years లో కొనాలనుకుంటున్నానండి", "budget": "70 lakhs అండి"}


def test_each_language_and_spelling():
    assert "budget" in known_facts(["మా బడ్జెట్ డెబ్బై లక్షలు"])
    assert "budget" in known_facts(["बजट एक करोड़ तक है"])
    assert "budget" in known_facts(["around 1.2 crore"])
    assert "flat type" in known_facts(["We need a 3 BHK"])
    assert "flat type" in known_facts(["టూ బీహెచ్కే కావాలి"])
    assert "plot size" in known_facts(["200 sq yards plot"])
    assert "when they plan to buy" in known_facts(["छह महीने में"])
    assert "when they plan to buy" in known_facts(["within 6 months"])


def test_latest_answer_wins_and_unrelated_text_gives_no_note():
    assert known_facts(["budget 70 lakhs", "actually 90 lakhs"])["budget"] == "actually 90 lakhs"
    assert known_facts_note(["Hello", "Yes speaking", "ok"]) is None
    note = known_facts_note(["70 lakhs అండి"])
    assert note is not None and "Do not ask for these again" in note and '"70 lakhs అండి"' in note
