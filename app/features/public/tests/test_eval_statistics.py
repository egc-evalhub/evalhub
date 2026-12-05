"""Landing page statistics with EvalHub datasets (#10)."""

import pytest

from app import db
from app.features.auth.models import User
from app.features.dataset.models import DataSet, DataSetType, DSMetaData, PublicationType
from app.features.featuremodel.models import FeatureModel
from app.features.hubfile.models import FileType, Hubfile, HubfileDownloadRecord, HubfileViewRecord

pytestmark = pytest.mark.integration


def _dataset(user, dataset_type, doi):
    meta = DSMetaData(title="D", description="D", publication_type=PublicationType.OTHER, dataset_doi=doi)
    db.session.add(meta)
    db.session.flush()
    dataset = DataSet(user_id=user.id, ds_meta_data_id=meta.id, dataset_type=dataset_type)
    db.session.add(dataset)
    db.session.flush()
    return dataset


def _file(dataset, name, file_type, views, downloads, feature_model=None):
    hubfile = Hubfile(
        name=name,
        checksum="x",
        size=1,
        data_set_id=dataset.id,
        file_type=file_type,
        feature_model_id=feature_model.id if feature_model else None,
    )
    db.session.add(hubfile)
    db.session.flush()
    db.session.add_all([HubfileViewRecord(file_id=hubfile.id, view_cookie=f"{name}-{i}") for i in range(views)])
    db.session.add_all(
        [HubfileDownloadRecord(file_id=hubfile.id, download_cookie=f"{name}-{i}") for i in range(downloads)]
    )


def test_index_does_not_count_eval_files_as_feature_models(test_app, test_client):
    with test_app.app_context():
        user = User(email="owner@example.com", password="ownerpass")
        db.session.add(user)
        db.session.flush()
        uvl = _dataset(user, DataSetType.UVL, "10.1234/uvl")
        feature_model = FeatureModel(data_set_id=uvl.id)
        db.session.add(feature_model)
        db.session.flush()
        _file(uvl, "model.uvl", FileType.UVL, views=2, downloads=3, feature_model=feature_model)
        _file(_dataset(user, DataSetType.EVAL, "10.1234/eval"), "cases.jsonl", FileType.JSONL, views=5, downloads=7)
        _dataset(user, DataSetType.EVAL, None)  # not published, so not counted
        db.session.commit()

    html = test_client.get("/").get_data(as_text=True)

    assert "2 datasets" in html
    assert "1 evaluation datasets" in html
    assert "1 feature models" in html
    assert "2 feature models viewed" in html
    assert "3 feature models downloaded" in html


def test_index_shows_no_eval_datasets_on_an_empty_database(test_client):
    assert "0 evaluation datasets" in test_client.get("/").get_data(as_text=True)
