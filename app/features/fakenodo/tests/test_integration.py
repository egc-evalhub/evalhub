import hashlib
from io import BytesIO
from pathlib import Path

import pytest

from app.features.fakenodo.models import DepositionState

pytestmark = pytest.mark.integration

API_PATH = "/api/deposit/depositions"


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
