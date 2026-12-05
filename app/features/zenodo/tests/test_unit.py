"""Unit tests for the zenodo feature — pure logic, no Flask app, no DB.

Covers how ``ZenodoService`` resolves its API URL from the environment and how
it wires the access token into the request parameters. No HTTP is performed:
these tests only exercise configuration logic.
"""

import pytest

from app.features.zenodo.services import ZenodoService

pytestmark = pytest.mark.unit

SANDBOX_URL = "https://sandbox.zenodo.org/api/deposit/depositions"
PRODUCTION_URL = "https://zenodo.org/api/deposit/depositions"
SANDBOX_RECORDS_URL = "https://sandbox.zenodo.org/records"
PRODUCTION_RECORDS_URL = "https://zenodo.org/records"


def _service(monkeypatch, **env):
    """Build a ZenodoService with a controlled environment."""
    for key in (
        "FLASK_ENV",
        "ZENODO_API_URL",
        "ZENODO_RECORDS_URL",
        "ZENODO_ACCESS_TOKEN",
        "ZENODO_CONNECT_TIMEOUT",
        "ZENODO_READ_TIMEOUT",
    ):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return ZenodoService()


def test_development_environment_uses_sandbox_url(monkeypatch):
    service = _service(monkeypatch, FLASK_ENV="development")
    assert service.ZENODO_API_URL == SANDBOX_URL


def test_production_environment_uses_live_url(monkeypatch):
    service = _service(monkeypatch, FLASK_ENV="production")
    assert service.ZENODO_API_URL == PRODUCTION_URL


def test_unknown_environment_falls_back_to_sandbox_url(monkeypatch):
    service = _service(monkeypatch, FLASK_ENV="staging")
    assert service.ZENODO_API_URL == SANDBOX_URL


def test_missing_flask_env_defaults_to_sandbox_url(monkeypatch):
    service = _service(monkeypatch)
    assert service.ZENODO_API_URL == SANDBOX_URL


def test_explicit_api_url_overrides_the_environment_default(monkeypatch):
    service = _service(
        monkeypatch,
        FLASK_ENV="production",
        ZENODO_API_URL="https://example.test/api/deposit/depositions",
    )
    assert service.ZENODO_API_URL == "https://example.test/api/deposit/depositions"


def test_api_url_trailing_slash_is_normalized(monkeypatch):
    service = _service(monkeypatch, ZENODO_API_URL="https://fakenodo.test/api/deposit/depositions/")
    assert service.ZENODO_API_URL == "https://fakenodo.test/api/deposit/depositions"


def test_public_records_url_is_separate_and_configurable(monkeypatch):
    service = _service(
        monkeypatch,
        FLASK_ENV="production",
        ZENODO_API_URL="https://api.example.test/depositions",
        ZENODO_RECORDS_URL="https://records.example.test/items/",
    )
    assert service.ZENODO_API_URL == "https://api.example.test/depositions"
    assert service.ZENODO_RECORDS_URL == "https://records.example.test/items"
    assert service.get_record_url(42) == "https://records.example.test/items/42"


@pytest.mark.parametrize(
    ("environment", "expected"),
    [("production", PRODUCTION_RECORDS_URL), ("development", SANDBOX_RECORDS_URL)],
)
def test_public_records_url_has_environment_defaults(monkeypatch, environment, expected):
    assert _service(monkeypatch, FLASK_ENV=environment).ZENODO_RECORDS_URL == expected


def test_access_token_is_read_from_the_environment(monkeypatch):
    service = _service(monkeypatch, FLASK_ENV="development", ZENODO_ACCESS_TOKEN="s3cr3t")
    assert service.ZENODO_ACCESS_TOKEN == "s3cr3t"
    assert service.params == {"access_token": "s3cr3t"}
    assert service.headers == {"Content-Type": "application/json"}


def test_missing_access_token_leaves_the_param_empty(monkeypatch):
    service = _service(monkeypatch, FLASK_ENV="development")
    assert service.ZENODO_ACCESS_TOKEN is None
    assert service.params == {}


def test_blank_access_token_is_not_sent(monkeypatch):
    service = _service(monkeypatch, ZENODO_ACCESS_TOKEN="   ")
    assert service.ZENODO_ACCESS_TOKEN is None
    assert service.params == {}


def test_connection_and_read_timeouts_are_configurable(monkeypatch):
    service = _service(monkeypatch, ZENODO_CONNECT_TIMEOUT="1.5", ZENODO_READ_TIMEOUT="12")
    assert service.timeout == (1.5, 12.0)
