import pytest

from app.core.config import (
    DEV_SECRET_KEY,
    ConfigurationError,
    get_secret_key,
    registration_enabled,
    validate_production_config,
)


def test_development_uses_default_secret(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.setenv("ENVIRONMENT", "development")

    assert get_secret_key() == DEV_SECRET_KEY


def test_production_requires_real_secret(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("SECRET_KEY", DEV_SECRET_KEY)

    with pytest.raises(ConfigurationError, match="SECRET_KEY"):
        get_secret_key()


def test_production_config_requires_database_cors_and_disabled_registration(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("SECRET_KEY", "x" * 48)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("ALLOW_REGISTRATION", "true")
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:6767")

    with pytest.raises(ConfigurationError) as exc:
        validate_production_config()

    message = str(exc.value)
    assert "DATABASE_URL" in message
    assert "ALLOW_REGISTRATION" in message
    assert "CORS_ORIGINS" in message


def test_registration_defaults_off_in_production(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv("ALLOW_REGISTRATION", raising=False)

    assert registration_enabled() is False
