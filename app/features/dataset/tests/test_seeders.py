"""Seeders of the EvalHub evaluation datasets (#11)."""

import hashlib
import json
import os
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from app.features.auth.seeders import AuthSeeder
from app.features.dataset.models import DataSet, DataSetType, EvalTaskType
from app.features.dataset.seeders import EVAL_DATASETS, EVAL_EXAMPLES_DIR, DataSetSeeder, EvalDataSetSeeder
from app.features.dataset.validators import validate_jsonl
from app.features.hubfile.models import DataSplit, FileType
from app.features.hubfile.services import HubfileService

SAMPLE_FILES = sorted(Path(EVAL_EXAMPLES_DIR).rglob("*.jsonl"))
CASE_KEYS = {"id", "input", "expected_output", "category", "difficulty", "choices"}


def _cases(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()]


def _sample_paths(sample):
    """Every JSONL file the sample uses, in any of its versions."""
    return [Path(EVAL_EXAMPLES_DIR) / file["source"] for file in sample["files"] + sample.get("v2_files", [])]


@pytest.mark.unit
def test_every_sample_file_is_used_by_a_dataset():
    used = {path for sample in EVAL_DATASETS for path in _sample_paths(sample)}

    assert used == set(SAMPLE_FILES)


@pytest.mark.unit
@pytest.mark.parametrize("path", SAMPLE_FILES, ids=lambda path: path.name)
def test_sample_file_is_valid_jsonl(path):
    assert validate_jsonl(path.read_bytes(), path.name) == []
    assert 20 <= len(_cases(path)) <= 40


@pytest.mark.unit
@pytest.mark.parametrize("sample", EVAL_DATASETS, ids=lambda sample: sample["slug"])
def test_sample_cases_follow_the_dataset_schema(sample):
    for files in (sample["files"], sample.get("v2_files", [])):
        seen_ids = {}
        for file in files:
            path = Path(EVAL_EXAMPLES_DIR) / file["source"]
            assert validate_jsonl(path.read_bytes(), file["name"], seen_ids) == []
            for case in _cases(path):
                assert set(case) <= CASE_KEYS
                expected = case["expected_output"]
                assert isinstance(expected, str) and expected.strip()
                assert case["category"] in sample["categories"]
                assert case["difficulty"] in {"easy", "medium", "hard"}
                if "choices" in case:
                    assert len(set(case["choices"])) == len(case["choices"]) > 1
                    assert expected in case["choices"]
                elif sample["task_type"] in (EvalTaskType.CLASSIFICATION, EvalTaskType.MULTIPLE_CHOICE):
                    pytest.fail(f"{file['source']}: case {case['id']} has no choices")


@pytest.fixture
def seeded(test_client, clean_database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_client.application.app_context():
        AuthSeeder().run()
        EvalDataSetSeeder().run()
    return test_client


def _by_slug(slug):
    datasets = [dataset for dataset in DataSet.query.all() if dataset.concept_doi == f"10.1234/eval-{slug}"]
    assert len(datasets) == 1
    return datasets[0]


def _assert_stored(dataset, hubfile, source):
    content = (Path(EVAL_EXAMPLES_DIR) / source).read_bytes()
    path = HubfileService().get_path_by_hubfile(hubfile)
    assert path.startswith(os.environ["WORKING_DIR"])
    assert Path(path).read_bytes() == content
    assert hubfile.checksum == hashlib.md5(content).hexdigest()
    assert hubfile.size == len(content)
    assert hubfile.file_type == FileType.JSONL
    assert hubfile.data_set_id == dataset.id
    assert hubfile.feature_model_id is None
    assert hubfile.eval_meta_data.record_count == len(content.splitlines())


@pytest.mark.integration
def test_seeder_creates_published_eval_datasets_with_their_files(seeded):
    with seeded.application.app_context():
        assert DataSet.query.count() == len(EVAL_DATASETS) == 5
        for sample in EVAL_DATASETS:
            dataset = _by_slug(sample["slug"])
            assert dataset.dataset_type == DataSetType.EVAL
            assert dataset.ds_meta_data.title == sample["title"]
            assert dataset.ds_meta_data.description
            assert dataset.ds_meta_data.tags
            assert dataset.ds_meta_data.authors
            assert dataset.ds_meta_data.dataset_doi == f"10.1234/eval-{sample['slug']}.v1"
            assert dataset.eval_meta_data.task_type == sample["task_type"]
            assert dataset.eval_meta_data.get_languages() == sample["languages"]
            assert dataset.eval_meta_data.get_evaluation_metrics() == sample["metrics"]
            assert dataset.eval_meta_data.get_categories() == sample["categories"]

            first = dataset.versions[0]
            assert first.is_published()
            assert first.version_doi == dataset.ds_meta_data.dataset_doi
            assert [file.name for file in first.files] == [file["name"] for file in sample["files"]]
            for hubfile, file in zip(first.files, sample["files"]):
                _assert_stored(dataset, hubfile, file["source"])
                assert hubfile.eval_meta_data.split == file["split"]


@pytest.mark.integration
def test_seeder_publishes_a_second_version_of_one_dataset(seeded):
    with seeded.application.app_context():
        versioned = [sample for sample in EVAL_DATASETS if "v2_files" in sample]
        assert len(versioned) == 1
        sample = versioned[0]
        dataset = _by_slug(sample["slug"])

        assert [version.version_number for version in dataset.versions] == [1, 2]
        second = dataset.latest_published_version()
        assert second.version_number == 2
        assert second.version_doi == f"10.1234/eval-{sample['slug']}.v2"
        assert second.changelog
        assert [file.name for file in dataset.files()] == [file["name"] for file in sample["v2_files"]]
        for hubfile, file in zip(dataset.files(), sample["v2_files"]):
            assert hubfile.stored_version == 2
            _assert_stored(dataset, hubfile, file["source"])
        for hubfile, file in zip(dataset.versions[0].files, sample["files"]):
            _assert_stored(dataset, hubfile, file["source"])


@pytest.mark.integration
def test_one_dataset_has_train_and_test_splits(seeded):
    with seeded.application.app_context():
        dataset = _by_slug("product-review-sentiment")

        assert [file.eval_meta_data.split for file in dataset.files()] == [DataSplit.TRAIN, DataSplit.TEST]


@pytest.mark.integration
def test_seeded_datasets_can_be_viewed_and_downloaded(seeded):
    with seeded.application.app_context():
        datasets = [
            (dataset.id, dataset.ds_meta_data.dataset_doi, [(file.name, file.size) for file in dataset.files()])
            for dataset in DataSet.query.all()
        ]

    for dataset_id, doi, files in datasets:
        view = seeded.get(f"/doi/{doi}/")
        download = seeded.get(f"/dataset/download/{dataset_id}")

        assert view.status_code == 200
        assert "Evaluation metadata" in view.get_data(as_text=True)
        assert download.status_code == 200
        with ZipFile(BytesIO(download.data)) as archive:
            assert sorted((Path(item.filename).name, item.file_size) for item in archive.infolist()) == sorted(files)


@pytest.mark.integration
def test_eval_seeder_runs_after_the_uvl_seeder(test_client, clean_database, monkeypatch, tmp_path):
    examples = Path(__file__).resolve().parents[1] / "uvl_examples"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    (tmp_path / "app" / "features" / "dataset").mkdir(parents=True)
    (tmp_path / "app" / "features" / "dataset" / "uvl_examples").symlink_to(examples)

    seeders = sorted([EvalDataSetSeeder(), DataSetSeeder(), AuthSeeder()], key=lambda seeder: seeder.priority)
    with test_client.application.app_context():
        for seeder in seeders:
            seeder.run()

        assert [type(seeder) for seeder in seeders] == [AuthSeeder, DataSetSeeder, EvalDataSetSeeder]
        assert DataSet.query.filter_by(dataset_type=DataSetType.UVL).count() == 4
        assert DataSet.query.filter_by(dataset_type=DataSetType.EVAL).count() == 5


@pytest.mark.integration
def test_eval_seeder_needs_the_seeded_users(test_client, clean_database):
    with test_client.application.app_context():
        with pytest.raises(Exception, match="seed users first"):
            EvalDataSetSeeder().run()
