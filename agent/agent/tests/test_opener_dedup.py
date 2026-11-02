"""The agent never opens two replies in a row with the same reaction ("సరే అండి,"); only the LLM's own words
are removed, never replaced, and a reply that is only the reaction is kept."""

import pytest
from agent.main import _opener_key, drop_repeated_opener
from livekit.agents import llm


async def _stream(*pieces):
    for p in pieces:
        yield p


async def _collect(gen):
    out = []
    async for c in gen:
        out.append(c)
    return out


def _text(chunks):
    return "".join(c if isinstance(c, str) else (c.delta.content or "") for c in chunks)


def test_opener_key():
    assert _opener_key("సరే అండి, మీ బడ్జెట్ ఎంత?") == "సరేఅండి"
    assert _opener_key("సరే అండి. మీ బడ్జెట్ ఎంత?") == "సరేఅండి"
    assert _opener_key("మీరు టూ బీహెచ్కే చూస్తున్నారా, త్రీ బీహెచ్కే చూస్తున్నారా?") == ""  # more than 3 words
    assert _opener_key("") == ""


@pytest.mark.asyncio
async def test_repeated_opener_is_dropped_across_token_pieces():
    out = await _collect(drop_repeated_opener(_stream("సరే", " అండి", ",", " మీ బడ్జెట్", " ఎంత?"), "సరే అండి, అర్థమైంది."))
    assert _text(out) == "మీ బడ్జెట్ ఎంత?"


@pytest.mark.asyncio
async def test_different_or_missing_opener_passes_unchanged():
    reply = ("తప్పకుండా అండి,", " సైట్ విజిట్ బుక్ చేస్తాను.")
    assert _text(await _collect(drop_repeated_opener(_stream(*reply), "సరే అండి, అర్థమైంది."))) == "".join(reply)
    reply2 = ("మా ప్రాజెక్ట్ కోకాపేట్ లో ఉంది", " అండి.")
    assert _text(await _collect(drop_repeated_opener(_stream(*reply2), "సరే అండి, అర్థమైంది."))) == "".join(reply2)
    # first reply of the call: nothing to compare with
    assert _text(await _collect(drop_repeated_opener(_stream("సరే అండి,", " చెప్పండి."), ""))) == "సరే అండి, చెప్పండి."


@pytest.mark.asyncio
async def test_reply_that_is_only_the_opener_is_kept():
    out = await _collect(drop_repeated_opener(_stream("సరే అండి."), "సరే అండి, అర్థమైంది."))
    assert _text(out) == "సరే అండి."


@pytest.mark.asyncio
async def test_chat_chunks_and_tool_calls_pass_through():
    def chunk(content=None, tool_calls=None):
        return llm.ChatChunk(id="c", delta=llm.ChoiceDelta(role="assistant", content=content, tool_calls=tool_calls or []))

    tool = llm.FunctionToolCall(name="book_site_visit", arguments="{}", call_id="t1")
    pieces = [chunk("సరే అండి,"), chunk(tool_calls=[tool])]
    out = await _collect(drop_repeated_opener(_stream(*pieces), "సరే అండి, అర్థమైంది."))
    # the opener had nothing after it but a tool call: it is kept, and the tool call still goes through
    assert out[0] == "సరే అండి,"
    assert out[1].delta.tool_calls[0].name == "book_site_visit"

    out = await _collect(drop_repeated_opener(_stream(chunk("సరే అండి,"), chunk(" ఇప్పుడే చెప్తాను.")), "సరే అండి."))
    assert _text(out) == "ఇప్పుడే చెప్తాను."
