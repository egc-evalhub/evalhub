"""Files of a major-version draft (#21): add, replace and remove without touching published versions."""

import hashlib
import os
from io import BytesIO
from zipfile import ZipFile

import pytest
from werkzeug.datastructures import FileStorage

from app import db
from app.features.auth.models import User
from app.features.dataset.models import DataSet, DataSetVersion, DataSetVersionState, DSMetaData, PublicationType
from app.features.dataset.services import DataSetService, DataSetVersionService, DraftFileError, DraftFileService
from app.features.hubfile.models import DataSplit, Hubfile, HubfileViewRecord

V1_CONTENT = b'{"id": 1, "input": "2+2", "expected_output": "4"}\n'
NEW_CONTENT = b'{"id": 2, "input": "3+3", "expected_output": "6", "difficulty": "easy"}\n'


def _jsonl(content, name="test.jsonl"):
    return FileStorage(stream=BytesIO(content), filename=name)


def _user(email="owner@example.com"):
    user = User(email=email, password="ownerpass")
    db.session.add(user)
    db.session.flush()
    return user


def _dataset_with_draft(root, owner):
    """Published v1 with test.jsonl on disk, plus the draft v2 that #20 creates from it."""
    meta = DSMetaData(
        title="Dataset", description="Description", publication_type=PublicationType.OTHER, dataset_doi="10.1234/d"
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
    draft = DataSetVersionService().create_draft(dataset, owner, base_version_number=1)
    return dataset, draft, folder


def _files(version):
    return Hubfile.query.filter_by(data_set_version_id=version.id).order_by(Hubfile.id).all()


def _v1(dataset):
    return DataSetVersion.query.filter_by(data_set_id=dataset.id, version_number=1).one()


def _read(path):
    with open(path, "rb") as file:
        return file.read()


@pytest.fixture
def draft_setup(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        owner = _user()
        dataset, draft, folder = _dataset_with_draft(tmp_path, owner)
        yield owner, dataset, draft, folder


# ------------------------------------------------------------------ add


@pytest.mark.service
def test_add_stores_the_file_in_the_draft_folder_with_checksum_and_size(draft_setup):
    owner, dataset, draft, folder = draft_setup

    hubfile = DraftFileService().add_file(dataset, owner, 2, _jsonl(NEW_CONTENT, "extra.jsonl"), split="train")

    assert hubfile.get_path() == os.path.join(folder, "v2", "extra.jsonl")
    assert _read(hubfile.get_path()) == NEW_CONTENT
    assert hubfile.checksum == hashlib.md5(NEW_CONTENT).hexdigest()
    assert hubfile.size == len(NEW_CONTENT)
    assert (hubfile.stored_version, hubfile.data_set_version_id) == (2, draft.id)
    assert hubfile.eval_meta_data.split == DataSplit.TRAIN
    assert hubfile.eval_meta_data.record_count == 1
    assert hubfile.eval_meta_data.get_detected_fields() == ["difficulty", "expected_output", "id", "input"]
    assert [f.name for f in _files(draft)] == ["test.jsonl", "extra.jsonl"]
    assert [f.name for f in _files(_v1(dataset))] == ["test.jsonl"]


@pytest.mark.service
def test_add_refuses_a_name_already_in_the_draft(draft_setup):
    owner, dataset, _draft, _folder = draft_setup

    with pytest.raises(DraftFileError, match="Replace it instead") as error:
        DraftFileService().add_file(dataset, owner, 2, _jsonl(NEW_CONTENT, "test.jsonl"))

    assert error.value.code == 409


@pytest.mark.service
def test_add_validates_jsonl_against_the_other_files_of_the_draft(draft_setup):
    owner, dataset, draft, folder = draft_setup

    with pytest.raises(DraftFileError, match="duplicate id 1") as error:
        DraftFileService().add_file(dataset, owner, 2, _jsonl(V1_CONTENT, "copy.jsonl"))

    assert error.value.code == 400
    assert len(_files(draft)) == 1
    assert not os.path.exists(os.path.join(folder, "v2"))


@pytest.mark.service
def test_add_rejects_empty_and_unsupported_files(draft_setup):
    owner, dataset, _draft, _folder = draft_setup
    service = DraftFileService()

    with pytest.raises(DraftFileError, match="empty"):
        service.add_file(dataset, owner, 2, _jsonl(b"", "empty.jsonl"))
    with pytest.raises(DraftFileError, match=".uvl or .jsonl"):
        service.add_file(dataset, owner, 2, _jsonl(b"data", "notes.txt"))
    with pytest.raises(DraftFileError, match="split must be"):
        service.add_file(dataset, owner, 2, _jsonl(NEW_CONTENT, "extra.jsonl"), split="dev")


@pytest.mark.service
def test_a_failed_save_leaves_no_temporary_file(draft_setup, monkeypatch):
    owner, dataset, draft, folder = draft_setup

    def broken_commit():
        raise RuntimeError("database is down")

    monkeypatch.setattr(db.session, "commit", broken_commit)
    with pytest.raises(RuntimeError):
        DraftFileService().add_file(dataset, owner, 2, _jsonl(NEW_CONTENT, "extra.jsonl"))
    monkeypatch.undo()

    assert os.listdir(os.path.join(folder, "v2")) == []
    assert len(_files(draft)) == 1


# --------------------------------------------------------------- replace


@pytest.mark.service
def test_replacing_a_copied_file_keeps_the_published_one_intact(draft_setup):
    owner, dataset, draft, folder = draft_setup
    [copy] = _files(draft)

    hubfile = DraftFileService().replace_file(dataset, owner, 2, copy.id, _jsonl(NEW_CONTENT, "any-name.jsonl"))

    assert hubfile.name == "test.jsonl"
    assert hubfile.get_path() == os.path.join(folder, "v2", "test.jsonl")
    assert _read(hubfile.get_path()) == NEW_CONTENT
    assert hubfile.checksum == hashlib.md5(NEW_CONTENT).hexdigest()
    [original] = _files(_v1(dataset))
    assert original.stored_version is None
    assert original.checksum == hashlib.md5(V1_CONTENT).hexdigest()
    assert _read(original.get_path()) == V1_CONTENT


@pytest.mark.service
def test_replacing_a_draft_file_again_overwrites_it(draft_setup):
    owner, dataset, draft, folder = draft_setup
    [copy] = _files(draft)
    service = DraftFileService()
    service.replace_file(dataset, owner, 2, copy.id, _jsonl(NEW_CONTENT))

    third = b'{"id": "a", "input": "x", "expected_output": "y"}\n{"id": "b", "input": "x", "expected_output": "y"}\n'
    hubfile = service.replace_file(dataset, owner, 2, copy.id, _jsonl(third))

    assert os.listdir(os.path.join(folder, "v2")) == ["test.jsonl"]
    assert _read(hubfile.get_path()) == third
    assert hubfile.eval_meta_data.record_count == 2


@pytest.mark.service
def test_replace_needs_the_same_file_type(draft_setup):
    owner, dataset, draft, _folder = draft_setup
    [copy] = _files(draft)

    with pytest.raises(DraftFileError, match="only be replaced by a .jsonl file") as error:
        DraftFileService().replace_file(dataset, owner, 2, copy.id, _jsonl(b"features\n", "model.uvl"))

    assert error.value.code == 400


# ---------------------------------------------------------------- remove


@pytest.mark.service
def test_removing_a_copied_file_keeps_the_published_one(draft_setup):
    owner, dataset, draft, folder = draft_setup
    [copy] = _files(draft)
    db.session.add(HubfileViewRecord(file_id=copy.id, view_cookie="cookie"))
    db.session.commit()

    DraftFileService().remove_file(dataset, owner, 2, copy.id)

    assert _files(draft) == []
    assert [f.name for f in _files(_v1(dataset))] == ["test.jsonl"]
    assert _read(os.path.join(folder, "test.jsonl")) == V1_CONTENT


@pytest.mark.service
def test_removing_a_file_added_to_the_draft_deletes_it_from_disk(draft_setup):
    owner, dataset, draft, folder = draft_setup
    service = DraftFileService()
    hubfile = service.add_file(dataset, owner, 2, _jsonl(NEW_CONTENT, "extra.jsonl"))
    path = hubfile.get_path()

    service.remove_file(dataset, owner, 2, hubfile.id)

    assert not os.path.exists(path)
    assert [f.name for f in _files(draft)] == ["test.jsonl"]


# ----------------------------------------------------------------- rules


@pytest.mark.service
def test_published_versions_reject_file_changes(draft_setup):
    owner, dataset, draft, _folder = draft_setup
    [original] = _files(_v1(dataset))
    service = DraftFileService()

    with pytest.raises(DraftFileError, match="published") as error:
        service.add_file(dataset, owner, 1, _jsonl(NEW_CONTENT, "extra.jsonl"))
    assert error.value.code == 409
    with pytest.raises(DraftFileError, match="published"):
        service.replace_file(dataset, owner, 1, original.id, _jsonl(NEW_CONTENT))
    with pytest.raises(DraftFileError, match="published"):
        service.remove_file(dataset, owner, 1, original.id)

    draft.state = DataSetVersionState.PUBLISHED
    db.session.commit()
    with pytest.raises(DraftFileError, match="published"):
        service.add_file(dataset, owner, 2, _jsonl(NEW_CONTENT, "extra.jsonl"))


@pytest.mark.service
def test_only_the_owner_can_change_draft_files(draft_setup):
    _owner, dataset, _draft, _folder = draft_setup
    stranger = _user("stranger@example.com")

    with pytest.raises(DraftFileError) as error:
        DraftFileService().add_file(dataset, stranger, 2, _jsonl(NEW_CONTENT, "extra.jsonl"))

    assert error.value.code == 403


@pytest.mark.service
def test_unknown_versions_and_files_are_not_found(draft_setup):
    owner, dataset, _draft, _folder = draft_setup
    [original] = _files(_v1(dataset))
    service = DraftFileService()

    with pytest.raises(DraftFileError) as error:
        service.add_file(dataset, owner, 7, _jsonl(NEW_CONTENT, "extra.jsonl"))
    assert error.value.code == 404
    with pytest.raises(DraftFileError) as error:
        service.remove_file(dataset, owner, 2, original.id)  # file of v1, not of the draft
    assert error.value.code == 404


@pytest.mark.service
def test_next_draft_points_to_the_folder_of_the_version_that_stored_the_file(draft_setup):
    owner, dataset, draft, folder = draft_setup
    DraftFileService().add_file(dataset, owner, 2, _jsonl(NEW_CONTENT, "extra.jsonl"))
    draft.state = DataSetVersionState.PUBLISHED
    db.session.commit()

    v3 = DataSetVersionService().create_draft(dataset, owner, base_version_number=2)

    paths = {f.name: f.get_path() for f in _files(v3)}
    assert paths == {
        "test.jsonl": os.path.join(folder, "test.jsonl"),
        "extra.jsonl": os.path.join(folder, "v2", "extra.jsonl"),
    }


@pytest.mark.service
def test_dataset_zip_leaves_out_the_draft_folder(draft_setup):
    owner, dataset, _draft, _folder = draft_setup
    DraftFileService().add_file(dataset, owner, 2, _jsonl(NEW_CONTENT, "extra.jsonl"))

    tmp_dir, zip_name = DataSetService().build_download_archive(dataset)

    with ZipFile(os.path.join(tmp_dir, zip_name)) as archive:
        assert archive.namelist() == [f"dataset_{dataset.id}/test.jsonl"]


# --------------------------------------------------------------------- HTTP


@pytest.fixture
def http_setup(test_client, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    response = test_client.post(
        "/signup/", data={"email": "owner@example.com", "password": "ownerpass", "name": "Olivia", "surname": "Owner"}
    )
    assert response.status_code in (302, 303)
    with test_client.application.app_context():
        owner = User.query.filter_by(email="owner@example.com").first()
        dataset, draft, _folder = _dataset_with_draft(tmp_path, owner)
        [copy] = _files(draft)
        ids = dataset.id, copy.id
    return test_client, *ids


@pytest.mark.integration
def test_endpoints_add_replace_and_remove_draft_files(http_setup):
    client, dataset_id, copy_id = http_setup
    base = f"/dataset/{dataset_id}/versions/2/files"

    added = client.post(base, data={"file": (BytesIO(NEW_CONTENT), "extra.jsonl"), "split": "validation"})
    assert added.status_code == 201
    assert added.get_json()["file"]["eval_meta_data"]["split"] == "validation"

    duplicated = client.post(f"{base}/{copy_id}/replace", data={"file": (BytesIO(NEW_CONTENT), "test.jsonl")})
    assert duplicated.status_code == 400  # id 2 is already in extra.jsonl

    replaced = client.post(f"{base}/{copy_id}/replace", data={"file": (BytesIO(V1_CONTENT), "test.jsonl")})
    assert replaced.status_code == 200
    assert replaced.get_json()["file"]["checksum"] == hashlib.md5(V1_CONTENT).hexdigest()

    removed = client.delete(f"{base}/{added.get_json()['file']['id']}")
    assert removed.status_code == 200


@pytest.mark.integration
def test_endpoint_reports_validation_errors(http_setup):
    client, dataset_id, _copy_id = http_setup

    response = client.post(
        f"/dataset/{dataset_id}/versions/2/files", data={"file": (BytesIO(b"not json\n"), "bad.jsonl")}
    )

    assert response.status_code == 400
    assert response.get_json()["errors"] == ["bad.jsonl: line 1: invalid JSON (Expecting value)"]


@pytest.mark.integration
def test_endpoint_needs_a_file(http_setup):
    client, dataset_id, _copy_id = http_setup

    response = client.post(f"/dataset/{dataset_id}/versions/2/files", data={})

    assert response.status_code == 400


@pytest.mark.integration
def test_endpoint_refuses_changes_to_published_versions(http_setup):
    client, dataset_id, _copy_id = http_setup

    response = client.post(f"/dataset/{dataset_id}/versions/1/files", data={"file": (BytesIO(NEW_CONTENT), "x.jsonl")})

    assert response.status_code == 409


@pytest.mark.integration
def test_endpoints_require_login(test_client):
    response = test_client.delete("/dataset/1/versions/2/files/1")

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
