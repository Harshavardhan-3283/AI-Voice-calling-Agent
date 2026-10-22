"""CRM -> Telugu voice platform integration (C5). The voice platform is replaced by fakes; no network."""
from typing import Any, Dict, List

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.database import Base, SessionLocal, engine
from app.core.schema_migrate import ensure_all_schema
from app.main import app
from app.models.models import AgentConfig, CallSession, KnowledgeDocument, User
from app.services import voice_platform_service as vp
from app.services.auth_service import create_access_token, hash_password
from app.services.seed_data import ensure_test_organization, seed_database

Base.metadata.create_all(bind=engine)
ensure_all_schema()
seed_database()
ORG = "org_test_voice_platform"
ensure_test_organization(ORG, "Surya Builders", "surya-builders-test")

client = TestClient(app)


@pytest.fixture(autouse=True)
def _test_org():
    # seed_database() in other test modules purges disposable test orgs; recreate before each test
    ensure_test_organization(ORG, "Surya Builders", "surya-builders-test")


def _token() -> str:
    db = SessionLocal()
    try:
        uid = "usr_voice_platform_test"
        if not db.query(User).filter(User.id == uid).first():
            db.add(
                User(
                    id=uid,
                    organization_id=ORG,
                    name="VP Test",
                    email=f"{uid}@example.test",
                    role="ADMIN",
                    password_hash=hash_password("unused-" + uid),
                    must_change_password=False,
                )
            )
            db.commit()
        return create_access_token(
            user_id=uid, email=f"{uid}@example.test", organization_id=ORG, role="ADMIN", must_change_password=False
        )
    finally:
        db.close()


def _ensure_agent_config(**fields: Any) -> None:
    db = SessionLocal()
    try:
        cfg = db.query(AgentConfig).filter(AgentConfig.organization_id == ORG).first()
        if not cfg:
            cfg = AgentConfig(organization_id=ORG)
            db.add(cfg)
        for k, v in fields.items():
            setattr(cfg, k, v)
        db.commit()
    finally:
        db.close()


class FakeVoice:
    def __init__(self, responses: List[vp.VoiceResult]) -> None:
        self.responses = responses
        self.dials: List[Dict[str, Any]] = []
        self.syncs: List[str] = []

    async def dial_lead(self, **kwargs: Any) -> vp.VoiceResult:
        self.dials.append(kwargs)
        return self.responses.pop(0)

    def sync_organization(self, db: Any, org_id: str) -> vp.VoiceResult:
        self.syncs.append(org_id)
        return vp.VoiceResult(ok=True, status_code=200, data={"tenant_id": "t1"})


@pytest.fixture
def voice(monkeypatch):
    monkeypatch.setattr(settings, "VOICE_PLATFORM_URL", "http://voice.test")
    monkeypatch.setattr(settings, "VOICE_PLATFORM_TOKEN", "test-token")

    def install(responses: List[vp.VoiceResult]) -> FakeVoice:
        fake = FakeVoice(responses)
        monkeypatch.setattr(vp, "dial_lead", fake.dial_lead)
        monkeypatch.setattr(vp, "sync_organization", fake.sync_organization)
        return fake

    return install


def _instant_call(phone: str) -> Any:
    return client.post(
        "/api/v1/leads/instant-call",
        headers={"Authorization": f"Bearer {_token()}"},
        json={"name": "Ravi Kumar", "phone": phone, "lead_context": "3BHK Flat Inquiry"},
    )


def test_instant_call_is_queued_on_the_voice_platform(voice):
    fake = voice([vp.VoiceResult(ok=True, status_code=202, data={"status": "queued", "lead_id": "vlead-1"})])
    r = _instant_call("9000011111")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mode"] == "voice_platform" and body["status"] == "QUEUED" and body["outcome"] == "PENDING"
    assert "dialogues" not in body  # no simulated conversation
    assert fake.dials[0]["org_id"] == ORG
    assert fake.dials[0]["crm_lead_id"] == body["lead_id"]
    assert fake.dials[0]["phone"] == "+919000011111"
    db = SessionLocal()
    try:
        call = db.query(CallSession).filter(CallSession.id == body["call_id"]).first()
        assert call.status == "QUEUED" and call.outcome == "PENDING"
        assert call.provider_call_id == "voice:vlead-1"
        assert call.duration_seconds == 0 and call.recording is None and call.messages == []
    finally:
        db.close()


def test_first_call_onboards_the_organization_then_retries(voice):
    fake = voice(
        [
            vp.VoiceResult(ok=False, status_code=404, data={}, error="TENANT_NOT_ONBOARDED"),
            vp.VoiceResult(ok=True, status_code=202, data={"status": "queued", "lead_id": "vlead-2"}),
        ]
    )
    r = _instant_call("9000022222")
    assert r.status_code == 200, r.text
    assert fake.syncs == [ORG]
    assert len(fake.dials) == 2


def test_dnc_refusal_is_an_http_error_and_no_call_is_recorded(voice):
    voice([vp.VoiceResult(ok=False, status_code=403, data={}, error="DNC_BLOCKED")])
    db = SessionLocal()
    before = db.query(CallSession).filter(CallSession.organization_id == ORG).count()
    db.close()
    r = _instant_call("9000033333")
    assert r.status_code == 409
    assert "Do Not Call" in r.json()["detail"]
    db = SessionLocal()
    try:
        assert db.query(CallSession).filter(CallSession.organization_id == ORG).count() == before
    finally:
        db.close()


def test_without_voice_platform_the_simulator_still_runs(monkeypatch):
    monkeypatch.setattr(settings, "VOICE_PLATFORM_URL", "")
    r = _instant_call("9000044444")
    assert r.status_code == 200, r.text
    assert "dialogues" in r.json()


def test_agent_page_and_knowledge_base_map_to_voice_settings():
    _ensure_agent_config(name="ప్రియ", voice_id="priya", system_instructions="2BHK ధర 85 లక్షల నుంచి. కొండాపూర్‌లో ఉంది.")
    db = SessionLocal()
    try:
        db.add(KnowledgeDocument(organization_id=ORG, title="Parking", content="ప్రతి ఫ్లాట్‌కు ఒక కార్ పార్కింగ్.", status="INDEXED"))
        db.commit()
        payload = vp.build_agent_payload(db, ORG)
    finally:
        db.close()
    agent = payload["agent"]
    assert payload["name"] == "Surya Builders"
    assert agent["agent_name"] == "ప్రియ" and agent["voice"] == "priya"
    assert "85 లక్షల" in agent["project_facts"] and "కార్ పార్కింగ్" in agent["project_facts"]
    assert len(agent["project_facts"]) <= vp.MAX_FACTS_CHARS

    # English labels and non-Sarvam voices are not sent; the default English instructions are not "facts"
    _ensure_agent_config(name="Telugu Sales Agent", voice_id="te-IN-Standard-A (Female)", system_instructions=vp._DEFAULT_INSTRUCTIONS)
    db = SessionLocal()
    try:
        agent = vp.build_agent_payload(db, ORG)["agent"]
    finally:
        db.close()
    assert "agent_name" not in agent and "voice" not in agent
    assert "Business details" not in agent["project_facts"]


def test_saving_the_agent_page_pushes_settings(voice):
    fake = voice([])
    _ensure_agent_config(name="ప్రియ")
    r = client.put(
        "/api/v1/agent/config",
        headers={"Authorization": f"Bearer {_token()}"},
        json={"system_instructions": "కొత్త ఆఫర్: ఈ నెల బుక్ చేస్తే 2 లక్షల తగ్గింపు."},
    )
    assert r.status_code == 200, r.text
    assert fake.syncs == [ORG]
