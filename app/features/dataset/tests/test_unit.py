"""Unit tests for dataset — pure logic, no app context and no database.

The helpers under test are either module-level functions or methods that only
read attributes off ``self``, so they are exercised against lightweight stubs
instead of persisted rows.
"""

import hashlib
import json
from types import SimpleNamespace

import pytest

from app.features.dataset.forms import DataSetForm
from app.features.dataset.models import DataSet, PublicationType
from app.features.dataset.services import SizeService, calculate_checksum_and_size
from app.features.dataset.validators import validate_jsonl

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "size, expected",
    [
        (0, "0 bytes"),
        (512, "512 bytes"),
        (1023, "1023 bytes"),
        (1024, "1.0 KB"),
        (1536, "1.5 KB"),
        (1024**2, "1.0 MB"),
        (5 * 1024**2, "5.0 MB"),
        (1024**3, "1.0 GB"),
    ],
)
def test_get_human_readable_size_picks_the_right_unit(size, expected):
    assert SizeService().get_human_readable_size(size) == expected


def test_calculate_checksum_and_size_matches_file_contents(tmp_path):
    content = b"features\n\tRoot\n"
    uvl = tmp_path / "model.uvl"
    uvl.write_bytes(content)

    checksum, size = calculate_checksum_and_size(str(uvl))

    assert checksum == hashlib.md5(content).hexdigest()
    assert size == len(content)


def test_convert_publication_type_maps_enum_value_to_name():
    assert DataSetForm.convert_publication_type(None, "article") == "JOURNAL_ARTICLE"
    assert DataSetForm.convert_publication_type(None, "datamanagementplan") == "DATA_MANAGEMENT_PLAN"


def test_convert_publication_type_falls_back_to_none_for_unknown_values():
    assert DataSetForm.convert_publication_type(None, "not-a-publication-type") == "NONE"


def test_get_cleaned_publication_type_humanises_the_enum_name():
    dataset = SimpleNamespace(ds_meta_data=SimpleNamespace(publication_type=PublicationType.DATA_MANAGEMENT_PLAN))

    assert DataSet.get_cleaned_publication_type(dataset) == "Data Management Plan"


def test_get_zenodo_url_is_none_without_a_dataset_doi():
    dataset = SimpleNamespace(ds_meta_data=SimpleNamespace(deposition_id=42, dataset_doi=None))

    assert DataSet.get_zenodo_url(dataset) is None


def test_get_zenodo_url_is_none_without_a_deposition_id():
    dataset = SimpleNamespace(ds_meta_data=SimpleNamespace(deposition_id=None, dataset_doi="10.1234/dataset1"))

    assert DataSet.get_zenodo_url(dataset) is None


def test_get_zenodo_url_points_at_the_configured_deposition_record(monkeypatch):
    monkeypatch.setenv("ZENODO_RECORDS_URL", "https://records.example.test/items/")
    dataset = SimpleNamespace(ds_meta_data=SimpleNamespace(deposition_id=42, dataset_doi="10.1234/dataset1"))

    assert DataSet.get_zenodo_url(dataset) == "https://records.example.test/items/42"


class _DataSetStub(SimpleNamespace):
    """Plain attributes plus the DataSet helpers that only read them."""

    latest_version = DataSet.latest_version
    latest_published_version = DataSet.latest_published_version
    current_version = DataSet.current_version
    files = DataSet.files
    get_files_count = DataSet.get_files_count
    get_file_total_size = DataSet.get_file_total_size


def _version(version_id, published):
    return SimpleNamespace(id=version_id, is_published=lambda: published)


def test_files_and_sizes_are_aggregated_from_the_dataset_files():
    dataset = _DataSetStub(
        versions=[],
        hubfiles=[
            SimpleNamespace(size=100, feature_model_id=1),
            SimpleNamespace(size=200, feature_model_id=1),
            SimpleNamespace(size=724, feature_model_id=None),
        ],
    )

    assert dataset.get_files_count() == 3
    assert dataset.get_file_total_size() == 1024
    assert len(dataset.files()) == 3


def test_files_of_a_draft_are_not_counted_twice():
    dataset = _DataSetStub(
        versions=[_version(1, published=True), _version(2, published=False)],
        hubfiles=[
            SimpleNamespace(size=100, data_set_version_id=1),
            SimpleNamespace(size=100, data_set_version_id=2),
        ],
    )

    assert dataset.current_version().id == 1
    assert dataset.get_files_count() == 1
    assert dataset.get_file_total_size() == 100


def test_publication_type_none_is_the_documented_default_value():
    assert PublicationType.NONE.value == "none"
    assert PublicationType("article") is PublicationType.JOURNAL_ARTICLE


def test_validate_jsonl_accepts_required_and_optional_fields():
    content = (
        b'{"id":"case-1","input":"Question","expected_output":"Answer"}\n'
        b'{"id":"case-2","input":"Other","expected_output":["Result","Alternative"],"category":"optional"}\n'
    )

    assert validate_jsonl(content, "valid.jsonl") == []


@pytest.mark.parametrize(
    "content, expected_error",
    [
        (b"\xff", "invalid UTF-8 encoding"),
        (b"", "file is empty"),
        (b"\n", "line 1: empty lines are not allowed"),
        (b"not-json\n", "line 1: invalid JSON"),
        (b"[1, 2, 3]\n", "line 1: each line must contain a JSON object"),
        (b'{"id":"case-1","input":"Question"}\n', "missing required fields: expected_output"),
    ],
)
def test_validate_jsonl_reports_file_and_line(content, expected_error):
    errors = validate_jsonl(content, "invalid.jsonl")

    assert len(errors) == 1
    assert errors[0].startswith("invalid.jsonl:")
    assert expected_error in errors[0]


@pytest.mark.parametrize(
    "field, value, expected_error",
    [
        ("id", True, "field 'id' must be a string or integer"),
        ("input", 123, "field 'input' must be a string"),
        (
            "expected_output",
            ["answer", 2],
            "field 'expected_output' must be a string or list of strings",
        ),
        (
            "expected_output",
            {"answer": "value"},
            "field 'expected_output' must be a string or list of strings",
        ),
    ],
)
def test_validate_jsonl_rejects_invalid_required_field_types(field, value, expected_error):
    record = {"id": "case-1", "input": "Question", "expected_output": "Answer"}
    record[field] = value

    errors = validate_jsonl((json.dumps(record) + "\n").encode(), "types.jsonl")

    assert errors == [f"types.jsonl: line 1: {expected_error}"]


def test_validate_jsonl_rejects_duplicate_ids_across_files():
    seen_ids = {}

    assert (
        validate_jsonl(
            b'{"id":1,"input":"Question","expected_output":"Answer"}\n',
            "first.jsonl",
            seen_ids,
        )
        == []
    )

    errors = validate_jsonl(
        b'{"id":1,"input":"Other","expected_output":"Result"}\n',
        "second.jsonl",
        seen_ids,
    )

    assert errors == ["second.jsonl: line 1: duplicate id 1 (first seen in first.jsonl at line 1)"]


def test_validate_jsonl_rejects_duplicate_ids_within_one_file():
    content = (
        b'{"id":"case-1","input":"Question","expected_output":"Answer"}\n'
        b'{"id":"case-1","input":"Other","expected_output":"Result"}\n'
    )

    errors = validate_jsonl(content, "duplicates.jsonl")

    assert errors == ["duplicates.jsonl: line 2: duplicate id 'case-1' (first seen in duplicates.jsonl at line 1)"]
