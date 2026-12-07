"""HTTP interface for published dataset version history (#26)."""

import pytest

from app import db
from app.features.auth.models import User
from app.features.dataset.models import DataSet
from app.features.dataset.tests.test_version_history_service import _metadata, _versioned_dataset
from app.features.profile.models import UserProfile


def _add_profile(user):
    db.session.add(UserProfile(user_id=user.id, name="History", surname="Owner"))
    db.session.commit()


@pytest.fixture
def history_dataset(test_app, clean_database):
    with test_app.app_context():
        dataset = _versioned_dataset()
        _add_profile(dataset.user)
        dataset_id = dataset.id
    return dataset_id


@pytest.mark.integration
def test_history_page_displays_every_published_version_newest_first(test_client, history_dataset):
    response = test_client.get(f"/dataset/{history_dataset}/versions")
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Version history" in body
    assert "Versioned dataset" in body
    assert body.index('id="version-2"') < body.index('id="version-1"')
    assert 'id="version-3"' not in body
    assert "February 10, 2026 at 12:00" in body
    assert "10.5281/zenodo.2" in body
    assert "Added the validation split" in body
    assert "Initial publication" in body


@pytest.mark.integration
def test_history_page_distinguishes_the_latest_version_and_concept_doi(test_client, history_dataset):
    response = test_client.get(f"/dataset/{history_dataset}/versions")
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert body.count("Latest version") == 1
    assert "Concept DOI (all versions)" in body
    assert "10.5281/zenodo.100" in body
    assert body.count("Version DOI") == 2


@pytest.mark.integration
def test_a_single_published_version_is_rendered_as_the_latest(test_client, test_app, clean_database):
    with test_app.app_context():
        owner = User(email="single-interface-owner@example.com", password="ownerpass")
        db.session.add(owner)
        db.session.flush()
        metadata = _metadata("10.5281/zenodo.1")
        dataset = DataSet(user_id=owner.id, ds_meta_data_id=metadata.id, concept_doi="10.5281/zenodo.100")
        db.session.add(dataset)
        db.session.commit()
        dataset_id = dataset.id

    response = test_client.get(f"/dataset/{dataset_id}/versions")
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'id="version-1"' in body
    assert 'id="version-2"' not in body
    assert body.count("Latest version") == 1


@pytest.mark.integration
def test_dataset_page_links_to_its_version_history(test_client, history_dataset):
    response = test_client.get("/doi/10.5281/zenodo.2/")
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'id="version_history_link"' in body
    assert f'href="/dataset/{history_dataset}/versions"' in body


@pytest.mark.integration
def test_empty_history_is_private_but_visible_to_the_owner(test_client, test_app, clean_database):
    with test_app.app_context():
        owner = User(email="draft-interface-owner@example.com", password="ownerpass")
        db.session.add(owner)
        db.session.flush()
        metadata = _metadata()
        dataset = DataSet(user_id=owner.id, ds_meta_data_id=metadata.id)
        db.session.add(dataset)
        db.session.commit()
        dataset_id = dataset.id

    assert test_client.get(f"/dataset/{dataset_id}/versions").status_code == 404

    login = test_client.post(
        "/login",
        data={"email": "draft-interface-owner@example.com", "password": "ownerpass"},
        follow_redirects=False,
    )
    assert login.status_code in (302, 303)

    response = test_client.get(f"/dataset/{dataset_id}/versions")
    assert response.status_code == 200
    assert "No published versions yet" in response.get_data(as_text=True)


@pytest.mark.integration
def test_unknown_dataset_history_returns_404(test_client):
    assert test_client.get("/dataset/999999/versions").status_code == 404
