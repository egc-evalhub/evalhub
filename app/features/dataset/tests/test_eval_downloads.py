"""Downloads of EvalHub datasets: the dataset ZIP and single JSONL files (#10)."""

import json
import os
import shutil
from io import BytesIO
from zipfile import ZipFile

import pytest
from werkzeug.datastructures import FileStorage

from app import db
from app.features.dataset.models import DataSetType, DataSetVersionState, DSDownloadRecord
from app.features.dataset.services import DataSetService, DraftFileService
from app.features.dataset.tests.test_draft_files import NEW_CONTENT, _dataset_with_draft, _user
from app.features.dataset.tests.test_eval_views import _make_eval_dataset
from app.features.dataset.tests.test_integration import _signup
from app.features.hubfile.models import FileType, Hubfile, HubfileDownloadRecord
from app.features.hubfile.services import HubfileService


def _jsonl(*cases):
    return "".join((case if isinstance(case, str) else json.dumps(case)) + "\n" for case in cases).encode()


def _case(number, **extra):
    return {"id": number, "input": "q", "expected_output": "a", **extra}


MIXED = _jsonl(_case(1, category="geography", difficulty="easy"), _case(2))


def _add_file(dataset, name, content, file_type=FileType.JSONL):
    hubfile = Hubfile(name=name, checksum="x", size=len(content or b""), file_type=file_type, data_set_id=dataset.id)
    db.session.add(hubfile)
    db.session.commit()
    if content is not None:
        directory = HubfileService.storage_dir(dataset.user_id, dataset.id)
        os.makedirs(directory, exist_ok=True)
        with open(os.path.join(directory, name), "wb") as file:
            file.write(content)
    return hubfile


@pytest.fixture
def client_user(test_client, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    return test_client, _signup(test_client)


@pytest.mark.integration
def test_dataset_zip_contains_the_jsonl_files_and_records_the_download(client_user):
    client, user_id = client_user
    with client.application.app_context():
        dataset, _hubfile = _make_eval_dataset(user_id, MIXED, doi="10.1234/eval-zip")
        _add_file(dataset, "more.jsonl", _jsonl(_case(7)))
        dataset_id = dataset.id

    response = client.get(f"/dataset/download/{dataset_id}")

    assert response.status_code == 200
    with ZipFile(BytesIO(response.data)) as archive:
        assert sorted(archive.namelist()) == [f"dataset_{dataset_id}/cases.jsonl", f"dataset_{dataset_id}/more.jsonl"]
        assert archive.read(f"dataset_{dataset_id}/cases.jsonl") == MIXED
    with client.application.app_context():
        assert DSDownloadRecord.query.filter_by(dataset_id=dataset_id).count() == 1


@pytest.mark.integration
def test_single_jsonl_file_can_be_downloaded_and_viewed(client_user):
    client, user_id = client_user
    content = _jsonl(_case(1, category="geografía"))
    with client.application.app_context():
        file_id = _make_eval_dataset(user_id, content)[1].id

    download = client.get(f"/file/download/{file_id}")
    view = client.get(f"/file/view/{file_id}")

    assert download.status_code == 200
    assert download.data == content
    assert "cases.jsonl" in download.headers["Content-Disposition"]
    assert view.get_json() == {"success": True, "content": content.decode()}
    with client.application.app_context():
        assert HubfileDownloadRecord.query.filter_by(file_id=file_id).count() == 1


@pytest.mark.service
def test_zip_of_a_published_major_version_holds_the_files_of_that_version(
    test_app, clean_database, monkeypatch, tmp_path
):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        owner = _user()
        dataset, draft, _folder = _dataset_with_draft(tmp_path, owner)
        dataset.dataset_type = DataSetType.EVAL
        [original] = [file for file in dataset.hubfiles if file.data_set_version_id == draft.id]
        service = DraftFileService()
        service.add_file(dataset, owner, 2, FileStorage(stream=BytesIO(NEW_CONTENT), filename="extra.jsonl"))
        service.remove_file(dataset, owner, 2, original.id)
        draft.state = DataSetVersionState.PUBLISHED
        db.session.commit()
        db.session.expire_all()

        tmp_dir, zip_name = DataSetService().build_download_archive(dataset)

        with ZipFile(os.path.join(tmp_dir, zip_name)) as archive:
            assert archive.namelist() == [f"dataset_{dataset.id}/extra.jsonl"]
            assert archive.read(f"dataset_{dataset.id}/extra.jsonl") == NEW_CONTENT
        shutil.rmtree(tmp_dir, ignore_errors=True)
