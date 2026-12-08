"""A DOI names exactly one dataset, also across Fakenodo redeploys.

Preproduction lost Fakenodo's id counter on every Render deploy while MariaDB kept the
datasets, so new datasets received DOIs and concept DOIs older datasets held, and
``All versions`` (the concept DOI) could open another user's dataset.
"""

import pytest

from app import db
from app.features.dataset.doi_repair import dataset_dois_cli, find_duplicate_dois
from app.features.dataset.models import DataSet, DSMetaData, PublicationType
from app.features.dataset.repositories import AmbiguousDOIError, DataSetRepository
from app.features.dataset.services import (
    DataSetVersionService,
    DOIConflictError,
    DOIResolutionService,
    DraftFileService,
    VersionPublicationError,
    VersionPublicationService,
)
from app.features.dataset.tests.test_version_publication import (
    NEW_CONTENT,
    FakeRemote,
    _FakenodoRequests,
    _jsonl,
    _published_dataset,
    _user,
)
from app.features.fakenodo.repositories import DatabaseStorage, FakenodoRepository
from app.features.zenodo.services import ZenodoService


def _unpublished_dataset(owner, title):
    meta = DSMetaData(title=title, description="Description", publication_type=PublicationType.NONE)
    db.session.add(meta)
    db.session.flush()
    dataset = DataSet(user_id=owner.id, ds_meta_data_id=meta.id)
    db.session.add(dataset)
    db.session.commit()
    return dataset


def _publish_first_version(zenodo, dataset, file_path):
    """What upload_dataset does with the remote service, reduced to the DOI bookkeeping."""
    deposition_id = zenodo.create_new_deposition(dataset)["id"]
    dataset.ds_meta_data.deposition_id = deposition_id
    zenodo.upload_file(deposition_id, file_path, filename="test.jsonl")
    zenodo.publish_deposition(deposition_id)
    remote = zenodo.get_deposition(deposition_id)
    versions = DataSetVersionService()
    versions.ensure_dois_available(dataset, remote["doi"], remote["conceptdoi"])
    dataset.concept_doi = remote["conceptdoi"]
    versions.mark_published(versions.repository.get_by_number(dataset.id, 1), remote["doi"])
    return remote


def _redeploy(test_app, monkeypatch, tmp_path, name, repository):
    """A new container: Fakenodo starts from whatever its storage kept, with an empty disk."""
    monkeypatch.setitem(test_app.extensions, "fakenodo_repository", repository)
    monkeypatch.setitem(test_app.config, "FAKENODO_FILES_PATH", str(tmp_path / f"fakenodo-files-{name}"))


@pytest.fixture
def fakenodo(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    monkeypatch.setenv("ZENODO_API_URL", "http://fakenodo.test/api/deposit/depositions")
    monkeypatch.delenv("ZENODO_ACCESS_TOKEN", raising=False)
    monkeypatch.setattr("app.features.zenodo.services.requests", _FakenodoRequests(test_app.test_client()))
    return test_app


def _old_dataset_with_two_versions(tmp_path):
    owner = _user()
    zenodo = ZenodoService()
    dataset = _published_dataset(tmp_path, owner, deposition_id=0)  # placeholder until Fakenodo answers
    deposition_id = zenodo.create_new_deposition(dataset)["id"]
    zenodo.upload_file(deposition_id, dataset.versions[0].files[0].get_path(), filename="test.jsonl")
    zenodo.publish_deposition(deposition_id)
    remote = zenodo.get_deposition(deposition_id)
    dataset.ds_meta_data.deposition_id = deposition_id
    dataset.ds_meta_data.dataset_doi = dataset.versions[0].version_doi = remote["doi"]
    dataset.concept_doi = remote["conceptdoi"]
    db.session.commit()
    DraftFileService().add_file(dataset, owner, 2, _jsonl(NEW_CONTENT, "extra.jsonl"))
    VersionPublicationService().publish(dataset, owner, 2)
    return owner, dataset


@pytest.mark.integration
def test_all_versions_opens_the_right_dataset_after_a_redeploy(fakenodo, monkeypatch, tmp_path):
    """Manu's reproduction: publish a dataset and a version, redeploy, publish another dataset."""
    database_repository = lambda: FakenodoRepository(DatabaseStorage(lambda: db.engine))  # noqa: E731
    _redeploy(fakenodo, monkeypatch, tmp_path, "first", database_repository())
    with fakenodo.app_context():
        owner, old = _old_dataset_with_two_versions(tmp_path)
        old_file = old.versions[0].files[0].get_path()

        _redeploy(fakenodo, monkeypatch, tmp_path, "second", database_repository())
        new = _unpublished_dataset(owner, "New dataset")
        _publish_first_version(ZenodoService(), new, old_file)

        assert new.concept_doi != old.concept_doi
        assert {v.version_doi for v in new.versions}.isdisjoint({v.version_doi for v in old.versions})
        assert find_duplicate_dois() == {}

    client = fakenodo.test_client()
    for dataset, latest_doi in ((old, old.versions[-1].version_doi), (new, new.versions[0].version_doi)):
        response = client.get(f"/doi/{dataset.concept_doi}/")
        assert response.status_code == 302
        assert response.headers["Location"].endswith(f"/doi/{latest_doi}/")


@pytest.mark.service
def test_a_reissued_doi_is_refused_instead_of_saved(fakenodo, monkeypatch, tmp_path):
    """With the old file storage a redeploy restarted the counter; the DOIs it reissues are now refused."""
    _redeploy(fakenodo, monkeypatch, tmp_path, "first", FakenodoRepository(tmp_path / "first.json"))
    with fakenodo.app_context():
        owner, old = _old_dataset_with_two_versions(tmp_path)
        old_file = old.versions[0].files[0].get_path()

        _redeploy(fakenodo, monkeypatch, tmp_path, "second", FakenodoRepository(tmp_path / "second.json"))
        new = _unpublished_dataset(owner, "New dataset")
        with pytest.raises(DOIConflictError) as conflict:
            _publish_first_version(ZenodoService(), new, old_file)

        assert conflict.value.dataset_ids == [old.id]
        db.session.rollback()
        assert db.session.get(DataSet, new.id).concept_doi is None


@pytest.mark.service
def test_publishing_a_version_with_another_datasets_doi_is_refused(fakenodo, tmp_path):
    with fakenodo.app_context():
        owner = _user()
        other = _published_dataset(tmp_path, owner, deposition_id=101)  # holds the DOI FakeRemote issues next
        dataset = _published_dataset(tmp_path, owner)
        DraftFileService().add_file(dataset, owner, 2, _jsonl(NEW_CONTENT, "extra.jsonl"))

        with pytest.raises(VersionPublicationError) as error:
            VersionPublicationService(FakeRemote()).publish(dataset, owner, 2)

        assert error.value.code == 409
        assert str(other.id) in str(error.value)
        assert not dataset.versions[1].is_published()


def _two_datasets_sharing_a_concept_doi(tmp_path):
    owner = _user()
    first = _published_dataset(tmp_path, owner, deposition_id=1)
    second = _published_dataset(tmp_path, owner, deposition_id=3)
    first.concept_doi = second.concept_doi = "10.5281/zenodo.2"
    db.session.commit()
    return first, second


@pytest.mark.integration
def test_a_duplicated_concept_doi_is_never_resolved_to_a_guess(fakenodo, tmp_path):
    with fakenodo.app_context():
        first, second = _two_datasets_sharing_a_concept_doi(tmp_path)

        with pytest.raises(AmbiguousDOIError) as ambiguous:
            DOIResolutionService().resolve("10.5281/zenodo.2")
        assert ambiguous.value.dataset_ids == [first.id, second.id]
        with pytest.raises(AmbiguousDOIError):
            DataSetRepository().get_by_concept_doi("10.5281/zenodo.2")

    assert fakenodo.test_client().get("/doi/10.5281/zenodo.2/").status_code == 409


@pytest.mark.service
def test_repair_keeps_the_doi_on_the_oldest_dataset(fakenodo, tmp_path):
    with fakenodo.app_context():
        first, second = _two_datasets_sharing_a_concept_doi(tmp_path)
        first_id, second_id = first.id, second.id
    runner = fakenodo.test_cli_runner()

    check = runner.invoke(dataset_dois_cli, ["check"])
    dry_run = runner.invoke(dataset_dois_cli, ["repair"])
    with fakenodo.app_context():
        assert db.session.get(DataSet, second_id).concept_doi == "10.5281/zenodo.2"
    applied = runner.invoke(dataset_dois_cli, ["repair", "--apply"])

    assert check.exit_code == 1 and "10.5281/zenodo.2" in check.output
    assert dry_run.exit_code == 0 and "Dry run" in dry_run.output
    assert applied.exit_code == 0 and "Duplicated DOIs left: 0" in applied.output
    with fakenodo.app_context():
        kept, detached = db.session.get(DataSet, first_id), db.session.get(DataSet, second_id)
        assert kept.concept_doi == "10.5281/zenodo.2"
        assert kept.ds_meta_data.dataset_doi == "10.5281/zenodo.1"
        assert detached.concept_doi is None
        assert detached.ds_meta_data.dataset_doi is None and detached.ds_meta_data.deposition_id is None
        assert all(version.version_doi is None for version in detached.versions)
        assert find_duplicate_dois() == {}
    assert runner.invoke(dataset_dois_cli, ["check"]).exit_code == 0
