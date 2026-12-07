"""Complete user workflow for dataset version history (#30)."""

import os
from urllib.parse import urlsplit

import pytest

from app.features.dataset.models import DataSet
from app.features.dataset.repositories import DOIMappingRepository
from app.features.dataset.tests import test_versioning_workflow as workflow_tests

pytestmark = pytest.mark.integration
workflow = workflow_tests.workflow


def test_complete_eval_version_history_workflow(workflow):
    client, fakenodo, _root = workflow
    dataset_id = workflow_tests._upload_eval_dataset(client)

    single_history = client.get(f"/dataset/{dataset_id}/versions").get_data(as_text=True)
    single_detail = client.get(f"/dataset/{dataset_id}/versions/1/view").get_data(as_text=True)
    assert 'id="version-1"' in single_history and 'id="version-2"' not in single_history
    assert single_history.count("Latest version") == 1
    assert 'id="outdated_version_warning"' not in single_detail
    assert 'id="previous_version_link"' not in single_detail
    assert 'id="next_version_link"' not in single_detail

    workflow_tests._publish_v2(client, dataset_id)

    history = client.get(f"/dataset/{dataset_id}/versions").get_data(as_text=True)
    assert history.index('id="version-2"') < history.index('id="version-1"')
    assert history.count("Latest version") == 1

    old_page = client.get(f"/dataset/{dataset_id}/versions/1/view").get_data(as_text=True)
    latest_page = client.get(f"/dataset/{dataset_id}/versions/2/view").get_data(as_text=True)
    assert 'id="outdated_version_warning"' in old_page
    assert f'href="/dataset/{dataset_id}/versions/2/view"' in old_page
    assert 'id="next_version_link"' in old_page and 'id="previous_version_link"' not in old_page
    assert 'id="previous_version_link"' in latest_page and 'id="next_version_link"' not in latest_page

    exact = client.get(f"/doi/{workflow_tests.V1_DOI}/")
    concept = client.get(f"/doi/{workflow_tests.CONCEPT_DOI}/", follow_redirects=True)
    assert exact.status_code == 200 and "Version 1" in exact.get_data(as_text=True)
    assert concept.request.path == f"/doi/{workflow_tests.V2_DOI}/"
    assert "Version 2" in concept.get_data(as_text=True)

    v1_file = workflow_tests._version_json(client, dataset_id, 1)["files"][0]
    assert client.get(v1_file["url"].replace("http://localhost", "")).data == workflow_tests.CASES_V1
    assert workflow_tests._zip(client, f"/dataset/{dataset_id}/versions/1/download") == {
        "cases.jsonl": workflow_tests.CASES_V1
    }
    assert client.get(f"/dataset/{dataset_id}/versions/99/view").status_code == 404
    assert client.get(f"/dataset/{dataset_id}/versions/99/download").status_code == 404

    with client.application.app_context():
        DOIMappingRepository().create(dataset_doi_old="10.1234/legacy-history", dataset_doi_new=workflow_tests.V1_DOI)
    legacy = client.get("/doi/10.1234/legacy-history/", follow_redirects=True)
    assert legacy.status_code == 200 and "Version 1" in legacy.get_data(as_text=True)

    assert fakenodo.urls
    assert {urlsplit(url).hostname for url in fakenodo.urls} == {"fakenodo.test"}


def test_complete_uvl_version_history_workflow(workflow):
    client, _fakenodo, _root = workflow
    with open(os.path.join(workflow_tests.UVL_EXAMPLES, "file1.uvl"), "rb") as file:
        model_v1 = file.read()
    with open(os.path.join(workflow_tests.UVL_EXAMPLES, "file2.uvl"), "rb") as file:
        model_v2 = file.read()

    workflow_tests._upload_temp(client, "model.uvl", model_v1)
    response = client.post(
        "/dataset/upload",
        data={
            "title": "Versioned product line",
            "desc": "UVL history workflow",
            "publication_type": "none",
            "feature_models-0-uvl_filename": "model.uvl",
            "feature_models-0-title": "Model",
            "feature_models-0-desc": "A feature model",
            "feature_models-0-publication_type": "none",
        },
    )
    assert response.status_code == 200 and response.get_json()["status"] == "ok"
    with client.application.app_context():
        dataset_id = DataSet.query.one().id

    assert workflow_tests._create_draft(client, dataset_id, 1, "Add a second model").status_code == 201
    assert workflow_tests._add_file(client, dataset_id, 2, "second.uvl", model_v2).status_code == 201
    assert workflow_tests._publish(client, dataset_id, 2).status_code == 200

    history = client.get(f"/dataset/{dataset_id}/versions").get_data(as_text=True)
    old_page = client.get(f"/dataset/{dataset_id}/versions/1/view").get_data(as_text=True)
    latest_page = client.get(f"/dataset/{dataset_id}/versions/2/view").get_data(as_text=True)
    assert 'id="version-1"' in history and 'id="version-2"' in history
    assert "model.uvl" in old_page and "second.uvl" not in old_page
    assert "model.uvl" in latest_page and "second.uvl" in latest_page
    assert workflow_tests._zip(client, f"/dataset/{dataset_id}/versions/1/download") == {"model.uvl": model_v1}
    assert workflow_tests._zip(client, f"/dataset/{dataset_id}/versions/2/download") == {
        "model.uvl": model_v1,
        "second.uvl": model_v2,
    }
