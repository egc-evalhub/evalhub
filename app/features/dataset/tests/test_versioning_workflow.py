"""Full major versioning workflow (#24), end to end through HTTP and a real Fakenodo.

Every step is a request a user would make: upload a dataset with the upload form, create a
draft of a new major version, add, replace and remove its files, publish it, and open each
version by its DOI. Fakenodo answers the deposition calls through its own routes, so the
DOIs, the concept DOI and the remote files are the ones the application really gets.

The pieces were tested one by one in #19-#23; these tests check that they work together.
"""

import hashlib
import io
import json
import os
from urllib.parse import urlsplit
from zipfile import ZipFile

import pytest
import requests

from app.features.dataset.models import DataSet, DataSetVersion, DataSetVersionState
from app.features.dataset.tests.test_integration import _signup
from app.features.dataset.tests.test_version_publication import _FakenodoRequests
from app.features.fakenodo.repositories import FakenodoRepository
from app.features.zenodo.services import ZenodoService

pytestmark = pytest.mark.integration

# Fakenodo numbers depositions in order: v1 is 1, the concept takes 2 (#23) and each new version the next id.
V1_DOI = "10.5281/zenodo.1"
CONCEPT_DOI = "10.5281/zenodo.2"
V2_DOI = "10.5281/zenodo.3"
V3_DOI = "10.5281/zenodo.4"

UVL_EXAMPLES = os.path.join(os.path.dirname(__file__), "..", "uvl_examples")


def _jsonl(*cases):
    return "".join(json.dumps(case) + "\n" for case in cases).encode()


CASES_V1 = _jsonl({"id": 1, "input": "Capital of France?", "expected_output": "Paris"})
CASES_V2 = _jsonl(
    {"id": 1, "input": "Capital of France?", "expected_output": "Paris"},
    {"id": 2, "input": "Capital of Portugal?", "expected_output": "Lisbon"},
)
EXTRA = _jsonl({"id": 3, "input": "Capital of Spain?", "expected_output": "Madrid"})


# ------------------------------------------------------------------ helpers


def _upload_temp(client, name, content):
    response = client.post(
        "/dataset/file/upload", data={"file": (io.BytesIO(content), name)}, content_type="multipart/form-data"
    )
    assert response.status_code == 200, response.get_json()
    return response.get_json()["filename"]


def _upload_eval_dataset(client):
    """Upload form: one JSONL file, published as v1 in Fakenodo. Returns the dataset id."""
    _upload_temp(client, "cases.jsonl", CASES_V1)
    response = client.post(
        "/dataset/upload",
        data={
            "title": "Capitals benchmark",
            "desc": "Questions about capitals",
            "publication_type": "none",
            "dataset_type": "eval",
            "task_type": "question_answering",
            "languages": "en",
            "jsonl_files-0-jsonl_filename": "cases.jsonl",
            "jsonl_files-0-split": "test",
        },
    )
    assert response.status_code == 200, response.get_json()
    assert response.get_json()["status"] == "ok", response.get_json()
    with client.application.app_context():
        return DataSet.query.order_by(DataSet.id.desc()).first().id


def _create_draft(client, dataset_id, base_version, changelog=None):
    return client.post(
        f"/dataset/{dataset_id}/versions/draft", json={"base_version": base_version, "changelog": changelog}
    )


def _add_file(client, dataset_id, version, name, content, split=None):
    data = {"file": (io.BytesIO(content), name)}
    if split:
        data["split"] = split
    return client.post(f"/dataset/{dataset_id}/versions/{version}/files", data=data, content_type="multipart/form-data")


def _replace_file(client, dataset_id, version, file_id, name, content):
    return client.post(
        f"/dataset/{dataset_id}/versions/{version}/files/{file_id}/replace",
        data={"file": (io.BytesIO(content), name)},
        content_type="multipart/form-data",
    )


def _remove_file(client, dataset_id, version, file_id):
    return client.delete(f"/dataset/{dataset_id}/versions/{version}/files/{file_id}")


def _publish(client, dataset_id, version):
    return client.post(f"/dataset/{dataset_id}/versions/{version}/publish")


def _version_json(client, dataset_id, version):
    response = client.get(f"/dataset/{dataset_id}/versions/{version}")
    assert response.status_code == 200, response.get_json()
    return response.get_json()["version"]


def _file_id(client, dataset_id, version, name):
    files = _version_json(client, dataset_id, version)["files"]
    return next(file["id"] for file in files if file["name"] == name)


def _zip(client, url):
    response = client.get(url)
    assert response.status_code == 200
    with ZipFile(io.BytesIO(response.data)) as archive:
        return {name.split("/", 1)[1]: archive.read(name) for name in archive.namelist()}


def _page(client, doi):
    return client.get(f"/doi/{doi}/").get_data(as_text=True)


def _publish_v2(client, dataset_id):
    """v2: cases.jsonl gets a second case and extra.jsonl is added."""
    assert _create_draft(client, dataset_id, 1, "Second case and extra file").status_code == 201
    cases_id = _file_id(client, dataset_id, 2, "cases.jsonl")
    assert _replace_file(client, dataset_id, 2, cases_id, "cases.jsonl", CASES_V2).status_code == 200
    assert _add_file(client, dataset_id, 2, "extra.jsonl", EXTRA, split="validation").status_code == 201
    response = _publish(client, dataset_id, 2)
    assert response.status_code == 200, response.get_json()
    return response.get_json()["version"]


def _publish_v3(client, dataset_id):
    """v3: extra.jsonl is removed again."""
    assert _create_draft(client, dataset_id, 2, "Without the extra file").status_code == 201
    extra_id = _file_id(client, dataset_id, 3, "extra.jsonl")
    assert _remove_file(client, dataset_id, 3, extra_id).status_code == 200
    response = _publish(client, dataset_id, 3)
    assert response.status_code == 200, response.get_json()
    return response.get_json()["version"]


class _InjectedResponse:
    """A controlled Fakenodo response used to exercise invalid contracts."""

    def __init__(self, status_code, payload):
        self.status_code = status_code
        self.payload = payload
        self.text = str(payload)

    def json(self):
        return self.payload


class _Fakenodo(_FakenodoRequests):
    """Fakenodo reached through its routes. It records every URL and can fail one request on purpose."""

    def __init__(self, client):
        super().__init__(client)
        self.urls = []
        self._failure = None

    def fail_once(self, method, path_end, error):
        """The next ``method`` request whose path ends with ``path_end`` fails with ``error``.

        ``error`` is an exception to raise, an HTTP status code or a complete
        injected response (for example, a 201 response missing its identifier).
        """
        self._failure = (method, path_end, error)

    def _failed(self, method, url):
        self.urls.append(url)
        if self._failure is None:
            return None
        failure_method, path_end, error = self._failure
        if failure_method != method or not urlsplit(url).path.endswith(path_end):
            return None
        self._failure = None
        if isinstance(error, _InjectedResponse):
            return error
        if isinstance(error, int):
            return _InjectedResponse(error, {"message": f"Fakenodo answered {error}"})
        raise error

    def get(self, url, **kwargs):
        return self._failed("GET", url) or super().get(url, **kwargs)

    def put(self, url, **kwargs):
        return self._failed("PUT", url) or super().put(url, **kwargs)

    def delete(self, url, **kwargs):
        return self._failed("DELETE", url) or super().delete(url, **kwargs)

    def post(self, url, **kwargs):
        return self._failed("POST", url) or super().post(url, **kwargs)


@pytest.fixture
def workflow(test_client, monkeypatch, tmp_path):
    """Logged in owner, isolated storage and a clean Fakenodo reached through its routes, not the network."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    monkeypatch.setenv("ZENODO_API_URL", "http://fakenodo.test/api/deposit/depositions")
    monkeypatch.delenv("ZENODO_ACCESS_TOKEN", raising=False)
    app = test_client.application
    monkeypatch.setitem(app.config, "FAKENODO_FILES_PATH", str(tmp_path / "fakenodo-files"))
    monkeypatch.setitem(app.extensions, "fakenodo_repository", FakenodoRepository(tmp_path / "fakenodo.json"))
    fakenodo = _Fakenodo(app.test_client())
    monkeypatch.setattr("app.features.zenodo.services.requests", fakenodo)
    _signup(test_client)
    return test_client, fakenodo, tmp_path


# ------------------------------------------------------------ the workflow


def test_a_dataset_goes_from_upload_to_its_third_major_version(workflow):
    client, _fakenodo, _root = workflow

    # 1. Upload: v1 is published in Fakenodo with its own DOI and a separate concept DOI.
    dataset_id = _upload_eval_dataset(client)
    v1 = _version_json(client, dataset_id, 1)
    assert (v1["state"], v1["doi"], v1["concept_doi"], v1["is_latest"]) == ("published", V1_DOI, CONCEPT_DOI, True)
    assert client.get(f"/doi/{CONCEPT_DOI}/").headers["Location"].endswith(f"/doi/{V1_DOI}/")

    # 2. Draft v2: starts with the files of v1, is not published and the concept DOI keeps opening v1.
    response = _create_draft(client, dataset_id, 1, "Second case and extra file")
    assert response.status_code == 201
    assert response.get_json()["version"]["state"] == "draft"
    assert [file["name"] for file in _version_json(client, dataset_id, 2)["files"]] == ["cases.jsonl"]
    assert client.get(f"/doi/{CONCEPT_DOI}/").headers["Location"].endswith(f"/doi/{V1_DOI}/")

    # 3. Files of the draft: replace one, add another.
    cases_id = _file_id(client, dataset_id, 2, "cases.jsonl")
    assert _replace_file(client, dataset_id, 2, cases_id, "cases.jsonl", CASES_V2).status_code == 200
    assert _add_file(client, dataset_id, 2, "extra.jsonl", EXTRA, split="validation").status_code == 201

    # 4. Publish v2: new DOI, same concept DOI, and the concept DOI moves to v2.
    response = _publish(client, dataset_id, 2)
    assert response.status_code == 200, response.get_json()
    assert response.get_json()["version"]["version_doi"] == V2_DOI
    assert client.get(f"/doi/{CONCEPT_DOI}/").headers["Location"].endswith(f"/doi/{V2_DOI}/")

    # 5. v3 from v2, removing a file.
    v3 = _publish_v3(client, dataset_id)
    assert (v3["version_number"], v3["state"], v3["version_doi"]) == (3, "published", V3_DOI)
    assert client.get(f"/doi/{CONCEPT_DOI}/").headers["Location"].endswith(f"/doi/{V3_DOI}/")

    # 6. Every version keeps its own DOI and only the last one is the latest.
    versions = [_version_json(client, dataset_id, number) for number in (1, 2, 3)]
    assert [(v["doi"], v["state"], v["is_latest"]) for v in versions] == [
        (V1_DOI, "published", False),
        (V2_DOI, "published", False),
        (V3_DOI, "published", True),
    ]
    assert {v["concept_doi"] for v in versions} == {CONCEPT_DOI}
    assert [v["changelog"] for v in versions] == [None, "Second case and extra file", "Without the extra file"]


def test_each_version_doi_opens_that_version_with_its_own_files(workflow):
    client, _fakenodo, _root = workflow
    dataset_id = _upload_eval_dataset(client)
    _publish_v2(client, dataset_id)
    _publish_v3(client, dataset_id)

    v1_page, v2_page, v3_page = _page(client, V1_DOI), _page(client, V2_DOI), _page(client, V3_DOI)

    assert "Version 1<" in v1_page and "extra.jsonl" not in v1_page and "Lisbon" not in v1_page
    assert "Version 2<" in v2_page and "extra.jsonl" in v2_page and "Lisbon" in v2_page
    assert "Version 3<" in v3_page and "extra.jsonl" not in v3_page and "Lisbon" in v3_page
    for page in (v1_page, v2_page):
        assert "There is a newer version" in page and f"/doi/{V3_DOI}/" in page
    assert "There is a newer version" not in v3_page

    landing = client.get(f"/doi/{CONCEPT_DOI}/", follow_redirects=True)
    assert landing.request.path == f"/doi/{V3_DOI}/"
    assert "Version 3<" in landing.get_data(as_text=True)


def test_every_version_is_downloaded_exactly_as_it_was_published(workflow):
    client, _fakenodo, root = workflow
    dataset_id = _upload_eval_dataset(client)
    _publish_v2(client, dataset_id)
    _publish_v3(client, dataset_id)
    base = f"/dataset/{dataset_id}/versions"

    assert _zip(client, f"{base}/1/download") == {"cases.jsonl": CASES_V1}
    assert _zip(client, f"{base}/2/download") == {"cases.jsonl": CASES_V2, "extra.jsonl": EXTRA}
    assert _zip(client, f"{base}/3/download") == {"cases.jsonl": CASES_V2}
    # "Download all" on the dataset page gives the current version.
    assert _zip(client, f"/dataset/download/{dataset_id}") == {"cases.jsonl": CASES_V2}

    # Each file of each version can also be downloaded on its own.
    for number, expected in ((1, CASES_V1), (2, CASES_V2)):
        file_url = _version_json(client, dataset_id, number)["files"][0]["url"]
        assert client.get(file_url.replace("http://localhost", "")).data == expected

    # The v1 file was never overwritten on disk.
    with client.application.app_context():
        owner_id = DataSet.query.get(dataset_id).user_id
    v1_file = root / "uploads" / f"user_{owner_id}" / f"dataset_{dataset_id}" / "cases.jsonl"
    assert v1_file.read_bytes() == CASES_V1


def _published_files(app, dataset_id):
    """(version, name) -> (checksum in the database, md5 of the bytes on disk) of every published file."""
    with app.app_context():
        versions = DataSetVersion.query.filter_by(data_set_id=dataset_id, state=DataSetVersionState.PUBLISHED)
        result = {}
        for version in versions:
            for hubfile in version.files:
                with open(hubfile.get_path(), "rb") as file:
                    result[(version.version_number, hubfile.name)] = (
                        hubfile.checksum,
                        hashlib.md5(file.read()).hexdigest(),
                    )
        return result


def test_published_files_never_change_afterwards(workflow):
    client, _fakenodo, _root = workflow
    dataset_id = _upload_eval_dataset(client)
    _publish_v2(client, dataset_id)
    before = _published_files(client.application, dataset_id)

    # Later versions replace and remove those same files, and a v4 draft replaces cases.jsonl again.
    _publish_v3(client, dataset_id)
    assert _create_draft(client, dataset_id, 3).status_code == 201
    cases_id = _file_id(client, dataset_id, 4, "cases.jsonl")
    assert _replace_file(client, dataset_id, 4, cases_id, "cases.jsonl", EXTRA).status_code == 200
    after = _published_files(client.application, dataset_id)

    assert set(before) == {(1, "cases.jsonl"), (2, "cases.jsonl"), (2, "extra.jsonl")}
    assert {key: after[key] for key in before} == before
    assert all(checksum == on_disk for checksum, on_disk in after.values())


def test_fakenodo_ends_with_one_deposition_per_version_under_the_same_concept(workflow):
    client, _fakenodo, _root = workflow
    dataset_id = _upload_eval_dataset(client)
    _publish_v2(client, dataset_id)
    _publish_v3(client, dataset_id)

    with client.application.app_context():
        zenodo = ZenodoService()
        depositions = {
            number: zenodo.get_deposition(
                DataSetVersion.query.filter_by(data_set_id=dataset_id, version_number=number)
                .one()
                .ds_meta_data.deposition_id
            )
            for number in (1, 2, 3)
        }

    assert [depositions[n]["doi"] for n in (1, 2, 3)] == [V1_DOI, V2_DOI, V3_DOI]
    assert {depositions[n]["conceptdoi"] for n in (1, 2, 3)} == {CONCEPT_DOI}
    assert all(depositions[n]["submitted"] for n in (1, 2, 3))
    assert [sorted(file["filename"] for file in depositions[n]["files"]) for n in (1, 2, 3)] == [
        ["cases.jsonl"],
        ["cases.jsonl", "extra.jsonl"],
        ["cases.jsonl"],
    ]
    assert [depositions[n]["metadata"].get("version") for n in (2, 3)] == ["2.0", "3.0"]


# ---------------------------------------------------------- who can do what


def test_only_the_owner_can_change_the_versions_of_a_dataset(workflow):
    client, _fakenodo, _root = workflow
    dataset_id = _upload_eval_dataset(client)
    assert _create_draft(client, dataset_id, 1).status_code == 201
    cases_id = _file_id(client, dataset_id, 2, "cases.jsonl")
    client.get("/logout")

    # Nobody logged in: every change sends to the login form.
    for response in (
        _create_draft(client, dataset_id, 1),
        _add_file(client, dataset_id, 2, "x.jsonl", EXTRA),
        _replace_file(client, dataset_id, 2, cases_id, "cases.jsonl", CASES_V2),
        _remove_file(client, dataset_id, 2, cases_id),
        _publish(client, dataset_id, 2),
    ):
        assert response.status_code == 302 and "/login" in response.headers["Location"]

    # Another user: forbidden, and the draft cannot even be seen.
    _signup(client, email="stranger@example.com")
    for response in (
        _create_draft(client, dataset_id, 1),
        _add_file(client, dataset_id, 2, "x.jsonl", EXTRA),
        _replace_file(client, dataset_id, 2, cases_id, "cases.jsonl", CASES_V2),
        _remove_file(client, dataset_id, 2, cases_id),
        _publish(client, dataset_id, 2),
    ):
        assert response.status_code == 403, response.get_json()
    assert client.get(f"/dataset/{dataset_id}/versions/2").status_code == 404
    assert client.get(f"/dataset/{dataset_id}/versions/2/download").status_code == 404
    assert client.get(f"/dataset/{dataset_id}/versions/1").status_code == 200

    # Nothing changed: the draft still has only the file of v1.
    client.get("/logout")
    client.post("/login", data={"email": "owner@example.com", "password": "ownerpass"})
    draft = _version_json(client, dataset_id, 2)
    assert draft["state"] == "draft"
    assert [file["name"] for file in draft["files"]] == ["cases.jsonl"]


def test_the_files_of_a_draft_cannot_be_opened_by_other_users(workflow):
    client, _fakenodo, _root = workflow
    dataset_id = _upload_eval_dataset(client)
    assert _create_draft(client, dataset_id, 1).status_code == 201
    new_file = _add_file(client, dataset_id, 2, "extra.jsonl", EXTRA).get_json()["file"]["id"]
    v1_file = _file_id(client, dataset_id, 1, "cases.jsonl")

    # The owner can open the new file while preparing the draft.
    assert client.get(f"/file/download/{new_file}").data == EXTRA
    assert client.get(f"/file/view/{new_file}").status_code == 200

    # Anyone else gets 404, as for the draft itself, but the files of v1 stay public.
    client.get("/logout")
    for email in (None, "stranger@example.com"):
        if email:
            _signup(client, email=email)
        assert client.get(f"/file/download/{new_file}").status_code == 404
        assert client.get(f"/file/view/{new_file}").status_code == 404
        assert client.get(f"/file/download/{v1_file}").data == CASES_V1

    # Once v2 is published, its files are public too.
    client.get("/logout")
    client.post("/login", data={"email": "owner@example.com", "password": "ownerpass"})
    assert _publish(client, dataset_id, 2).status_code == 200
    client.get("/logout")
    assert client.get(f"/file/download/{new_file}").data == EXTRA


def test_anyone_can_read_and_download_the_published_versions(workflow):
    client, _fakenodo, _root = workflow
    dataset_id = _upload_eval_dataset(client)
    _publish_v2(client, dataset_id)
    client.get("/logout")

    for number in (1, 2):
        assert client.get(f"/dataset/{dataset_id}/versions/{number}").status_code == 200
        assert client.get(f"/dataset/{dataset_id}/versions/{number}/download").status_code == 200
    assert client.get(f"/doi/{V1_DOI}/").status_code == 200
    assert client.get(f"/doi/{CONCEPT_DOI}/").status_code == 302


# ------------------------------------------------------- invalid transitions


def test_the_workflow_rejects_steps_out_of_order(workflow):
    client, _fakenodo, _root = workflow
    dataset_id = _upload_eval_dataset(client)

    # v1 comes from the upload form: it can be neither edited nor published again.
    v1_file = _file_id(client, dataset_id, 1, "cases.jsonl")
    assert _add_file(client, dataset_id, 1, "extra.jsonl", EXTRA).status_code == 409
    assert _remove_file(client, dataset_id, 1, v1_file).status_code == 409
    assert _publish(client, dataset_id, 1).status_code == 409

    # A version that does not exist yet.
    assert _publish(client, dataset_id, 2).status_code == 404
    assert _add_file(client, dataset_id, 2, "extra.jsonl", EXTRA).status_code == 404

    # One draft at a time, and always from the latest published version.
    assert _create_draft(client, dataset_id, 1).status_code == 201
    assert _create_draft(client, dataset_id, 1).status_code == 409

    # A draft without changes cannot be published, and its files are checked.
    response = _publish(client, dataset_id, 2)
    assert response.status_code == 400 and "same files as version 1" in response.get_json()["message"]
    assert _add_file(client, dataset_id, 2, "broken.jsonl", b"not json\n").status_code == 400
    assert _add_file(client, dataset_id, 2, "cases.jsonl", EXTRA).status_code == 409

    # Once published, v2 is locked and v1 is too old to start a new draft from.
    assert _add_file(client, dataset_id, 2, "extra.jsonl", EXTRA).status_code == 201
    assert _publish(client, dataset_id, 2).status_code == 200
    assert _publish(client, dataset_id, 2).status_code == 409
    assert _add_file(client, dataset_id, 2, "more.jsonl", EXTRA).status_code == 409
    response = _create_draft(client, dataset_id, 1)
    assert response.status_code == 409 and "outdated" in response.get_json()["message"]
    assert _create_draft(client, dataset_id, 2).status_code == 201


@pytest.mark.parametrize(
    "method, path_end, error",
    [
        ("POST", "/actions/newversion", requests.Timeout("Fakenodo took too long")),
        ("POST", "/actions/newversion", _InjectedResponse(201, {})),
        ("POST", "/files", 500),
        ("POST", "/actions/publish", requests.ConnectionError("Fakenodo is down")),
        ("POST", "/actions/publish", _InjectedResponse(202, {})),
    ],
    ids=[
        "timeout-creating-the-new-version",
        "missing-id-creating-the-new-version",
        "error-uploading-a-file",
        "down-when-publishing",
        "missing-doi-when-publishing",
    ],
)
def test_a_publication_that_fails_in_fakenodo_can_be_retried(workflow, method, path_end, error):
    client, fakenodo, _root = workflow
    dataset_id = _upload_eval_dataset(client)
    assert _create_draft(client, dataset_id, 1).status_code == 201
    assert _add_file(client, dataset_id, 2, "extra.jsonl", EXTRA).status_code == 201
    fakenodo.fail_once(method, path_end, error)

    failed = _publish(client, dataset_id, 2)

    assert failed.status_code == 502 and "still a draft" in failed.get_json()["message"]
    assert _version_json(client, dataset_id, 2)["state"] == "draft"
    assert client.get(f"/doi/{CONCEPT_DOI}/").headers["Location"].endswith(f"/doi/{V1_DOI}/")

    retried = _publish(client, dataset_id, 2)

    assert retried.status_code == 200, retried.get_json()
    # The retry reuses the remote draft of the first attempt (if there was one): no deposition is left behind.
    assert retried.get_json()["version"]["version_doi"] == V2_DOI
    assert client.get(f"/doi/{CONCEPT_DOI}/").headers["Location"].endswith(f"/doi/{V2_DOI}/")


@pytest.mark.parametrize(
    "method, path_end, error",
    [
        ("POST", "/depositions", requests.Timeout("Fakenodo took too long")),
        ("POST", "/depositions", _InjectedResponse(201, {})),
        ("POST", "/actions/publish", 500),
        ("POST", "/actions/publish", _InjectedResponse(202, {})),
    ],
    ids=[
        "timeout-creating-the-deposition",
        "missing-id-creating-the-deposition",
        "error-publishing",
        "missing-doi-after-publishing",
    ],
)
def test_an_upload_that_fails_in_fakenodo_leaves_no_version_to_start_from(workflow, method, path_end, error):
    client, fakenodo, _root = workflow
    fakenodo.fail_once(method, path_end, error)
    _upload_temp(client, "cases.jsonl", CASES_V1)

    response = client.post(
        "/dataset/upload",
        data={
            "title": "Capitals benchmark",
            "desc": "Questions about capitals",
            "publication_type": "none",
            "dataset_type": "eval",
            "task_type": "question_answering",
            "languages": "en",
            "jsonl_files-0-jsonl_filename": "cases.jsonl",
        },
    )

    # The dataset is kept locally, but v1 is not published, so no new version can start from it.
    assert response.status_code == 200 and response.get_json()["status"] == "partial", response.get_json()
    with client.application.app_context():
        dataset = DataSet.query.one()
        assert dataset.versions[0].state == DataSetVersionState.DRAFT
        dataset_id = dataset.id
    draft = _create_draft(client, dataset_id, 1)
    assert draft.status_code == 409 and "no published version" in draft.get_json()["message"]


def test_no_request_reaches_the_real_zenodo(workflow):
    client, fakenodo, _root = workflow
    dataset_id = _upload_eval_dataset(client)
    _publish_v2(client, dataset_id)

    assert fakenodo.urls
    assert {urlsplit(url).hostname for url in fakenodo.urls} == {"fakenodo.test"}


# ------------------------------------------------------------- regressions


def test_a_uvl_dataset_follows_the_same_workflow(workflow):
    client, _fakenodo, _root = workflow
    with open(os.path.join(UVL_EXAMPLES, "file1.uvl"), "rb") as file:
        model_v1 = file.read()
    with open(os.path.join(UVL_EXAMPLES, "file2.uvl"), "rb") as file:
        model_new = file.read()
    _upload_temp(client, "model.uvl", model_v1)
    response = client.post(
        "/dataset/upload",
        data={
            "title": "Product line",
            "desc": "A UVL dataset",
            "publication_type": "none",
            "feature_models-0-uvl_filename": "model.uvl",
            "feature_models-0-title": "Model",
            "feature_models-0-desc": "A feature model",
            "feature_models-0-publication_type": "none",
        },
    )
    assert response.status_code == 200 and response.get_json()["status"] == "ok", response.get_json()
    with client.application.app_context():
        dataset_id = DataSet.query.one().id

    assert _create_draft(client, dataset_id, 1).status_code == 201
    assert _add_file(client, dataset_id, 2, "second.uvl", model_new).status_code == 201
    assert _publish(client, dataset_id, 2).status_code == 200

    v1_page, v2_page = _page(client, V1_DOI), _page(client, V2_DOI)
    assert "model.uvl" in v1_page and "second.uvl" not in v1_page
    assert "model.uvl" in v2_page and "second.uvl" in v2_page
    assert _zip(client, f"/dataset/{dataset_id}/versions/2/download") == {
        "model.uvl": model_v1,
        "second.uvl": model_new,
    }


def test_a_versioned_dataset_is_listed_once(workflow):
    client, _fakenodo, _root = workflow
    dataset_id = _upload_eval_dataset(client)
    _publish_v2(client, dataset_id)
    _publish_v3(client, dataset_id)

    explore = client.post("/explore", json={"query": "capitals"})
    assert explore.status_code == 200
    assert [dataset["id"] for dataset in explore.get_json()] == [dataset_id]

    api = client.get("/api/v1/datasets/").get_json()
    assert [item["dataset_id"] for item in api["items"]] == [dataset_id]

    my_datasets = client.get("/dataset/list").get_data(as_text=True)
    assert my_datasets.count("Capitals benchmark") == 1
