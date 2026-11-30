from datetime import datetime, timezone

import pytest

from app import db
from app.features.auth.models import User
from app.features.dataset.models import (
    DataSet,
    DataSetType,
    DSMetaData,
    EvalMetaData,
    EvalTaskType,
    PublicationType,
)
from app.features.dataset.repositories import DataSetRepository, EvalMetaDataRepository
from app.features.featuremodel.models import FeatureModel
from app.features.hubfile.models import DataSplit, EvalFileMetaData, FileType, Hubfile
from app.features.hubfile.repositories import EvalFileMetaDataRepository, HubfileRepository


def _user(email="owner@example.com"):
    user = User(email=email, password="ownerpass")
    db.session.add(user)
    db.session.flush()
    return user


def _dataset(user, dataset_type=None, title="Sample dataset"):
    meta = DSMetaData(title=title, description="Description", publication_type=PublicationType.OTHER)
    db.session.add(meta)
    db.session.flush()
    dataset = DataSet(user_id=user.id, ds_meta_data_id=meta.id)
    if dataset_type is not None:
        dataset.dataset_type = dataset_type
    db.session.add(dataset)
    db.session.flush()
    return dataset


def _uvl_file(dataset, name="model.uvl", size=100):
    """Create a UVL file the way UVLHub did: only through its FeatureModel."""
    feature_model = FeatureModel(data_set_id=dataset.id)
    db.session.add(feature_model)
    db.session.flush()
    hubfile = Hubfile(name=name, checksum="uvl-checksum", size=size, feature_model_id=feature_model.id)
    db.session.add(hubfile)
    db.session.flush()
    return hubfile


def _jsonl_file(dataset, name="test.jsonl", size=200):
    hubfile = Hubfile(name=name, checksum="jsonl-checksum", size=size, data_set_id=dataset.id)
    db.session.add(hubfile)
    db.session.flush()
    return hubfile


# --------------------------------------------------------------------- unit


@pytest.mark.unit
@pytest.mark.parametrize(
    "filename, expected",
    [
        ("data.jsonl", FileType.JSONL),
        ("DATA.JSONL", FileType.JSONL),
        ("model.uvl", FileType.UVL),
        ("model", FileType.UVL),
        (None, FileType.UVL),
    ],
)
def test_file_type_is_inferred_from_the_extension(filename, expected):
    assert FileType.from_filename(filename) == expected


@pytest.mark.unit
def test_eval_meta_data_splits_comma_separated_fields():
    meta = EvalMetaData(
        task_type=EvalTaskType.QUESTION_ANSWERING,
        languages="es, en,",
        evaluation_metrics="exact_match,f1",
        categories=None,
    )

    assert meta.to_dict() == {
        "task_type": "question_answering",
        "languages": ["es", "en"],
        "evaluation_metrics": ["exact_match", "f1"],
        "categories": [],
        "license": None,
        "source_url": None,
    }


@pytest.mark.unit
def test_eval_file_meta_data_stores_detected_fields_as_sorted_json():
    meta = EvalFileMetaData(split=DataSplit.TRAIN, record_count=3)
    meta.set_detected_fields({"input", "id", "expected_output"})

    assert meta.detected_fields == '["expected_output", "id", "input"]'
    assert meta.get_detected_fields() == ["expected_output", "id", "input"]
    assert meta.to_dict()["split"] == "train"


# --------------------------------------------------------- UVL compatibility


@pytest.mark.repository
def test_existing_datasets_default_to_uvl(test_app, clean_database):
    with test_app.app_context():
        dataset = _dataset(_user())
        db.session.commit()

        assert dataset.dataset_type == DataSetType.UVL
        assert dataset.is_uvl() and not dataset.is_eval()


@pytest.mark.repository
def test_uvl_file_created_through_its_feature_model_gets_dataset_and_type(test_app, clean_database):
    with test_app.app_context():
        dataset = _dataset(_user())
        hubfile = _uvl_file(dataset)
        db.session.commit()

        assert hubfile.data_set_id == dataset.id
        assert hubfile.file_type == FileType.UVL
        assert hubfile.feature_model is not None


@pytest.mark.repository
def test_uvl_dataset_counts_files_and_sizes_as_before(test_app, clean_database):
    with test_app.app_context():
        dataset = _dataset(_user())
        _uvl_file(dataset, name="a.uvl", size=100)
        _uvl_file(dataset, name="b.uvl", size=924)
        db.session.commit()
        db.session.expire_all()

        dataset = db.session.get(DataSet, dataset.id)
        assert dataset.get_files_count() == 2
        assert dataset.get_file_total_size() == 1024
        assert [f.name for f in dataset.files()] == ["a.uvl", "b.uvl"]


# ------------------------------------------------------------ eval datasets


@pytest.mark.repository
def test_jsonl_file_belongs_to_the_dataset_without_a_feature_model(test_app, clean_database):
    with test_app.app_context():
        dataset = _dataset(_user(), dataset_type=DataSetType.EVAL)
        hubfile = _jsonl_file(dataset)
        db.session.commit()

        assert hubfile.feature_model_id is None
        assert hubfile.file_type == FileType.JSONL
        assert dataset.is_eval()
        assert dataset.get_files_count() == 1
        assert dataset.feature_models == []


@pytest.mark.repository
def test_file_size_supports_files_bigger_than_2_gib(test_app, clean_database):
    with test_app.app_context():
        dataset = _dataset(_user(), dataset_type=DataSetType.EVAL)
        hubfile = _jsonl_file(dataset, size=3 * 1024**3)
        db.session.commit()
        db.session.expire_all()

        assert db.session.get(Hubfile, hubfile.id).size == 3 * 1024**3


@pytest.mark.repository
def test_hubfile_repository_resolves_dataset_and_owner_of_a_jsonl_file(test_app, clean_database):
    with test_app.app_context():
        user = _user(email="eval-owner@example.com")
        dataset = _dataset(user, dataset_type=DataSetType.EVAL)
        hubfile = _jsonl_file(dataset)
        db.session.commit()

        repository = HubfileRepository()
        assert repository.get_dataset_by_hubfile(hubfile).id == dataset.id
        assert repository.get_owner_user_by_hubfile(hubfile).id == user.id
        assert [f.id for f in repository.get_by_dataset(dataset.id)] == [hubfile.id]


@pytest.mark.repository
def test_eval_metadata_is_stored_and_serialized(test_app, clean_database):
    with test_app.app_context():
        dataset = _dataset(_user(), dataset_type=DataSetType.EVAL)
        dataset.eval_meta_data = EvalMetaData(
            task_type=EvalTaskType.CLASSIFICATION,
            languages="es",
            evaluation_metrics="accuracy",
            license="CC-BY-4.0",
        )
        hubfile = _jsonl_file(dataset)
        hubfile.eval_meta_data = EvalFileMetaData(
            split=DataSplit.TEST, record_count=42, validated_at=datetime.now(timezone.utc)
        )
        hubfile.eval_meta_data.set_detected_fields(["id", "input", "expected_output"])
        db.session.commit()
        db.session.expire_all()

        stored = EvalMetaDataRepository().get_by_dataset(dataset.id)
        assert stored.task_type == EvalTaskType.CLASSIFICATION
        assert stored.license == "CC-BY-4.0"

        file_meta = EvalFileMetaDataRepository().get_by_file(hubfile.id)
        assert file_meta.record_count == 42
        assert file_meta.split == DataSplit.TEST
        assert file_meta.file.id == hubfile.id


@pytest.mark.repository
def test_to_dict_exposes_type_files_and_eval_metadata(test_app, clean_database):
    with test_app.test_request_context():
        dataset = _dataset(_user(), dataset_type=DataSetType.EVAL)
        dataset.eval_meta_data = EvalMetaData(task_type=EvalTaskType.GENERATION, languages="en")
        _jsonl_file(dataset, name="train.jsonl")
        db.session.commit()

        data = dataset.to_dict()

        assert data["dataset_type"] == "eval"
        assert data["files_count"] == 1
        assert data["files"][0]["name"] == "train.jsonl"
        assert data["files"][0]["file_type"] == "jsonl"
        assert data["eval_meta_data"]["task_type"] == "generation"


@pytest.mark.repository
def test_uvl_to_dict_keeps_its_previous_keys(test_app, clean_database):
    with test_app.test_request_context():
        dataset = _dataset(_user())
        _uvl_file(dataset)
        db.session.commit()

        data = dataset.to_dict()

        assert data["dataset_type"] == "uvl"
        assert data["eval_meta_data"] is None
        for key in ("title", "id", "files", "files_count", "total_size_in_bytes", "download", "zenodo"):
            assert key in data


@pytest.mark.repository
def test_deleting_an_eval_dataset_removes_its_files_and_metadata(test_app, clean_database):
    with test_app.app_context():
        dataset = _dataset(_user(), dataset_type=DataSetType.EVAL)
        dataset.eval_meta_data = EvalMetaData(task_type=EvalTaskType.OTHER, languages="en")
        hubfile = _jsonl_file(dataset)
        hubfile.eval_meta_data = EvalFileMetaData(record_count=1)
        db.session.commit()

        db.session.delete(dataset)
        db.session.commit()

        assert Hubfile.query.count() == 0
        assert EvalMetaData.query.count() == 0
        assert EvalFileMetaData.query.count() == 0


@pytest.mark.repository
def test_deleting_a_uvl_dataset_still_removes_its_files(test_app, clean_database):
    with test_app.app_context():
        dataset = _dataset(_user())
        _uvl_file(dataset)
        db.session.commit()

        db.session.delete(dataset)
        db.session.commit()

        assert Hubfile.query.count() == 0
        assert FeatureModel.query.count() == 0


@pytest.mark.repository
def test_count_by_type(test_app, clean_database):
    with test_app.app_context():
        user = _user()
        _dataset(user, title="uvl 1")
        _dataset(user, title="uvl 2")
        _dataset(user, dataset_type=DataSetType.EVAL, title="eval")
        db.session.commit()

        repository = DataSetRepository()
        assert repository.count_by_type(DataSetType.UVL) == 2
        assert repository.count_by_type(DataSetType.EVAL) == 1
