"""HTTP subset of the Zenodo depositions API used by EvalHub."""

from hmac import compare_digest

from flask import current_app, jsonify, request, url_for

from app.features.fakenodo import fakenodo_bp
from app.features.fakenodo.repositories import (
    DepositionNotFoundError,
    FakenodoStorageError,
    InvalidVersionStateError,
    PublishedDepositionError,
)
from app.features.fakenodo.services import (
    FakenodoService,
    IncompleteDepositionError,
    InvalidDepositionPayloadError,
    InvalidFileUploadError,
)

API_PATH = "/api/deposit/depositions"


@fakenodo_bp.before_request
def require_production_token():
    """Keep local development tokenless and fail closed when exposed in production."""
    if not current_app.config.get("FAKENODO_REQUIRE_AUTH", False):
        return None

    expected_token = current_app.config.get("FAKENODO_ACCESS_TOKEN")
    if not expected_token:
        current_app.logger.error("Fakenodo authentication is required but no access token is configured")
        return (
            jsonify(
                {
                    "error": "configuration_error",
                    "message": "Fakenodo authentication is not configured",
                }
            ),
            503,
        )

    supplied_token = request.args.get("access_token")
    authorization = request.headers.get("Authorization", "")
    if not supplied_token and authorization.startswith("Bearer "):
        supplied_token = authorization.removeprefix("Bearer ").strip()

    if not supplied_token or not compare_digest(supplied_token, expected_token):
        return jsonify({"error": "unauthorized", "message": "A valid access token is required"}), 401
    return None


def _service() -> FakenodoService:
    return FakenodoService(
        current_app.extensions["fakenodo_repository"],
        current_app.config["FAKENODO_FILES_PATH"],
    )


def _with_links(deposition: dict) -> dict:
    result = dict(deposition)
    deposition_id = deposition["id"]
    result["links"] = {
        "self": url_for("fakenodo.get_deposition", deposition_id=deposition_id, _external=True),
        "files": f"{url_for('fakenodo.get_deposition', deposition_id=deposition_id, _external=True)}/files",
        "publish": (
            f"{url_for('fakenodo.get_deposition', deposition_id=deposition_id, _external=True)}/actions/publish"
        ),
        "newversion": (
            f"{url_for('fakenodo.get_deposition', deposition_id=deposition_id, _external=True)}/actions/newversion"
        ),
    }
    if deposition.get("previous_version_id") is not None:
        result["links"]["previous"] = url_for(
            "fakenodo.get_deposition",
            deposition_id=deposition["previous_version_id"],
            _external=True,
        )
    return result


@fakenodo_bp.route(API_PATH, methods=["POST"], strict_slashes=False)
def create_deposition():
    if request.content_length:
        payload = request.get_json(silent=True)
        if payload is None:
            raise InvalidDepositionPayloadError("The request body must contain valid JSON")
    else:
        payload = {}
    deposition = _service().create_deposition(payload)
    return jsonify(_with_links(deposition)), 201


@fakenodo_bp.route(API_PATH, methods=["GET"], strict_slashes=False)
def list_depositions():
    return jsonify([_with_links(deposition) for deposition in _service().list_depositions()])


@fakenodo_bp.route(f"{API_PATH}/<int:deposition_id>", methods=["GET"])
def get_deposition(deposition_id: int):
    return jsonify(_with_links(_service().get_deposition(deposition_id)))


@fakenodo_bp.route(f"{API_PATH}/<int:deposition_id>", methods=["PUT"])
def update_deposition(deposition_id: int):
    payload = request.get_json(silent=True)
    if payload is None:
        raise InvalidDepositionPayloadError("The request body must contain valid JSON")
    return jsonify(_with_links(_service().update_deposition(deposition_id, payload)))


@fakenodo_bp.route(f"{API_PATH}/<int:deposition_id>", methods=["DELETE"])
def delete_deposition(deposition_id: int):
    _service().delete_deposition(deposition_id)
    return "", 204


@fakenodo_bp.route(f"{API_PATH}/<int:deposition_id>/files", methods=["POST"])
def upload_file(deposition_id: int):
    file_metadata = _service().upload_file(
        deposition_id,
        request.files.get("file"),
        request.form.get("name"),
    )
    return jsonify(file_metadata), 201


@fakenodo_bp.route(f"{API_PATH}/<int:deposition_id>/files/<file_id>", methods=["DELETE"])
def delete_file(deposition_id: int, file_id: str):
    _service().delete_file(deposition_id, file_id)
    return "", 204


@fakenodo_bp.route(f"{API_PATH}/<int:deposition_id>/actions/publish", methods=["POST"])
def publish_deposition(deposition_id: int):
    return jsonify(_service().publish_deposition(deposition_id)), 202


@fakenodo_bp.route(f"{API_PATH}/<int:deposition_id>/actions/newversion", methods=["POST"])
def create_new_version(deposition_id: int):
    return jsonify(_with_links(_service().create_new_version(deposition_id))), 201


@fakenodo_bp.errorhandler(InvalidDepositionPayloadError)
def invalid_payload(error):
    return jsonify({"error": "invalid_payload", "message": str(error)}), 400


@fakenodo_bp.errorhandler(InvalidFileUploadError)
def invalid_file_upload(error):
    return jsonify({"error": "invalid_file_upload", "message": str(error)}), 400


@fakenodo_bp.errorhandler(IncompleteDepositionError)
def incomplete_deposition(error):
    return jsonify({"error": "incomplete_deposition", "message": str(error)}), 400


@fakenodo_bp.errorhandler(DepositionNotFoundError)
def deposition_not_found(error):
    return jsonify({"error": "not_found", "message": str(error)}), 404


@fakenodo_bp.errorhandler(PublishedDepositionError)
def published_deposition(error):
    return jsonify({"error": "published_deposition", "message": str(error)}), 409


@fakenodo_bp.errorhandler(InvalidVersionStateError)
def invalid_version_state(error):
    return jsonify({"error": "invalid_version_state", "message": str(error)}), 409


@fakenodo_bp.errorhandler(FakenodoStorageError)
def storage_error(error):
    current_app.logger.error("Fakenodo storage failure: %s", error)
    return jsonify({"error": "storage_error", "message": "Fakenodo storage is unavailable"}), 500
