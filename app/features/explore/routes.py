from flask import jsonify, render_template, request

from app.features.dataset.models import EvalTaskType
from app.features.explore import explore_bp
from app.features.explore.forms import ExploreForm
from app.features.explore.services import ExploreService

explore_service = ExploreService()


@explore_bp.route("/explore", methods=["GET"])
def index():
    return render_template(
        "explore/index.html",
        form=ExploreForm(),
        query=request.args.get("query", ""),
        available_tags=explore_service.available_tags(),
        eval_task_types=list(EvalTaskType),
        eval_values=explore_service.available_eval_values(),
    )


@explore_bp.route("/explore", methods=["POST"])
def search():
    criteria = request.get_json(silent=True)
    datasets = explore_service.filter(**(criteria if isinstance(criteria, dict) else {}))
    return jsonify([dataset.to_dict() for dataset in datasets])
