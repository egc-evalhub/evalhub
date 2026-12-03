import pytest

from app.features.fakenodo.models import DepositionState
from app.features.fakenodo.repositories import (
    DepositionNotFoundError,
    FakenodoRepository,
    PublishedDepositionError,
)

pytestmark = pytest.mark.repository


def test_repository_persists_depositions_and_monotonic_ids(tmp_path):
    storage_path = tmp_path / "depositions.json"
    repository = FakenodoRepository(storage_path)

    first = repository.create({"title": "First"})
    repository.delete(first.id)
    second = repository.create({"title": "Second"})

    reloaded = FakenodoRepository(storage_path)
    assert second.id == 2
    assert reloaded.get(second.id).metadata == {"title": "Second"}


def test_repository_lists_depositions_in_identifier_order(tmp_path):
    repository = FakenodoRepository(tmp_path / "depositions.json")
    first = repository.create({"title": "First"})
    second = repository.create({"title": "Second"})

    assert [deposition.id for deposition in repository.list()] == [first.id, second.id]


def test_repository_rejects_unknown_depositions(tmp_path):
    repository = FakenodoRepository(tmp_path / "depositions.json")

    with pytest.raises(DepositionNotFoundError):
        repository.get(999)
    with pytest.raises(DepositionNotFoundError):
        repository.delete(999)


def test_repository_does_not_delete_published_depositions(tmp_path):
    repository = FakenodoRepository(tmp_path / "depositions.json")
    deposition = repository.create({"title": "Published"})
    repository.set_state(deposition.id, DepositionState.PUBLISHED)

    with pytest.raises(PublishedDepositionError):
        repository.delete(deposition.id)

    assert repository.get(deposition.id).state is DepositionState.PUBLISHED
