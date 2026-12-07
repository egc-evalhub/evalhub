"""Navigation among published dataset versions (#28)."""

import pytest

from app import db
from app.features.dataset.tests.test_version_history_service import _versioned_dataset
from app.features.profile.models import UserProfile


@pytest.fixture
def navigation_dataset_id(test_app, clean_database):
    with test_app.app_context():
        dataset = _versioned_dataset()
        db.session.add(UserProfile(user_id=dataset.user_id, name="Navigation", surname="Owner"))
        db.session.commit()
        return dataset.id


@pytest.mark.integration
def test_history_entries_open_their_exact_version(test_client, navigation_dataset_id):
    body = test_client.get(f"/dataset/{navigation_dataset_id}/versions").get_data(as_text=True)

    assert f'href="/dataset/{navigation_dataset_id}/versions/1/view"' in body
    assert f'href="/dataset/{navigation_dataset_id}/versions/2/view"' in body


@pytest.mark.integration
def test_first_version_links_forward_and_back_to_history(test_client, navigation_dataset_id):
    body = test_client.get(f"/dataset/{navigation_dataset_id}/versions/1/view").get_data(as_text=True)

    assert 'id="previous_version_link"' not in body
    assert 'id="next_version_link"' in body
    assert f'href="/dataset/{navigation_dataset_id}/versions/2/view"' in body
    assert f'href="/dataset/{navigation_dataset_id}/versions"' in body


@pytest.mark.integration
def test_latest_version_links_backwards_without_a_next_link(test_client, navigation_dataset_id):
    body = test_client.get(f"/dataset/{navigation_dataset_id}/versions/2/view").get_data(as_text=True)

    assert 'id="previous_version_link"' in body
    assert f'href="/dataset/{navigation_dataset_id}/versions/1/view"' in body
    assert 'id="next_version_link"' not in body


@pytest.mark.integration
def test_version_and_concept_dois_keep_their_navigation_semantics(test_client, navigation_dataset_id):
    exact = test_client.get("/doi/10.5281/zenodo.1/")
    latest = test_client.get("/doi/10.5281/zenodo.100/", follow_redirects=True)

    assert exact.status_code == 200 and "Version 1" in exact.get_data(as_text=True)
    assert latest.status_code == 200 and "Version 2" in latest.get_data(as_text=True)
    assert test_client.get(f"/dataset/{navigation_dataset_id}/versions/99/view").status_code == 404
