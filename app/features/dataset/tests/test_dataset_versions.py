import pytest
from sqlalchemy.exc import IntegrityError

from app import db
from app.features.auth.models import User
from app.features.dataset.models import (
    DataSet,
    DataSetVersion,
    DataSetVersionState,
    DSMetaData,
    PublicationType,
)
from app.features.hubfile.models import Hubfile


def _dataset(doi=None):
    user = User(email="owner@example.com", password="ownerpass")
    db.session.add(user)
    db.session.flush()
    meta = DSMetaData(
        title="Dataset", description="Description", publication_type=PublicationType.OTHER, dataset_doi=doi
    )
    db.session.add(meta)
    db.session.flush()
    dataset = DataSet(user_id=user.id, ds_meta_data_id=meta.id)
    db.session.add(dataset)
    db.session.flush()
    return dataset


def _new_version(dataset, number, state=DataSetVersionState.DRAFT, doi=None):
    version = DataSetVersion(
        data_set_id=dataset.id,
        version_number=number,
        state=state,
        ds_meta_data_id=dataset.ds_meta_data_id,
        version_doi=doi,
        changelog=f"Changes in v{number}",
    )
    db.session.add(version)
    db.session.flush()
    return version


@pytest.mark.unit
def test_version_state_helpers():
    assert DataSetVersion(state=DataSetVersionState.DRAFT).is_draft()
    assert DataSetVersion(state=DataSetVersionState.PUBLISHED).is_published()


@pytest.mark.repository
def test_new_dataset_starts_with_a_draft_version_1(test_app, clean_database):
    with test_app.app_context():
        dataset = _dataset()
        db.session.commit()
        db.session.expire_all()

        [version] = db.session.get(DataSet, dataset.id).versions
        assert version.version_number == 1
        assert version.is_draft()
        assert version.ds_meta_data_id == dataset.ds_meta_data_id


@pytest.mark.repository
def test_dataset_with_doi_starts_with_a_published_version_1(test_app, clean_database):
    with test_app.app_context():
        dataset = _dataset(doi="10.1234/ds")
        db.session.commit()
        db.session.expire_all()

        version = db.session.get(DataSet, dataset.id).latest_version()
        assert version.is_published()
        assert version.version_doi == "10.1234/ds"


@pytest.mark.repository
def test_files_go_to_the_latest_version_by_default(test_app, clean_database):
    with test_app.app_context():
        dataset = _dataset()
        hubfile = Hubfile(name="test.jsonl", checksum="c", size=10, data_set_id=dataset.id)
        db.session.add(hubfile)
        db.session.commit()

        assert hubfile.data_set_version.version_number == 1


@pytest.mark.repository
def test_each_version_keeps_its_own_files(test_app, clean_database):
    with test_app.app_context():
        dataset = _dataset()
        v2 = _new_version(dataset, 2)
        db.session.add(
            Hubfile(name="v2.jsonl", checksum="c", size=10, data_set_id=dataset.id, data_set_version_id=v2.id)
        )
        db.session.commit()
        db.session.expire_all()

        dataset = db.session.get(DataSet, dataset.id)
        v1, v2 = dataset.versions
        assert v1.files == []
        assert [f.name for f in v2.files] == ["v2.jsonl"]


@pytest.mark.repository
def test_latest_and_latest_published_version(test_app, clean_database):
    with test_app.app_context():
        dataset = _dataset(doi="10.1234/v1")
        _new_version(dataset, 2, DataSetVersionState.PUBLISHED, doi="10.1234/v2")
        _new_version(dataset, 3)
        dataset.concept_doi = "10.1234/concept"
        db.session.commit()
        db.session.expire_all()

        dataset = db.session.get(DataSet, dataset.id)
        assert dataset.latest_version().version_number == 3
        assert dataset.latest_published_version().version_number == 2
        assert dataset.latest_published_version().version_doi != dataset.concept_doi


@pytest.mark.repository
def test_version_numbers_are_unique_per_dataset(test_app, clean_database):
    with test_app.app_context():
        dataset = _dataset()
        with pytest.raises(IntegrityError):
            _new_version(dataset, 1)
        db.session.rollback()


@pytest.mark.repository
def test_deleting_a_dataset_deletes_its_versions(test_app, clean_database):
    with test_app.app_context():
        dataset = _dataset()
        db.session.add(Hubfile(name="a.jsonl", checksum="c", size=10, data_set_id=dataset.id))
        db.session.commit()

        dataset.delete()

        assert DataSetVersion.query.count() == 0
        assert Hubfile.query.count() == 0
