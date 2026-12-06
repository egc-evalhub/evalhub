"""Publishing a major-version draft (#22) through a fake of the Zenodo deposition API."""

import hashlib
import os
from io import BytesIO
from urllib.parse import urlsplit

import pytest
from werkzeug.datastructures import FileStorage

from app import db
from app.features.auth.models import User
from app.features.dataset import routes
from app.features.dataset.models import DataSet, DataSetVersion, DataSetVersionState, DSMetaData, PublicationType
from app.features.dataset.services import (
    DataSetVersionService,
    DraftFileError,
    DraftFileService,
    VersionPublicationError,
    VersionPublicationService,
)
from app.features.fakenodo.repositories import FakenodoRepository
from app.features.hubfile.models import Hubfile
from app.features.zenodo.services import ZenodoService

V1_CONTENT = b'{"id": 1, "input": "2+2", "expected_output": "4"}\n'
NEW_CONTENT = b'{"id": 2, "input": "3+3", "expected_output": "6"}\n'
V1_DEPOSITION = 100


class FakeRemote:
    """In-memory Zenodo: a new version is a draft deposition that starts with the files of the previous one."""

    deposition_metadata = staticmethod(ZenodoService.deposition_metadata)

    def __init__(self, fail_on=None):
        self.fail_on = fail_on
        self.calls = []
        self.next_id = V1_DEPOSITION + 1
        self.depositions = {
            V1_DEPOSITION: {
                "id": V1_DEPOSITION,
                "submitted": True,
                "doi": f"10.5281/zenodo.{V1_DEPOSITION}",
                "metadata": {},
                "files": [{"id": "f-v1", "filename": "test.jsonl"}],
            }
        }

    def _call(self, name, *args):
        self.calls.append((name, *args))
        if self.fail_on == name:
            self.fail_on = None  # fail once, like a network error
            raise Exception(f"{name} failed")

    def new_version(self, deposition_id):
        self._call("new_version", deposition_id)
        draft_id = self.next_id
        self.next_id += 1
        files = [dict(file) for file in self.depositions[deposition_id]["files"]]
        self.depositions[draft_id] = {"id": draft_id, "submitted": False, "metadata": {}, "files": files}
        return draft_id

    def get_deposition(self, deposition_id):
        self._call("get_deposition", deposition_id)
        return self.depositions[deposition_id]

    def update_metadata(self, deposition_id, metadata):
        self._call("update_metadata", deposition_id)
        self.depositions[deposition_id]["metadata"] = metadata

    def delete_file(self, deposition_id, file_id):
        self._call("delete_file", deposition_id, file_id)
        files = self.depositions[deposition_id]["files"]
        files[:] = [file for file in files if file["id"] != file_id]

    def upload_file(self, deposition_id, file_path, filename=None, content_type=None):
        self._call("upload_file", deposition_id, filename)
        with open(file_path, "rb") as file:
            file.read()
        self.depositions[deposition_id]["files"].append({"id": f"f-{filename}", "filename": filename})

    def publish_deposition(self, deposition_id):
        self._call("publish_deposition", deposition_id)
        deposition = self.depositions[deposition_id]
        deposition.update(submitted=True, doi=f"10.5281/zenodo.{deposition_id}", conceptdoi="10.5281/zenodo.99")
        return {"id": deposition_id, "doi": deposition["doi"], "conceptrecid": 99}

    def remote_files(self, deposition_id):
        return sorted(file["filename"] for file in self.depositions[deposition_id]["files"])


def _jsonl(content, name):
    return FileStorage(stream=BytesIO(content), filename=name)


def _user(email="owner@example.com"):
    user = User(email=email, password="ownerpass")
    db.session.add(user)
    db.session.flush()
    return user


def _published_dataset(root, owner, deposition_id=V1_DEPOSITION):
    """v1 published in Zenodo with test.jsonl on disk, plus the draft v2 that #20 creates from it."""
    meta = DSMetaData(
        title="Dataset",
        description="Description",
        publication_type=PublicationType.NONE,
        dataset_doi=f"10.5281/zenodo.{deposition_id}",
        deposition_id=deposition_id,
    )
    db.session.add(meta)
    db.session.flush()
    dataset = DataSet(user_id=owner.id, ds_meta_data_id=meta.id)
    db.session.add(dataset)
    db.session.flush()
    db.session.add(
        Hubfile(name="test.jsonl", checksum=hashlib.md5(V1_CONTENT).hexdigest(), size=50, data_set_id=dataset.id)
    )
    db.session.commit()
    folder = os.path.join(str(root), "uploads", f"user_{owner.id}", f"dataset_{dataset.id}")
    os.makedirs(folder)
    with open(os.path.join(folder, "test.jsonl"), "wb") as file:
        file.write(V1_CONTENT)
    DataSetVersionService().create_draft(dataset, owner, base_version_number=1)
    return dataset


def _version(dataset, number):
    return DataSetVersion.query.filter_by(data_set_id=dataset.id, version_number=number).one()


@pytest.fixture
def publish_setup(test_app, clean_database, monkeypatch, tmp_path):
    """Owner, dataset with a published v1 and a draft v2 that already has one new file."""
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        owner = _user()
        dataset = _published_dataset(tmp_path, owner)
        DraftFileService().add_file(dataset, owner, 2, _jsonl(NEW_CONTENT, "extra.jsonl"))
        yield owner, dataset, FakeRemote()


# ------------------------------------------------------------------ publish


@pytest.mark.service
def test_publishing_a_valid_draft_creates_a_new_version_of_the_v1_deposition(publish_setup):
    owner, dataset, remote = publish_setup

    version = VersionPublicationService(remote).publish(dataset, owner, 2)

    assert version.version_number == 2
    assert version.state == DataSetVersionState.PUBLISHED
    assert version.published_at is not None
    assert remote.calls[0] == ("new_version", V1_DEPOSITION)
    new_id = version.ds_meta_data.deposition_id
    assert new_id != V1_DEPOSITION
    assert version.version_doi == version.ds_meta_data.dataset_doi == f"10.5281/zenodo.{new_id}"
    assert dataset.concept_doi == "10.5281/zenodo.99"


@pytest.mark.service
def test_the_remote_version_gets_exactly_the_files_and_metadata_of_the_draft(publish_setup):
    owner, dataset, remote = publish_setup

    version = VersionPublicationService(remote).publish(dataset, owner, 2)

    new_id = version.ds_meta_data.deposition_id
    assert remote.remote_files(new_id) == ["extra.jsonl", "test.jsonl"]
    assert ("delete_file", new_id, "f-v1") in remote.calls  # the copy Zenodo makes is replaced, not duplicated
    metadata = remote.depositions[new_id]["metadata"]
    assert metadata["version"] == "2.0"
    assert metadata["title"] == "Dataset"
    assert "publication_date" in metadata
    assert remote.remote_files(V1_DEPOSITION) == ["test.jsonl"]


@pytest.mark.service
def test_the_published_version_becomes_the_latest_and_v1_is_kept(publish_setup):
    owner, dataset, remote = publish_setup

    VersionPublicationService(remote).publish(dataset, owner, 2)

    db.session.refresh(dataset)
    assert dataset.latest_published_version().version_number == 2
    assert sorted(file.name for file in dataset.files()) == ["extra.jsonl", "test.jsonl"]
    v1 = _version(dataset, 1)
    assert v1.is_published()
    assert v1.ds_meta_data.deposition_id == V1_DEPOSITION
    assert v1.version_doi == f"10.5281/zenodo.{V1_DEPOSITION}"


@pytest.mark.service
def test_a_published_version_is_locked_and_v3_starts_from_it(publish_setup):
    owner, dataset, remote = publish_setup
    VersionPublicationService(remote).publish(dataset, owner, 2)

    with pytest.raises(DraftFileError, match="is published") as error:
        DraftFileService().add_file(
            dataset, owner, 2, _jsonl(b'{"id": 9, "input": "a", "expected_output": "b"}\n', "x.jsonl")
        )
    assert error.value.code == 409

    v3 = DataSetVersionService().create_draft(dataset, owner, base_version_number=2)
    assert sorted(file.name for file in v3.files) == ["extra.jsonl", "test.jsonl"]
    assert all(os.path.exists(file.get_path()) for file in v3.files)


# ------------------------------------------------------------- state rules


@pytest.mark.service
def test_invalid_state_transitions_are_rejected(publish_setup):
    owner, dataset, remote = publish_setup
    service = VersionPublicationService(remote)

    with pytest.raises(VersionPublicationError, match="Version 1 is published when") as error:
        service.publish(dataset, owner, 1)
    assert error.value.code == 409
    with pytest.raises(VersionPublicationError, match="no version 7") as error:
        service.publish(dataset, owner, 7)
    assert error.value.code == 404

    service.publish(dataset, owner, 2)
    calls = len(remote.calls)
    with pytest.raises(VersionPublicationError, match="already published") as error:
        service.publish(dataset, owner, 2)
    assert error.value.code == 409
    assert len(remote.calls) == calls


@pytest.mark.service
def test_only_the_owner_can_publish(publish_setup):
    _owner, dataset, remote = publish_setup

    with pytest.raises(VersionPublicationError, match="Only the owner") as error:
        VersionPublicationService(remote).publish(dataset, _user("stranger@example.com"), 2)

    assert error.value.code == 403
    assert remote.calls == []


@pytest.mark.service
def test_a_draft_with_the_same_files_as_the_previous_version_is_rejected(
    test_app, clean_database, monkeypatch, tmp_path
):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        owner = _user()
        dataset = _published_dataset(tmp_path, owner)
        remote = FakeRemote()

        with pytest.raises(VersionPublicationError, match="same files as version 1") as error:
            VersionPublicationService(remote).publish(dataset, owner, 2)

        assert error.value.code == 400
        assert remote.calls == []
        assert _version(dataset, 2).is_draft()


@pytest.mark.service
def test_a_draft_without_files_or_with_a_missing_file_is_rejected(publish_setup):
    owner, dataset, remote = publish_setup
    service = VersionPublicationService(remote)
    draft = _version(dataset, 2)
    extra = next(file for file in draft.files if file.name == "extra.jsonl")
    os.remove(extra.get_path())

    with pytest.raises(VersionPublicationError, match="extra.jsonl: the file is missing") as error:
        service.publish(dataset, owner, 2)
    assert error.value.code == 400

    for hubfile in list(draft.files):
        DraftFileService().remove_file(dataset, owner, 2, hubfile.id)
    with pytest.raises(VersionPublicationError, match="has no files"):
        service.publish(dataset, owner, 2)
    assert remote.calls == []


@pytest.mark.service
def test_a_previous_version_that_is_not_in_zenodo_cannot_get_a_new_version(publish_setup):
    owner, dataset, remote = publish_setup
    _version(dataset, 1).ds_meta_data.deposition_id = None
    db.session.commit()

    with pytest.raises(VersionPublicationError, match="Version 1 is not in Zenodo") as error:
        VersionPublicationService(remote).publish(dataset, owner, 2)

    assert error.value.code == 409
    assert remote.calls == []


# ---------------------------------------------------------------- failures


@pytest.mark.service
def test_a_failed_upload_keeps_the_draft_and_publishing_again_resumes_it(publish_setup):
    owner, dataset, remote = publish_setup
    remote.fail_on = "upload_file"
    service = VersionPublicationService(remote)

    with pytest.raises(VersionPublicationError, match="still a draft") as error:
        service.publish(dataset, owner, 2)

    assert error.value.code == 502
    draft = _version(dataset, 2)
    assert draft.is_draft()
    assert draft.version_doi is None and draft.ds_meta_data.dataset_doi is None
    remote_draft = draft.ds_meta_data.deposition_id
    assert remote_draft is not None  # remembered, so the retry does not create a second remote draft
    assert dataset.latest_published_version().version_number == 1

    version = service.publish(dataset, owner, 2)

    assert version.is_published()
    assert version.ds_meta_data.deposition_id == remote_draft
    assert [call for call in remote.calls if call[0] == "new_version"] == [("new_version", V1_DEPOSITION)]
    assert remote.remote_files(remote_draft) == ["extra.jsonl", "test.jsonl"]


@pytest.mark.service
def test_a_failed_new_version_changes_nothing(publish_setup):
    owner, dataset, remote = publish_setup
    remote.fail_on = "new_version"

    with pytest.raises(VersionPublicationError) as error:
        VersionPublicationService(remote).publish(dataset, owner, 2)

    assert error.value.code == 502
    draft = _version(dataset, 2)
    assert draft.is_draft()
    assert draft.ds_meta_data.deposition_id is None


@pytest.mark.service
def test_a_version_published_remotely_but_not_locally_is_only_synced(publish_setup):
    """The remote publish worked but the local commit did not: publishing again must not upload anything."""
    owner, dataset, remote = publish_setup
    draft = _version(dataset, 2)
    remote_id = remote.new_version(V1_DEPOSITION)
    remote.publish_deposition(remote_id)
    draft.ds_meta_data.deposition_id = remote_id
    db.session.commit()
    remote.calls.clear()

    version = VersionPublicationService(remote).publish(dataset, owner, 2)

    assert version.is_published()
    assert version.version_doi == f"10.5281/zenodo.{remote_id}"
    assert [call[0] for call in remote.calls] == ["get_deposition"]


# --------------------------------------------------- end to end with Fakenodo


class _ResponseAdapter:
    def __init__(self, response):
        self.status_code = response.status_code
        self.text = response.get_data(as_text=True)
        self._response = response

    def json(self):
        return self._response.get_json()


class _FakenodoRequests:
    """Sends the requests-style calls of ZenodoService to the Fakenodo routes, never to the network."""

    def __init__(self, client):
        self.client = client

    def get(self, url, **kwargs):
        return _ResponseAdapter(self.client.get(urlsplit(url).path))

    def put(self, url, **kwargs):
        return _ResponseAdapter(self.client.put(urlsplit(url).path, json=kwargs.get("json")))

    def delete(self, url, **kwargs):
        return _ResponseAdapter(self.client.delete(urlsplit(url).path))

    def post(self, url, **kwargs):
        path = urlsplit(url).path
        if kwargs.get("files"):
            name, stream, *_ = kwargs["files"]["file"]
            data = {**(kwargs.get("data") or {}), "file": (BytesIO(stream.read()), name)}
            return _ResponseAdapter(self.client.post(path, data=data, content_type="multipart/form-data"))
        return _ResponseAdapter(self.client.post(path, json=kwargs.get("json")))


@pytest.mark.integration
def test_publishing_through_fakenodo_keeps_local_and_remote_in_sync(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    monkeypatch.setenv("ZENODO_API_URL", "http://fakenodo.test/api/deposit/depositions")
    monkeypatch.delenv("ZENODO_ACCESS_TOKEN", raising=False)
    monkeypatch.setitem(test_app.config, "FAKENODO_FILES_PATH", str(tmp_path / "fakenodo-files"))
    monkeypatch.setitem(test_app.extensions, "fakenodo_repository", FakenodoRepository(tmp_path / "fakenodo.json"))
    monkeypatch.setattr("app.features.zenodo.services.requests", _FakenodoRequests(test_app.test_client()))

    with test_app.app_context():
        zenodo = ZenodoService()
        owner = _user()
        # v1 published in Fakenodo, as upload_dataset does.
        dataset = _published_dataset(tmp_path, owner, deposition_id=1)
        v1_path = _version(dataset, 1).files[0].get_path()
        assert zenodo.create_new_deposition(dataset)["id"] == 1
        zenodo.upload_file(1, v1_path, filename="test.jsonl")
        zenodo.publish_deposition(1)
        DraftFileService().add_file(dataset, owner, 2, _jsonl(NEW_CONTENT, "extra.jsonl"))

        version = VersionPublicationService().publish(dataset, owner, 2)

        assert version.is_published()
        assert version.ds_meta_data.deposition_id == 3
        assert version.version_doi == "10.5281/zenodo.3"
        assert dataset.concept_doi == "10.5281/zenodo.2"
        remote_v2 = zenodo.get_deposition(3)
        assert sorted(file["filename"] for file in remote_v2["files"]) == ["extra.jsonl", "test.jsonl"]
        assert remote_v2["metadata"]["version"] == "2.0"
        assert remote_v2["conceptdoi"] == "10.5281/zenodo.2"
        assert [file["filename"] for file in zenodo.get_deposition(1)["files"]] == ["test.jsonl"]
        assert dataset.latest_published_version().version_number == 2


# --------------------------------------------------------------------- HTTP


def _signup(test_client, email="owner@example.com"):
    response = test_client.post(
        "/signup/", data={"email": email, "password": "ownerpass", "name": "Olivia", "surname": "Owner"}
    )
    assert response.status_code in (302, 303)
    with test_client.application.app_context():
        return User.query.filter_by(email=email).first()


@pytest.fixture
def http_setup(test_client, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    remote = FakeRemote()
    monkeypatch.setattr(routes.publication_service, "_remote", remote)
    owner = _signup(test_client)
    with test_client.application.app_context():
        owner = db.session.get(User, owner.id)
        dataset = _published_dataset(tmp_path, owner)
        DraftFileService().add_file(dataset, owner, 2, _jsonl(NEW_CONTENT, "extra.jsonl"))
        dataset_id = dataset.id
    return test_client, dataset_id, remote


@pytest.mark.integration
def test_endpoint_publishes_the_draft(http_setup):
    test_client, dataset_id, _remote = http_setup

    response = test_client.post(f"/dataset/{dataset_id}/versions/2/publish")

    assert response.status_code == 200
    body = response.get_json()
    assert body["version"]["state"] == "published"
    assert body["version"]["version_doi"].startswith("10.5281/zenodo.")


@pytest.mark.integration
def test_endpoint_answers_502_when_zenodo_fails(http_setup):
    test_client, dataset_id, remote = http_setup
    remote.fail_on = "publish_deposition"

    response = test_client.post(f"/dataset/{dataset_id}/versions/2/publish")

    assert response.status_code == 502
    assert "still a draft" in response.get_json()["message"]


@pytest.mark.integration
def test_endpoint_rejects_invalid_transitions(http_setup):
    test_client, dataset_id, _remote = http_setup

    assert test_client.post(f"/dataset/{dataset_id}/versions/1/publish").status_code == 409
    assert test_client.post(f"/dataset/{dataset_id}/versions/9/publish").status_code == 404


@pytest.mark.integration
def test_endpoint_requires_login(test_client):
    response = test_client.post("/dataset/1/versions/2/publish")

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
