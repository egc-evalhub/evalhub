"""DOI resolution and access to previous versions (#23).

Each published version has its own DOI and every version shares the concept DOI of the dataset.
A version DOI opens that exact version and the concept DOI the latest published one. Previous
versions keep their metadata and files, and can still be downloaded.
"""

import os
from io import BytesIO
from zipfile import ZipFile

import pytest

from app import db
from app.features.auth.models import User
from app.features.dataset import routes
from app.features.dataset.models import DataSet, DataSetType, DataSetVersion
from app.features.dataset.repositories import DOIMappingRepository
from app.features.dataset.services import (
    DataSetService,
    DataSetVersionService,
    DOIResolutionService,
    DraftFileService,
    DraftVersionError,
    VersionPublicationService,
)
from app.features.dataset.tests.test_version_publication import (
    NEW_CONTENT,
    V1_CONTENT,
    FakeRemote,
    _FakenodoRequests,
    _jsonl,
    _published_dataset,
    _user,
)
from app.features.fakenodo.repositories import FakenodoRepository
from app.features.zenodo.services import ZenodoService

V1_DOI = "10.5281/zenodo.100"  # deposition 100 of FakeRemote
V2_DOI = "10.5281/zenodo.101"  # the new version FakeRemote creates from it
CONCEPT_DOI = "10.5281/zenodo.99"  # concept DOI FakeRemote gives every version
REPLACED_CONTENT = b'{"id": 1, "input": "2+2", "expected_output": "four"}\n'


def _version(dataset, number):
    return DataSetVersion.query.filter_by(data_set_id=dataset.id, version_number=number).one()


def _files(version):
    return {file.name: file for file in version.files}


def _publish_v2(owner, dataset):
    """Draft v2 replaces test.jsonl (same name, new content) and adds extra.jsonl, then is published."""
    drafts = DraftFileService()
    drafts.replace_file(
        dataset, owner, 2, _files(_version(dataset, 2))["test.jsonl"].id, _jsonl(REPLACED_CONTENT, "t.jsonl")
    )
    drafts.add_file(dataset, owner, 2, _jsonl(NEW_CONTENT, "extra.jsonl"))
    return VersionPublicationService(remote=FakeRemote()).publish(dataset, owner, 2)


def _zip_contents(tmp_dir, zip_name):
    with ZipFile(os.path.join(tmp_dir, zip_name)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


@pytest.fixture
def versions_setup(test_app, clean_database, monkeypatch, tmp_path):
    """Owner and a dataset with v1 and v2 published: v2 changed test.jsonl and added extra.jsonl."""
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        owner = _user()
        dataset = _published_dataset(tmp_path, owner)
        _publish_v2(owner, dataset)
        yield owner, dataset


# ------------------------------------------------------------------- DOIs


@pytest.mark.service
def test_each_published_version_has_its_own_doi_and_all_share_the_concept_doi(versions_setup):
    _owner, dataset = versions_setup
    v1, v2 = _version(dataset, 1), _version(dataset, 2)

    assert (v1.get_doi(), v2.get_doi()) == (V1_DOI, V2_DOI)
    assert v1.ds_meta_data.dataset_doi == V1_DOI and v2.ds_meta_data.dataset_doi == V2_DOI
    assert dataset.concept_doi == CONCEPT_DOI
    assert CONCEPT_DOI not in (V1_DOI, V2_DOI)


@pytest.mark.service
def test_a_version_doi_resolves_to_that_exact_version(versions_setup):
    _owner, dataset = versions_setup
    service = DOIResolutionService()

    for number, doi in ((1, V1_DOI), (2, V2_DOI)):
        resolved = service.resolve(doi)
        assert resolved.dataset.id == dataset.id
        assert resolved.version.version_number == number
        assert resolved.is_concept is False


@pytest.mark.service
def test_the_concept_doi_resolves_to_the_latest_published_version(versions_setup):
    owner, dataset = versions_setup
    service = DOIResolutionService()

    resolved = service.resolve(CONCEPT_DOI)
    assert (resolved.dataset.id, resolved.version.version_number, resolved.is_concept) == (dataset.id, 2, True)

    # A draft v3 is not published yet, so the concept DOI keeps opening v2.
    DataSetVersionService().create_draft(dataset, owner, base_version_number=2)
    assert service.resolve(CONCEPT_DOI).version.version_number == 2


@pytest.mark.service
def test_a_doi_kept_only_in_the_metadata_still_resolves(versions_setup):
    _owner, dataset = versions_setup
    v1 = _version(dataset, 1)
    v1.version_doi = None  # as a row written before #19 could be
    db.session.commit()

    assert DOIResolutionService().resolve(V1_DOI).version.version_number == 1


@pytest.mark.service
def test_an_unknown_doi_resolves_to_nothing(versions_setup):
    assert DOIResolutionService().resolve("10.5281/zenodo.404") is None


# ------------------------------------------------------- previous versions


@pytest.mark.service
def test_a_new_version_does_not_overwrite_the_files_of_the_previous_one(versions_setup, tmp_path):
    owner, dataset = versions_setup
    v1_files, v2_files = _files(_version(dataset, 1)), _files(_version(dataset, 2))
    folder = tmp_path / "uploads" / f"user_{owner.id}" / f"dataset_{dataset.id}"

    assert set(v1_files) == {"test.jsonl"}
    assert set(v2_files) == {"test.jsonl", "extra.jsonl"}
    assert v1_files["test.jsonl"].get_path() == str(folder / "test.jsonl")
    assert v2_files["test.jsonl"].get_path() == str(folder / "v2" / "test.jsonl")
    with open(v1_files["test.jsonl"].get_path(), "rb") as file:
        assert file.read() == V1_CONTENT
    with open(v2_files["test.jsonl"].get_path(), "rb") as file:
        assert file.read() == REPLACED_CONTENT
    assert v1_files["test.jsonl"].checksum != v2_files["test.jsonl"].checksum


@pytest.mark.service
def test_the_metadata_of_the_previous_version_is_kept(versions_setup):
    _owner, dataset = versions_setup
    v1, v2 = _version(dataset, 1), _version(dataset, 2)

    assert v1.ds_meta_data_id != v2.ds_meta_data_id
    assert v1.is_published() and v1.published_at is not None
    assert dataset.ds_meta_data_id == v1.ds_meta_data_id
    assert (v1.get_doi(), v1.is_latest_published(), v2.is_latest_published()) == (V1_DOI, False, True)


@pytest.mark.service
def test_every_version_can_be_downloaded_as_it_was_published(versions_setup):
    _owner, dataset = versions_setup
    service = DataSetService()
    stem = f"dataset_{dataset.id}"

    v1_zip = _zip_contents(*service.build_download_archive(dataset, _version(dataset, 1)))
    v2_zip = _zip_contents(*service.build_download_archive(dataset, _version(dataset, 2)))
    tmp_dir, current_name = service.build_download_archive(dataset)

    assert v1_zip == {f"{stem}_v1/test.jsonl": V1_CONTENT}
    assert v2_zip == {f"{stem}_v2/test.jsonl": REPLACED_CONTENT, f"{stem}_v2/extra.jsonl": NEW_CONTENT}
    # Without a version, the dataset zip has the files of the current version (v2).
    assert current_name == f"{stem}.zip"
    assert _zip_contents(tmp_dir, current_name) == {
        f"{stem}/test.jsonl": REPLACED_CONTENT,
        f"{stem}/extra.jsonl": NEW_CONTENT,
    }


@pytest.mark.service
def test_a_draft_is_only_visible_to_its_owner(versions_setup):
    owner, dataset = versions_setup
    DataSetVersionService().create_draft(dataset, owner, base_version_number=2)
    stranger = _user("stranger@example.com")
    service = DataSetVersionService()

    assert service.get_visible(dataset, owner, 3).version_number == 3
    assert service.get_visible(dataset, stranger, 1).version_number == 1
    with pytest.raises(DraftVersionError) as error:
        service.get_visible(dataset, stranger, 3)
    assert error.value.code == 404
    with pytest.raises(DraftVersionError):
        service.get_visible(dataset, owner, 9)


# --------------------------------------------------- end to end with Fakenodo


@pytest.mark.integration
def test_with_fakenodo_the_concept_doi_and_the_v1_doi_open_different_versions(
    test_app, clean_database, monkeypatch, tmp_path
):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    monkeypatch.setenv("ZENODO_API_URL", "http://fakenodo.test/api/deposit/depositions")
    monkeypatch.delenv("ZENODO_ACCESS_TOKEN", raising=False)
    monkeypatch.setitem(test_app.config, "FAKENODO_FILES_PATH", str(tmp_path / "fakenodo-files"))
    monkeypatch.setitem(test_app.extensions, "fakenodo_repository", FakenodoRepository(tmp_path / "fakenodo.json"))
    monkeypatch.setattr("app.features.zenodo.services.requests", _FakenodoRequests(test_app.test_client()))

    with test_app.app_context():
        zenodo = ZenodoService()
        owner = _user()
        dataset = _published_dataset(tmp_path, owner, deposition_id=1)
        zenodo.create_new_deposition(dataset)
        zenodo.upload_file(1, _version(dataset, 1).files[0].get_path(), filename="test.jsonl")
        zenodo.publish_deposition(1)
        DraftFileService().add_file(dataset, owner, 2, _jsonl(NEW_CONTENT, "extra.jsonl"))
        VersionPublicationService().publish(dataset, owner, 2)
        service = DOIResolutionService()

        assert dataset.concept_doi == "10.5281/zenodo.2"
        assert service.resolve("10.5281/zenodo.1").version.version_number == 1
        assert service.resolve("10.5281/zenodo.3").version.version_number == 2
        assert service.resolve(dataset.concept_doi).version.version_number == 2


# --------------------------------------------------------------------- HTTP


def _signup(test_client, email="owner@example.com"):
    response = test_client.post(
        "/signup/", data={"email": email, "password": "ownerpass", "name": "Olivia", "surname": "Owner"}
    )
    assert response.status_code in (302, 303)
    with test_client.application.app_context():
        return User.query.filter_by(email=email).first().id


@pytest.fixture
def http_setup(test_client, monkeypatch, tmp_path):
    """v1 and v2 published, draft v3 created, and nobody logged in."""
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    monkeypatch.setattr(routes.publication_service, "_remote", FakeRemote())
    owner_id = _signup(test_client)
    with test_client.application.app_context():
        owner = db.session.get(User, owner_id)
        dataset = _published_dataset(tmp_path, owner)
        _publish_v2(owner, dataset)
        DataSetVersionService().create_draft(dataset, owner, base_version_number=2)
        dataset_id = dataset.id
    test_client.get("/logout")
    return test_client, dataset_id


@pytest.mark.integration
def test_the_page_of_a_version_doi_shows_that_version(http_setup):
    test_client, _dataset_id = http_setup

    v1_page = test_client.get(f"/doi/{V1_DOI}/")
    v2_page = test_client.get(f"/doi/{V2_DOI}/")

    assert v1_page.status_code == 200 and v2_page.status_code == 200
    v1_html, v2_html = v1_page.get_data(as_text=True), v2_page.get_data(as_text=True)
    assert "Version 1" in v1_html and "extra.jsonl" not in v1_html
    assert "There is a newer version" in v1_html and f"/doi/{V2_DOI}/" in v1_html
    assert "Version 2" in v2_html and "extra.jsonl" in v2_html
    assert "There is a newer version" not in v2_html
    assert f"/doi/{CONCEPT_DOI}" in v2_html


@pytest.mark.integration
def test_the_page_of_an_eval_version_lists_the_files_of_that_version(http_setup):
    test_client, dataset_id = http_setup
    with test_client.application.app_context():
        dataset = db.session.get(DataSet, dataset_id)
        dataset.dataset_type = DataSetType.EVAL
        db.session.commit()

    v1_html = test_client.get(f"/doi/{V1_DOI}/").get_data(as_text=True)
    v2_html = test_client.get(f"/doi/{V2_DOI}/").get_data(as_text=True)

    assert "Evaluation files" in v1_html and "Evaluation files" in v2_html
    assert "extra.jsonl" not in v1_html and "extra.jsonl" in v2_html
    assert "four" not in v1_html and "four" in v2_html  # preview of test.jsonl as each version has it


@pytest.mark.integration
def test_the_concept_doi_redirects_to_the_latest_version(http_setup):
    test_client, _dataset_id = http_setup

    response = test_client.get(f"/doi/{CONCEPT_DOI}/")

    assert response.status_code == 302
    assert response.headers["Location"].endswith(f"/doi/{V2_DOI}/")


@pytest.mark.integration
def test_existing_doi_redirects_still_work(http_setup):
    test_client, _dataset_id = http_setup
    with test_client.application.app_context():
        DOIMappingRepository().create(dataset_doi_old="10.1234/old-v1", dataset_doi_new=V1_DOI)
        DOIMappingRepository().create(dataset_doi_old="10.1234/old-concept", dataset_doi_new=CONCEPT_DOI)

    to_v1 = test_client.get("/doi/10.1234/old-v1/", follow_redirects=True)
    to_concept = test_client.get("/doi/10.1234/old-concept/", follow_redirects=True)

    assert to_v1.status_code == 200 and "Version 1" in to_v1.get_data(as_text=True)
    assert to_concept.status_code == 200 and "Version 2" in to_concept.get_data(as_text=True)
    assert [step.request.path for step in to_concept.history] == ["/doi/10.1234/old-concept/", f"/doi/{CONCEPT_DOI}/"]


@pytest.mark.integration
def test_the_metadata_of_a_previous_version_can_be_read(http_setup):
    test_client, dataset_id = http_setup

    response = test_client.get(f"/dataset/{dataset_id}/versions/1")

    assert response.status_code == 200
    version = response.get_json()["version"]
    assert (version["version_number"], version["state"], version["doi"]) == (1, "published", V1_DOI)
    assert version["concept_doi"] == CONCEPT_DOI
    assert version["is_latest"] is False
    assert version["title"] == "Dataset"
    assert [file["name"] for file in version["files"]] == ["test.jsonl"]
    assert version["download"].endswith(f"/dataset/{dataset_id}/versions/1/download")


@pytest.mark.integration
def test_the_files_of_a_previous_version_can_be_downloaded(http_setup):
    test_client, dataset_id = http_setup

    response = test_client.get(f"/dataset/{dataset_id}/versions/1/download")

    assert response.status_code == 200
    assert response.mimetype == "application/zip"
    with ZipFile(BytesIO(response.data)) as archive:
        assert archive.read(f"dataset_{dataset_id}_v1/test.jsonl") == V1_CONTENT


@pytest.mark.integration
def test_drafts_and_unknown_versions_are_not_found(http_setup):
    test_client, dataset_id = http_setup

    assert test_client.get(f"/dataset/{dataset_id}/versions/3").status_code == 404
    assert test_client.get(f"/dataset/{dataset_id}/versions/3/download").status_code == 404
    assert test_client.get(f"/dataset/{dataset_id}/versions/9").status_code == 404
    assert test_client.get("/dataset/9999/versions/1").status_code == 404
