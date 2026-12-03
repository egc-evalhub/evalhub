import pytest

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
