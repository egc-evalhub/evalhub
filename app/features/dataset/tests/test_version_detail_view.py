"""HTML detail view for a specific published dataset version (#27)."""

import pytest

from app import db
from app.features.dataset.tests.test_version_history_service import _versioned_dataset
from app.features.profile.models import UserProfile


@pytest.fixture
def versioned_dataset_id(test_app, clean_database):
    with test_app.app_context():
        dataset = _versioned_dataset()
        db.session.add(UserProfile(user_id=dataset.user_id, name="Version", surname="Owner"))
        db.session.commit()
        return dataset.id


@pytest.mark.integration
def test_version_detail_displays_the_selected_version(test_client, versioned_dataset_id):
    response = test_client.get(f"/dataset/{versioned_dataset_id}/versions/1/view")
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Versioned dataset" in body
    assert "Version 1" in body
    assert "10.5281/zenodo.1" in body
    assert "January 10, 2026 at 12:00" in body
    assert "Initial publication" in body


@pytest.mark.integration
def test_old_version_warns_and_links_to_the_latest(test_client, versioned_dataset_id):
    response = test_client.get(f"/dataset/{versioned_dataset_id}/versions/1/view")
    body = response.get_data(as_text=True)

    assert 'id="outdated_version_warning"' in body
    assert "You are viewing an older version" in body
    assert 'href="/doi/10.5281/zenodo.2/"' in body


@pytest.mark.integration
def test_latest_version_is_identified_without_an_outdated_warning(test_client, versioned_dataset_id):
    response = test_client.get(f"/dataset/{versioned_dataset_id}/versions/2/view")
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Version 2" in body
    assert "Added the validation split" in body
    assert 'id="latest_version_badge"' in body
    assert 'id="outdated_version_warning"' not in body


@pytest.mark.integration
def test_unknown_version_detail_returns_404(test_client, versioned_dataset_id):
    assert test_client.get(f"/dataset/{versioned_dataset_id}/versions/99/view").status_code == 404
