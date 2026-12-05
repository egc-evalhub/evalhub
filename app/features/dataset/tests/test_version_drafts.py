"""Drafts of new major versions (#20): service rules and the HTTP endpoint."""

from datetime import datetime, timezone

import pytest

from app import db
from app.features.auth.models import User
from app.features.dataset.models import (
    Author,
    DataSet,
    DataSetVersion,
    DataSetVersionState,
    DSMetaData,
    PublicationType,
)
from app.features.dataset.services import DataSetVersionService, DraftVersionError
from app.features.hubfile.models import DataSplit, EvalFileMetaData, Hubfile

DOI = "10.1234/dataset.v1"


def _user(email="owner@example.com"):
    user = User(email=email, password="ownerpass")
    db.session.add(user)
    db.session.flush()
    return user


def _published_dataset(owner, doi=DOI):
    """Dataset whose v1 is published (it has a DOI), with one JSONL file and one author."""
    meta = DSMetaData(
        title="Dataset",
        description="Description",
        publication_type=PublicationType.OTHER,
        dataset_doi=doi,
        tags="nlp,qa",
    )
    meta.authors = [Author(name="Ada Lovelace", affiliation="US", orcid="0000-0001")]
    db.session.add(meta)
    db.session.flush()
    dataset = DataSet(user_id=owner.id, ds_meta_data_id=meta.id)
    db.session.add(dataset)
    db.session.flush()
    hubfile = Hubfile(name="test.jsonl", checksum="abc", size=10, data_set_id=dataset.id)
    hubfile.eval_meta_data = EvalFileMetaData(
        split=DataSplit.TEST, record_count=3, validated_at=datetime.now(timezone.utc)
    )
    db.session.add(hubfile)
    db.session.commit()
    return dataset


def _versions(dataset_id):
    return DataSetVersion.query.filter_by(data_set_id=dataset_id).order_by(DataSetVersion.version_number).all()


# ------------------------------------------------------------------ service


@pytest.mark.service
def test_owner_creates_draft_v2_from_the_latest_published_version(test_app, clean_database):
    with test_app.app_context():
        owner = _user()
        dataset = _published_dataset(owner)

        draft = DataSetVersionService().create_draft(dataset, owner, base_version_number=1, changelog="More cases")

        v1, v2 = _versions(dataset.id)
        assert (v2.id, v2.version_number, v2.state) == (draft.id, 2, DataSetVersionState.DRAFT)
        assert v2.changelog == "More cases"
        assert v2.version_doi is None and v2.published_at is None
        assert v1.is_published()


@pytest.mark.service
def test_draft_gets_its_own_copy_of_the_metadata(test_app, clean_database):
    with test_app.app_context():
        owner = _user()
        dataset = _published_dataset(owner)

        draft = DataSetVersionService().create_draft(dataset, owner, base_version_number=1)

        original = dataset.ds_meta_data
        copy = draft.ds_meta_data
        assert copy.id != original.id
        assert (copy.title, copy.description, copy.tags) == (original.title, original.description, original.tags)
        assert copy.dataset_doi is None and copy.deposition_id is None
        assert [(a.name, a.orcid) for a in copy.authors] == [("Ada Lovelace", "0000-0001")]
        assert copy.authors[0].id != original.authors[0].id


@pytest.mark.service
def test_draft_gets_new_file_rows_for_the_same_files(test_app, clean_database):
    with test_app.app_context():
        owner = _user()
        dataset = _published_dataset(owner)

        draft = DataSetVersionService().create_draft(dataset, owner, base_version_number=1)

        v1, v2 = _versions(dataset.id)
        [original] = v1.files
        [copy] = v2.files
        assert copy.id != original.id
        assert (copy.name, copy.checksum, copy.size, copy.file_type) == (
            original.name,
            original.checksum,
            original.size,
            original.file_type,
        )
        assert copy.get_path() == original.get_path()
        assert copy.eval_meta_data.record_count == 3
        assert copy.data_set_version_id == draft.id


@pytest.mark.service
def test_draft_files_are_not_counted_twice_on_the_dataset(test_app, clean_database):
    with test_app.app_context():
        owner = _user()
        dataset = _published_dataset(owner)

        DataSetVersionService().create_draft(dataset, owner, base_version_number=1)
        db.session.expire_all()

        dataset = db.session.get(DataSet, dataset.id)
        assert len(dataset.hubfiles) == 2
        assert dataset.get_files_count() == 1
        assert dataset.current_version().version_number == 1


@pytest.mark.service
def test_only_the_owner_can_create_a_draft(test_app, clean_database):
    with test_app.app_context():
        dataset = _published_dataset(_user())
        stranger = _user("stranger@example.com")

        with pytest.raises(DraftVersionError) as error:
            DataSetVersionService().create_draft(dataset, stranger, base_version_number=1)

        assert error.value.code == 403
        assert len(_versions(dataset.id)) == 1


@pytest.mark.service
def test_only_one_draft_at_a_time(test_app, clean_database):
    with test_app.app_context():
        owner = _user()
        dataset = _published_dataset(owner)
        service = DataSetVersionService()
        service.create_draft(dataset, owner, base_version_number=1)

        with pytest.raises(DraftVersionError, match="already has a draft"):
            service.create_draft(dataset, owner, base_version_number=1)

        assert len(_versions(dataset.id)) == 2


@pytest.mark.service
def test_outdated_base_version_is_rejected(test_app, clean_database):
    with test_app.app_context():
        owner = _user()
        dataset = _published_dataset(owner)
        v2 = DataSetVersion(
            data_set_id=dataset.id,
            version_number=2,
            state=DataSetVersionState.PUBLISHED,
            ds_meta_data_id=dataset.ds_meta_data_id,
            version_doi="10.1234/dataset.v2",
        )
        db.session.add(v2)
        db.session.commit()

        with pytest.raises(DraftVersionError, match="outdated"):
            DataSetVersionService().create_draft(dataset, owner, base_version_number=1)

        draft = DataSetVersionService().create_draft(dataset, owner, base_version_number=2)
        assert draft.version_number == 3


@pytest.mark.service
def test_unpublished_dataset_cannot_have_a_draft(test_app, clean_database):
    with test_app.app_context():
        owner = _user()
        dataset = _published_dataset(owner, doi=None)

        with pytest.raises(DraftVersionError, match="no published version"):
            DataSetVersionService().create_draft(dataset, owner, base_version_number=1)


@pytest.mark.service
def test_deleting_a_dataset_with_a_draft_deletes_both_versions_and_their_files(test_app, clean_database):
    with test_app.app_context():
        owner = _user()
        dataset = _published_dataset(owner)
        DataSetVersionService().create_draft(dataset, owner, base_version_number=1)

        dataset.delete()

        assert DataSetVersion.query.count() == 0
        assert Hubfile.query.count() == 0
        assert EvalFileMetaData.query.count() == 0


# --------------------------------------------------------------------- HTTP


def _signup(test_client, email="owner@example.com"):
    response = test_client.post(
        "/signup/", data={"email": email, "password": "ownerpass", "name": "Olivia", "surname": "Owner"}
    )
    assert response.status_code in (302, 303)
    with test_client.application.app_context():
        return User.query.filter_by(email=email).first()


@pytest.mark.integration
def test_endpoint_creates_the_draft(test_client):
    owner = _signup(test_client)
    with test_client.application.app_context():
        dataset_id = _published_dataset(db.session.get(User, owner.id)).id

    response = test_client.post(f"/dataset/{dataset_id}/versions/draft", json={"base_version": 1})

    assert response.status_code == 201
    assert response.get_json()["version"]["version_number"] == 2
    assert response.get_json()["version"]["state"] == "draft"


@pytest.mark.integration
def test_endpoint_refuses_other_users(test_client):
    _signup(test_client)
    with test_client.application.app_context():
        dataset_id = _published_dataset(_user("stranger@example.com")).id

    response = test_client.post(f"/dataset/{dataset_id}/versions/draft", json={"base_version": 1})

    assert response.status_code == 403


@pytest.mark.integration
def test_endpoint_needs_the_base_version(test_client):
    owner = _signup(test_client)
    with test_client.application.app_context():
        dataset_id = _published_dataset(db.session.get(User, owner.id)).id

    response = test_client.post(f"/dataset/{dataset_id}/versions/draft", json={})

    assert response.status_code == 400


@pytest.mark.integration
def test_endpoint_requires_login(test_client):
    response = test_client.post("/dataset/1/versions/draft", json={"base_version": 1})

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
