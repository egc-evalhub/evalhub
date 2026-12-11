import logging
import uuid

from flask import (
    abort,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from flask_login import current_user, login_required

from app.features.dataset import dataset_bp
from app.features.dataset.forms import DataSetForm
from app.features.dataset.repositories import AmbiguousDOIError
from app.features.dataset.services import (
    DataSetService,
    DataSetVersionService,
    DOIMappingService,
    DOIResolutionService,
    DraftFileError,
    DraftFileService,
    DraftVersionError,
    DSDownloadRecordService,
    DSMetaDataService,
    DSViewRecordService,
    VersionPublicationService,
)

logger = logging.getLogger(__name__)


dataset_service = DataSetService()
dsmetadata_service = DSMetaDataService()
doi_mapping_service = DOIMappingService()
ds_view_record_service = DSViewRecordService()
version_service = DataSetVersionService()
draft_file_service = DraftFileService()
publication_service = VersionPublicationService()
doi_mapping_service = DOIMappingService()
doi_resolution_service = DOIResolutionService()


def _render_dataset(dataset, version=None):
    version = version or dataset.current_version()
    previews = dataset_service.get_eval_previews(dataset, version) if dataset.is_eval() else {}
    stats = dataset_service.get_eval_stats(dataset, version) if dataset.is_eval() else None
    previous_version, next_version = version_service.get_navigation(dataset, version)
    return render_template(
        "dataset/view_dataset.html",
        dataset=dataset,
        version=version,
        previews=previews,
        stats=stats,
        previous_version=previous_version,
        next_version=next_version,
    )


@dataset_bp.route("/dataset/upload", methods=["GET"])
@login_required
def create_dataset():
    return render_template("dataset/upload_dataset.html", form=DataSetForm())


@dataset_bp.route("/dataset/upload", methods=["POST"])
@login_required
def upload_dataset():
    form = DataSetForm()
    if not form.validate_on_submit():
        return jsonify({"message": form.errors}), 400

    result = dataset_service.upload_dataset(form=form, current_user=current_user)
    return jsonify({"status": result["status"], "message": result["message"]}), result["code"]


@dataset_bp.route("/dataset/list", methods=["GET", "POST"])
@login_required
def list_dataset():
    return render_template(
        "dataset/list_datasets.html",
        datasets=dataset_service.get_synchronized(current_user.id),
        local_datasets=dataset_service.get_unsynchronized(current_user.id),
    )


@dataset_bp.route("/dataset/file/upload", methods=["POST"])
@login_required
def upload():
    files = request.files.getlist("file") + request.files.getlist("files")
    result = dataset_service.save_temp_files(files, current_user)
    payload = {"message": result["message"]}
    if "filename" in result:
        payload["filename"] = result["filename"]
    if "filenames" in result:
        payload["filenames"] = result["filenames"]
    if "errors" in result:
        payload["errors"] = result["errors"]
    return jsonify(payload), result["code"]


@dataset_bp.route("/dataset/file/delete", methods=["POST"])
@login_required
def delete():
    filename = (request.get_json() or {}).get("file")
    result = dataset_service.delete_temp_file(filename, current_user)
    payload = {k: result[k] for k in ("message", "error") if k in result}
    return jsonify(payload), result["code"]


def _send_archive(dataset, version=None):
    tmp_dir, zip_name = dataset_service.build_download_archive(dataset, version)

    cookie = request.cookies.get("download_cookie") or str(uuid.uuid4())
    resp = make_response(send_from_directory(tmp_dir, zip_name, as_attachment=True, mimetype="application/zip"))
    if not request.cookies.get("download_cookie"):
        # Two years, matching hubfile: a session cookie made the download
        # dedupe reset whenever the browser closed.
        resp.set_cookie("download_cookie", cookie, max_age=60 * 60 * 24 * 365 * 2)

    DSDownloadRecordService().record_download(current_user, dataset.id, cookie)
    return resp


@dataset_bp.route("/dataset/download/<int:dataset_id>", methods=["GET"])
def download_dataset(dataset_id):
    return _send_archive(dataset_service.get_or_404(dataset_id))


@dataset_bp.route("/doi/<path:doi>/", methods=["GET"])
def subdomain_index(doi):

    # An old DOI that was replaced keeps working: redirect to its new DOI.
    new_doi = doi_mapping_service.get_new_doi(doi)
    if new_doi:
        return redirect(url_for("dataset.subdomain_index", doi=new_doi), code=302)

    try:
        resolved = doi_resolution_service.resolve(doi)
    except AmbiguousDOIError as exc:
        # Never guess: any choice could open someone else's dataset. Repair the data
        # with ``flask dataset-dois check`` instead.
        logger.error("Cannot resolve DOI: %s", exc)
        abort(409, description=f"DOI {doi} is assigned to more than one dataset.")
    if resolved is None:
        abort(404)

    # The concept DOI opens the latest version under its own DOI, as Zenodo does.
    latest_doi = resolved.version.get_doi()
    if resolved.is_concept and latest_doi and latest_doi != doi:
        return redirect(url_for("dataset.subdomain_index", doi=latest_doi), code=302)

    dataset = resolved.dataset
    user_cookie = ds_view_record_service.create_cookie(dataset=dataset)
    resp = make_response(_render_dataset(dataset, resolved.version))
    resp.set_cookie("view_cookie", user_cookie, max_age=60 * 60 * 24 * 365 * 2)

    return resp


@dataset_bp.route("/dataset/unsynchronized/<int:dataset_id>/", methods=["GET"])
@login_required
def get_unsynchronized_dataset(dataset_id):

    # Get dataset
    dataset = dataset_service.get_unsynchronized_dataset(current_user.id, dataset_id)

    if not dataset:
        abort(404)

    return _render_dataset(dataset)


@dataset_bp.route("/dataset/<int:dataset_id>/versions/<int:version_number>", methods=["GET"])
def get_version(dataset_id, version_number):
    dataset = dataset_service.get_or_404(dataset_id)
    try:
        version = version_service.get_visible(dataset, current_user, version_number)
    except DraftVersionError as exc:
        return jsonify({"message": str(exc)}), exc.code
    return jsonify({"version": version.to_detail_dict()})


@dataset_bp.route("/dataset/<int:dataset_id>/versions/<int:version_number>/view", methods=["GET"])
def view_version(dataset_id, version_number):
    dataset = dataset_service.get_or_404(dataset_id)
    try:
        version = version_service.get_visible(dataset, current_user, version_number)
    except DraftVersionError as exc:
        abort(exc.code)
    return _render_dataset(dataset, version)


@dataset_bp.route("/dataset/<int:dataset_id>/versions", methods=["GET"])
def get_version_history(dataset_id):
    dataset = dataset_service.get_or_404(dataset_id)
    history = version_service.get_history(dataset)
    is_owner = current_user.is_authenticated and current_user.id == dataset.user_id
    if not history["versions"] and not is_owner:
        abort(404)

    latest = dataset.latest_published_version()
    dataset_title = latest.ds_meta_data.title if latest else dataset.name()
    return render_template(
        "dataset/version_history.html",
        dataset=dataset,
        dataset_title=dataset_title,
        history=history,
    )


@dataset_bp.route("/dataset/<int:dataset_id>/versions/<int:version_number>/download", methods=["GET"])
def download_version(dataset_id, version_number):
    dataset = dataset_service.get_or_404(dataset_id)
    try:
        version = version_service.get_visible(dataset, current_user, version_number)
    except DraftVersionError as exc:
        return jsonify({"message": str(exc)}), exc.code
    return _send_archive(dataset, version)


@dataset_bp.route("/dataset/<int:dataset_id>/versions/draft", methods=["POST"])
@login_required
def create_version_draft(dataset_id):
    dataset = dataset_service.get_or_404(dataset_id)
    data = request.get_json(silent=True) or request.form
    try:
        base_version = int(data.get("base_version"))
    except (TypeError, ValueError):
        return jsonify({"message": "base_version must be the number of the version you start from."}), 400

    try:
        draft = version_service.create_draft(dataset, current_user, base_version, data.get("changelog"))
    except DraftVersionError as exc:
        return jsonify({"message": str(exc)}), exc.code

    return jsonify({"message": f"Draft version {draft.version_number} created.", "version": draft.to_dict()}), 201


def _draft_file_error(exc: DraftFileError):
    payload = {"message": str(exc)}
    if exc.errors:
        payload["errors"] = exc.errors
    return jsonify(payload), exc.code


@dataset_bp.route("/dataset/<int:dataset_id>/versions/<int:version_number>/files", methods=["POST"])
@login_required
def add_draft_file(dataset_id, version_number):
    dataset = dataset_service.get_or_404(dataset_id)
    try:
        hubfile = draft_file_service.add_file(
            dataset, current_user, version_number, request.files.get("file"), request.form.get("split")
        )
    except DraftFileError as exc:
        return _draft_file_error(exc)
    return jsonify({"message": f"{hubfile.name} added to version {version_number}.", "file": hubfile.to_dict()}), 201


@dataset_bp.route(
    "/dataset/<int:dataset_id>/versions/<int:version_number>/files/<int:file_id>/replace", methods=["POST"]
)
@login_required
def replace_draft_file(dataset_id, version_number, file_id):
    dataset = dataset_service.get_or_404(dataset_id)
    try:
        hubfile = draft_file_service.replace_file(
            dataset, current_user, version_number, file_id, request.files.get("file")
        )
    except DraftFileError as exc:
        return _draft_file_error(exc)
    return jsonify({"message": f"{hubfile.name} replaced in version {version_number}.", "file": hubfile.to_dict()})


@dataset_bp.route("/dataset/<int:dataset_id>/versions/<int:version_number>/files/<int:file_id>", methods=["DELETE"])
@login_required
def remove_draft_file(dataset_id, version_number, file_id):
    dataset = dataset_service.get_or_404(dataset_id)
    try:
        draft_file_service.remove_file(dataset, current_user, version_number, file_id)
    except DraftFileError as exc:
        return _draft_file_error(exc)
    return jsonify({"message": f"File {file_id} removed from version {version_number}."})


@dataset_bp.route("/dataset/<int:dataset_id>/versions/<int:version_number>/publish", methods=["POST"])
@login_required
def publish_version(dataset_id, version_number):
    dataset = dataset_service.get_or_404(dataset_id)
    try:
        version = publication_service.publish(dataset, current_user, version_number)
    except DraftFileError as exc:
        return _draft_file_error(exc)
    return jsonify(
        {"message": f"Version {version_number} published with DOI {version.version_doi}.", "version": version.to_dict()}
    )
