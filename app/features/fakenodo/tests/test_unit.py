from io import BytesIO

import pytest
from flask import Flask
from werkzeug.datastructures import FileStorage

from app.feature_loader import declared_features
from app.features.fakenodo.config import inject_config
from app.features.fakenodo.repositories import FakenodoRepository
from app.features.fakenodo.services import FakenodoService, InvalidDepositionPayloadError

pytestmark = pytest.mark.unit


def test_fakenodo_is_loaded_in_development_and_production():
    assert "fakenodo" in declared_features("dev")
    assert "fakenodo" in declared_features("prod")


def test_production_app_requires_fakenodo_auth_even_without_flask_env(monkeypatch, tmp_path):
    monkeypatch.delenv("FLASK_ENV", raising=False)
    monkeypatch.delenv("ZENODO_ACCESS_TOKEN", raising=False)
    app = Flask(__name__, instance_path=str(tmp_path / "instance"))
    app.config["APP_ENV"] = "production"

    inject_config(app)

    assert app.config["FAKENODO_REQUIRE_AUTH"] is True
    assert app.config["FAKENODO_ACCESS_TOKEN"] is None


def test_service_rejects_non_object_metadata(tmp_path):
    service = FakenodoService(FakenodoRepository(tmp_path / "depositions.json"))

    with pytest.raises(InvalidDepositionPayloadError, match="metadata must be a JSON object"):
        service.create_deposition({"metadata": []})


def test_service_normalizes_and_disambiguates_filenames(tmp_path):
    repository = FakenodoRepository(tmp_path / "depositions.json")
    deposition = repository.create({})
    service = FakenodoService(repository, tmp_path / "files")

    first = service.upload_file(
        deposition.id,
        FileStorage(stream=BytesIO(b"first"), filename="ignored.txt"),
        "../evaluation cases.jsonl",
    )
    second = service.upload_file(
        deposition.id,
        FileStorage(stream=BytesIO(b"second"), filename="ignored.txt"),
        "../evaluation cases.jsonl",
    )

    assert first["filename"] == "evaluation_cases.jsonl"
    assert second["filename"] == "evaluation_cases (1).jsonl"
