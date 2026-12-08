"""Dataset view of an EvalHub dataset: metadata, preview of the first cases and unchanged UVL view (#9)."""

import json
import os

import pytest

from app.features.dataset.models import DataSet, DataSetType, EvalMetaData, EvalTaskType
from app.features.dataset.tests.test_integration import _attach_file, _make_dataset, _signup
from app.features.hubfile.models import DataSplit, EvalFileMetaData, FileType, Hubfile
from app.features.hubfile.services import PREVIEW_MAX_LINE_BYTES, HubfileService

pytestmark = pytest.mark.integration


def _lines(count):
    cases = [{"id": n, "input": f"Question number {n}", "expected_output": f"Answer {n}"} for n in range(1, count + 1)]
    return "".join(json.dumps(case) + "\n" for case in cases).encode()


def _make_eval_dataset(user_id, content, doi=None):
    """An eval dataset with one JSONL file. ``content=None`` leaves the file out of the disk."""
    dataset = _make_dataset(user_id, title="Capitals benchmark", doi=doi)
    session = DataSet.query.session
    dataset.dataset_type = DataSetType.EVAL
    dataset.eval_meta_data = EvalMetaData(
        task_type=EvalTaskType.MULTIPLE_CHOICE,
        languages="en, es",
        evaluation_metrics="exact_match",
        categories="geography, history",
    )
    hubfile = Hubfile(
        name="cases.jsonl", checksum="x", size=len(content or b""), file_type=FileType.JSONL, data_set_id=dataset.id
    )
    hubfile.eval_meta_data = EvalFileMetaData(split=DataSplit.TEST, record_count=8)
    session.add(hubfile)
    session.commit()
    if content is not None:
        directory = HubfileService.storage_dir(user_id, dataset.id)
        os.makedirs(directory, exist_ok=True)
        with open(os.path.join(directory, hubfile.name), "wb") as file:
            file.write(content)
    return dataset, hubfile


@pytest.fixture
def viewer(test_client, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    return test_client, _signup(test_client)


def test_eval_view_shows_metadata_and_only_the_first_cases(viewer):
    client, user_id = viewer
    with client.application.app_context():
        dataset_id = _make_eval_dataset(user_id, _lines(8))[0].id

    response = client.get(f"/dataset/unsynchronized/{dataset_id}/")
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    for text in ("Evaluation metadata", "Multiple Choice", "exact_match", "geography", "history", "cases.jsonl"):
        assert text in body
    assert "Question number 1" in body
    assert "Answer 5" in body
    assert "Question number 6" not in body
    assert "UVL models" not in body


def test_published_eval_dataset_shows_the_preview_on_its_doi_page(viewer):
    client, user_id = viewer
    with client.application.app_context():
        _make_eval_dataset(user_id, _lines(1), doi="10.1234/eval")

    body = client.get("/doi/10.1234/eval/").get_data(as_text=True)

    assert "Question number 1" in body


def test_eval_view_escapes_the_content_of_the_cases(viewer):
    client, user_id = viewer
    case = {"id": 1, "input": "<script>alert(1)</script>", "expected_output": "a", "choices": ["<b>x</b>"]}
    with client.application.app_context():
        dataset_id = _make_eval_dataset(user_id, json.dumps(case).encode())[0].id

    body = client.get(f"/dataset/unsynchronized/{dataset_id}/").get_data(as_text=True)

    assert "<script>alert(1)</script>" not in body
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in body
    assert "<b>x</b>" not in body


def test_eval_view_survives_a_missing_file(viewer):
    client, user_id = viewer
    with client.application.app_context():
        dataset_id = _make_eval_dataset(user_id, None)[0].id

    response = client.get(f"/dataset/unsynchronized/{dataset_id}/")

    assert response.status_code == 200
    assert "No preview available" in response.get_data(as_text=True)


def test_uvl_view_is_unchanged(viewer):
    client, user_id = viewer
    with client.application.app_context():
        dataset = _make_dataset(user_id)
        _attach_file(dataset)
        dataset_id = dataset.id

    body = client.get(f"/dataset/unsynchronized/{dataset_id}/").get_data(as_text=True)

    assert "UVL models" in body
    assert "file1.uvl" in body
    assert "Syntax check" in body
    assert "Evaluation metadata" not in body


def test_preview_never_reads_past_the_requested_lines(viewer):
    client, user_id = viewer
    with client.application.app_context():
        _dataset, hubfile = _make_eval_dataset(user_id, _lines(2) + b"\xff not utf-8, not json\n")

        cases = HubfileService().preview_jsonl(hubfile, limit=2)

    assert [case["id"] for case in cases] == [1, 2]


def test_preview_stops_at_a_line_too_long_to_show(viewer):
    client, user_id = viewer
    huge = json.dumps({"id": 2, "input": "x" * PREVIEW_MAX_LINE_BYTES, "expected_output": "a"}).encode() + b"\n"
    with client.application.app_context():
        _dataset, hubfile = _make_eval_dataset(user_id, _lines(1) + huge + _lines(1))

        cases = HubfileService().preview_jsonl(hubfile)

    assert [case["id"] for case in cases] == [1]
