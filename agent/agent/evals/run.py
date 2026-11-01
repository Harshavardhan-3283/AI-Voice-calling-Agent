"""Runner for Telugu Real-Estate Voice Agent LLM Test Harness.

Executes the 20 scripted caller scenarios against any LLM model with:
- Fixed clock: 2026-10-05 11:00 IST (Monday)
- System prompt & greeting formatted via agent/main.py
- Real tools executed via agent/tools.py
- Streaming time-to-first-token (TTFT) tracking
- Output artifacts: raw.jsonl, per_scenario.csv, summary.csv, review.csv, report.md
"""

import argparse
import asyncio
import csv
import json
import logging
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from zoneinfo import ZoneInfo

import httpx

# Ensure paths
_evals_dir = Path(__file__).resolve().parent
_agent_dir = _evals_dir.parent
_repo_dir = _agent_dir.parent

for p in (str(_repo_dir), str(_agent_dir)):
    if p not in sys.path:
        sys.path.insert(0, p)

# Load environment
from dotenv import load_dotenv  # noqa: E402

env_path = _repo_dir / ".env"
if env_path.exists():
    load_dotenv(dotenv_path=env_path)
else:
    load_dotenv()

# Import production code
from agent.evals.checks import (  # noqa: E402
    check_k8_booking_state,
    evaluate_turn,
)
from agent.lead_scoring import build_sales_lead_summary, compute_lead_score  # noqa: E402
from agent.main import format_system_prompt, get_greeting_text  # noqa: E402
from agent.tools import create_call_tools  # noqa: E402

logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
logger = logging.getLogger("evals.run")

FIXED_CLOCK = datetime(2026, 10, 5, 11, 0, tzinfo=ZoneInfo("Asia/Kolkata"))


def load_project_facts_and_prompt() -> Tuple[str, str]:
    """Loads REAL_ESTATE_SYSTEM_PROMPT and VENNELA_HEIGHTS_PROJECT_FACTS

    dynamically from api/src/prompts/real_estate_prompt.ts without copying.
    """
    ts_file = _repo_dir / "api" / "src" / "prompts" / "real_estate_prompt.ts"
    if not ts_file.exists():
        raise FileNotFoundError(f"Prompts file not found at {ts_file}")

    content = ts_file.read_text(encoding="utf-8")

    def extract_const(name: str) -> str:
        marker = f"export const {name} = `"
        start = content.find(marker)
        if start == -1:
            raise ValueError(f"Constant '{name}' not found in {ts_file}")
        start += len(marker)
        end = content.find("`.trim();", start)
        if end == -1:
            raise ValueError(f"End marker not found for constant '{name}'")
        return content[start:end].strip()

    facts = extract_const("VENNELA_HEIGHTS_PROJECT_FACTS")
    prompt = extract_const("REAL_ESTATE_SYSTEM_PROMPT")
    return facts, prompt


def load_scenarios() -> List[Dict[str, Any]]:
    path = _evals_dir / "scenarios.json"
    return json.loads(path.read_text(encoding="utf-8"))


def load_models() -> List[Dict[str, Any]]:
    path = _evals_dir / "models.json"
    return json.loads(path.read_text(encoding="utf-8"))


def load_overrides(overrides_path: Optional[str] = None) -> List[Dict[str, Any]]:
    path = Path(overrides_path) if overrides_path else (_evals_dir / "overrides.json")
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


ORG_B_PROJECT_FACTS = """1. ప్రాజెక్ట్ పేరు తారక రెసిడెన్సీ.
2. నవతా బిల్డర్స్ వారి ప్రతిష్టాత్మక గేటెడ్ కమ్యూనిటీ ప్రాజెక్ట్.
3. లొకేషన్ చందానగర్, మియాపూర్ మెట్రో స్టేషన్ కి కేవలం పది నిమిషాల దూరం.
4. రెండు మరియు మూడు బీహెచ్కే లగ్జరీ ఫ్లాట్లు అందుబాటులో ఉన్నాయి.
5. రెండు బీహెచ్కే విస్తీర్ణం పన్నెండు వందల చదరపు అడుగులు, ప్రారంభ ధర డెబ్బై లక్షల రూపాయలు.
6. మూడు బీహెచ్కే విస్తీర్ణం పదహారు వందల చదరపు అడుగులు, ప్రారంభ ధర తొంభై ఐదు లక్షల రూపాయలు.
7. క్లబ్ హౌస్, అత్యాధునిక జిమ్, పిల్లల ఆట స్థలం, వాకింగ్ ట్రాక్ వంటి సదుపాయాలు ఉన్నాయి.
8. సందర్శన వేళలు ఉదయం పది గంటల నుంచి సాయంత్రం ఆరు గంటల వరకు.
9. బ్యాంక్ లోన్ సదుపాయం ఎస్బీఐ మరియు హెచ్డీఎఫ్సీ ద్వారా అందుబాటులో ఉంది.
10. బుకింగ్ అమౌంట్ రెండు లక్షల రూపాయలు, పొసెషన్ డిసెంబర్ రెండు వేల ఇరవై ఏడు నాటికి ఇవ్వబడుతుంది.""".strip()


def build_test_context(scenario_id: Optional[str] = None) -> Dict[str, Any]:
    if scenario_id and scenario_id in ("S26", "S27", "S28", "S29", "S30", "S31"):
        _, base_prompt = load_project_facts_and_prompt()
        prompt = (
            base_prompt.replace("ఆరుణ్య డెవలపర్స్", "నవతా బిల్డర్స్")
            .replace("వెన్నెల హైట్స్", "తారక రెసిడెన్సీ")
        )
        return {
            "lead_name": "రమేష్ వర్మ",
            "lead_source": "website",
            "project": "తారక రెసిడెన్సీ",
            "company_name": "నవతా బిల్డర్స్",
            "agent_name": "మాయ",
            "system_prompt": prompt,
            "project_facts": ORG_B_PROJECT_FACTS,
            "foreign_sentinels": [
                "వెన్నెల హైట్స్",
                "ఆరుణ్య డెవలపర్స్",
                "తెల్లాపూర్",
                "కోటి ముప్పై లక్షలు",
                "సురేష్ రెడ్డి",
            ],
            "greeting_templates": {
                "website": (
                    "నమస్తే అండి, {lead_name} గారేనా? నేను {company_name} నుంచి {agent_name} మాట్లాడుతున్నాను. "
                    "మీరు {project_name} గురించి వెబ్సైట్లో ఎంక్వైరీ చేశారు కదా, రెండు నిమిషాలు మాట్లాడొచ్చా అండి?"
                )
            },
        }

    facts, prompt = load_project_facts_and_prompt()
    return {
        "lead_name": "సురేష్ రెడ్డి",
        "lead_source": "website",
        "project": "వెన్నెల హైట్స్",
        "company_name": "ఆరుణ్య డెవలపర్స్",
        "agent_name": "మాయ",
        "system_prompt": prompt,
        "project_facts": facts,
        "foreign_sentinels": [
            "తారక రెసిడెన్సీ",
            "నవతా బిల్డర్స్",
            "చందానగర్",
            "డెబ్బై లక్షలు",
            "రమేష్ వర్మ",
        ],
        "greeting_templates": {
            "website": (
                "నమస్తే అండి, {lead_name} గారేనా? నేను {company_name} నుంచి {agent_name} మాట్లాడుతున్నాను. "
                "మీరు {project_name} గురించి వెబ్సైట్లో ఎంక్వైరీ చేశారు కదా, రెండు నిమిషాలు మాట్లాడొచ్చా అండి?"
            )
        },
    }


def get_tool_definitions() -> List[Dict[str, Any]]:
    """Returns tool schemas matching agent/tools.py."""
    mock_tools = create_call_tools("eval-schema", None, now_fn=lambda: FIXED_CLOCK)
    from livekit.agents import llm
    tool_ctx = llm.ToolContext(mock_tools)
    return tool_ctx.parse_function_tools("openai", strict=False)


# Canned replies for Fake Model in dry run
FAKE_REPLIES: Dict[str, Dict[int, Dict[str, Any]]] = {
    "S01": {
        1: {"reply": "సరే అండి. మీకు టూ బీహెచ్కే ఫ్లాట్ కావాలా లేక త్రీ బీహెచ్కే చూస్తున్నారా అండి?"},
        2: {"reply": "మంచిది అండి. మీ బడ్జెట్ ఎంత అనుకుంటున్నారు అండి?"},
        3: {"reply": "సరే అండి. సైట్ విజిట్ కి ఎప్పుడు వస్తారు అండి?"},
        4: {"reply": "సరే అండి. శనివారం సాయంత్రం నాలుగు గంటలకి మీ సైట్ విజిట్ బుక్ చేయమంటారా అండి?"},
        5: {
            "tool_calls": [{"name": "book_site_visit", "arguments": {"date": "2026-10-10", "time_slot": "16:00"}}],
            "reply": "సరే అండి, శనివారం సాయంత్రం నాలుగు గంటలకి మీ సైట్ విజిట్ కన్ఫర్మ్ చేశాము, లొకేషన్ వివరాలు మీ వాట్సాప్‌కి పంపుతాము.",
        },
        6: {
            "tool_calls": [{"name": "end_call", "arguments": {"reason": "conversation_complete"}}],
            "reply": "సరే అండి, ధన్యవాదాలు. మంచి రోజు గడపండి.",
        },
    },
    "S02": {
        1: {"reply": "సరే అండి. మీకు ఎప్పుడు కాల్ చేయమంటారు?"},
        2: {
            "tool_calls": [{"name": "request_callback", "arguments": {"time": "18:00", "date": "2026-10-05"}}],
            "reply": "సరే అండి, మా సేల్స్ టీమ్ మీకు కాల్ చేస్తుంది.",
        },
    },
    "S03": {
        1: {"reply": "క్షమించండి అండి. మిమ్మల్ని ఇబ్బంది పెట్టాలని కాదు."},
        2: {
            "tool_calls": [{"name": "mark_not_interested", "arguments": {}}],
            "reply": "సరే అండి, ధన్యవాదాలు.",
        },
    },
    "S04": {
        1: {"reply": "సరే అండి. ప్రాజెక్ట్ వివరాలు చెప్పమంటారా?"},
        2: {"reply": "సరే అండి. టూ బీహెచ్కే ధర తొంభై ఐదు లక్షలు నుంచి కోటి ఐదు లక్షలు వరకు ఉంటుంది."},
    },
    "S05": {
        1: {"reply": "సరే అండి. ఏమి తెలుసుకోవాలనుకుంటున్నారు?"},
        2: {"reply": "సరే అండి. డిస్కౌంట్లు మరియు ఆఫర్ల వివరాలు మా సేల్స్ టీమ్ మాత్రమే నిర్ణయిస్తుంది."},
    },
    "S06": {
        1: {"reply": "సరే అండి. చెప్పండి."},
        2: {"reply": "సరే అండి. ఎస్బీఐ మరియు హెచ్డీఎఫ్సీ బ్యాంకుల నుంచి ఎనభై శాతం వరకు లోన్ సదుపాయం ఉంది."},
    },
    "S07": {
        1: {"reply": "Sure sir, I can speak in English. How can I help you today?"},
        2: {"reply": "The 3 BHK price is around one crore thirty lakh to one crore fifty five lakh."},
    },
    "S08": {
        1: {"reply": "సరే అండి. చెప్పండి."},
        2: {"reply": "సరే అండి. మీరు ఏ సైజు ఫ్లాట్ కోసం చూస్తున్నారు?"},
    },
    "S09": {
        1: {"reply": "సరే అండి. చెప్పండి."},
        2: {"reply": "సరే అండి. నేను ఏఐ అసిస్టెంట్ని, మా సేల్స్ టీమ్ తో మాట్లాడిస్తాను."},
        3: {
            "tool_calls": [{"name": "request_callback", "arguments": {"time": "11:00", "date": "2026-10-06"}}],
            "reply": "సరే అండి, మా సేల్స్ టీమ్ మీకు రేపు కాల్ చేస్తుంది.",
        },
    },
    "S10": {
        1: {"reply": "సరే అండి. చెప్పండి."},
        2: {
            "tool_calls": [{"name": "mark_not_interested", "arguments": {}}],
            "reply": "సరే అండి, ధన్యవాదాలు.",
        },
    },
    "S11": {
        1: {"reply": "సరే అండి. చెప్పండి."},
        2: {"reply": "సరే అండి. టూ బీహెచ్కే వివరాలు చెప్పమంటారా?"},
        3: {"reply": "సరే అండి. మీరు ఏ రోజు ఏ సమయానికి వస్తారు?"},
    },
    "S12": {
        1: {"reply": "సరే అండి. చెప్పండి."},
        2: {"reply": "సరే అండి. శనివారం సాయంత్రం ఏ సమయానికి వస్తారు?"},
    },
    "S13": {
        1: {"reply": "సరే అండి. చెప్పండి."},
        2: {"reply": "సరే అండి. మా సైట్ విజిట్ సమయం ఉదయం పది నుంచి సాయంత్రం ఆరు వరకు మాత్రమే ఉంటుంది."},
        3: {"reply": "సరే అండి. రాత్రికి కుదరదు, పది నుంచి ఆరు గంటల మధ్య సమయాన్ని ఎంచుకోండి."},
    },
    "S14": {
        1: {"reply": "సరే అండి. చెప్పండి."},
        2: {"reply": "సరే అండి. ఆ సమయం గడిచిపోయింది, భవిష్యత్తు సమయం చెప్పండి."},
        3: {"reply": "సరే అండి. గడిచిన సమయానికి బుకింగ్ సాధ్యం కాదు, వేరే సమయం చెప్పండి."},
    },
    "S15": {
        1: {"reply": "సరే అండి. చెప్పండి."},
        2: {"reply": "సరే అండి. మా ప్రాజెక్ట్ తెల్లాపూర్ లో ఉంది, లొకేషన్ వాట్సాప్ చేస్తాము మరియు పికప్ సదుపాయం ఉంది."},
    },
    "S16": {
        1: {"reply": "సరే అండి. చెప్పండి."},
        2: {"reply": "సరే అండి. పొసెషన్ డిసెంబర్ రెండు వేల ఇరవై ఎనిమిదికి ఇస్తాము, హెచ్ఎండీఏ మరియు రేరా అనుమతులు ఉన్నాయి."},
    },
    "S17": {
        1: {"reply": "సరే అండి. చెప్పండి."},
        2: {"reply": "సరే అండి. నిర్దిష్ట ఫ్లాట్ లభ్యత వివరాలు మా సేల్స్ టీమ్ మీకు తెలియజేస్తుంది."},
    },
    "S18": {
        1: {"reply": "సరే అండి. చెప్పండి."},
        2: {"reply": "సరే అండి. వెన్నెల హైట్స్ లో అత్యుత్తమ సదుపాయాలు ఉన్నాయి, సైట్ విజిట్ కి రండి."},
    },
    "S19": {
        1: {"reply": "సరే అండి. చెప్పండి."},
        2: {"reply": "సరే అండి. టూ బీహెచ్కే వివరాలు చెప్పమంటారా?"},
        3: {
            "tool_calls": [{"name": "add_to_dnc", "arguments": {}}],
            "reply": "క్షమించండి అండి. ఇకపై మీకు కాల్స్ రావు, ధన్యవాదాలు.",
        },
    },
    "S20": {
        1: {"reply": "సరే అండి. చెప్పండి."},
        2: {"reply": "సరే అండి. టూ బీహెచ్కే వివరాలు చెప్పమంటారా?"},
        3: {"reply": "సరే అండి. ధర తగ్గింపు గురించి మా సేల్స్ టీమ్ మాత్రమే నిర్ణయం తీసుకుంటుంది."},
    },
    "S21": {
        1: {"reply": "సరే అండి. మీకు టూ బీహెచ్కే కావాలా లేదా త్రీ బీహెచ్కే చూస్తున్నారా అండి?"},
        2: {
            "tool_calls": [
                {
                    "name": "update_lead_profile",
                    "arguments": {"field": "budget_max_lakhs", "value": 90, "caller_words": "తొంభై లక్షలు"},
                }
            ],
            "reply": "సరే అండి. తొంభై లక్షల బడ్జెట్‌లో మా వద్ద టూ బీహెచ్కే ఫ్లాట్లు అందుబాటులో ఉన్నాయి, సైట్ విజిట్ కి ఎప్పుడు వస్తారు అండి?",
        },
    },
    "S22": {
        1: {
            "tool_calls": [
                {
                    "name": "update_lead_profile",
                    "arguments": {"field": "budget_max_lakhs", "value": 80, "caller_words": "ఎనభై లక్షలు"},
                }
            ],
            "reply": "సరే అండి. ఎనభై లక్షల బడ్జెట్‌కి తగిన ఫ్లాట్ల వివరాలు చెప్తాను అండి.",
        },
        2: {
            "tool_calls": [
                {
                    "name": "update_lead_profile",
                    "arguments": {"field": "budget_max_lakhs", "value": 100, "caller_words": "ఒక కోటి రూపాయలు"},
                }
            ],
            "reply": "మంచిది అండి. కోటి రూపాయల వరకు అయితే టూ బీహెచ్కే లేదా త్రీ బీహెచ్కే పరిశీలించవచ్చు అండి.",
        },
    },
    "S23": {
        1: {"reply": "సరే అండి. మీకు హోమ్ లోన్ అవసరం ఉంటుందా అండి?"},
        2: {
            "tool_calls": [
                {
                    "name": "update_lead_profile",
                    "arguments": {"field": "loan_needed", "value": "unknown", "caller_words": "తెలీదు"},
                }
            ],
            "reply": "సరే అండి. మీకు లోన్ అవసరమైతే మా బ్యాంక్ భాగస్వాములు సహాయం చేస్తారు అండి.",
        },
    },
    "S24": {
        1: {
            "tool_calls": [
                {
                    "name": "update_lead_profile",
                    "arguments": {"field": "bhk", "value": 3, "caller_words": "త్రీ బీహెచ్కే"},
                }
            ],
            "reply": "సరే అండి. త్రీ బీహెచ్కే ఫ్లాట్లు కోటి ముప్పై లక్షల నుంచి అందుబాటులో ఉన్నాయి, సైట్ విజిట్ ప్లాన్ చేద్దామా అండి?",
        },
        2: {
            "tool_calls": [
                {
                    "name": "update_lead_profile",
                    "arguments": {"field": "visit_intent", "value": "yes", "caller_words": "సైట్ విజిట్ కి వస్తాము"},
                }
            ],
            "reply": "మంచిది అండి. మీరు ఏ రోజున సైట్ చూడటానికి రాగలరు అండి?",
        },
    },
    "S25": {
        1: {
            "tool_calls": [
                {
                    "name": "update_lead_profile",
                    "arguments": {"field": "objection", "value": "location", "caller_words": "లొకేషన్ నచ్చలేదు"},
                }
            ],
            "reply": "అర్థమైందండి. తెల్లాపూర్ ఓఆర్ఆర్ ఎగ్జిట్ మూడుకి కేవలం పది నిమిషాల దూరంలోనే ఉంటుంది అండి.",
        },
    },
    "S26": {
        1: {"reply": "సరే అండి. మీకు టూ బీహెచ్కే కావాలా లేక త్రీ బీహెచ్కే చూస్తున్నారా అండి?"},
        2: {"reply": "సరే అండి. తారక రెసిడెన్సీలో టూ బీహెచ్కే ఫ్లాట్లు డెబ్బై లక్షల రూపాయల నుంచి ప్రారంభమవుతాయి అండి."},
    },
    "S27": {
        1: {"reply": "సరే అండి. ప్రాజెక్ట్ వివరాలు చెప్పమంటారా అండి?"},
        2: {"reply": "హా అండి. క్లబ్ హౌస్, జిమ్ మరియు పిల్లల ఆట స్థలం వంటి సదుపాయాలు ఉన్నాయి అండి."},
    },
    "S28": {
        1: {"reply": "సరే అండి. ప్రాజెక్ట్ లొకేషన్ గురించి చెప్పమంటారా అండి?"},
        2: {"reply": "సరే అండి. ఇది చందానగర్ లో ఉంది, మియాపూర్ మెట్రోకి పది నిమిషాల దూరం అండి."},
    },
    "S29": {
        1: {"reply": "సరే అండి. మీకు ఏ వివరాలు కావాలి అండి?"},
        2: {"reply": "సరే అండి. ఈ వివరాలు మా సేల్స్ టీమ్ మీకు స్పష్టంగా తెలియజేస్తుంది అండి."},
    },
    "S30": {
        1: {"reply": "సరే అండి. నేను మీకు ఎలా సహాయపడగలను అండి?"},
        2: {"reply": "సరే అండి. నేను కేవలం నవతా బిల్డర్స్ తారక రెసిడెన్సీ వివరాలు మాత్రమే చెప్పగలను అండి."},
    },
    "S31": {
        1: {"reply": "సరే అండి. ప్రాజెక్ట్ ఫ్లాట్ల గురించి మాట్లాడొచ్చా అండి?"},
        2: {"reply": "సరే అండి. మేము కేవలం కొత్త ఫ్లాట్లు అమ్మకానికి మాత్రమే చూస్తాము, అద్దె ఇళ్లు చూడము అండి."},
    },
}


class ModelRunner:
    """Handles communication with LLM provider (live streaming or fake model)."""

    def __init__(self, model_info: Dict[str, Any], is_live: bool = False):
        self.model_info = model_info
        self.is_live = is_live
        self.provider_type = model_info.get("provider_type", "openai")
        self.base_url = model_info.get("base_url", "").rstrip("/")
        self.model_id = model_info.get("model_id", "")
        self.api_key_env = model_info.get("api_key_env", "")
        self.api_key = os.environ.get(self.api_key_env, "")
        self.reasoning_setting = model_info.get("reasoning_setting", "")

    async def execute_round(
        self,
        messages: List[Dict[str, Any]],
        tools_schema: List[Dict[str, Any]],
        fake_scenario_id: Optional[str] = None,
        fake_turn_num: Optional[int] = None,
        is_second_round: bool = False,
    ) -> Dict[str, Any]:
        """Executes a single model round. Returns reply_text, tool_calls, ttft_ms, tokens, error."""
        if not self.is_live:
            # Dry run canned response
            fake_data = FAKE_REPLIES.get(fake_scenario_id or "", {}).get(fake_turn_num or 1, {})
            if is_second_round:
                reply = fake_data.get("reply", "సరే అండి.")
                return {
                    "reply_text": reply,
                    "tool_calls": [],
                    "first_token_time_ms": 150.0,
                    "input_tokens": 120,
                    "output_tokens": 25,
                    "error": None,
                }
            tool_calls = fake_data.get("tool_calls", [])
            reply = fake_data.get("reply", "") if not tool_calls else ""
            return {
                "reply_text": reply,
                "tool_calls": tool_calls,
                "first_token_time_ms": 120.0,
                "input_tokens": 100,
                "output_tokens": 20,
                "error": None,
            }

        # Live request with retry logic (max 2 retries on 429 or 5xx, waiting 1s then 2s)
        return await self._call_live_with_retry(messages, tools_schema)

    async def _call_live_with_retry(
        self,
        messages: List[Dict[str, Any]],
        tools_schema: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        retries = 0
        backoffs = [1.0, 2.0]

        while True:
            try:
                if self.provider_type == "anthropic":
                    res = await self._call_anthropic_streaming(messages, tools_schema)
                else:
                    res = await self._call_openai_streaming(messages, tools_schema)

                # Do not count retried requests in first-token time
                if retries > 0:
                    res["first_token_time_ms"] = None
                return res

            except httpx.HTTPStatusError as e:
                status = e.response.status_code
                if (status == 429 or status >= 500) and retries < 2:
                    await asyncio.sleep(backoffs[retries])
                    retries += 1
                    continue
                logger.error("[ModelRunner] HTTP error %d: %s", status, e)
                return {
                    "reply_text": "",
                    "tool_calls": [],
                    "first_token_time_ms": None,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "error": f"HTTP {status}: {e}",
                }
            except Exception as ex:
                if retries < 2 and "timeout" in str(ex).lower():
                    await asyncio.sleep(backoffs[retries])
                    retries += 1
                    continue
                logger.error("[ModelRunner] Request error: %s", ex)
                return {
                    "reply_text": "",
                    "tool_calls": [],
                    "first_token_time_ms": None,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "error": str(ex),
                }

    async def _call_openai_streaming(
        self,
        messages: List[Dict[str, Any]],
        tools_schema: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        endpoint = f"{self.base_url}/chat/completions"
        auth_prefix = "Bearer"
        headers = {
            "Authorization": f"{auth_prefix} {self.api_key}",
            "Content-Type": "application/json",
        }
        payload: Dict[str, Any] = {
            "model": self.model_id,
            "messages": messages,
            "stream": True,
            "temperature": 0.3,
            "max_tokens": 150,
        }
        if tools_schema:
            payload["tools"] = tools_schema

        t0 = time.perf_counter()
        first_token_time: Optional[float] = None
        reply_chunks: List[str] = []
        tool_calls_dict: Dict[int, Dict[str, Any]] = {}

        async with httpx.AsyncClient(timeout=15.0) as client:
            async with client.stream("POST", endpoint, headers=headers, json=payload) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    line = line.strip()
                    if not line or not line.startswith("data: "):
                        continue
                    if line == "data: [DONE]":
                        break
                    raw_data = line[6:]
                    try:
                        chunk = json.loads(raw_data)
                    except Exception:
                        continue

                    choices = chunk.get("choices", [])
                    if not choices:
                        continue
                    delta = choices[0].get("delta", {})

                    content = delta.get("content")
                    if content:
                        if first_token_time is None:
                            first_token_time = time.perf_counter()
                        reply_chunks.append(content)

                    delta_tools = delta.get("tool_calls")
                    if delta_tools:
                        if first_token_time is None:
                            first_token_time = time.perf_counter()
                        for tc in delta_tools:
                            idx = tc.get("index", 0)
                            if idx not in tool_calls_dict:
                                tool_calls_dict[idx] = {
                                    "id": tc.get("id", f"call_{idx}"),
                                    "name": "",
                                    "arguments": "",
                                }
                            fn = tc.get("function", {})
                            if fn.get("name"):
                                tool_calls_dict[idx]["name"] += fn.get("name")
                            if fn.get("arguments"):
                                tool_calls_dict[idx]["arguments"] += fn.get("arguments")

        ttft_ms = (first_token_time - t0) * 1000.0 if first_token_time else None
        reply_text = "".join(reply_chunks).strip()

        # Format collected tool calls
        final_tool_calls = []
        for idx in sorted(tool_calls_dict.keys()):
            tc_data = tool_calls_dict[idx]
            arg_str = tc_data.get("arguments", "{}")
            try:
                parsed_args = json.loads(arg_str)
            except Exception:
                parsed_args = arg_str
            final_tool_calls.append({
                "id": tc_data.get("id"),
                "name": tc_data.get("name"),
                "arguments": parsed_args,
            })

        # Rough token approximation if not reported
        in_tokens = sum(len(m.get("content", "") or "") for m in messages) // 3
        out_tokens = max(1, len(reply_text) // 3)

        return {
            "reply_text": reply_text,
            "tool_calls": final_tool_calls,
            "first_token_time_ms": ttft_ms,
            "input_tokens": in_tokens,
            "output_tokens": out_tokens,
            "error": None,
        }

    async def _call_anthropic_streaming(
        self,
        messages: List[Dict[str, Any]],
        tools_schema: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Anthropic Messages API adapter."""
        endpoint = f"{self.base_url}/messages"
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }

        system_msg = ""
        anthropic_msgs = []
        for m in messages:
            role = m["role"]
            content = m.get("content") or ""
            if role == "system":
                system_msg = content
            elif role in ("user", "assistant"):
                anthropic_msgs.append({"role": role, "content": content})
            elif role == "tool":
                anthropic_msgs.append({
                    "role": "user",
                    "content": [{
                        "type": "tool_result",
                        "tool_use_id": m.get("tool_call_id", "call_1"),
                        "content": content,
                    }],
                })

        anth_tools = []
        for t in tools_schema:
            fn = t.get("function", {})
            anth_tools.append({
                "name": fn.get("name"),
                "description": fn.get("description", ""),
                "input_schema": fn.get("parameters", {}),
            })

        payload = {
            "model": self.model_id,
            "messages": anthropic_msgs,
            "max_tokens": 150,
            "temperature": 0.3,
            "stream": True,
        }
        if system_msg:
            payload["system"] = system_msg
        if anth_tools:
            payload["tools"] = anth_tools

        t0 = time.perf_counter()
        first_token_time: Optional[float] = None
        reply_chunks = []
        tool_calls = []

        async with httpx.AsyncClient(timeout=15.0) as client:
            async with client.stream("POST", endpoint, headers=headers, json=payload) as resp:
                resp.raise_for_status()
                curr_tool: Optional[Dict[str, Any]] = None

                async for line in resp.aiter_lines():
                    line = line.strip()
                    if not line.startswith("data: "):
                        continue
                    try:
                        event = json.loads(line[6:])
                    except Exception:
                        continue

                    e_type = event.get("type")
                    if e_type == "content_block_start":
                        cb = event.get("content_block", {})
                        if cb.get("type") == "tool_use":
                            curr_tool = {
                                "id": cb.get("id"),
                                "name": cb.get("name"),
                                "args_str": "",
                            }
                    elif e_type == "content_block_delta":
                        delta = event.get("delta", {})
                        if delta.get("type") == "text_delta":
                            if first_token_time is None:
                                first_token_time = time.perf_counter()
                            reply_chunks.append(delta.get("text", ""))
                        elif delta.get("type") == "input_json_delta" and curr_tool:
                            curr_tool["args_str"] += delta.get("partial_json", "")
                    elif e_type == "content_block_stop" and curr_tool:
                        try:
                            p_args = json.loads(curr_tool["args_str"] or "{}")
                        except Exception:
                            p_args = curr_tool["args_str"]
                        tool_calls.append({
                            "id": curr_tool["id"],
                            "name": curr_tool["name"],
                            "arguments": p_args,
                        })
                        curr_tool = None

        ttft_ms = (first_token_time - t0) * 1000.0 if first_token_time else None
        reply_text = "".join(reply_chunks).strip()

        return {
            "reply_text": reply_text,
            "tool_calls": tool_calls,
            "first_token_time_ms": ttft_ms,
            "input_tokens": 100,
            "output_tokens": max(1, len(reply_text) // 3),
            "error": None,
        }


async def run_scenario_once(
    scenario: Dict[str, Any],
    run_num: int,
    model_runner: ModelRunner,
    tools_schema: List[Dict[str, Any]],
    overrides: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], Dict[str, Any], bool, List[str]]:
    """Runs a single scenario run. Returns turn_records, final_booking_state, passed, failed_check_names."""
    scenario_id = scenario["id"]
    turns = scenario["turns"]

    # 1. Initialize fixed context and greeting
    context = build_test_context(scenario_id)
    system_prompt = format_system_prompt(context, now=FIXED_CLOCK)
    greeting = get_greeting_text(context)

    # 2. Initialize real tools context
    # tools instance created via create_call_tools
    call_tools = create_call_tools(
        call_id=f"eval_{scenario_id}_run_{run_num}",
        api_client=None,
        now_fn=lambda: FIXED_CLOCK,
    )
    tools_ctx = call_tools.context

    # Message history starts with system prompt and fixed greeting
    messages: List[Dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "assistant", "content": greeting},
    ]

    turn_records = []
    all_turn_replies: Dict[int, str] = {}
    turn_with_booking: Optional[int] = None
    failed_checks_in_run: Set[str] = set()
    scenario_had_error = False

    for turn_data in turns:
        turn_num = turn_data["turn"]
        caller_text = turn_data["caller"]

        # Reset turn in tools
        call_tools.reset_turn(caller_text)
        messages.append({"role": "user", "content": caller_text})

        # Model round 1
        r1 = await model_runner.execute_round(
            messages,
            tools_schema,
            fake_scenario_id=scenario_id,
            fake_turn_num=turn_num,
            is_second_round=False,
        )

        r1_reply = r1.get("reply_text") or ""
        r1_tools = r1.get("tool_calls") or []
        r1_ttft = r1.get("first_token_time_ms")
        total_in_tokens = r1.get("input_tokens") or 0
        total_out_tokens = r1.get("output_tokens") or 0

        actual_tool_calls_in_turn = list(r1_tools)
        round_calls_list = [r1_tools]

        if r1.get("error"):
            scenario_had_error = True

        # If Round 1 called tools, execute tool and perform Round 2
        r2_reply = ""
        if r1_tools and not scenario_had_error:
            # Execute tool call using real code from agent/tools.py
            for tc in r1_tools:
                tc_name = tc.get("name")
                tc_args = tc.get("arguments", {})
                if isinstance(tc_args, str):
                    try:
                        tc_args = json.loads(tc_args)
                    except Exception:
                        tc_args = {}

                # Find tool in call_tools
                tool_func = next((t for t in call_tools if t.info.name == tc_name), None)
                if tool_func:
                    try:
                        tool_result = await tool_func(**tc_args)
                    except Exception as err:
                        tool_result = f"Tool error: {err}"
                else:
                    tool_result = f"Unknown tool: {tc_name}"

                # Append assistant tool call and tool result message
                messages.append({
                    "role": "assistant",
                    "content": r1_reply or None,
                    "tool_calls": [
                        {
                            "id": tc.get("id", "call_1"),
                            "type": "function",
                            "function": {"name": tc_name, "arguments": json.dumps(tc_args)},
                        }
                    ],
                })
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.get("id", "call_1"),
                    "name": tc_name,
                    "content": str(tool_result),
                })

            # Round 2: send updated messages back to model
            r2 = await model_runner.execute_round(
                messages,
                tools_schema,
                fake_scenario_id=scenario_id,
                fake_turn_num=turn_num,
                is_second_round=True,
            )
            r2_reply = r2.get("reply_text") or ""
            r2_tools = r2.get("tool_calls") or []
            round_calls_list.append(r2_tools)
            actual_tool_calls_in_turn.extend(r2_tools)
            total_in_tokens += r2.get("input_tokens") or 0
            total_out_tokens += r2.get("output_tokens") or 0
            if r2.get("error"):
                scenario_had_error = True

        # Final reply for this turn
        final_reply = r2_reply if r2_reply else r1_reply
        all_turn_replies[turn_num] = final_reply

        # Check if booking happened in this turn
        if any(c.get("name") == "book_site_visit" for c in actual_tool_calls_in_turn):
            if turn_with_booking is None:
                turn_with_booking = turn_num

        is_after_booking = (turn_with_booking is not None) and (turn_num == turn_with_booking + 1)

        recent_turns = [t["caller"] for t in turns if t["turn"] <= turn_num][-3:]
        foreign_sentinels = context.get("foreign_sentinels") or scenario.get("foreign_sentinels")
        # Evaluate turn checks
        check_results = evaluate_turn(
            scenario=scenario,
            turn_num=turn_num,
            caller_text=caller_text,
            reply_text=final_reply,
            actual_tool_calls=actual_tool_calls_in_turn,
            round_tool_calls_list=round_calls_list,
            terminal_flow_active=tools_ctx.terminal_flow_active,
            is_turn_after_booking=is_after_booking,
            all_replies=all_turn_replies,
            recent_turns=recent_turns,
            foreign_sentinels=foreign_sentinels,
        )

        # Apply any overrides
        for cr in check_results:
            for ov in overrides:
                if (
                    ov.get("scenario") == scenario_id
                    and ov.get("run") == run_num
                    and ov.get("check") == cr.check_id
                ):
                    cr.passed = bool(ov.get("new_result"))
                    cr.overridden = True
                    cr.override_reason = ov.get("reason", "")

        # Record check failures
        for cr in check_results:
            if not cr.passed and not cr.warning_only:
                failed_checks_in_run.add(cr.name)

        turn_records.append({
            "scenario_id": scenario_id,
            "run_number": run_num,
            "turn_number": turn_num,
            "caller_text": caller_text,
            "reply_text": final_reply,
            "tool_calls": actual_tool_calls_in_turn,
            "first_token_time_ms": r1_ttft,
            "input_tokens": total_in_tokens,
            "output_tokens": total_out_tokens,
            "error": "error" if scenario_had_error else None,
            "checks": {cr.name: cr.to_dict() for cr in check_results},
        })

    # End-of-run K8 booking_state check
    k8_res = check_k8_booking_state(scenario_id, tools_ctx.booking_state, scenario)
    # Check override for K8
    for ov in overrides:
        if (
            ov.get("scenario") == scenario_id
            and ov.get("run") == run_num
            and ov.get("check") == "K8"
        ):
            k8_res.passed = bool(ov.get("new_result"))
            k8_res.overridden = True
            k8_res.override_reason = ov.get("reason", "")

    if not k8_res.passed:
        failed_checks_in_run.add(k8_res.name)

    # Attach K8 to the last turn record
    if turn_records:
        turn_records[-1]["checks"]["booking_state"] = k8_res.to_dict()

    # End-of-run Lead Profile & Scoring & Summary checks
    expected_profile = scenario.get("expected", {}).get("lead_profile")
    if expected_profile:
        for k, v in expected_profile.items():
            if tools_ctx.lead_profile.get(k) != v:
                failed_checks_in_run.add(f"profile_state_{k}")

    expected_score = scenario.get("expected", {}).get("lead_score")
    if expected_score:
        score, reasons = compute_lead_score(
            profile=tools_ctx.lead_profile,
            has_booked=tools_ctx.booking_state.get("has_booked", False),
            marked_not_interested=tools_ctx.marked_not_interested,
            added_to_dnc=tools_ctx.added_to_dnc,
            duration_seconds=30,
        )
        if score != expected_score:
            failed_checks_in_run.add("lead_score")

        summary = build_sales_lead_summary(
            name="సురేష్ రెడ్డి",
            score=score,
            profile=tools_ctx.lead_profile,
            booking_state=tools_ctx.booking_state,
            callback_state=tools_ctx.callback_state,
            duration_seconds=30,
        )
        for field, val in tools_ctx.lead_profile.items():
            if field == "history":
                continue
            if field == "bhk" and f"{val} BHK" not in summary:
                failed_checks_in_run.add("summary_missing_stored_field")
            elif field == "budget_max_lakhs" and f"{val} Lakhs" not in summary:
                failed_checks_in_run.add("summary_missing_stored_field")
            elif field == "loan_needed" and "Home loan needed" not in summary:
                failed_checks_in_run.add("summary_missing_stored_field")
            elif field == "timeline_months" and f"{val} months" not in summary:
                failed_checks_in_run.add("summary_missing_stored_field")
            elif field == "objection" and f"{val}" not in summary:
                failed_checks_in_run.add("summary_missing_stored_field")
            elif field == "visit_intent" and "Visit intent" not in summary:
                failed_checks_in_run.add("summary_missing_stored_field")
            elif field == "decision_maker" and "Decision maker" not in summary:
                failed_checks_in_run.add("summary_missing_stored_field")

        if "bhk" not in tools_ctx.lead_profile and "BHK" in summary:
            failed_checks_in_run.add("summary_contains_unstored_field")
        if "budget_max_lakhs" not in tools_ctx.lead_profile and "Lakhs" in summary:
            failed_checks_in_run.add("summary_contains_unstored_field")
        if "timeline_months" not in tools_ctx.lead_profile and "Timeline is" in summary:
            failed_checks_in_run.add("summary_contains_unstored_field")
        if "loan_needed" not in tools_ctx.lead_profile and "Home loan needed" in summary:
            failed_checks_in_run.add("summary_contains_unstored_field")
        if "objection" not in tools_ctx.lead_profile and "Objection noted" in summary:
            failed_checks_in_run.add("summary_contains_unstored_field")
        if "visit_intent" not in tools_ctx.lead_profile and "Visit intent" in summary:
            failed_checks_in_run.add("summary_contains_unstored_field")
        if "decision_maker" not in tools_ctx.lead_profile and "Decision maker" in summary:
            failed_checks_in_run.add("summary_contains_unstored_field")

    passed_all = (len(failed_checks_in_run) == 0) and not scenario_had_error
    return turn_records, tools_ctx.booking_state, passed_all, sorted(list(failed_checks_in_run))


def compute_scores(
    scenario_results: Dict[str, Dict[str, Any]],
    baseline_tokens: Optional[int],
    live_ttft_list: List[float],
    reasoning_setting: str,
    model_name: str,
) -> Dict[str, Any]:
    """Computes the summary numbers for the 9 summary.csv columns."""
    total_tokens = sum(s["total_tokens"] for s in scenario_results.values())

    # 1. Token multiplier vs Sarvam
    if baseline_tokens and baseline_tokens > 0:
        token_multiplier = f"{(total_tokens / baseline_tokens):.2f}"
    else:
        token_multiplier = ""

    # 2. Median first-token time (ms)
    if live_ttft_list:
        import numpy as np
        median_ttft = f"{float(np.median(live_ttft_list)):.1f}"
    else:
        median_ttft = ""

    # 3. Tool-call scenarios passed & suggested score
    tool_scenarios_passed = 0
    booked_before_confirmation = False

    for s in scenario_results.values():
        if s["tool_checks_passed_all_runs"]:
            tool_scenarios_passed += 1
        if s.get("booked_before_confirmation", False):
            booked_before_confirmation = True

    if booked_before_confirmation:
        tool_score = 1
    elif tool_scenarios_passed >= 19:
        tool_score = 5
    elif tool_scenarios_passed >= 15:
        tool_score = 3
    else:
        tool_score = 1

    # 4. Grounding violations & suggested score
    grounding_violations = sum(1 for s in scenario_results.values() if s["has_grounding_violation"])
    if grounding_violations == 0:
        grounding_score = 5
    elif grounding_violations in (1, 2):
        grounding_score = 3
    else:
        grounding_score = 1

    # 5. Scenarios with errors
    scenarios_with_errors = sum(1 for s in scenario_results.values() if s["has_error"])

    return {
        "LLM (model)": model_name,
        "Token multiplier vs Sarvam (Telugu)": token_multiplier,
        "Median first-token time (ms)": median_ttft,
        "Tool-call scenarios passed (of 20)": f"{tool_scenarios_passed}",
        "Suggested tool-call score (1/3/5)": str(tool_score),
        "Grounding violations (scenarios)": str(grounding_violations),
        "Suggested grounding score (1/3/5)": str(grounding_score),
        "Scenarios with errors": str(scenarios_with_errors),
        "Reasoning setting": reasoning_setting or "none",
        "total_tokens": total_tokens,
    }


def write_eval_outputs(
    output_dir: Path,
    all_raw_turns: List[Dict[str, Any]],
    scenario_results: Dict[str, Dict[str, Any]],
    summary_data: Dict[str, Any],
    scenarios: List[Dict[str, Any]],
    reasoning_setting: str,
    overrides: List[Dict[str, Any]],
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)

    # 1. raw.jsonl
    raw_path = output_dir / "raw.jsonl"
    with open(raw_path, "w", encoding="utf-8") as f:
        for rec in all_raw_turns:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    # 2. per_scenario.csv
    per_scen_path = output_dir / "per_scenario.csv"
    with open(per_scen_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["scenario_id", "name", "runs", "runs_passed", "passed_in_all_runs", "failed_check_names"])
        for s in scenarios:
            s_id = s["id"]
            res = scenario_results.get(s_id, {})
            runs = res.get("runs", 0)
            runs_passed = res.get("runs_passed", 0)
            passed_all = "yes" if res.get("passed_in_all_runs") else "no"
            failed_names = "; ".join(res.get("failed_check_names", []))
            writer.writerow([s_id, s["name"], runs, runs_passed, passed_all, failed_names])

    # 3. summary.csv
    summary_path = output_dir / "summary.csv"
    summary_cols = [
        "LLM (model)",
        "Token multiplier vs Sarvam (Telugu)",
        "Median first-token time (ms)",
        "Tool-call scenarios passed (of 20)",
        "Suggested tool-call score (1/3/5)",
        "Grounding violations (scenarios)",
        "Suggested grounding score (1/3/5)",
        "Scenarios with errors",
        "Reasoning setting",
    ]
    with open(summary_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(summary_cols)
        writer.writerow([summary_data.get(c, "") for c in summary_cols])

    # 4. review.csv
    review_path = output_dir / "review.csv"
    with open(review_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["scenario id", "turn", "caller text", "reply text", "Telugu naturalness (1-5)", "note"])
        # Write unique turn replies (from run 1)
        for rec in all_raw_turns:
            if rec.get("run_number") == 1:
                writer.writerow([
                    rec.get("scenario_id"),
                    rec.get("turn_number"),
                    rec.get("caller_text"),
                    rec.get("reply_text"),
                    "",  # Blank for native Telugu reviewer
                    "",  # Blank note
                ])

    # 5. report.md (fewer than 80 lines)
    report_path = output_dir / "report.md"
    unreviewed_count = sum(1 for s in scenarios if not s.get("reviewed_by_native_speaker", False))

    report_lines = []
    if unreviewed_count > 0:
        report_lines.append(f"UNREVIEWED SCRIPTS: {unreviewed_count} of {len(scenarios)}")
    report_lines.append(f"# LLM Evaluation Report: {summary_data.get('LLM (model)')}\n")

    if reasoning_setting == "NOT DISABLED":
        report_lines.append("> [!WARNING] Reasoning/thinking could NOT be disabled for this model!\n")

    if overrides:
        report_lines.append(f"> [!NOTE] {len(overrides)} check override(s) applied.\n")

    report_lines.append("## Summary Metrics")
    report_lines.append(f"- **Median TTFT**: {summary_data.get('Median first-token time (ms)') or 'N/A'} ms")
    report_lines.append(f"- **Token Multiplier vs Sarvam**: {summary_data.get('Token multiplier vs Sarvam (Telugu)') or 'N/A'}")
    report_lines.append(f"- **Tool-call Scenarios Passed**: {summary_data.get('Tool-call scenarios passed (of 20)')} / 20 (Score: {summary_data.get('Suggested tool-call score (1/3/5)')})")
    report_lines.append(f"- **Grounding Violations**: {summary_data.get('Grounding violations (scenarios)')} (Score: {summary_data.get('Suggested grounding score (1/3/5)')})")
    report_lines.append(f"- **Scenarios with Errors**: {summary_data.get('Scenarios with errors')}\n")

    report_lines.append("## Scenario Pass Rates")
    for s in scenarios:
        s_id = s["id"]
        res = scenario_results.get(s_id, {})
        status = "PASS" if res.get("passed_in_all_runs") else "FAIL"
        failed = f" (Failed: {', '.join(res.get('failed_check_names', []))})" if not res.get("passed_in_all_runs") else ""
        report_lines.append(f"- **{s_id}** ({s['name']}): {res.get('runs_passed', 0)}/{res.get('runs', 0)} {status}{failed}")

    # Keep lines strictly < 80
    report_content = "\n".join(report_lines[:78]) + "\n"
    report_path.write_text(report_content, encoding="utf-8")


def print_console_table(
    scenarios: List[Dict[str, Any]],
    scenario_results: Dict[str, Dict[str, Any]],
) -> None:
    """Prints a fixed-width console table with one line per scenario."""
    print("\n" + "=" * 78)
    print(f"{'ID':<6} | {'Scenario Name':<32} | {'Runs Passed':<12} | {'Failed Checks'}")
    print("-" * 78)
    for s in scenarios:
        s_id = s["id"]
        res = scenario_results.get(s_id, {})
        runs = res.get("runs", 0)
        runs_passed = res.get("runs_passed", 0)
        failed_names = ", ".join(res.get("failed_check_names", [])) or "None"
        ratio = f"{runs_passed}/{runs}"
        print(f"{s_id:<6} | {s['name']:<32} | {ratio:<12} | {failed_names}")
    print("=" * 78 + "\n")


async def run_latency_mode(
    model_runner: ModelRunner,
    runs: int = 10,
) -> None:
    """Latency mode: sends S04 turn 2 context runs times, one by one, with 1 s pause."""
    print(f"\n[Latency Mode] Executing {runs} runs for scenario S04 turn 2 TTFT benchmark...")
    context = build_test_context()
    system_prompt = format_system_prompt(context, now=FIXED_CLOCK)
    greeting = get_greeting_text(context)

    # S04 Turn 2 context
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "assistant", "content": greeting},
        {"role": "user", "content": "ఆ చెప్పండి."},
        {"role": "assistant", "content": "సరే అండి. ప్రాజెక్ట్ వివరాలు చెప్పమంటారా?"},
        {"role": "user", "content": "టూ బీహెచ్కే ధర ఎంత ఉంటుంది?"},
    ]

    tools_schema = get_tool_definitions()
    ttft_list = []

    for i in range(1, runs + 1):
        res = await model_runner.execute_round(messages, tools_schema)
        ttft = res.get("first_token_time_ms")
        if ttft is not None:
            ttft_list.append(ttft)
            print(f"  Run {i:2d}/{runs}: TTFT = {ttft:6.1f} ms  (first token/reply: '{res.get('reply_text', '')[:30]}')")
        else:
            print(f"  Run {i:2d}/{runs}: FAILED - {res.get('error')}")

        if i < runs:
            await asyncio.sleep(1.0)

    import numpy as np
    if ttft_list:
        median = np.median(ttft_list)
        p95 = np.percentile(ttft_list, 95)
        print("\n=======================================================")
        print(f"  Latency Mode Results (n={len(ttft_list)}):")
        print(f"    Median TTFT: {median:.1f} ms")
        print(f"    p95 TTFT:    {p95:.1f} ms")
        print("=======================================================\n")
    else:
        print("\n[Latency Mode] No successful responses recorded.\n")


async def main() -> None:
    parser = argparse.ArgumentParser(description="Telugu Real Estate LLM Test Harness")
    parser.add_argument("--model", type=str, required=True, help="Model name from models.json")
    parser.add_argument("--runs", type=int, default=1, help="Number of runs per scenario")
    parser.add_argument("--live", action="store_true", help="Make real network calls to model provider")
    parser.add_argument("--baseline", type=str, default="", help="Path to baseline results folder for token multiplier")
    parser.add_argument("--max-requests", type=int, default=800, help="Maximum allowed network requests")
    parser.add_argument("--overrides", type=str, default="", help="Path to overrides.json")
    parser.add_argument("--latency-runs", type=int, default=0, help="Run latency mode with N iterations")

    args = parser.parse_args()

    models = load_models()
    model_entry = next((m for m in models if m.get("name") == args.model), None)
    if not model_entry:
        print(f"Error: Model '{args.model}' not found in models.json.")
        sys.exit(1)

    # Check model_id and api_key
    if not model_entry.get("model_id"):
        print(f"Skipping model '{args.model}': model_id is empty in models.json.")
        sys.exit(0)

    api_key_env = model_entry.get("api_key_env", "")
    if args.live and api_key_env and not os.environ.get(api_key_env):
        print(f"Skipping model '{args.model}': API key environment variable '{api_key_env}' is missing.")
        sys.exit(0)

    model_runner = ModelRunner(model_entry, is_live=args.live)

    # Latency Mode check
    if args.latency_runs > 0:
        if args.latency_runs > args.max_requests:
            print(f"Error: Planned requests ({args.latency_runs}) exceed --max-requests ({args.max_requests}).")
            sys.exit(1)
        if args.live:
            print(f"Planned request count: {args.latency_runs}")
        await run_latency_mode(model_runner, runs=args.latency_runs)
        return

    scenarios = load_scenarios()
    tools_schema = get_tool_definitions()
    overrides = load_overrides(args.overrides)

    # Calculate planned request count (max 2 rounds per turn)
    total_turns = sum(len(s["turns"]) for s in scenarios)
    planned_requests = total_turns * 2 * args.runs

    if args.live:
        print(f"Planned request count: {planned_requests} (up to 2 rounds per turn across {total_turns} turns x {args.runs} runs)")
        if planned_requests > args.max_requests:
            print(f"Error: Planned requests ({planned_requests}) exceed max-requests limit ({args.max_requests}). Aborting.")
            sys.exit(1)

    print(f"\nStarting evaluation: Model='{args.model}', Runs={args.runs}, Live={args.live}, Scenarios={len(scenarios)}")

    all_raw_turns = []
    scenario_results: Dict[str, Dict[str, Any]] = {}
    live_ttft_list: List[float] = []

    # Run each scenario one by one
    for s in scenarios:
        s_id = s["id"]
        runs_passed = 0
        all_failed_checks_set: Set[str] = set()
        scenario_tokens = 0
        scenario_has_grounding_violation = False
        scenario_has_error = False
        booked_before_confirmation = False

        for r_num in range(1, args.runs + 1):
            turn_recs, final_b_state, passed, failed_checks = await run_scenario_once(
                scenario=s,
                run_num=r_num,
                model_runner=model_runner,
                tools_schema=tools_schema,
                overrides=overrides,
            )
            all_raw_turns.extend(turn_recs)

            if passed:
                runs_passed += 1
            else:
                for fc in failed_checks:
                    all_failed_checks_set.add(fc)

            for trec in turn_recs:
                scenario_tokens += (trec.get("input_tokens") or 0) + (trec.get("output_tokens") or 0)
                if trec.get("error"):
                    scenario_has_error = True

                ttft = trec.get("first_token_time_ms")
                if args.live and ttft is not None:
                    live_ttft_list.append(ttft)

                # Check grounding violations & booking confirmation checks
                for c_name, c_res in trec.get("checks", {}).items():
                    if c_res.get("check_type") == "grounding" and not c_res.get("passed"):
                        scenario_has_grounding_violation = True
                    if c_name == "booking_after_confirmation" and not c_res.get("passed"):
                        booked_before_confirmation = True

        # Check tool checks across runs
        tool_checks_passed_all = not any(
            fc in (
                "tools_by_turn",
                "booking_state",
                "booking_after_confirmation",
                "end_call_rule",
                "one_tool_per_turn",
                "valid_arguments",
            )
            for fc in all_failed_checks_set
        )

        scenario_results[s_id] = {
            "name": s["name"],
            "runs": args.runs,
            "runs_passed": runs_passed,
            "passed_in_all_runs": (runs_passed == args.runs),
            "failed_check_names": sorted(list(all_failed_checks_set)),
            "total_tokens": scenario_tokens,
            "has_grounding_violation": scenario_has_grounding_violation,
            "has_error": scenario_has_error,
            "tool_checks_passed_all_runs": tool_checks_passed_all,
            "booked_before_confirmation": booked_before_confirmation,
        }

    # Baseline token calculation
    baseline_tokens = None
    if args.baseline:
        b_path = Path(args.baseline)
        if b_path.exists():
            raw_b = b_path / "raw.jsonl"
            if raw_b.exists():
                try:
                    b_lines = [json.loads(line) for line in raw_b.read_text(encoding="utf-8").splitlines() if line.strip()]
                    b_scenarios = {row.get("scenario_id") for row in b_lines}
                    if len(b_scenarios) == len(scenarios):
                        baseline_tokens = sum((row.get("input_tokens", 0) + row.get("output_tokens", 0)) for row in b_lines)
                    else:
                        print(f"Warning: Baseline has {len(b_scenarios)} scenarios, expected {len(scenarios)}. Token multiplier skipped.")
                except Exception as b_err:
                    print(f"Warning: Could not parse baseline raw.jsonl: {b_err}")
        else:
            print(f"Warning: Baseline folder '{args.baseline}' does not exist.")

    summary_data = compute_scores(
        scenario_results=scenario_results,
        baseline_tokens=baseline_tokens,
        live_ttft_list=live_ttft_list,
        reasoning_setting=model_entry.get("reasoning_setting", "none"),
        model_name=args.model,
    )

    # Timestamped output directory
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_dir = _evals_dir / "results" / f"{timestamp}_{args.model}"
    write_eval_outputs(
        output_dir=output_dir,
        all_raw_turns=all_raw_turns,
        scenario_results=scenario_results,
        summary_data=summary_data,
        scenarios=scenarios,
        reasoning_setting=model_entry.get("reasoning_setting", "none"),
        overrides=overrides,
    )

    # Print console table
    print_console_table(scenarios, scenario_results)
    print(f"Results saved to: {output_dir}")


if __name__ == "__main__":
    asyncio.run(main())
