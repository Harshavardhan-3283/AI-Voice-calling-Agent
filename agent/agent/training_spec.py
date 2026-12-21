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
class OfferingSpec:
    name: str
    id: str = ""
    price: str = ""
    description: str = ""
    features: List[str] = field(default_factory=list)
    price_tokens: set[str] = field(default_factory=set)

    def searchable_text(self) -> str:
        return " ".join(p for p in (self.name, self.price, self.description, " ".join(self.features)) if p)

    def match_tokens(self) -> set[str]:
        """Distinctive keywords and stems from name + features for paraphrased offering matching."""
        raw = f"{self.name} {' '.join(self.features)}".lower()
        stop = {"and", "the", "for", "with", "custom", "services", "service", "tools", "solutions", "plan", "package"}
        toks = {w for w in re.findall(r"[a-z0-9]{3,}", raw) if w not in stop}
        extra: set[str] = set()
        for t in list(toks):
            if t.startswith("app"):
                extra.update({"app", "apps", "application", "applications"})
            if t.endswith("s") and len(t) > 4:
                extra.add(t[:-1])
            if t == "web":
                extra.update({"web", "website", "websites", "portal"})
        return toks | extra


@dataclass
class FAQSpec:
    question: str
    answer: str


@dataclass
class StageSpec:
    name: str
    instructions: str = ""
    objective: str = ""


@dataclass
class TrainingSpec:
    company_name: str = ""
    project_name: str = ""
    industry: str = ""
    description: str = ""
    address_locations: str = ""
    working_hours: str = ""
    offerings_type: str = ""
    offerings: List[OfferingSpec] = field(default_factory=list)
    benefits: str = ""
    terms_conditions: str = ""
    faqs: List[FAQSpec] = field(default_factory=list)
    reference_links: Dict[str, str] = field(default_factory=dict)
    agent_name: str = ""
    agent_role: str = ""
    voice_language: str = ""
    primary_objective: str = ""
    welcome_message: str = ""
    unknown_strategy: str = ""
    never_say_raw: str = ""
    rules_raw: str = ""
    objection_handling: str = ""
    questions_to_ask: List[str] = field(default_factory=list)
    collected_fields: List[str] = field(default_factory=list)
    opening_instructions: str = ""
    stages: List[StageSpec] = field(default_factory=list)
    closing_instructions: str = ""
    appointment_booking_enabled: bool = True
    callback_scheduling_enabled: bool = True
    human_transfer_enabled: bool = False
    human_transfer_number: str = ""
    organization_id: Optional[int] = None
    crm_project_id: Optional[int] = None
    training_version: int = 0
    published_at: str = ""
    facts_hash: str = ""
    has_training_context: bool = False
    allowed_phones: set[str] = field(default_factory=set)
    allowed_emails: set[str] = field(default_factory=set)
    allowed_urls: set[str] = field(default_factory=set)
    forbidden_never_say_terms: List[str] = field(default_factory=list)
    forbidden_demo_terms: List[str] = field(default_factory=list)
    raw_facts: str = ""

    def vocabulary_terms(self, max_terms: int = 40) -> List[str]:
        """Project-scoped entities & product terms for post-STT correction and keyterms."""
        terms: List[str] = []
        seen: set[str] = set()
        candidates = [self.company_name, self.project_name, self.agent_name]
        for off in self.offerings:
            candidates.append(off.name)
        for item in candidates:
            clean = (item or "").strip()
            if clean and clean.lower() not in seen and len(clean) >= 2:
                seen.add(clean.lower())
                terms.append(clean)
            if len(terms) >= max_terms:
                break
        return terms


def _parse_offerings_from_text(clean_facts: str) -> List[OfferingSpec]:
    block = _extract_block(clean_facts, "Key Offerings & Pricing")
    if not block:
        return []
    offerings: List[OfferingSpec] = []
    cur: Optional[OfferingSpec] = None
    for raw_line in block.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        # Multi-line TrainingRoomPage format:
        # Offering 1: Custom Web Applications
        # - Description: ...
        # - Price: Rs 75,000
        # - Features: React, Node.js
        om = re.match(r"^Offering\s+\d+\s*:\s*(.+)$", stripped, re.IGNORECASE)
        if om:
            if cur is not None and cur.name:
                offerings.append(cur)
            cur = OfferingSpec(id=f"off_{len(offerings) + 1}", name=om.group(1).strip())
            continue
        if cur is not None and stripped.startswith("-"):
            kv = stripped.lstrip("-").strip()
            if ":" in kv:
                k, v = kv.split(":", 1)
                kl = k.strip().lower()
                val = v.strip()
                if kl.startswith("desc"):
                    cur.description = val
                    continue
                if kl.startswith("price"):
                    cur.price = val
                    continue
                if kl.startswith("feat"):
                    cur.features = [x.strip() for x in re.split(r"[,;]+", val) if x.strip()]
                    continue
        if cur is not None:
            offerings.append(cur)
            cur = None

        line = re.sub(r"^[\-\*\u2022\d.)\s]+", "", stripped).strip()
        if not line:
            continue
        name = line
        price = ""
        desc = ""
        m = re.match(r"^([^:(|\-]+?)\s*\(([^)]+)\)\s*(?::\s*(.+))?$", line)
        if m:
            name = m.group(1).strip()
            price = m.group(2).strip()
            desc = (m.group(3) or "").strip()
        elif ":" in line:
            parts = line.split(":", 1)
            name = parts[0].strip()
            desc = parts[1].strip()
        if name:
            offerings.append(OfferingSpec(id=f"off_{len(offerings) + 1}", name=name, price=price, description=desc))
    if cur is not None and cur.name:
        offerings.append(cur)
    return offerings


def _parse_faqs_from_text(clean_facts: str) -> List[FAQSpec]:
    block = _extract_block(clean_facts, "Frequently Asked Questions")
    if not block:
        return []
    faqs: List[FAQSpec] = []
    cur_q = ""
    for raw_line in block.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        qm = re.match(r"^(?:Q[:.\s]+|\d+[.)]\s*)(.+)", line, re.IGNORECASE)
        am = re.match(r"^A[:.\s]+(.+)", line, re.IGNORECASE)
        if qm:
            cur_q = qm.group(1).strip()
        elif am and cur_q:
            faqs.append(FAQSpec(question=cur_q, answer=am.group(1).strip()))
            cur_q = ""
        elif ":" in line and "?" in line.split(":", 1)[0]:
            q_part, a_part = line.split(":", 1)
            faqs.append(FAQSpec(question=q_part.strip(), answer=a_part.strip()))
    return faqs


def _parse_stages_from_text(clean_facts: str) -> List[StageSpec]:
    block = _extract_block(clean_facts, "Conversation Stages")
    if not block:
        return []
    stages: List[StageSpec] = []
    for raw_line in block.splitlines():
        line = re.sub(r"^[\-\*\u2022\d.)\s]+", "", raw_line).strip()
        if not line:
            continue
        if ":" in line:
            name, instr = line.split(":", 1)
            stages.append(StageSpec(name=name.strip(), instructions=instr.strip()))
        else:
            stages.append(StageSpec(name=line, instructions=line))
    return stages


def parse_training_spec(context_or_facts: Any) -> TrainingSpec:
    """Build a normalized TrainingSpec from CallContext dict, training_spec JSON, or compiled text."""
    spec_json: Dict[str, Any] = {}
    facts = ""
    company = ""
    project = ""
    org_id: Optional[int] = None
    crm_proj_id: Optional[int] = None
    version = 0
    published_at = ""
    facts_hash = ""
    voice_language = ""

    if isinstance(context_or_facts, dict):
        spec_json = dict(context_or_facts.get("training_spec") or {})
        facts = str(context_or_facts.get("project_facts") or context_or_facts.get("system_prompt") or "")
        company = str(context_or_facts.get("company_name") or spec_json.get("company_name") or "").strip()
        project = str(
            context_or_facts.get("project")
            or context_or_facts.get("project_name")
            or spec_json.get("project_name")
            or ""
        ).strip()
        voice_language = str(
            spec_json.get("voice_language")
            or context_or_facts.get("language")
            or context_or_facts.get("primary_language")
            or ""
        ).strip()
        raw_org = spec_json.get("organization_id") or context_or_facts.get("organization_id") or context_or_facts.get("tenant_id")
        if raw_org is not None and str(raw_org).strip().isdigit():
            org_id = int(str(raw_org).strip())
        raw_proj = spec_json.get("crm_project_id") or context_or_facts.get("crm_project_id")
        if raw_proj is not None and str(raw_proj).strip().isdigit():
            crm_proj_id = int(str(raw_proj).strip())
        try:
            version = int(spec_json.get("training_version") or context_or_facts.get("training_version") or 0)
        except (TypeError, ValueError):
            version = 0
        published_at = str(spec_json.get("published_at") or "").strip()
        facts_hash = str(spec_json.get("facts_hash") or "").strip()
    else:
        facts = str(context_or_facts or "")

    match = re.search(r"<<<FACTS\s*(.*?)\s*FACTS>>>", facts, re.DOTALL)
    clean_facts = (match.group(1) if match else facts).strip()

    if not company:
        company = _extract_block(clean_facts, "Company Name") or _extract_block(clean_facts, "Business Name")
    if not project:
        project = _extract_block(clean_facts, "Project Name") or company

    industry = str(spec_json.get("industry") or _extract_block(clean_facts, "Industry") or "").strip()
    description = str(spec_json.get("description") or _extract_block(clean_facts, "About") or "").strip()
    address = str(spec_json.get("address_locations") or _extract_block(clean_facts, "Address / Locations") or "").strip()
    working_hours = str(spec_json.get("working_hours") or _extract_block(clean_facts, "Working Hours") or "").strip()
    offerings_type = str(spec_json.get("offerings_type") or _extract_block(clean_facts, "Offerings Type") or "").strip()
    benefits = str(spec_json.get("benefits") or _extract_block(clean_facts, "Benefits to Customers") or "").strip()
    terms_conditions = str(spec_json.get("terms_conditions") or _extract_block(clean_facts, "Terms & Conditions") or "").strip()
    agent_name = str(spec_json.get("agent_name") or _extract_block(clean_facts, "AI Agent Name") or "").strip()
    agent_role = str(spec_json.get("agent_role") or _extract_block(clean_facts, "Role") or "").strip()
    primary_objective = str(spec_json.get("primary_objective") or _extract_block(clean_facts, "Primary Calling Objective") or "").strip()
    welcome_message = str(spec_json.get("welcome_message") or _extract_block(clean_facts, "Welcome Greeting") or "").strip()
    opening_instructions = str(spec_json.get("opening_instructions") or _extract_block(clean_facts, "Opening Protocol") or "").strip()
    closing_instructions = str(spec_json.get("closing_instructions") or _extract_block(clean_facts, "Closing Protocol") or "").strip()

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

    offerings: List[OfferingSpec] = []
    if isinstance(spec_json.get("offerings"), list):
        for item in spec_json["offerings"]:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or item.get("title") or "").strip()
            if not name:
                continue
            feats_raw = item.get("features") or item.get("highlights") or []
            if isinstance(feats_raw, str):
                feats = [x.strip() for x in re.split(r"[\n,;]+", feats_raw) if x.strip()]
            elif isinstance(feats_raw, list):
                feats = [str(x).strip() for x in feats_raw if str(x).strip()]
            else:
                feats = []
            offerings.append(
                OfferingSpec(
                    id=str(item.get("id") or f"off_{len(offerings) + 1}"),
                    name=name,
                    price=str(item.get("price") or item.get("price_range") or "").strip(),
                    description=str(item.get("description") or "").strip(),
                    features=feats,
                )
            )
    if not offerings:
        offerings = _parse_offerings_from_text(clean_facts)

    faqs: List[FAQSpec] = []
    if isinstance(spec_json.get("faqs"), list):
        for item in spec_json["faqs"]:
            if isinstance(item, dict):
                q = str(item.get("question") or item.get("q") or "").strip()
                a = str(item.get("answer") or item.get("a") or "").strip()
                if q or a:
                    faqs.append(FAQSpec(question=q, answer=a))
    if not faqs:
        faqs = _parse_faqs_from_text(clean_facts)

    stages: List[StageSpec] = []
    if isinstance(spec_json.get("stages"), list):
        for item in spec_json["stages"]:
            if isinstance(item, dict):
                sname = str(item.get("name") or item.get("title") or item.get("stage") or "").strip()
                sinstr = str(item.get("instructions") or item.get("description") or item.get("prompt") or "").strip()
                sobj = str(item.get("objective") or "").strip()
                if sname or sinstr:
                    stages.append(StageSpec(name=sname or sinstr, instructions=sinstr, objective=sobj))
            elif isinstance(item, str) and item.strip():
                stages.append(StageSpec(name=item.strip(), instructions=item.strip()))
    if not stages:
        stages = _parse_stages_from_text(clean_facts)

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

    human_transfer_enabled = bool(spec_json.get("human_transfer_enabled", False))
    human_transfer_number = str(spec_json.get("human_transfer_number") or "").strip()

    reference_links: Dict[str, str] = {}
    if isinstance(spec_json.get("links"), dict):
        reference_links = {str(k): str(v) for k, v in spec_json["links"].items() if v}

    contact_blob = clean_facts
    if reference_links:
        contact_blob += "\n" + "\n".join(reference_links.values())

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
    has_training = bool(spec_json or offerings or faqs or (match is not None) or company or project)

    return TrainingSpec(
        company_name=company,
        project_name=project,
        industry=industry,
        description=description,
        address_locations=address,
        working_hours=working_hours,
        offerings_type=offerings_type,
        offerings=offerings,
        benefits=benefits,
        terms_conditions=terms_conditions,
        faqs=faqs,
        reference_links=reference_links,
        agent_name=agent_name,
        agent_role=agent_role,
        voice_language=voice_language,
        primary_objective=primary_objective,
        welcome_message=welcome_message,
        unknown_strategy=unknown_strategy,
        never_say_raw=never_say_raw,
        rules_raw=rules_raw,
        objection_handling=objection_handling,
        questions_to_ask=questions,
        collected_fields=collected,
        opening_instructions=opening_instructions,
        stages=stages,
        closing_instructions=closing_instructions,
        appointment_booking_enabled=booking_enabled,
        callback_scheduling_enabled=callback_enabled,
        human_transfer_enabled=human_transfer_enabled,
        human_transfer_number=human_transfer_number,
        organization_id=org_id,
        crm_project_id=crm_proj_id,
        training_version=version,
        published_at=published_at,
        facts_hash=facts_hash,
        has_training_context=has_training,
        allowed_phones=allowed_phones,
        allowed_emails=allowed_emails,
        allowed_urls=allowed_urls,
        forbidden_never_say_terms=forbidden_never,
        forbidden_demo_terms=forbidden_demo,
        raw_facts=clean_facts,
    )
