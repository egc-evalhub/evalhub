"""Published dataset version history service (#25)."""

from datetime import datetime

import pytest

from app import db
from app.features.auth.models import User
from app.features.dataset.models import (
    DataSet,
    DataSetVersion,
    DataSetVersionState,
    DSMetaData,
    PublicationType,
)
from app.features.dataset.repositories import DataSetVersionRepository
from app.features.dataset.services import DataSetVersionService


def _metadata(doi=None):
    metadata = DSMetaData(
        title="Versioned dataset",
        description="A dataset with major versions",
        publication_type=PublicationType.NONE,
        dataset_doi=doi,
    )
    db.session.add(metadata)
    db.session.flush()
    return metadata


def _versioned_dataset():
    owner = User(email="history-owner@example.com", password="ownerpass")
    db.session.add(owner)
    db.session.flush()

    v1_metadata = _metadata("10.5281/zenodo.1")
    dataset = DataSet(user_id=owner.id, ds_meta_data_id=v1_metadata.id, concept_doi="10.5281/zenodo.100")
    db.session.add(dataset)
    db.session.flush()

    v1 = DataSetVersion.query.filter_by(data_set_id=dataset.id, version_number=1).one()
    v1.published_at = datetime(2026, 1, 10, 12, 0)

    v2_metadata = _metadata("10.5281/zenodo.2")
    v2 = DataSetVersion(
        data_set_id=dataset.id,
        version_number=2,
        state=DataSetVersionState.PUBLISHED,
        ds_meta_data_id=v2_metadata.id,
        version_doi="10.5281/zenodo.2",
        changelog="Added the validation split",
        published_at=datetime(2026, 2, 10, 12, 0),
    )
    draft_metadata = _metadata()
    draft = DataSetVersion(
        data_set_id=dataset.id,
        version_number=3,
        state=DataSetVersionState.DRAFT,
        ds_meta_data_id=draft_metadata.id,
        changelog="Work in progress",
    )
    db.session.add_all([v2, draft])
    db.session.commit()
    return dataset


@pytest.mark.repository
def test_repository_returns_only_published_versions_newest_first(test_app, clean_database):
    with test_app.app_context():
        dataset = _versioned_dataset()

        versions = DataSetVersionRepository().get_published(dataset.id)

        assert [version.version_number for version in versions] == [2, 1]
        assert all(version.is_published() for version in versions)


@pytest.mark.service
def test_history_contains_publication_metadata_and_identifies_the_latest_version(test_app, clean_database):
    with test_app.app_context():
        dataset = _versioned_dataset()

        history = DataSetVersionService().get_history(dataset)

        assert history["dataset_id"] == dataset.id
        assert history["concept_doi"] == "10.5281/zenodo.100"
        assert history["latest_version_number"] == 2
        assert [version["version_number"] for version in history["versions"]] == [2, 1]

        latest, original = history["versions"]
        assert latest == {
            "id": latest["id"],
            "version_number": 2,
            "published_at": datetime(2026, 2, 10, 12, 0),
            "version_doi": "10.5281/zenodo.2",
            "changelog": "Added the validation split",
            "is_latest": True,
        }
        assert original["version_doi"] == "10.5281/zenodo.1"
        assert original["changelog"] == "Initial publication"
        assert original["is_latest"] is False


@pytest.mark.service
def test_history_handles_a_dataset_with_only_its_initial_version(test_app, clean_database):
    with test_app.app_context():
        owner = User(email="single-version-owner@example.com", password="ownerpass")
        db.session.add(owner)
        db.session.flush()
        metadata = _metadata("10.5281/zenodo.1")
        dataset = DataSet(user_id=owner.id, ds_meta_data_id=metadata.id, concept_doi="10.5281/zenodo.100")
        db.session.add(dataset)
        db.session.commit()

        history = DataSetVersionService().get_history(dataset)

        assert history["latest_version_number"] == 1
        assert len(history["versions"]) == 1
        assert history["versions"][0]["version_number"] == 1
        assert history["versions"][0]["changelog"] == "Initial publication"
        assert history["versions"][0]["is_latest"] is True


@pytest.mark.service
def test_history_handles_a_dataset_without_published_versions(test_app, clean_database):
    with test_app.app_context():
        owner = User(email="draft-owner@example.com", password="ownerpass")
        db.session.add(owner)
        db.session.flush()
        metadata = _metadata()
        dataset = DataSet(user_id=owner.id, ds_meta_data_id=metadata.id)
        db.session.add(dataset)
        db.session.commit()

        history = DataSetVersionService().get_history(dataset)

        assert history == {
            "dataset_id": dataset.id,
            "concept_doi": None,
            "latest_version_number": None,
            "versions": [],
        }
