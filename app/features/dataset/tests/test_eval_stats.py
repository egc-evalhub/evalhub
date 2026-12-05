"""Statistics of EvalHub datasets (#10)."""

import json
import os

import pytest

from app import db
from app.features.dataset.models import DataSet
from app.features.dataset.services import DataSetService
from app.features.dataset.tests.test_eval_views import _make_eval_dataset
from app.features.dataset.tests.test_integration import _attach_file, _make_dataset, _signup
from app.features.hubfile.models import FileType, Hubfile
from app.features.hubfile.services import HubfileService


def _jsonl(*cases):
    return "".join((case if isinstance(case, str) else json.dumps(case)) + "\n" for case in cases).encode()


def _case(number, **extra):
    return {"id": number, "input": "q", "expected_output": "a", **extra}


MIXED = _jsonl(
    _case(1, category="geography", difficulty="easy"),
    _case(2, category="geography", difficulty="Hard "),
    _case(3, category="history", difficulty="medium"),
    _case(4),
    _case(5, category="  ", difficulty=None),
    _case(6, category=["a", "list"], difficulty=True),
)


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


@pytest.mark.service
def test_stats_count_cases_by_category_and_difficulty(client_user):
    client, user_id = client_user
    with client.application.app_context():
        dataset, _hubfile = _make_eval_dataset(user_id, MIXED)

        stats = DataSetService().get_eval_stats(dataset)

    assert stats["total_cases"] == 6
    assert stats["by_category"] == {"geography": 2, "history": 1, "unspecified": 3}
    assert list(stats["by_category"]) == ["geography", "history", "unspecified"]
    assert stats["by_difficulty"] == {"easy": 1, "medium": 1, "hard": 1, "unspecified": 3}
    assert list(stats["by_difficulty"]) == ["easy", "medium", "hard", "unspecified"]
    assert stats["unavailable_files"] == []


@pytest.mark.service
def test_stats_ignore_lines_that_are_not_json_objects(client_user):
    client, user_id = client_user
    content = b"\xef\xbb\xbf" + _jsonl(_case(1), "", "not json", "[1, 2]", '"text"', "[" * 100_000) + b"\xff\n"
    with client.application.app_context():
        dataset, _hubfile = _make_eval_dataset(user_id, content + json.dumps(_case(2)).encode())

        stats = DataSetService().get_eval_stats(dataset)

    assert stats["total_cases"] == 2


@pytest.mark.service
def test_stats_add_up_every_jsonl_file_and_skip_other_files(client_user):
    client, user_id = client_user
    with client.application.app_context():
        dataset, _hubfile = _make_eval_dataset(user_id, _jsonl(_case(1, category="math")))
        _add_file(dataset, "more.jsonl", _jsonl(_case(2, category="math"), _case(3)))
        _add_file(dataset, "model.uvl", _jsonl(_case(4)), file_type=FileType.UVL)
        _add_file(dataset, "gone.jsonl", None)

        stats = DataSetService().get_eval_stats(dataset)

    assert stats["total_cases"] == 3
    assert stats["by_category"] == {"math": 2, "unspecified": 1}
    assert stats["unavailable_files"] == ["gone.jsonl"]


@pytest.mark.service
def test_stats_follow_a_file_that_changes_on_disk(client_user):
    client, user_id = client_user
    with client.application.app_context():
        dataset, hubfile = _make_eval_dataset(user_id, _jsonl(_case(1)))
        assert DataSetService().get_eval_stats(dataset)["total_cases"] == 1

        with open(HubfileService().get_path_by_hubfile(hubfile), "ab") as file:
            file.write(_jsonl(_case(2)))

        assert DataSetService().get_eval_stats(dataset)["total_cases"] == 2


@pytest.mark.integration
def test_eval_view_shows_the_statistics(client_user):
    client, user_id = client_user
    with client.application.app_context():
        dataset_id = _make_eval_dataset(user_id, MIXED)[0].id

    body = client.get(f"/dataset/unsynchronized/{dataset_id}/").get_data(as_text=True)

    assert "Evaluation statistics" in body
    assert 'id="eval_total_cases">6<' in body
    for text in ("By category", "By difficulty", "geography", "medium", "unspecified"):
        assert text in body


@pytest.mark.integration
def test_eval_view_warns_about_files_left_out_of_the_statistics(client_user):
    client, user_id = client_user
    with client.application.app_context():
        dataset_id = _make_eval_dataset(user_id, None)[0].id

    body = client.get(f"/dataset/unsynchronized/{dataset_id}/").get_data(as_text=True)

    assert "Not counted (file unavailable): cases.jsonl" in body


@pytest.mark.integration
def test_uvl_view_and_dict_have_no_statistics(client_user):
    client, user_id = client_user
    with client.application.app_context():
        dataset = _make_dataset(user_id)
        _attach_file(dataset)
        dataset_id = dataset.id

    body = client.get(f"/dataset/unsynchronized/{dataset_id}/").get_data(as_text=True)

    assert "Evaluation statistics" not in body
    with client.application.test_request_context():
        assert db.session.get(DataSet, dataset_id).to_dict()["eval_stats"] is None


@pytest.mark.integration
def test_to_dict_adds_the_statistics_of_an_eval_dataset(client_user):
    client, user_id = client_user
    with client.application.app_context():
        dataset_id = _make_eval_dataset(user_id, MIXED)[0].id

    with client.application.test_request_context():
        data = db.session.get(DataSet, dataset_id).to_dict()

    assert data["eval_stats"]["total_cases"] == 6
    assert data["eval_meta_data"]["task_type"] == "multiple_choice"
