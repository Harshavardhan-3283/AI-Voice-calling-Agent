"""Structured Training Room specification parsed from call context JSON or markdown text."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

_URL_RE = re.compile(r"(?:https?://[^\s<>()]+|\bwww\.[a-z0-9\-]+\.[a-z]{2,}[^\s<>()]*)", re.IGNORECASE)
_EMAIL_RE = re.compile(r"[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}", re.IGNORECASE)
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d[\d\s\-]{6,15}\d)(?!\d)")

_KNOWN_SECTION_HEADERS = {
    "company name",
    "project name",
    "business name",
    "industry",
    "about",
    "address / locations",
    "address",
    "locations",
    "working hours",
    "offerings type",
    "key offerings & pricing",
    "benefits to customers",
    "terms & conditions",
    "frequently asked questions",
    "ai agent name",
    "role",
    "welcome greeting",
    "primary calling objective",
    "key questions ai must ask",
    "information to collect",
    "rules to follow",
    "things ai must never say or do",
    "unknown question response strategy",
    "objection handling strategy",
    "opening protocol",
    "conversation stages",
    "closing protocol",
    "call actions",
    "reference links",
    "knowledge notes",
}

_CROSS_TENANT_DEMO_TERMS: Tuple[str, ...] = (
    "vennela heights",
    "వెన్నెల హైట్స్",
    "వెన్నెల హైట్స్",
    "arunya developers",
    "ఆరుణ్య డెవలపర్స్",
    "demo builders",
    "kotagagan87",
    "kokapet",
)

_REAL_ESTATE_HINT_RE = re.compile(
    r"\b(?:bhk|rera|villa|plots?|flats?|apartments?|sq\.?\s*yards?|sq\.?\s*ft|gated community|possession|floor plan)\b|"
    r"ఫ్లాట్|విల్లా|ప్లాట్|బీహెచ్కే|సైట్ విజిట్",
    re.IGNORECASE,
)


def is_real_estate_vertical(facts: str = "", industry: str = "") -> bool:
    """Return True only when the configured industry/facts represent real estate."""
    ind = (industry or "").strip().upper()
    if ind and ind not in ("REAL_ESTATE", "REAL ESTATE", "GENERAL", "GENERAL BUSINESS", "CUSTOM"):
        if any(k in ind for k in ("HEALTH", "CLINIC", "DENTAL", "HOSPITAL", "EDU", "ACADEMY", "LOAN", "BFSI", "AUTO", "SAAS", "SOLAR", "COMMERCE")):
            return False
    if "REAL_ESTATE" in ind or "REAL ESTATE" in ind:
        return True
    return bool(_REAL_ESTATE_HINT_RE.search(facts or ""))


def _extract_block(text: str, heading: str) -> str:
    """Extract lines following `Heading:` until the next section header or divider."""
    if not text:
        return ""
    lines = text.splitlines()
    target = heading.strip().rstrip(":").lower()
    collecting = False
    collected: List[str] = []

    for line in lines:
        stripped = line.strip()
        clean_header = stripped.lstrip("#").strip()
        if ":" in clean_header:
            before_colon = clean_header.split(":", 1)[0].strip().lower()
            inline_val = clean_header.split(":", 1)[1].strip()
        else:
            before_colon = clean_header.lower()
            inline_val = ""

        is_known_hdr = (
            before_colon in _KNOWN_SECTION_HEADERS
            or bool(re.match(r"^#{1,3}\s+", stripped))
            or bool(re.match(r"^[A-Z][A-Z0-9 &/'\-]{3,}:?$", stripped))
            or stripped == "---"
        )

        if not collecting:
            if before_colon == target:
                collecting = True
                if inline_val:
                    collected.append(inline_val)
            continue

        if is_known_hdr:
            break
        collected.append(line.rstrip())

    return "\n".join(collected).strip()


def _parse_never_say_phrases(raw_never_say: str, items: Optional[List[str]] = None) -> List[str]:
    candidates: List[str] = []
    if items:
        candidates.extend(str(x).strip() for x in items if str(x).strip())
    if raw_never_say:
        for line in raw_never_say.splitlines():
            clean = re.sub(r"^[\-\*\u2022\d.)\s]+", "", line).strip()
            if clean:
                candidates.append(clean)

    forbidden: List[str] = []
    seen = set()
    for entry in candidates:
        for quoted in re.findall(r"[\"']([^\"']{2,60})[\"']", entry):
            q = quoted.strip().lower()
            if q and q not in seen:
                seen.add(q)
                forbidden.append(q)
        m = re.search(
            r"(?:never\s+(?:say|mention|promise|quote|offer|share)|do\s+not\s+(?:say|mention|promise|quote|offer))\s+([^.,;\n]{2,60})",
            entry,
            re.IGNORECASE,
        )
        if m:
            phrase = m.group(1).strip().lower()
            phrase = re.sub(r"^(?:about|the|any|a|an)\s+", "", phrase).strip()
            if len(phrase) >= 3 and phrase not in seen:
                seen.add(phrase)
                forbidden.append(phrase)
        elif 3 <= len(entry) <= 40 and " " not in entry.strip():
            word = entry.strip().lower()
            if word not in seen:
                seen.add(word)
                forbidden.append(word)
    return forbidden


def _digits_only(raw: str) -> str:
    return re.sub(r"\D", "", raw or "")


@dataclass
class TrainingSpec:
    company_name: str = ""
    project_name: str = ""
    industry: str = ""
    address_locations: str = ""
    working_hours: str = ""
    unknown_strategy: str = ""
    never_say_raw: str = ""
    rules_raw: str = ""
    objection_handling: str = ""
    questions_to_ask: List[str] = field(default_factory=list)
    collected_fields: List[str] = field(default_factory=list)
    appointment_booking_enabled: bool = True
    callback_scheduling_enabled: bool = True
    allowed_phones: set[str] = field(default_factory=set)
    allowed_emails: set[str] = field(default_factory=set)
    allowed_urls: set[str] = field(default_factory=set)
    forbidden_never_say_terms: List[str] = field(default_factory=list)
    forbidden_demo_terms: List[str] = field(default_factory=list)
    raw_facts: str = ""


def parse_training_spec(context_or_facts: Any) -> TrainingSpec:
    """Build a normalized TrainingSpec from CallContext dict, training_spec JSON, or compiled text."""
    spec_json: Dict[str, Any] = {}
    facts = ""
    company = ""
    project = ""

    if isinstance(context_or_facts, dict):
        spec_json = dict(context_or_facts.get("training_spec") or {})
        facts = str(context_or_facts.get("project_facts") or context_or_facts.get("system_prompt") or "")
        company = str(context_or_facts.get("company_name") or "").strip()
        project = str(context_or_facts.get("project") or context_or_facts.get("project_name") or "").strip()
    else:
        facts = str(context_or_facts or "")

    match = re.search(r"<<<FACTS\s*(.*?)\s*FACTS>>>", facts, re.DOTALL)
    clean_facts = (match.group(1) if match else facts).strip()

    if not company:
        company = _extract_block(clean_facts, "Company Name") or _extract_block(clean_facts, "Business Name")
    if not project:
        project = _extract_block(clean_facts, "Project Name") or company

    industry = str(spec_json.get("industry") or _extract_block(clean_facts, "Industry") or "").strip()
    address = str(spec_json.get("address_locations") or _extract_block(clean_facts, "Address / Locations") or "").strip()
    working_hours = str(spec_json.get("working_hours") or _extract_block(clean_facts, "Working Hours") or "").strip()
    unknown_strategy = str(
        spec_json.get("unknown_response")
        or _extract_block(clean_facts, "Unknown Question Response Strategy")
        or ""
    ).strip()
    never_say_raw = str(
        spec_json.get("never_say_or_do")
        or _extract_block(clean_facts, "Things AI Must NEVER Say or Do")
        or ""
    ).strip()
    rules_raw = str(spec_json.get("rules") or _extract_block(clean_facts, "Rules to Follow") or "").strip()
    objection_handling = str(
        spec_json.get("objection_handling") or _extract_block(clean_facts, "Objection Handling Strategy") or ""
    ).strip()

    raw_q = spec_json.get("questions_to_ask")
    if isinstance(raw_q, list):
        questions = [str(q).strip() for q in raw_q if str(q).strip()]
    else:
        q_block = _extract_block(clean_facts, "Key Questions AI Must Ask")
        questions = [re.sub(r"^\d+[.)]\s*", "", ln).strip() for ln in q_block.splitlines() if ln.strip()]

    raw_fields = spec_json.get("collected_fields")
    if isinstance(raw_fields, list):
        collected = [str(c).strip() for c in raw_fields if str(c).strip()]
    else:
        f_block = _extract_block(clean_facts, "Information to Collect")
        collected = [c.strip() for c in f_block.split(",") if c.strip()]

    if isinstance(spec_json.get("appointment_booking_enabled"), bool):
        booking_enabled = spec_json["appointment_booking_enabled"]
    elif re.search(r"Appointment Booking\s+Disabled", clean_facts, re.IGNORECASE):
        booking_enabled = False
    else:
        booking_enabled = True

    if isinstance(spec_json.get("callback_scheduling_enabled"), bool):
        callback_enabled = spec_json["callback_scheduling_enabled"]
    elif re.search(r"Callback Scheduling\s+Disabled", clean_facts, re.IGNORECASE):
        callback_enabled = False
    else:
        callback_enabled = True

    contact_blob = clean_facts
    if isinstance(spec_json.get("links"), dict):
        contact_blob += "\n" + "\n".join(str(v) for v in spec_json["links"].values() if v)

    allowed_phones = {
        _digits_only(m.group(0))[-10:]
        for m in _PHONE_RE.finditer(contact_blob)
        if len(_digits_only(m.group(0))) >= 7
    }
    allowed_emails = {m.group(0).lower() for m in _EMAIL_RE.finditer(contact_blob)}
    allowed_urls = {m.group(0).lower().rstrip(".,;)") for m in _URL_RE.finditer(contact_blob)}

    facts_lower = clean_facts.lower()
    forbidden_demo = [t for t in _CROSS_TENANT_DEMO_TERMS if t.lower() not in facts_lower]

    never_items = spec_json.get("never_say_items") if isinstance(spec_json.get("never_say_items"), list) else None
    forbidden_never = _parse_never_say_phrases(never_say_raw, items=never_items)

    return TrainingSpec(
        company_name=company,
        project_name=project,
        industry=industry,
        address_locations=address,
        working_hours=working_hours,
        unknown_strategy=unknown_strategy,
        never_say_raw=never_say_raw,
        rules_raw=rules_raw,
        objection_handling=objection_handling,
        questions_to_ask=questions,
        collected_fields=collected,
        appointment_booking_enabled=booking_enabled,
        callback_scheduling_enabled=callback_enabled,
        allowed_phones=allowed_phones,
        allowed_emails=allowed_emails,
        allowed_urls=allowed_urls,
        forbidden_never_say_terms=forbidden_never,
        forbidden_demo_terms=forbidden_demo,
        raw_facts=clean_facts,
    )
