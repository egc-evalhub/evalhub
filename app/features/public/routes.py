import logging

from flask import render_template

from app.features.dataset.services import DataSetService
from app.features.featuremodel.services import FeatureModelService
from app.features.hubfile.models import FileType
from app.features.hubfile.services import HubfileService
from app.features.public import public_bp

logger = logging.getLogger(__name__)

dataset_service = DataSetService()
feature_model_service = FeatureModelService()
hubfile_service = HubfileService()


@public_bp.route("/")
def index():
    logger.info("Access index")
    return render_template(
        "public/index.html",
        datasets=dataset_service.latest_synchronized(),
        datasets_counter=dataset_service.count_synchronized_datasets(),
        eval_datasets_counter=dataset_service.count_synchronized_eval_datasets(),
        feature_models_counter=feature_model_service.count_feature_models(),
        total_dataset_downloads=dataset_service.total_dataset_downloads(),
        # Feature models are the UVL files: views and downloads of JSONL files are not counted here.
        total_feature_model_downloads=hubfile_service.total_hubfile_downloads(FileType.UVL),
        total_dataset_views=dataset_service.total_dataset_views(),
        total_feature_model_views=hubfile_service.total_hubfile_views(FileType.UVL),
    )
