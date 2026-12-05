"""EvalHub upload form: validation, creation of the dataset with its evaluation metadata and upload page (#9)."""

import io
import json
import os

import pytest

from app.features.dataset.forms import DataSetForm
from app.features.dataset.models import DataSet, DataSetType, DSMetaData, EvalTaskType
from app.features.dataset.tests.test_integration import _signup
from app.features.hubfile.models import DataSplit, FileType
from app.features.zenodo.services import ZenodoService


def _case(identifier, **extra):
    return {"id": identifier, "input": f"Question {identifier}", "expected_output": "Answer", **extra}


def _jsonl(*cases):
    return "".join(json.dumps(case) + "\n" for case in cases).encode()


def _eval_data(**overrides):
    data = {
        "title": "Capitals benchmark",
        "desc": "Questions about capitals",
        "publication_type": "none",
        "dataset_type": "eval",
        "task_type": "question_answering",
        "languages": " en ,es,",
        "evaluation_metrics": "exact_match, f1",
        "categories": "geography",
        "jsonl_files-0-jsonl_filename": "cases.jsonl",
        "jsonl_files-0-split": "validation",
    }
    data.update(overrides)
    return {key: value for key, value in data.items() if value is not None}


def _validate(test_app, data):
    with test_app.test_request_context("/dataset/upload", method="POST", data=data):
        form = DataSetForm()
        return form.validate(), form.errors


# ------------------------------------------------------------------ form


@pytest.mark.unit
def test_eval_form_is_valid_without_any_uvl_model(test_app):
    valid, errors = _validate(test_app, _eval_data())

    assert valid, errors


@pytest.mark.unit
@pytest.mark.parametrize("field", ["task_type", "languages"])
def test_eval_form_requires_task_and_language(test_app, field):
    valid, errors = _validate(test_app, _eval_data(**{field: ""}))

    assert not valid
    assert field in errors


@pytest.mark.unit
def test_eval_form_rejects_an_unknown_task(test_app):
    valid, errors = _validate(test_app, _eval_data(task_type="dancing"))

    assert not valid
    assert "task_type" in errors


@pytest.mark.unit
def test_eval_form_rejects_a_language_list_of_only_commas(test_app):
    valid, errors = _validate(test_app, _eval_data(languages=" , "))

    assert not valid
    assert "languages" in errors


@pytest.mark.unit
@pytest.mark.parametrize("field, length", [("languages", 121), ("evaluation_metrics", 256), ("categories", 256)])
def test_eval_form_limits_the_metadata_to_the_column_size(test_app, field, length):
    valid, errors = _validate(test_app, _eval_data(**{field: "x" * length}))

    assert not valid
    assert field in errors


@pytest.mark.unit
def test_eval_form_requires_at_least_one_jsonl_file(test_app):
    valid, errors = _validate(test_app, _eval_data(**{"jsonl_files-0-jsonl_filename": None}))

    assert not valid
    assert "jsonl_files" in errors


@pytest.mark.unit
@pytest.mark.parametrize("filename", ["model.uvl", "../cases.jsonl", "/etc/cases.jsonl"])
def test_eval_form_only_takes_plain_jsonl_filenames(test_app, filename):
    valid, errors = _validate(test_app, _eval_data(**{"jsonl_files-0-jsonl_filename": filename}))

    assert not valid
    assert "jsonl_files" in errors


@pytest.mark.unit
def test_eval_form_rejects_the_same_file_twice(test_app):
    valid, errors = _validate(test_app, _eval_data(**{"jsonl_files-1-jsonl_filename": "cases.jsonl"}))

    assert not valid
    assert "jsonl_files" in errors


@pytest.mark.unit
def test_uvl_form_stays_the_default_and_needs_no_eval_field(test_app):
    data = {"title": "T", "desc": "D", "publication_type": "none", "feature_models-0-uvl_filename": "model.uvl"}

    valid, errors = _validate(test_app, data)

    assert valid, errors


@pytest.mark.unit
def test_uvl_form_still_requires_a_model(test_app):
    valid, errors = _validate(test_app, {"title": "T", "desc": "D", "publication_type": "none"})

    assert not valid
    assert "feature_models" in errors
    assert "task_type" not in errors


# ------------------------------------------------------------------ upload


@pytest.fixture
def uploader(test_client, monkeypatch, tmp_path):
    """A logged in user with an isolated storage folder and no remote deposition service."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    monkeypatch.setattr(ZenodoService, "create_new_deposition", lambda self, dataset: {})
    user_id = _signup(test_client)
    return test_client, user_id, tmp_path


def _upload_temp(client, name, content):
    response = client.post(
        "/dataset/file/upload", data={"file": (io.BytesIO(content), name)}, content_type="multipart/form-data"
    )
    assert response.status_code == 200
    return response.get_json()["filename"]


def test_upload_creates_an_eval_dataset_with_its_metadata(uploader):
    client, user_id, root = uploader
    _upload_temp(client, "cases.jsonl", _jsonl(_case(1, difficulty="easy"), _case(2)))

    response = client.post("/dataset/upload", data=_eval_data())

    assert response.status_code == 200, response.get_json()
    with client.application.app_context():
        dataset = DataSet.query.one()
        assert dataset.dataset_type == DataSetType.EVAL
        assert dataset.feature_models == []

        meta = dataset.eval_meta_data
        assert meta.task_type == EvalTaskType.QUESTION_ANSWERING
        assert meta.languages == "en, es"
        assert meta.evaluation_metrics == "exact_match, f1"
        assert meta.categories == "geography"

        (hubfile,) = dataset.files()
        assert hubfile.file_type == FileType.JSONL
        assert hubfile.feature_model_id is None
        assert hubfile.size > 0
        assert hubfile.eval_meta_data.split == DataSplit.VALIDATION
        assert hubfile.eval_meta_data.record_count == 2
        assert hubfile.eval_meta_data.get_detected_fields() == ["difficulty", "expected_output", "id", "input"]
        assert os.path.isfile(root / "uploads" / f"user_{user_id}" / f"dataset_{dataset.id}" / "cases.jsonl")


def test_upload_stores_empty_optional_eval_metadata_as_null(uploader):
    client, _user_id, _root = uploader
    _upload_temp(client, "cases.jsonl", _jsonl(_case(1)))

    response = client.post("/dataset/upload", data=_eval_data(evaluation_metrics="", categories=None))

    assert response.status_code == 200, response.get_json()
    with client.application.app_context():
        meta = DataSet.query.one().eval_meta_data
        assert meta.evaluation_metrics is None
        assert meta.categories is None


def test_upload_rejects_ids_repeated_across_files_and_saves_nothing(uploader):
    client, _user_id, _root = uploader
    _upload_temp(client, "cases.jsonl", _jsonl(_case(1)))
    _upload_temp(client, "more.jsonl", _jsonl(_case(1)))

    response = client.post("/dataset/upload", data=_eval_data(**{"jsonl_files-1-jsonl_filename": "more.jsonl"}))

    assert response.status_code == 400
    assert "duplicate id" in response.get_json()["message"]
    with client.application.app_context():
        assert DataSet.query.count() == 0
        assert DSMetaData.query.count() == 0


def test_upload_rejects_a_file_that_was_never_uploaded_and_saves_nothing(uploader):
    client, _user_id, _root = uploader

    response = client.post("/dataset/upload", data=_eval_data())

    assert response.status_code == 400
    assert response.get_json()["message"] == "cases.jsonl: the file was not uploaded"
    with client.application.app_context():
        assert DataSet.query.count() == 0
        assert DSMetaData.query.count() == 0


def test_upload_page_offers_the_eval_fields(uploader):
    client, _user_id, _root = uploader

    body = client.get("/dataset/upload").get_data(as_text=True)

    for name in ("dataset_type", "task_type", "languages", "evaluation_metrics", "categories"):
        assert f'name="{name}"' in body
    assert "Question Answering" in body
    assert ".jsonl" in body
