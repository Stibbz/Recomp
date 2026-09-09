"""BUILD_SPEC §9 -- the startup guard on header trust."""

from __future__ import annotations

import pytest

from app.config import Settings


def test_refuses_to_start_untrusted_without_a_dev_user():
    """"Someone ran it with `docker run -p 8000:8000` to test something" must
    fail loudly, not silently expose both users' data."""
    settings = Settings(trust_auth_headers=False, dev_username=None)
    with pytest.raises(RuntimeError, match="TRUST_AUTH_HEADERS"):
        settings.validate_auth_posture()


def test_behind_traefik_the_headers_are_trusted():
    Settings(trust_auth_headers=True).validate_auth_posture()


def test_local_development_needs_an_explicit_fake_user():
    Settings(trust_auth_headers=False, dev_username="stibbz").validate_auth_posture()


def test_header_names_match_the_authentik_outpost():
    settings = Settings()
    assert settings.authentik_username_header == "X-authentik-username"
    assert settings.authentik_email_header == "X-authentik-email"


def test_trust_defaults_to_false():
    assert Settings().trust_auth_headers is False
