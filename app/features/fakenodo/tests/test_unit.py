from io import BytesIO

import pytest
from werkzeug.datastructures import FileStorage

from app.feature_loader import declared_features
from app.features.fakenodo.repositories import FakenodoRepository
from app.features.fakenodo.services import FakenodoService, InvalidDepositionPayloadError

pytestmark = pytest.mark.unit


def test_fakenodo_is_loaded_only_outside_production():
    assert "fakenodo" in declared_features("dev")
    assert "fakenodo" not in declared_features("prod")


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
