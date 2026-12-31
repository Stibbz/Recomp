"""BUILD_SPEC §11 Phase 1 -- the skeleton comes up."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TRUST_AUTH_HEADERS", "true")
    monkeypatch.setenv("PHOTO_ROOT", str(tmp_path / "photos"))
    monkeypatch.setenv("STATIC_ROOT", str(tmp_path / "static"))
    get_settings.cache_clear()
    with TestClient(create_app()) as c:
        yield c
    get_settings.cache_clear()


def test_healthz_needs_no_auth_and_leaks_no_data(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_the_api_browser_is_closed_behind_sso(client):
    """It would be a page that can call every write endpoint as you."""
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_the_api_browser_is_open_in_development(tmp_path, monkeypatch):
    monkeypatch.setenv("TRUST_AUTH_HEADERS", "false")
    monkeypatch.setenv("DEV_USERNAME", "dev")
    monkeypatch.setenv("PHOTO_ROOT", str(tmp_path / "photos"))
    monkeypatch.setenv("STATIC_ROOT", str(tmp_path / "static"))
    get_settings.cache_clear()
    try:
        with TestClient(create_app()) as c:
            assert c.get("/openapi.json").status_code == 200
    finally:
        get_settings.cache_clear()


def test_photo_root_is_created_at_startup(client, tmp_path):
    assert (tmp_path / "photos").is_dir()


def test_startup_aborts_when_auth_posture_is_unsafe(tmp_path, monkeypatch):
    monkeypatch.setenv("TRUST_AUTH_HEADERS", "false")
    monkeypatch.delenv("DEV_USERNAME", raising=False)
    monkeypatch.setenv("PHOTO_ROOT", str(tmp_path / "photos"))
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="TRUST_AUTH_HEADERS"):
            with TestClient(create_app()):
                pass
    finally:
        get_settings.cache_clear()


def test_a_built_frontend_is_served_at_the_root(tmp_path, monkeypatch):
    """When dist/ exists it takes over "/", replacing the placeholder. The SPA
    mount must stay last so it never shadows /api."""
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<!doctype html><title>Weight</title>")

    monkeypatch.setenv("TRUST_AUTH_HEADERS", "true")
    monkeypatch.setenv("PHOTO_ROOT", str(tmp_path / "photos"))
    monkeypatch.setenv("STATIC_ROOT", str(static))
    get_settings.cache_clear()
    try:
        with TestClient(create_app()) as client:
            root = client.get("/")
            assert root.status_code == 200
            assert "Weight" in root.text
            # /api and /healthz must still resolve, not fall into the SPA mount.
            assert client.get("/healthz").status_code == 200
    finally:
        get_settings.cache_clear()
