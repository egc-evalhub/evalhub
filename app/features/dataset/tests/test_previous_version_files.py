"""Display and download files from a previous dataset version (#29)."""

from io import BytesIO
from zipfile import ZipFile

import pytest

from app.features.dataset.models import DataSetVersion
from app.features.dataset.tests import test_doi_resolution as doi_tests
from app.features.dataset.tests.test_version_publication import V1_CONTENT

http_setup = doi_tests.http_setup


@pytest.mark.integration
def test_previous_version_lists_only_its_files_with_size_and_checksum(http_setup):
    test_client, dataset_id = http_setup
    with test_client.application.app_context():
        version = DataSetVersion.query.filter_by(data_set_id=dataset_id, version_number=1).one()
        file = version.files[0]
        file_id, checksum = file.id, file.checksum

    body = test_client.get(f"/dataset/{dataset_id}/versions/1/view").get_data(as_text=True)

    assert "test.jsonl" in body and "extra.jsonl" not in body
    assert "50 bytes" in body
    assert f"Checksum: {checksum}" in body
    assert f'href="/file/download/{file_id}"' in body
    assert f'href="/dataset/{dataset_id}/versions/1/download"' in body


@pytest.mark.integration
def test_previous_version_file_download_keeps_its_original_contents(http_setup):
    test_client, dataset_id = http_setup
    with test_client.application.app_context():
        version = DataSetVersion.query.filter_by(data_set_id=dataset_id, version_number=1).one()
        file_id = version.files[0].id

    response = test_client.get(f"/file/download/{file_id}")

    assert response.status_code == 200
    assert response.data == V1_CONTENT
    assert "attachment" in response.headers["Content-Disposition"]


@pytest.mark.integration
def test_download_all_uses_the_exact_previous_version(http_setup):
    test_client, dataset_id = http_setup

    response = test_client.get(f"/dataset/{dataset_id}/versions/1/download")

    assert response.status_code == 200
    with ZipFile(BytesIO(response.data)) as archive:
        assert archive.namelist() == [f"dataset_{dataset_id}_v1/test.jsonl"]
        assert archive.read(f"dataset_{dataset_id}_v1/test.jsonl") == V1_CONTENT
