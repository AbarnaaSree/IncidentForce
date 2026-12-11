"""Deployment configuration regressions for M10."""

import pytest

from backend.app.graph.manager import _configured_store_path
from backend.app.main import DEFAULT_CORS_ORIGINS, _cors_origins_from_env


def test_cors_origins_default_to_local_development_origins(monkeypatch):
    monkeypatch.delenv("INCIDENTFORCE_CORS_ORIGINS", raising=False)
    assert _cors_origins_from_env() == DEFAULT_CORS_ORIGINS


def test_cors_origins_parse_explicit_production_origins(monkeypatch):
    monkeypatch.setenv("INCIDENTFORCE_CORS_ORIGINS", " https://app.example.test/ , https://admin.example.test ")
    assert _cors_origins_from_env() == [
        "https://app.example.test",
        "https://admin.example.test",
    ]


def test_cors_origins_reject_wildcard(monkeypatch):
    monkeypatch.setenv("INCIDENTFORCE_CORS_ORIGINS", "*")
    with pytest.raises(ValueError, match="explicit origins"):
        _cors_origins_from_env()


def test_relate_path_honors_documented_setting_and_legacy_override(monkeypatch):
    monkeypatch.setenv("RELATE_STORE_PATH", "./data/from-example.rl")
    monkeypatch.delenv("INCIDENTFORCE_RELATE_STORE", raising=False)
    assert _configured_store_path() == "./data/from-example.rl"

    monkeypatch.setenv("INCIDENTFORCE_RELATE_STORE", "./data/override.rl")
    assert _configured_store_path() == "./data/override.rl"


def test_relate_path_has_stable_default(monkeypatch):
    monkeypatch.delenv("RELATE_STORE_PATH", raising=False)
    monkeypatch.delenv("INCIDENTFORCE_RELATE_STORE", raising=False)
    assert _configured_store_path() == "./data/incidentforce.rl"
