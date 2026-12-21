import secrets

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.whatsapp_service import whatsapp_service


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def _verification_params(token: str) -> dict[str, str]:
    return {
        "hub.mode": "subscribe",
        "hub.verify_token": token,
        "hub.challenge": "test-challenge",
    }


def test_whatsapp_webhook_challenge_accepts_configured_token(client, monkeypatch):
    configured_token = secrets.token_urlsafe(24)
    monkeypatch.setattr(whatsapp_service, "webhook_verify_token", configured_token)

    response = client.get("/api/v1/follow-up/webhooks/whatsapp", params=_verification_params(configured_token))

    assert response.status_code == 200
    assert response.text == "test-challenge"


def test_whatsapp_webhook_challenge_rejects_wrong_token(client, monkeypatch):
    monkeypatch.setattr(whatsapp_service, "webhook_verify_token", secrets.token_urlsafe(24))

    response = client.get(
        "/api/v1/follow-up/webhooks/whatsapp",
        params=_verification_params(secrets.token_urlsafe(24)),
    )

    assert response.status_code == 403


def test_whatsapp_webhook_challenge_fails_closed_without_configuration(client, monkeypatch, caplog):
    monkeypatch.setattr(whatsapp_service, "webhook_verify_token", "")

    response = client.get(
        "/api/v1/follow-up/webhooks/whatsapp",
        params=_verification_params(secrets.token_urlsafe(24)),
    )

    assert response.status_code == 503
    assert "WHATSAPP_WEBHOOK_VERIFY_TOKEN is not configured" in caplog.text
