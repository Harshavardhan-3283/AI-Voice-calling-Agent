"""Shared test setup: no test reaches Sarvam's paid transliterate API (names fall back as they do offline)."""

import httpx
import pytest


@pytest.fixture(autouse=True)
def _no_sarvam_transliteration(monkeypatch: pytest.MonkeyPatch) -> None:
    real_post = httpx.Client.post

    def _post(self, url, *args, **kwargs):
        if "api.sarvam.ai/transliterate" in str(url):
            raise httpx.ConnectError("transliteration is disabled in tests")
        return real_post(self, url, *args, **kwargs)

    monkeypatch.setattr(httpx.Client, "post", _post)
