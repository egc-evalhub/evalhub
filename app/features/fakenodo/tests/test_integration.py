import hashlib
from io import BytesIO
from pathlib import Path

import pytest

from app.features.fakenodo.models import DepositionState

pytestmark = pytest.mark.integration

API_PATH = "/api/deposit/depositions"


def test_production_fakenodo_rejects_missing_and_invalid_tokens(protected_fakenodo_client):
    missing = protected_fakenodo_client.get(API_PATH)
    invalid = protected_fakenodo_client.get(f"{API_PATH}?access_token=wrong-token")

    assert missing.status_code == 401
    assert missing.get_json()["error"] == "unauthorized"
    assert invalid.status_code == 401
    assert invalid.get_json()["error"] == "unauthorized"


def test_production_fakenodo_accepts_configured_token(protected_fakenodo_client):
    query_response = protected_fakenodo_client.post(
        f"{API_PATH}?access_token=preproduction-secret",
        json={"metadata": {"title": "Protected dataset"}},
    )
    bearer_response = protected_fakenodo_client.get(
        f"{API_PATH}/{query_response.get_json()['id']}",
        headers={"Authorization": "Bearer preproduction-secret"},
    )

    assert query_response.status_code == 201
    assert bearer_response.status_code == 200
    assert bearer_response.get_json()["metadata"]["title"] == "Protected dataset"


def test_production_fakenodo_fails_closed_without_a_server_token(protected_fakenodo_app):
    protected_fakenodo_app.config["FAKENODO_ACCESS_TOKEN"] = None

    response = protected_fakenodo_app.test_client().get(API_PATH)

    assert response.status_code == 503
    assert response.get_json()["error"] == "configuration_error"


def _create_and_publish(fakenodo_client, title="Version one"):
    created = fakenodo_client.post(API_PATH, json={"metadata": {"title": title}}).get_json()
    uploaded = fakenodo_client.post(
        f"{API_PATH}/{created['id']}/files",
        data={"file": (BytesIO(b"features\n\tRoot\n"), "model.uvl")},
        content_type="multipart/form-data",
    )
    assert uploaded.status_code == 201
    published = fakenodo_client.post(f"{API_PATH}/{created['id']}/actions/publish")
    assert published.status_code == 202
    return published.get_json()


def test_create_and_retrieve_a_draft_deposition(fakenodo_client, monkeypatch):
    monkeypatch.delenv("ZENODO_ACCESS_TOKEN", raising=False)

    created = fakenodo_client.post(API_PATH, json={"metadata": {"title": "Evaluation dataset"}})

    assert created.status_code == 201
    body = created.get_json()
    assert body["id"] == 1
    assert body["metadata"] == {"title": "Evaluation dataset"}
    assert body["state"] == "draft"
    assert body["submitted"] is False
    assert body["files"] == []
    assert body["links"]["self"].endswith(f"{API_PATH}/1")

    retrieved = fakenodo_client.get(f"{API_PATH}/1")
    assert retrieved.status_code == 200
    assert retrieved.get_json() == body


def test_list_depositions(fakenodo_client):
    fakenodo_client.post(API_PATH, json={"metadata": {"title": "First"}})
    fakenodo_client.post(API_PATH, json={"metadata": {"title": "Second"}})

    response = fakenodo_client.get(API_PATH)

    assert response.status_code == 200
    assert [deposition["metadata"]["title"] for deposition in response.get_json()] == ["First", "Second"]


def test_delete_a_draft_deposition(fakenodo_client):
    fakenodo_client.post(API_PATH, json={"metadata": {"title": "Temporary"}})

    deleted = fakenodo_client.delete(f"{API_PATH}/1")

    assert deleted.status_code == 204
    assert fakenodo_client.get(f"{API_PATH}/1").status_code == 404


def test_upload_file_stores_content_and_metadata(fakenodo_app, fakenodo_client):
    fakenodo_client.post(API_PATH, json={"metadata": {"title": "Dataset"}})
    content = b'{"feature": "root"}\n'

    response = fakenodo_client.post(
        f"{API_PATH}/1/files",
        data={
            "name": "../evaluation cases.jsonl",
            "file": (BytesIO(content), "original.jsonl"),
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 201
    metadata = response.get_json()
    assert metadata["id"]
    assert metadata["filename"] == "evaluation_cases.jsonl"
    assert metadata["filesize"] == len(content)
    assert metadata["checksum"] == f"md5:{hashlib.md5(content).hexdigest()}"

    deposition = fakenodo_client.get(f"{API_PATH}/1").get_json()
    assert deposition["files"] == [metadata]
    stored_file = Path(fakenodo_app.config["FAKENODO_FILES_PATH"]) / "1" / metadata["filename"]
    assert stored_file.read_bytes() == content


def test_repeated_filenames_are_disambiguated(fakenodo_client):
    fakenodo_client.post(API_PATH, json={})

    first = fakenodo_client.post(
        f"{API_PATH}/1/files",
        data={"file": (BytesIO(b"first"), "results.jsonl")},
        content_type="multipart/form-data",
    )
    second = fakenodo_client.post(
        f"{API_PATH}/1/files",
        data={"file": (BytesIO(b"second"), "results.jsonl")},
        content_type="multipart/form-data",
    )

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.get_json()["filename"] == "results.jsonl"
    assert second.get_json()["filename"] == "results (1).jsonl"
    assert [item["filename"] for item in fakenodo_client.get(f"{API_PATH}/1").get_json()["files"]] == [
        "results.jsonl",
        "results (1).jsonl",
    ]


def test_upload_to_unknown_deposition_returns_404(fakenodo_client):
    response = fakenodo_client.post(
        f"{API_PATH}/999/files",
        data={"file": (BytesIO(b"content"), "dataset.jsonl")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 404
    assert response.get_json()["error"] == "not_found"


def test_published_deposition_rejects_uploads(fakenodo_app, fakenodo_client):
    created = fakenodo_client.post(API_PATH, json={}).get_json()
    fakenodo_app.extensions["fakenodo_repository"].set_state(created["id"], DepositionState.PUBLISHED)

    response = fakenodo_client.post(
        f"{API_PATH}/{created['id']}/files",
        data={"file": (BytesIO(b"content"), "dataset.jsonl")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 409
    assert response.get_json()["error"] == "published_deposition"


def test_upload_requires_a_file_part(fakenodo_client):
    fakenodo_client.post(API_PATH, json={})

    response = fakenodo_client.post(
        f"{API_PATH}/1/files",
        data={"name": "dataset.jsonl"},
        content_type="multipart/form-data",
    )

    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_file_upload"


def test_delete_deposition_removes_its_files(fakenodo_app, fakenodo_client):
    fakenodo_client.post(API_PATH, json={})
    fakenodo_client.post(
        f"{API_PATH}/1/files",
        data={"file": (BytesIO(b"content"), "dataset.jsonl")},
        content_type="multipart/form-data",
    )
    deposition_directory = Path(fakenodo_app.config["FAKENODO_FILES_PATH"]) / "1"
    assert deposition_directory.exists()

    response = fakenodo_client.delete(f"{API_PATH}/1")

    assert response.status_code == 204
    assert not deposition_directory.exists()


def test_publish_deposition_generates_identifiers_and_persists_them(fakenodo_client):
    fakenodo_client.post(API_PATH, json={"metadata": {"title": "Publishable dataset"}})
    upload = fakenodo_client.post(
        f"{API_PATH}/1/files",
        data={"file": (BytesIO(b"features\n\tRoot\n"), "model.uvl")},
        content_type="multipart/form-data",
    )
    assert upload.status_code == 201

    response = fakenodo_client.post(f"{API_PATH}/1/actions/publish")

    assert response.status_code == 202
    assert response.get_json() == {
        "id": 1,
        "doi": "10.5281/zenodo.1",
        "conceptrecid": 2,
    }
    published = fakenodo_client.get(f"{API_PATH}/1").get_json()
    assert published["state"] == "published"
    assert published["submitted"] is True
    assert published["doi"] == "10.5281/zenodo.1"
    assert published["conceptrecid"] == 2
    assert published["conceptdoi"] == "10.5281/zenodo.2"
    assert fakenodo_client.get(f"{API_PATH}/2").status_code == 404


def test_published_deposition_cannot_be_published_again(fakenodo_client):
    fakenodo_client.post(API_PATH, json={"metadata": {"title": "Publish once"}})
    fakenodo_client.post(
        f"{API_PATH}/1/files",
        data={"file": (BytesIO(b"content"), "dataset.jsonl")},
        content_type="multipart/form-data",
    )
    first = fakenodo_client.post(f"{API_PATH}/1/actions/publish")

    repeated = fakenodo_client.post(f"{API_PATH}/1/actions/publish")

    assert first.status_code == 202
    assert repeated.status_code == 409
    assert repeated.get_json()["error"] == "published_deposition"
    assert fakenodo_client.get(f"{API_PATH}/1").get_json()["doi"] == first.get_json()["doi"]


def test_publish_unknown_deposition_returns_404(fakenodo_client):
    response = fakenodo_client.post(f"{API_PATH}/999/actions/publish")

    assert response.status_code == 404
    assert response.get_json()["error"] == "not_found"


def test_publish_requires_metadata(fakenodo_client):
    fakenodo_client.post(API_PATH, json={})
    fakenodo_client.post(
        f"{API_PATH}/1/files",
        data={"file": (BytesIO(b"content"), "dataset.jsonl")},
        content_type="multipart/form-data",
    )

    response = fakenodo_client.post(f"{API_PATH}/1/actions/publish")

    assert response.status_code == 400
    assert response.get_json()["error"] == "incomplete_deposition"


def test_publish_requires_at_least_one_file(fakenodo_client):
    fakenodo_client.post(API_PATH, json={"metadata": {"title": "No files"}})

    response = fakenodo_client.post(f"{API_PATH}/1/actions/publish")

    assert response.status_code == 400
    assert response.get_json()["error"] == "incomplete_deposition"


def test_new_version_copies_the_published_deposition(fakenodo_app, fakenodo_client):
    first = _create_and_publish(fakenodo_client)

    response = fakenodo_client.post(f"{API_PATH}/{first['id']}/actions/newversion")

    assert response.status_code == 201
    draft = response.get_json()
    assert draft["id"] == 3
    assert draft["state"] == "draft"
    assert draft["submitted"] is False
    assert draft["version"] == 2
    assert draft["previous_version_id"] == 1
    assert draft["conceptrecid"] == first["conceptrecid"]
    assert draft["conceptdoi"] == "10.5281/zenodo.2"
    assert draft["doi"] == first["doi"]
    assert draft["metadata"] == {"title": "Version one"}
    assert draft["links"]["previous"].endswith(f"{API_PATH}/1")

    previous = fakenodo_client.get(f"{API_PATH}/1")
    assert previous.status_code == 200
    assert previous.get_json()["state"] == "published"
    copied_file = Path(fakenodo_app.config["FAKENODO_FILES_PATH"]) / "3" / "model.uvl"
    assert copied_file.read_bytes() == b"features\n\tRoot\n"


def test_metadata_only_version_preserves_the_doi(fakenodo_client):
    first = _create_and_publish(fakenodo_client)
    fakenodo_client.post(f"{API_PATH}/1/actions/newversion")

    updated = fakenodo_client.put(
        f"{API_PATH}/3",
        json={"metadata": {"title": "Updated metadata"}},
    )
    published = fakenodo_client.post(f"{API_PATH}/3/actions/publish")

    assert updated.status_code == 200
    assert updated.get_json()["metadata"] == {"title": "Updated metadata"}
    assert published.status_code == 202
    assert published.get_json()["doi"] == first["doi"]
    assert published.get_json()["conceptrecid"] == first["conceptrecid"]
    assert fakenodo_client.get(f"{API_PATH}/3").get_json()["conceptdoi"] == "10.5281/zenodo.2"
    assert fakenodo_client.get(f"{API_PATH}/1").get_json()["metadata"] == {"title": "Version one"}


def test_file_change_generates_a_new_doi_and_keeps_the_concept(fakenodo_client):
    first = _create_and_publish(fakenodo_client)
    fakenodo_client.post(f"{API_PATH}/1/actions/newversion")
    uploaded = fakenodo_client.post(
        f"{API_PATH}/3/files",
        data={"file": (BytesIO(b'{"case": 1}\n'), "cases.jsonl")},
        content_type="multipart/form-data",
    )

    published = fakenodo_client.post(f"{API_PATH}/3/actions/publish")

    assert uploaded.status_code == 201
    assert published.status_code == 202
    assert published.get_json()["doi"] == "10.5281/zenodo.3"
    assert published.get_json()["doi"] != first["doi"]
    assert published.get_json()["conceptrecid"] == first["conceptrecid"]
    assert fakenodo_client.get(f"{API_PATH}/3").get_json()["conceptdoi"] == "10.5281/zenodo.2"
    assert fakenodo_client.get(f"{API_PATH}/1").status_code == 200
    assert fakenodo_client.get(f"{API_PATH}/3").status_code == 200


def test_versions_are_created_in_order(fakenodo_client):
    _create_and_publish(fakenodo_client)
    fakenodo_client.post(f"{API_PATH}/1/actions/newversion")
    fakenodo_client.put(f"{API_PATH}/3", json={"metadata": {"title": "Version two"}})
    fakenodo_client.post(f"{API_PATH}/3/actions/publish")

    third = fakenodo_client.post(f"{API_PATH}/3/actions/newversion")

    assert third.status_code == 201
    assert third.get_json()["id"] == 4
    assert third.get_json()["version"] == 3
    assert third.get_json()["previous_version_id"] == 3
    assert third.get_json()["conceptrecid"] == 2


def test_new_version_requires_the_latest_published_deposition(fakenodo_client):
    _create_and_publish(fakenodo_client)
    created = fakenodo_client.post(f"{API_PATH}/1/actions/newversion")

    from_draft = fakenodo_client.post(f"{API_PATH}/3/actions/newversion")
    from_old_version = fakenodo_client.post(f"{API_PATH}/1/actions/newversion")

    assert created.status_code == 201
    assert from_draft.status_code == 409
    assert from_draft.get_json()["error"] == "invalid_version_state"
    assert from_old_version.status_code == 409
    assert from_old_version.get_json()["error"] == "invalid_version_state"


def test_new_version_unknown_deposition_returns_404(fakenodo_client):
    response = fakenodo_client.post(f"{API_PATH}/999/actions/newversion")

    assert response.status_code == 404
    assert response.get_json()["error"] == "not_found"


def test_published_deposition_metadata_cannot_be_updated(fakenodo_client):
    _create_and_publish(fakenodo_client)

    response = fakenodo_client.put(
        f"{API_PATH}/1",
        json={"metadata": {"title": "Too late"}},
    )

    assert response.status_code == 409
    assert response.get_json()["error"] == "published_deposition"


def _published_v1(client):
    client.post(API_PATH, json={"metadata": {"title": "Versioned"}})
    client.post(
        f"{API_PATH}/1/files",
        data={"file": (BytesIO(b"content"), "dataset.jsonl")},
        content_type="multipart/form-data",
    )
    client.post(f"{API_PATH}/1/actions/publish")


def test_a_file_copied_into_a_new_version_can_be_deleted(fakenodo_app, fakenodo_client):
    _published_v1(fakenodo_client)
    draft = fakenodo_client.post(f"{API_PATH}/1/actions/newversion").get_json()
    file_id = draft["files"][0]["id"]

    response = fakenodo_client.delete(f"{API_PATH}/{draft['id']}/files/{file_id}")

    assert response.status_code == 204
    assert fakenodo_client.get(f"{API_PATH}/{draft['id']}").get_json()["files"] == []
    files_path = Path(fakenodo_app.config["FAKENODO_FILES_PATH"])
    assert not (files_path / str(draft["id"]) / "dataset.jsonl").exists()
    assert (files_path / "1" / "dataset.jsonl").exists()
    assert len(fakenodo_client.get(f"{API_PATH}/1").get_json()["files"]) == 1


def test_files_of_a_published_deposition_cannot_be_deleted(fakenodo_client):
    _published_v1(fakenodo_client)
    file_id = fakenodo_client.get(f"{API_PATH}/1").get_json()["files"][0]["id"]

    response = fakenodo_client.delete(f"{API_PATH}/1/files/{file_id}")

    assert response.status_code == 409
    assert response.get_json()["error"] == "published_deposition"


def test_deleting_an_unknown_file_returns_404(fakenodo_client):
    fakenodo_client.post(API_PATH, json={"metadata": {"title": "Draft"}})

    response = fakenodo_client.delete(f"{API_PATH}/1/files/missing")

    assert response.status_code == 404
    assert response.get_json()["error"] == "not_found"


@pytest.mark.parametrize("method", ["get", "delete"])
def test_unknown_depositions_return_404(fakenodo_client, method):
    response = getattr(fakenodo_client, method)(f"{API_PATH}/999")

    assert response.status_code == 404
    assert response.get_json()["error"] == "not_found"


def test_published_depositions_cannot_be_deleted(fakenodo_app, fakenodo_client):
    created = fakenodo_client.post(API_PATH, json={"metadata": {"title": "Published"}}).get_json()
    repository = fakenodo_app.extensions["fakenodo_repository"]
    repository.set_state(created["id"], DepositionState.PUBLISHED)

    response = fakenodo_client.delete(f"{API_PATH}/{created['id']}")

    assert response.status_code == 409
    assert response.get_json()["error"] == "published_deposition"


@pytest.mark.parametrize(
    "body, content_type",
    [
        ("not-json", "application/json"),
        ('{"metadata": []}', "application/json"),
        ("plain text", "text/plain"),
    ],
)
def test_invalid_payloads_return_400(fakenodo_client, body, content_type):
    response = fakenodo_client.post(API_PATH, data=body, content_type=content_type)

    assert response.status_code == 400
    assert response.get_json()["error"] == "invalid_payload"
