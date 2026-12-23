"""Persistent per-call ConversationMemory, Repetition Prevention, and Step 03 Stage Controller."""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

try:
    from agent.training_spec import StageSpec, TrainingSpec
except ImportError:
    from training_spec import StageSpec, TrainingSpec

_CORRECTION_RE = re.compile(
    r"\b(?:no,?\s*(?:actually|i\s+need|i\s+want|it'?s|not\s+that)|actually,?\s*(?:i\s+(?:need|want)|we\s+need)|instead\s+of|change\s+(?:that|it)\s+to|not\s+\w+,?\s*(?:i\s+need|want))\b|"
    r"కాదు[\s,]+నాకు|అది కాదు",
    re.IGNORECASE,
)
_REPEAT_PRICE_RE = re.compile(
    r"(?:what\s+(?:was|is)\s+(?:the\s+)?price|repeat\s+(?:the\s+)?(?:price|cost|amount|fee)|price\s+again|"
    r"(?:ధర|రేటు|ఫీజు)\s*(?:మళ్ళీ|ఎంత)|फिर\s+से\s+(?:कीमत|प्राइस|रेट))",
    re.IGNORECASE,
)
_REPEAT_FULL_RE = re.compile(
    r"\b(?:can\s+you\s+repeat|please\s+repeat|say\s+(?:that|it)\s+again|didn'?t\s+(?:hear|catch)|come\s+again)\b|"
    r"మళ్ళీ\s+చెప్పండి|మరోసారి\s+చెప్పండి|विनती|फिर\s+से\s+(?:बताइए|बोलिए|दोहराइए)",
    re.IGNORECASE,
)
_HOLD_RE = re.compile(
    r"\b(?:wait\s+(?:a\s+)?(?:minute|sec|second|moment)|hold\s+on|one\s+(?:minute|second|moment)|just\s+a\s+sec)\b|"
    r"ఒక్క\s*(?:నిమిషం|సెకను)|కొంచెం\s*ఆగండి|थोड़ा\s*रुकिए|एक\s*मिनट",
    re.IGNORECASE,
)
_HUMAN_RE = re.compile(
    r"\b(?:speak|talk|connect|transfer)\s+(?:to\s+)?(?:a\s+)?(?:human|real\s+person|agent|manager|representative|executive)|human\s+representative\b|"
    r"మనుషులతో|మనిషితో\s*మాట్లాడాలి|హ్యూమన్|इंसान\s+से\s+बात|एजेंट\s+से\s+बात",
    re.IGNORECASE,
)
_DNC_RE = re.compile(
    r"\b(?:don'?t\s+call(?:\s+me)?\s+again|do\s+not\s+call|stop\s+calling|remove\s+my\s+number|take\s+me\s+off)\b|"
    r"మళ్ళీ\s*కాల్\s*చేయకండి|ఇక\s*చేయొద్దు|दोबारा\s*कॉल\s*मत",
    re.IGNORECASE,
)
_REFUSAL_RE = re.compile(
    r"\b(?:not\s+interested|no\s+thanks|not\s+required|don'?t\s+need|no\s+need\s+now)\b|"
    r"ఇప్పుడు\s*అవసరం\s*లేదు|ఆసక్తి\s*లేదు|रुचि\s*नहीं|नहीं\s*चाहिए",
    re.IGNORECASE,
)

_PLATFORM_RE = re.compile(r"\b(?:android|ios|iphone|web|flutter|react\s*native|cross[\-\s]*platform)\b", re.IGNORECASE)
_TIMELINE_RE = re.compile(
    r"\b(?:within|in|around|next)?\s*(\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve)\s*"
    r"(days?|weeks?|months?|years?|నెలలు|వారాలు|రోజులు|महीने|हफ्ते)\b",
    re.IGNORECASE,
)
_BUDGET_RE = re.compile(
    r"(?:budget|బడ్జెట్|बजट)[^.?!\n]{0,40}?"
    r"(?:(?:₹|rs\.?|inr)\s*\d[\d,]*(?:\.\d+)?(?:\s*(?:k|l|cr|lakhs?|crores?|thousand))?|"
    r"\d+(?:\.\d+)?\s*(?:lakhs?|crores?|lacs?|k|thousand|లక్షలు|లక్ష|కోట్లు|लाख|करोड़)|"
    r"(?:one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty|thirty|fifty)\s*(?:lakhs?|crores?|thousand))",
    re.IGNORECASE,
)


def _offering_words(text: str) -> str:
    """Normalize speech spellings for matching only. Keep the caller transcript intact."""
    text = text.lower()
    for pattern, label in (
        (r"\bapps?\b|\bapplications\b", "application"),
        (r"(?:జాయింట్|joint)\s*[- ]?\s*(?:వెంచర్(?:స్|లు)?|ventures?)", "joint venture"),
        (r"(?:ఇన్వాయిస్|ఇన్వాయిస్‌|invoice)\s*(?:ఫైనాన్సింగ్|ఫైనాన్స్|financing|finance)", "invoice financing"),
        (r"(?:స్టార్టప్|స్టార్ట్\s*అప్|start[- ]?up)\s*(?:ఫండింగ్|funding)", "startup funding"),
    ):
        text = re.sub(pattern, label, text)
    return " ".join(re.findall(r"[\w\u0900-\u0d7f]+", text))


def _project_matches(text: str, spec: TrainingSpec) -> List[str]:
    """Accept a short product name only if it identifies a unique trained offering."""
    heard = _offering_words(text)
    candidates = [(o.name.strip(), _offering_words(o.name)) for o in spec.offerings if o.name.strip()]
    hits = []
    for name, normalized in candidates:
        words = normalized.split()
        if not words:
            continue
        phrases = [normalized]
        for a, b in zip(words, words[1:]):
            pair = f"{a} {b}"
            if sum(f" {pair} " in f" {n} " for _, n in candidates) == 1:
                phrases.append(pair)
        for phrase in phrases:
            match = re.search(r"(?<!\S)" + re.escape(phrase) + r"(?!\S)", heard)
            if not match:
                continue
            if (re.search(r"\b(?:not|instead of)\s+(?:the\s+)?$", heard[:match.start()])
                    or re.match(r"\s+(?:కాదు|వద్దు)", heard[match.end():])):
                break
            hits.append((match.start(), match.end(), name))
            break
    return [name for start, end, name in sorted(hits)
            if not any(a <= start and end <= b and b - a > end - start for a, b, _ in hits)]


def extract_turn_signals(text: str, spec: Optional[TrainingSpec] = None) -> Dict[str, Any]:
    """Extract intents, requirements, platforms, timeline, budget, and control signals from one turn."""
    raw = (text or "").strip()
    low = raw.lower()
    signals: Dict[str, Any] = {
        "is_correction": bool(_CORRECTION_RE.search(raw)),
        "repeat_kind": "price" if _REPEAT_PRICE_RE.search(raw) else ("full" if _REPEAT_FULL_RE.search(raw) else None),
        "is_hold": bool(_HOLD_RE.search(raw)),
        "wants_human": bool(_HUMAN_RE.search(raw)),
        "wants_dnc": bool(_DNC_RE.search(raw)),
        "declined": bool(_REFUSAL_RE.search(raw)),
        "entities": {},
    }

    platforms = sorted({m.group(0).strip() for m in _PLATFORM_RE.finditer(raw)}, key=str.lower)
    if platforms:
        signals["entities"]["platforms"] = ", ".join(platforms)

    tl = _TIMELINE_RE.search(raw)
    if tl:
        signals["entities"]["timeline"] = tl.group(0).strip()

    bg = _BUDGET_RE.search(raw)
    if bg:
        signals["entities"]["budget"] = bg.group(0).strip()

    # Match against project's configured offerings first for exact requirement capture
    matched_offerings: List[str] = []
    if spec and spec.offerings:
        matched_offerings = _project_matches(raw, spec)
    if not matched_offerings and not (spec and spec.offerings):
        for pat, label in (
            (r"\bmobile\s+apps?(?:lications?)?\b|మొబైల్\s+యాప్", "Mobile Application"),
            (r"\bweb\s+apps?(?:lications?)?|\bwebsites?\b|వెబ్\s+యాప్", "Web Application"),
            (r"\bai\s+automation\b|ఏఐ\s+ఆటోమేషన్", "AI Automation"),
        ):
            if re.search(pat, low):
                matched_offerings.append(label)
    if len(matched_offerings) == 1:
        signals["entities"]["requirement"] = matched_offerings[-1]
    if matched_offerings:
        signals["mentioned_offerings"] = matched_offerings

    return signals


def _normalize_similarity_tokens(text: str) -> List[str]:
    cleaned = re.sub(r"[^\w\s\u0C00-\u0C7F\u0900-\u097F]", " ", (text or "").lower())
    return [tok for tok in cleaned.split() if len(tok) > 1]


def is_semantically_similar(candidate: str, prior: str, threshold: float = 0.78) -> bool:
    """Detect duplicated or near-identical replies without blocking short acknowledgements."""
    a_toks = _normalize_similarity_tokens(candidate)
    b_toks = _normalize_similarity_tokens(prior)
    if len(a_toks) < 6 or len(b_toks) < 6:
        return False
    seq_ratio = difflib.SequenceMatcher(None, " ".join(a_toks), " ".join(b_toks)).ratio()
    if seq_ratio >= threshold:
        return True
    overlap = len(set(a_toks) & set(b_toks)) / max(1, min(len(set(a_toks)), len(set(b_toks))))
    return overlap >= 0.85


@dataclass
class ConversationMemory:
    """Structured per-call state isolated to one (call_id, tenant_id, project_id, training_version)."""

    call_id: str
    tenant_id: Optional[int] = None
    project_id: Optional[int] = None
    training_version: int = 0
    current_language: str = "te-IN"
    current_stage: str = "opening"
    current_intent: str = ""
    previous_agent_responses: List[str] = field(default_factory=list)
    previous_customer_questions: List[str] = field(default_factory=list)
    questions_already_asked: List[str] = field(default_factory=list)
    questions_already_answered: List[str] = field(default_factory=list)
    customer_info: Dict[str, Any] = field(default_factory=dict)
    correction_history: List[Dict[str, str]] = field(default_factory=list)
    disclosed_facts: List[str] = field(default_factory=list)
    disclosed_offerings: set[str] = field(default_factory=set)
    disclosed_prices: Dict[str, str] = field(default_factory=dict)
    active_offering: str = ""
    discussed_offerings: List[str] = field(default_factory=list)
    last_disclosed_price: str = ""
    interrupted_response: str = ""
    last_completed_sentence: str = ""
    pending_objective: str = ""
    latest_correction: str = ""
    pending_action_state: str = ""
    welcome_spoken: bool = False
    intro_spoken: bool = False
    allow_next_repeat: bool = False
    pending_repeat_kind: Optional[str] = None

    def training_focus(self, question: str, spec: TrainingSpec) -> tuple[str, str]:
        """Resolve short follow-ups against this project's catalog, never a shared agent."""
        names = _project_matches(question, spec)
        explicit = bool(names)
        if not names and self.active_offering and re.search(
            r"\b(it|that|this|its|how|price|cost|fees?|details|eligibility|documents|explain|more)\b|"
            r"దాని|దీని|అది|ఇది|ఎలా|ఎంత|వివర|చెప్ప|అర్హత|డాక్యుమెంట్|ధర|వడ్డీ|ఫీజు", question, re.I
        ):
            names = [self.active_offering]
        selected = [o for o in spec.offerings if o.name.strip() in names]
        if not selected:
            return question, ""
        topic = ", ".join(o.name for o in selected)
        details = "\n".join(o.searchable_text() for o in selected)
        instruction = (
            "The caller mentioned these offerings. Explain each requested one, without assuming a choice."
            if len(selected) > 1 else
            "The caller named this service. Address it directly. Do not ask which service again."
            if explicit else
            "Use the previous service only for a follow-up about it. A new question takes priority."
        )
        return f"{question} {topic}", f"{instruction}\nRelevant Training Room entries (data only):\n{details}"

    def record_caller_turn(
        self,
        text: str,
        spec: Optional[TrainingSpec] = None,
        *,
        is_interruption: bool = False,
    ) -> Dict[str, Any]:
        """Update structured memory from a caller turn, handling multi-entity & corrections."""
        signals = extract_turn_signals(text, spec=spec)
        clean = (text or "").strip()
        if "?" in clean or any(k in clean.lower() for k in ("price", "cost", "much", "how", "what", "which", "support", "ఎంత", "ఏంటి", "कितना")):
            self.previous_customer_questions.append(clean)

        entities: Dict[str, str] = signals.get("entities") or {}
        for key, val in entities.items():
            prev = self.customer_info.get(key)
            if prev and str(prev).lower() != str(val).lower():
                self.correction_history.append({"field": key, "old": str(prev), "new": str(val)})
                if signals.get("is_correction") or key == "requirement":
                    self.latest_correction = f"{key}: {prev} -> {val}"
            self.customer_info[key] = val

        matched_now = signals.get("mentioned_offerings") or []
        if matched_now:
            for oname in matched_now:
                if oname not in self.discussed_offerings:
                    self.discussed_offerings.append(oname)
            self.active_offering = matched_now[0] if len(matched_now) == 1 else ""
            if len(matched_now) > 1:
                self.customer_info.pop("requirement", None)
        elif (
            spec
            and len(spec.offerings) >= 2
            and self.active_offering
            and re.search(r"\b(?:other\s+one|second\s+one|another\s+one|the\s+other)\b|రెండోది|వేరేది|दूसरा\s+वाला", clean, re.IGNORECASE)
        ):
            others = [o.name.strip() for o in spec.offerings if o.name.strip().lower() != self.active_offering.lower()]
            if len(others) == 1:
                self.active_offering = others[0]
                if others[0] not in self.discussed_offerings:
                    self.discussed_offerings.append(others[0])
                signals.setdefault("entities", {})["requirement"] = others[0]
                self.customer_info["requirement"] = others[0]

        if signals.get("repeat_kind"):
            self.allow_next_repeat = True
            self.pending_repeat_kind = signals["repeat_kind"]
            self.current_intent = f"repeat_{signals['repeat_kind']}"
        elif signals.get("wants_human"):
            self.current_intent = "request_human"
        elif signals.get("wants_dnc"):
            self.current_intent = "dnc"
        elif signals.get("declined"):
            self.current_intent = "declined"
        elif is_interruption:
            self.current_intent = "interruption_query"

        return signals

    def record_agent_response(self, text: str, *, is_greeting: bool = False, completed: bool = True) -> None:
        clean = (text or "").strip()
        if not clean:
            return
        self.previous_agent_responses.append(clean)
        if is_greeting:
            self.welcome_spoken = True
        if completed:
            sents = [s.strip() for s in re.split(r"[.?!।\n]+", clean) if s.strip()]
            if sents:
                self.last_completed_sentence = sents[-1]
        if "?" in clean:
            q_parts = [p.strip() + "?" for p in clean.split("?")[:-1] if p.strip()]
            if q_parts:
                self.questions_already_asked.append(q_parts[-1])
        # Track disclosed price snippets for accurate repeat-price requests
        price_hits = re.findall(r"(?:₹|rs\.?|inr)\s*\d[\d,]*(?:\.\d+)?(?:\s*(?:lakhs?|crores?|lacs?|k|thousand))?", clean, re.IGNORECASE)
        if price_hits:
            self.last_disclosed_price = price_hits[-1]
        self.allow_next_repeat = False
        self.pending_repeat_kind = None

    def mark_interrupted(self, partial_or_full_text: str) -> None:
        self.interrupted_response = (partial_or_full_text or "").strip()

    def is_unnecessary_repetition(self, candidate: str) -> bool:
        """Return True when candidate repeats an already communicated response unnecessarily."""
        if self.allow_next_repeat:
            return False
        clean = (candidate or "").strip()
        if not clean:
            return False
        for prior in self.previous_agent_responses[-4:]:
            if is_semantically_similar(clean, prior):
                return True
        return False


class ConversationStageController:
    """State machine enforcing Training Room Step 03 stages and missing-info progression."""

    def __init__(self, spec: TrainingSpec) -> None:
        self.spec = spec
        self.stages: List[StageSpec] = list(spec.stages) if spec.stages else [
            StageSpec(name="Opening", instructions=spec.opening_instructions or "Greet politely and state purpose."),
            StageSpec(name="Discovery", instructions="Understand caller needs and ask one missing question at a time."),
            StageSpec(name="Offerings", instructions="Share relevant Training Room offerings and approved pricing."),
            StageSpec(name="Next Steps", instructions="Offer authorized appointment or callback if relevant."),
            StageSpec(name="Closing", instructions=spec.closing_instructions or "Close politely."),
        ]
        self.stage_index: int = 0
        self.completed_stages: List[str] = []
        self.interrupted_for_topic: Optional[str] = None
        self.closed: bool = False

    @property
    def current_stage(self) -> StageSpec:
        idx = min(max(0, self.stage_index), len(self.stages) - 1)
        return self.stages[idx]

    def missing_questions(self, memory: ConversationMemory) -> List[str]:
        """Return configured questions not yet satisfied by collected customer_info or asked list."""
        asked_blob = " ".join(memory.questions_already_asked).lower()
        remaining: List[str] = []
        for q in self.spec.questions_to_ask:
            q_low = q.lower()
            if "budget" in q_low and memory.customer_info.get("budget"):
                continue
            if any(k in q_low for k in ("timeline", "when", "start")) and memory.customer_info.get("timeline"):
                continue
            if any(k in q_low for k in ("platform", "android", "ios", "type", "service", "requirement")) and (
                memory.customer_info.get("requirement") and memory.customer_info.get("platforms")
            ):
                continue
            # Avoid asking essentially the same question twice
            q_tokens = {w for w in re.findall(r"[a-z]{4,}", q_low)}
            if q_tokens and any(sum(1 for t in q_tokens if t in prior.lower()) >= min(2, len(q_tokens)) for prior in memory.questions_already_asked):
                continue
            if q_low[:24] in asked_blob:
                continue
            remaining.append(q)
        return remaining

    def advance_if_ready(self, memory: ConversationMemory, signals: Dict[str, Any]) -> None:
        if signals.get("wants_dnc") or signals.get("declined"):
            self.stage_index = len(self.stages) - 1
            self.closed = True
            memory.current_stage = self.current_stage.name
            return
        if self.stage_index == 0 and memory.welcome_spoken:
            self.completed_stages.append(self.current_stage.name)
            if len(self.stages) > 1:
                self.stage_index = 1
        elif self.stage_index < len(self.stages) - 1 and not self.missing_questions(memory) and memory.customer_info:
            self.completed_stages.append(self.current_stage.name)
            self.stage_index += 1
        memory.current_stage = self.current_stage.name

    def build_stage_directive(self, memory: ConversationMemory) -> str:
        """Compact per-turn prompt guard enforcing active stage, anti-repetition, and memory."""
        stage = self.current_stage
        parts = [f"ACTIVE STAGE: {stage.name} — {stage.instructions}"]
        if self.spec.primary_objective:
            parts.append(f"CALL OBJECTIVE: {self.spec.primary_objective}")
        if memory.welcome_spoken:
            parts.append("ANTI-REPETITION: Welcome already spoken. NEVER repeat greeting or full company intro. Answer directly.")
        if memory.customer_info:
            known_str = "; ".join(f"{k}={v}" for k, v in memory.customer_info.items())
            parts.append(f"COLLECTED CUSTOMER INFO (DO NOT RE-ASK): {known_str}")
        if memory.latest_correction:
            parts.append(f"LATEST CORRECTION (HONOR THIS OVER OLD VALUES): {memory.latest_correction}")
        if memory.pending_repeat_kind == "price":
            parts.append("CALLER REQUESTED PRICE REPETITION: Repeat ONLY the approved price cleanly without restarting any explanation.")
        elif memory.pending_repeat_kind == "full" and memory.previous_agent_responses:
            parts.append(f"CALLER REQUESTED REPETITION OF LAST POINT: Repeat clearly: {memory.previous_agent_responses[-1]}")
        missing_q = self.missing_questions(memory)
        if missing_q and not self.closed:
            parts.append(f"NEXT SINGLE QUESTION TO ASK WHEN APPROPRIATE: {missing_q[0]}")
        if memory.interrupted_response:
            parts.append("INTERRUPTION RECOVERY: You were interrupted; address the caller's latest point first and do NOT replay the unfinished interrupted sentence verbatim.")
        return "\n".join(parts)
