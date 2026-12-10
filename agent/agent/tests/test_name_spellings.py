"""The call's company / agent / project names reach a Telugu reply in Telugu script, never in English letters
(English letters make the voice switch accent mid-sentence)."""

import contextvars

import agent.main as main_mod
import pytest
from agent.main import name_spelling_note, spoken_name_spellings
from agent.normalizer import bind_call_names, bind_speech_language, normalize_text


def test_bound_names_become_telugu_script_in_telugu_replies():
    def _run():
        bind_speech_language({"lang": "te-IN"})
        bind_call_names({"Demo Builders": "డెమో బిల్డర్స్", "Maya": "మాయ"})
        return (
            normalize_text("నేను Demo Builders నుంచి Mayaని అండి."),
            normalize_text("Hello sir, I am Maya from Demo Builders. Can we talk for two minutes?"),
        )

    telugu, english = contextvars.copy_context().run(_run)
    assert telugu == "నేను డెమో బిల్డర్స్ నుంచి మాయని అండి."
    assert "Demo Builders" in english and "Maya" in english  # an English reply keeps the names as they are


def test_no_bound_names_changes_nothing():
    assert "Demo Builders" in contextvars.copy_context().run(lambda: normalize_text("నేను Demo Builders నుంచి."))


@pytest.mark.asyncio
async def test_spoken_name_spellings_maps_only_latin_names(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    seen = []

    def _translit(name, lang="te-IN", keep_on_failure=False):
        seen.append((name, lang, keep_on_failure))
        return {"Demo Builders": "డెమో బిల్డర్స్", "Maya": "మాయ"}.get(name, name)

    monkeypatch.setattr(main_mod, "transliterate_name_to_language", _translit)
    context = {"company_name": "Demo Builders", "agent_name": "Maya (AI)", "project": "వెన్నెల హైట్స్"}
    assert await spoken_name_spellings(context) == {"Demo Builders": "డెమో బిల్డర్స్", "Maya": "మాయ"}
    assert all(lang == "te-IN" and keep for _, lang, keep in seen)
    assert {name for name, _, _ in seen} == {"Demo Builders", "Maya"}  # the Telugu project name is not looked up


@pytest.mark.asyncio
async def test_spoken_name_spellings_without_key_or_on_failure(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "")
    assert await spoken_name_spellings({"company_name": "Demo Builders"}) == {}
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    # the API is unreachable in tests (conftest): the name stays as written and is not mapped
    assert await spoken_name_spellings({"company_name": "Demo Builders"}) == {}


def test_failed_lookup_keeps_whole_company_name(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "")
    assert main_mod.transliterate_name_to_language("Demo Builders", "te-IN", keep_on_failure=True) == "Demo Builders"
    assert main_mod.transliterate_name_to_language("Ravi Kumar", "te-IN") == "Ravi"  # lead names: first name


def test_name_spelling_note():
    assert name_spelling_note({}) == ""
    note = name_spelling_note({"Demo Builders": "డెమో బిల్డర్స్"})
    assert "Demo Builders → డెమో బిల్డర్స్" in note and "Telugu script" in note


def test_leftover_english_words_are_logged(caplog):
    with caplog.at_level("INFO", logger="voice_agent.normalizer"):
        out = contextvars.copy_context().run(lambda: normalize_text("మా sales executive మీకు కాల్ చేస్తారు అండి."))
    assert "sales executive" in out
    assert any("[Leftover English] sales executive" in r.getMessage() for r in caplog.records)


def test_devdoes_transliterates_to_dev_does_not_devadootha():
    # Bug fix: "devdoes" was getting transliterated by Sarvam to "దేవదూత" (Devadootha)
    assert main_mod.transliterate_name_to_language("NTR", "te-IN") == "ఎన్ టీ ఆర్"
    assert main_mod.transliterate_name_to_language("devdoes", "te-IN") == "డెవ్ డస్"
    assert main_mod.transliterate_name_to_language("DevDoes", "te-IN") == "డెవ్ డస్"
    assert main_mod.transliterate_name_to_language("dev does", "te-IN") == "డెవ్ డస్"
