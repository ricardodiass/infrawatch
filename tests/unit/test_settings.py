import pytest
from pydantic import SecretStr, ValidationError

from app.core.settings import Settings


def test_default_settings():
    config = Settings(_env_file=None)

    assert config.app_name == "InfraWatch"
    assert config.app_env == "development"
    assert config.app_debug is False
    assert config.api_port == 8000
    assert config.metrics_port == 9100
    assert config.api_key.get_secret_value() == ""


def test_settings_read_environment_variables(monkeypatch):
    monkeypatch.setenv("APP_NAME", "InfraWatch Test")
    monkeypatch.setenv("APP_ENV", "testing")
    monkeypatch.setenv("APP_DEBUG", "true")
    monkeypatch.setenv("API_PORT", "9000")
    monkeypatch.setenv("API_KEY", "a" * 64)

    config = Settings(_env_file=None)

    assert config.app_name == "InfraWatch Test"
    assert config.app_env == "testing"
    assert config.app_debug is True
    assert config.api_port == 9000
    assert config.api_key.get_secret_value() == "a" * 64


def test_database_url_uses_secret_string():
    config = Settings(_env_file=None)

    assert isinstance(config.database_url, SecretStr)
    assert "infrawatch:infrawatch" not in repr(config.database_url)


def test_api_key_uses_secret_string():
    config = Settings(_env_file=None, api_key="a" * 64)

    assert isinstance(config.api_key, SecretStr)
    assert "a" * 64 not in repr(config.api_key)


@pytest.mark.parametrize("api_key", ["short", "g" * 64, "a" * 63, "a" * 65])
def test_invalid_api_key_is_rejected(api_key):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, api_key=api_key)


def test_invalid_environment_is_rejected(monkeypatch):
    monkeypatch.setenv("APP_ENV", "invalid")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize("port", ["0", "65536", "-1"])
def test_invalid_api_port_is_rejected(monkeypatch, port):
    monkeypatch.setenv("API_PORT", port)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_invalid_port_type_is_rejected(monkeypatch):
    monkeypatch.setenv("API_PORT", "not-a-port")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)
