"""Contract test proving that ``ZenodoService`` can drive local Fakenodo."""

from io import BytesIO
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from flask import Flask

from app.features.fakenodo import fakenodo_bp, init_feature
from app.features.fakenodo import routes as fakenodo_routes  # noqa: F401
from app.features.zenodo.services import ZenodoService

pytestmark = pytest.mark.integration


class _ResponseAdapter:
    def __init__(self, response):
        self.status_code = response.status_code
        self.content = response.data
        self.text = response.get_data(as_text=True)
        self._response = response

    def json(self):
        return self._response.get_json()


class _FakenodoRequests:
    """Route requests-style calls through a Flask client, never the network."""

    def __init__(self, client):
        self.client = client
        self.calls = []

    def _record(self, method, url, kwargs):
        self.calls.append((method, url, kwargs))
        return urlsplit(url).path

    def get(self, url, **kwargs):
        path = self._record("GET", url, kwargs)
        return _ResponseAdapter(self.client.get(path))

    def post(self, url, **kwargs):
        path = self._record("POST", url, kwargs)
        files = kwargs.get("files")
        if files:
            upload_name, stream, *content_type = files["file"]
            data = dict(kwargs.get("data") or {})
            data["file"] = (
                BytesIO(stream.read()),
                upload_name,
                content_type[0] if content_type else "application/octet-stream",
            )
            response = self.client.post(path, data=data, content_type="multipart/form-data")
        else:
            response = self.client.post(path, json=kwargs.get("json"))
        return _ResponseAdapter(response)

    def delete(self, url, **kwargs):
        path = self._record("DELETE", url, kwargs)
        return _ResponseAdapter(self.client.delete(path))


def _dataset():
    metadata = SimpleNamespace(
        title="Mixed evaluation dataset",
        description="UVL and JSONL files",
        publication_type=SimpleNamespace(value="none"),
        authors=[SimpleNamespace(name="Ada Lovelace", affiliation="Analytical Engine", orcid=None)],
        tags="uvl, jsonl",
    )
    return SimpleNamespace(ds_meta_data=metadata)


def test_fakenodo_round_trip_without_access_token(monkeypatch, tmp_path):
    app = Flask(__name__)
    app.config.update(
        TESTING=True,
        FAKENODO_STORAGE_PATH=str(tmp_path / "depositions.json"),
        FAKENODO_FILES_PATH=str(tmp_path / "files"),
    )
    init_feature(app)
    app.register_blueprint(fakenodo_bp)

    api_url = "http://fakenodo.test/api/deposit/depositions"
    monkeypatch.setenv("ZENODO_API_URL", api_url)
    monkeypatch.setenv("ZENODO_RECORDS_URL", api_url)
    monkeypatch.delenv("ZENODO_ACCESS_TOKEN", raising=False)
    adapter = _FakenodoRequests(app.test_client())
    monkeypatch.setattr("app.features.zenodo.services.requests", adapter)

    uvl_path = tmp_path / "model.uvl"
    jsonl_path = tmp_path / "cases.jsonl"
    uvl_path.write_text("features\n    Root\n")
    jsonl_path.write_text('{"id":"case-1","input":"Q","expected_output":"A"}\n')

    with app.app_context():
        service = ZenodoService()
        assert service.params == {}
        created = service.create_new_deposition(_dataset())
        service.upload_file(created["id"], uvl_path)
        service.upload_file(created["id"], jsonl_path)
        published = service.publish_deposition(created["id"])
        stored = service.get_deposition(created["id"])

    assert published["doi"] == "10.5281/zenodo.1"
    assert stored["conceptdoi"] == "10.5281/zenodo.1"
    assert [file["filename"] for file in stored["files"]] == ["model.uvl", "cases.jsonl"]
    assert service.get_record_url(created["id"]) == f"{api_url}/1"
    assert all(url.startswith(api_url) for _method, url, _kwargs in adapter.calls)
    assert all(call[2]["timeout"] == service.timeout for call in adapter.calls)
