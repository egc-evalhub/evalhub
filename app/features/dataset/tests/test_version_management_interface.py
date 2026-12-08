"""Owner-facing controls for the major-version workflow (#20, #21 and #22)."""

import pytest

from app import db
from app.features.auth.models import User
from app.features.dataset.tests.test_version_drafts import DOI, _published_dataset, _signup


@pytest.fixture
def owner_dataset(test_client):
    owner = _signup(test_client)
    with test_client.application.app_context():
        dataset = _published_dataset(db.session.get(User, owner.id))
        [file] = dataset.current_version().files
        return dataset.id, file.id


@pytest.mark.integration
def test_owner_can_start_a_new_major_version_from_the_latest_page(test_client, owner_dataset):
    dataset_id, _file_id = owner_dataset

    response = test_client.get(f"/doi/{DOI}/")
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'id="create_version_button"' in body
    assert 'id="create_version_form"' in body
    assert f'data-dataset-id="{dataset_id}"' in body
    assert 'data-base-version="1"' in body
    assert "Create new major version" in body


@pytest.mark.integration
def test_existing_draft_is_linked_and_has_file_management_controls(test_client, owner_dataset):
    dataset_id, _original_file_id = owner_dataset
    created = test_client.post(
        f"/dataset/{dataset_id}/versions/draft",
        json={"base_version": 1, "changelog": "More evaluation cases"},
    )
    assert created.status_code == 201
    draft_file_id = test_client.get(f"/dataset/{dataset_id}/versions/2").get_json()["version"]["files"][0]["id"]

    published_page = test_client.get(f"/doi/{DOI}/").get_data(as_text=True)
    assert 'id="continue_version_draft"' in published_page
    assert f"/dataset/{dataset_id}/versions/2/view" in published_page
    assert 'id="create_version_button"' not in published_page

    draft = test_client.get(f"/dataset/{dataset_id}/versions/2/view")
    body = draft.get_data(as_text=True)

    assert draft.status_code == 200
    assert 'id="draft_version_badge"' in body
    assert 'id="version_manager"' in body
    assert 'id="publish_version_button"' in body
    assert 'id="add_version_file_form"' in body
    assert "Manage version 2 draft" in body
    assert "More evaluation cases" in body
    assert "data-version-file-replace" in body
    assert "data-version-file-remove" in body
    assert f'data-managed-file="{draft_file_id}"' in body


@pytest.mark.integration
def test_version_management_controls_are_hidden_from_visitors(test_client, owner_dataset):
    test_client.get("/logout")

    body = test_client.get(f"/doi/{DOI}/").get_data(as_text=True)

    assert 'id="create_version_button"' not in body
    assert 'id="create_version_form"' not in body
    assert 'id="version_manager"' not in body
