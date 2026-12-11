import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
import uuid
from datetime import date, datetime, timezone
from typing import NamedTuple, Optional

from flask import request
from splent_framework.services.BaseService import BaseService
from sqlalchemy.exc import IntegrityError
from werkzeug.utils import secure_filename

from app.features.auth.services import AuthenticationService
from app.features.dataset.eval_stats import compute_eval_stats
from app.features.dataset.models import (
    Author,
    DataSet,
    DataSetType,
    DataSetVersion,
    DataSetVersionState,
    DSMetaData,
    DSMetrics,
    DSViewRecord,
    EvalMetaData,
)
from app.features.dataset.repositories import (
    AmbiguousDOIError,
    AuthorRepository,
    DataSetRepository,
    DataSetVersionRepository,
    DOIMappingRepository,
    DSDownloadRecordRepository,
    DSMetaDataRepository,
    DSViewRecordRepository,
)
from app.features.dataset.validators import validate_jsonl
from app.features.featuremodel.repositories import FeatureModelRepository, FMMetaDataRepository
from app.features.hubfile.models import (
    DataSplit,
    EvalFileMetaData,
    FileType,
    Hubfile,
    HubfileDownloadRecord,
    HubfileViewRecord,
)
from app.features.hubfile.repositories import (
    HubfileDownloadRecordRepository,
    HubfileRepository,
    HubfileViewRecordRepository,
)
from app.features.hubfile.services import HubfileService

logger = logging.getLogger(__name__)

VERSION_FOLDER = re.compile(r"v\d+")


def calculate_checksum_and_size(file_path):
    file_size = os.path.getsize(file_path)
    with open(file_path, "rb") as file:
        content = file.read()
        hash_md5 = hashlib.md5(content).hexdigest()
        return hash_md5, file_size


class DataSetService(BaseService):
    def __init__(self):
        super().__init__(DataSetRepository())
        self.feature_model_repository = FeatureModelRepository()
        self.author_repository = AuthorRepository()
        self.dsmetadata_repository = DSMetaDataRepository()
        self.fmmetadata_repository = FMMetaDataRepository()
        self.dsdownloadrecord_repository = DSDownloadRecordRepository()
        self.hubfiledownloadrecord_repository = HubfileDownloadRecordRepository()
        self.hubfilerepository = HubfileRepository()
        self.dsviewrecord_repostory = DSViewRecordRepository()
        self.hubfileviewrecord_repository = HubfileViewRecordRepository()

    def move_files(self, dataset: DataSet):
        """Move every persisted dataset file from staging into local storage."""
        current_user = AuthenticationService().get_authenticated_user()
        source_dir = current_user.temp_folder()

        working_dir = os.getenv("WORKING_DIR", "")
        dest_dir = os.path.join(working_dir, "uploads", f"user_{current_user.id}", f"dataset_{dataset.id}")

        os.makedirs(dest_dir, exist_ok=True)

        for hubfile in dataset.files():
            shutil.move(os.path.join(source_dir, hubfile.name), dest_dir)

    def get_synchronized(self, current_user_id: int) -> DataSet:
        return self.repository.get_synchronized(current_user_id)

    def get_unsynchronized(self, current_user_id: int) -> DataSet:
        return self.repository.get_unsynchronized(current_user_id)

    def get_unsynchronized_dataset(self, current_user_id: int, dataset_id: int) -> DataSet:
        return self.repository.get_unsynchronized_dataset(current_user_id, dataset_id)

    def latest_synchronized(self):
        return self.repository.latest_synchronized()

    def count_synchronized_datasets(self):
        return self.repository.count_synchronized_datasets()

    def count_authors(self) -> int:
        return self.author_repository.count()

    def count_dsmetadata(self) -> int:
        return self.dsmetadata_repository.count()

    def total_dataset_downloads(self) -> int:
        return self.dsdownloadrecord_repository.total_dataset_downloads()

    def total_dataset_views(self) -> int:
        return self.dsviewrecord_repostory.total_dataset_views()

    def create_from_form(self, form, current_user) -> DataSet:
        # Checked before anything is saved, so a bad file leaves no half-created dataset behind.
        eval_files = self._read_eval_files(form, current_user) if form.is_eval() else []
        main_author = {
            "name": f"{current_user.profile.surname}, {current_user.profile.name}",
            "affiliation": current_user.profile.affiliation,
            "orcid": current_user.profile.orcid,
        }
        try:
            logger.info(f"Creating dsmetadata...: {form.get_dsmetadata()}")
            dsmetadata = self.dsmetadata_repository.create(**form.get_dsmetadata())
            for author_data in [main_author] + form.get_authors():
                author = self.author_repository.create(commit=False, ds_meta_data_id=dsmetadata.id, **author_data)
                dsmetadata.authors.append(author)

            dataset = self.create(
                commit=False,
                user_id=current_user.id,
                ds_meta_data_id=dsmetadata.id,
                dataset_type=DataSetType.EVAL if form.is_eval() else DataSetType.UVL,
            )
            if form.is_eval():
                self._add_eval_content(dataset, form, current_user, eval_files)

            for feature_model in form.feature_models:
                uvl_filename = feature_model.uvl_filename.data
                fmmetadata = self.fmmetadata_repository.create(commit=False, **feature_model.get_fmmetadata())
                for author_data in feature_model.get_authors():
                    author = self.author_repository.create(commit=False, fm_meta_data_id=fmmetadata.id, **author_data)
                    fmmetadata.authors.append(author)

                fm = self.feature_model_repository.create(
                    commit=False, data_set_id=dataset.id, fm_meta_data_id=fmmetadata.id
                )

                # associated files in feature model
                file_path = os.path.join(current_user.temp_folder(), uvl_filename)
                checksum, size = calculate_checksum_and_size(file_path)

                file = self.hubfilerepository.create(
                    commit=False,
                    name=uvl_filename,
                    checksum=checksum,
                    size=size,
                    data_set_id=dataset.id,
                    feature_model_id=fm.id,
                    file_type=FileType.UVL,
                )
                fm.files.append(file)
            self.repository.session.commit()
        except Exception as exc:
            logger.info(f"Exception creating dataset from form...: {exc}")
            self.repository.session.rollback()
            raise exc
        return dataset

    @staticmethod
    def _read_eval_files(form, current_user) -> list[tuple[str, DataSplit, bytes]]:
        """Read the temporary JSONL files of the form and validate them together.

        Each upload request was validated on its own, so ids repeated across files are only found here.
        """
        files, errors = [], []
        seen_ids: dict[str, tuple[str, int]] = {}
        for filename, split in form.get_eval_files():
            path = os.path.join(current_user.temp_folder(), filename)
            if not os.path.isfile(path):
                raise ValueError(f"{filename}: the file was not uploaded")
            with open(path, "rb") as file:
                content = file.read()
            errors.extend(validate_jsonl(content, filename, seen_ids))
            files.append((filename, split, content))
        if errors:
            raise ValueError(errors[0])
        return files

    def _add_eval_content(self, dataset: DataSet, form, current_user, files):
        """Add the evaluation metadata and the JSONL files, linked directly to the dataset."""
        dataset.eval_meta_data = EvalMetaData(**form.get_eval_metadata())
        for filename, split, content in files:
            checksum, size = calculate_checksum_and_size(os.path.join(current_user.temp_folder(), filename))
            hubfile = self.hubfilerepository.create(
                commit=False,
                name=filename,
                checksum=checksum,
                size=size,
                data_set_id=dataset.id,
                file_type=FileType.JSONL,
            )
            DraftFileService._fill_eval_metadata(hubfile, content, split)

    def get_eval_previews(self, dataset: DataSet, version: Optional[DataSetVersion] = None) -> dict[int, list[dict]]:
        hubfile_service = HubfileService()
        files = version.files if version is not None else dataset.files()
        return {file.id: hubfile_service.preview_jsonl(file) for file in files if file.is_jsonl()}

    def get_eval_stats(self, dataset: DataSet, version: Optional[DataSetVersion] = None) -> dict:
        hubfile_service = HubfileService()
        files = version.files if version is not None else dataset.files()
        return compute_eval_stats(
            [(file.name, hubfile_service.get_path_by_hubfile(file)) for file in files if file.is_jsonl()]
        )

    def count_synchronized_eval_datasets(self) -> int:
        return self.repository.count_synchronized_datasets(DataSetType.EVAL)

    def update_dsmetadata(self, id, **kwargs):
        return self.dsmetadata_repository.update(id, **kwargs)

    def save_temp_uvl(self, file, current_user) -> dict:
        """Persist an uploaded UVL file under the current user's temp folder.

        Disambiguates collisions by appending ``" (n)"`` until the name is
        free. Returns a result dict the route turns into JSON.
        """
        if not file or not file.filename.endswith(".uvl"):
            return {"status": "error", "code": 400, "message": "No valid file"}

        temp_folder = current_user.temp_folder()
        os.makedirs(temp_folder, exist_ok=True)

        filename = file.filename
        target = os.path.join(temp_folder, filename)
        if os.path.exists(target):
            base, ext = os.path.splitext(filename)
            i = 1
            while os.path.exists(os.path.join(temp_folder, f"{base} ({i}){ext}")):
                i += 1
            filename = f"{base} ({i}){ext}"
            target = os.path.join(temp_folder, filename)

        try:
            file.save(target)
        except Exception as exc:
            return {"status": "error", "code": 500, "message": str(exc)}

        return {
            "status": "ok",
            "code": 200,
            "message": "UVL uploaded and validated successfully",
            "filename": filename,
        }

    def save_temp_files(self, files, current_user) -> dict:
        """Validate and persist one or more UVL or JSONL temporary files.

        Every file is validated before any file is written. JSONL identifiers
        must be unique across the complete request, not only within one file.
        """
        uploads = [file for file in files if file and file.filename]
        if not uploads:
            return {"status": "error", "code": 400, "message": "No valid file"}

        validated_uploads = []
        validation_errors = []
        seen_ids: dict[str, tuple[str, int]] = {}

        for file in uploads:
            filename = secure_filename(file.filename)
            extension = os.path.splitext(filename)[1].lower()

            if not filename or extension not in {".uvl", ".jsonl"}:
                validation_errors.append(f"{file.filename}: unsupported file type")
                continue

            if extension == ".jsonl":
                content = file.stream.read()
                file.stream.seek(0)
                validation_errors.extend(validate_jsonl(content, filename, seen_ids))

            validated_uploads.append((file, filename, extension))

        if validation_errors:
            return {
                "status": "error",
                "code": 400,
                "message": validation_errors[0],
                "errors": validation_errors,
            }

        temp_folder = current_user.temp_folder()
        os.makedirs(temp_folder, exist_ok=True)
        saved_paths = []
        saved_filenames = []

        try:
            for file, original_filename, _extension in validated_uploads:
                filename = original_filename
                target = os.path.join(temp_folder, filename)
                if os.path.exists(target):
                    base, ext = os.path.splitext(filename)
                    index = 1
                    while os.path.exists(os.path.join(temp_folder, f"{base} ({index}){ext}")):
                        index += 1
                    filename = f"{base} ({index}){ext}"
                    target = os.path.join(temp_folder, filename)

                file.save(target)
                saved_paths.append(target)
                saved_filenames.append(filename)
        except Exception as exc:
            for path in saved_paths:
                if os.path.exists(path):
                    os.remove(path)
            return {"status": "error", "code": 500, "message": str(exc)}

        result = {
            "status": "ok",
            "code": 200,
            "message": "Files uploaded and validated successfully",
            "filenames": saved_filenames,
        }
        if len(saved_filenames) == 1:
            result["filename"] = saved_filenames[0]
        return result

    def delete_temp_file(self, filename: str, current_user) -> dict:
        """Remove a previously uploaded dataset file from the user's temp folder."""
        if not filename:
            return {"status": "error", "code": 400, "error": "Error: filename missing"}
        target = os.path.join(current_user.temp_folder(), filename)
        if not os.path.exists(target):
            return {"status": "error", "code": 404, "error": "Error: File not found"}
        os.remove(target)
        return {"status": "ok", "code": 200, "message": "File deleted successfully"}

    def upload_dataset(self, form, current_user) -> dict:
        """End-to-end dataset upload: persist locally, push to Zenodo, clean up.

        Returns a result dict with ``status`` ("ok" | "partial" | "error") and a
        ``message`` summarising what happened. The route layer only needs to
        translate that into a JSON response — none of this orchestration
        belongs in a request handler.
        """
        # ── Persist locally ─────────────────────────────────────────────
        try:
            dataset = self.create_from_form(form=form, current_user=current_user)
            logger.info("Created dataset: %s", dataset)
            self.move_files(dataset)
        except Exception as exc:
            logger.exception("Exception while creating dataset locally: %s", exc)
            return {"status": "error", "code": 400, "message": str(exc)}

        # ── Push to the configured deposition service ───────────────────
        # Imported inside the method to avoid a circular import at module load.
        from app.features.zenodo.services import ZenodoService

        zenodo = ZenodoService()
        try:
            zenodo_data = zenodo.create_new_deposition(dataset) or {}
        except Exception as exc:
            logger.exception("Exception while creating the remote deposition: %s", exc)
            return {
                "status": "partial",
                "code": 200,
                "message": f"Dataset saved locally but remote synchronization failed: {exc}",
            }

        deposition_id = zenodo_data.get("id")
        if deposition_id is None:
            return {
                "status": "partial",
                "code": 200,
                "message": "Dataset saved locally but the remote service returned no deposition id.",
            }

        self.update_dsmetadata(dataset.ds_meta_data_id, deposition_id=deposition_id)
        try:
            for hubfile in dataset.files():
                zenodo.upload_file(
                    deposition_id,
                    hubfile.get_path(),
                    filename=hubfile.name,
                )

            published = zenodo.publish_deposition(deposition_id) or {}
            remote_deposition = zenodo.get_deposition(deposition_id)
            if not remote_deposition.get("submitted"):
                raise Exception("the remote deposition was not published")
            deposition_doi = remote_deposition.get("doi") or published.get("doi")
            concept_doi = remote_deposition.get("conceptdoi") or published.get("conceptdoi")
            if not deposition_doi:
                raise Exception("the published deposition did not return a DOI")

            version_service = DataSetVersionService()
            version_service.ensure_dois_available(dataset, deposition_doi, concept_doi)
            self.update_dsmetadata(dataset.ds_meta_data_id, dataset_doi=deposition_doi)
            if concept_doi:
                self.update(dataset.id, concept_doi=concept_doi)
            version_service.mark_published(version_service.repository.get_by_number(dataset.id, 1), deposition_doi)

        except Exception as exc:
            logger.exception("Exception while publishing deposition %s: %s", deposition_id, exc)
            return {
                "status": "partial",
                "code": 200,
                "message": f"Dataset saved locally but remote publication is incomplete: {exc}",
            }

        # ── Clean up the user's temp folder ─────────────────────────────
        temp_path = current_user.temp_folder()
        if os.path.isdir(temp_path):
            shutil.rmtree(temp_path)

        return {
            "status": "ok",
            "code": 200,
            "message": "Dataset saved locally and published successfully.",
        }

    def build_download_archive(self, dataset: DataSet, version: Optional[DataSetVersion] = None) -> tuple[str, str]:
        """Zip the dataset's uploaded files and return ``(zip_path, filename)``.

        A dataset on its first version zips its upload folder (draft folders left out). Once a
        later major version is published, the archive holds exactly the files of that version.
        With ``version`` (#23) the archive holds exactly the files of that version, so every
        version can still be downloaded as it was published, and is named ``dataset_<id>_v<n>.zip``.

        ``zip_path`` lives under a fresh tempdir; the caller is responsible for
        sending it (usually via ``send_from_directory``) — Linux keeps the
        inode alive until the response stream drains, so the tempdir can be
        left to OS cleanup.
        """
        import tempfile
        from zipfile import ZipFile

        working_dir = os.getenv("WORKING_DIR", "")
        source_dir = os.path.join(working_dir, "uploads", f"user_{dataset.user_id}", f"dataset_{dataset.id}")
        tmp_dir = tempfile.mkdtemp()
        zip_name = (
            f"dataset_{dataset.id}.zip" if version is None else f"dataset_{dataset.id}_v{version.version_number}.zip"
        )
        zip_path = os.path.join(tmp_dir, zip_name)

        current = dataset.current_version()
        with ZipFile(zip_path, "w") as zipf:
            if version is not None:
                self._zip_files(zipf, version.files, zip_name[:-4])
                return tmp_dir, zip_name
            if current is not None and current.is_published() and current.version_number > 1:
                self._zip_files(zipf, dataset.files(), zip_name[:-4])
                return tmp_dir, zip_name
            for subdir, dirs, files in os.walk(source_dir):
                if subdir == source_dir:
                    dirs[:] = [name for name in dirs if not VERSION_FOLDER.fullmatch(name)]
                for filename in files:
                    full_path = os.path.join(subdir, filename)
                    relative_path = os.path.relpath(full_path, source_dir)
                    zipf.write(full_path, arcname=os.path.join(zip_name[:-4], relative_path))

        return tmp_dir, zip_name

    @staticmethod
    def _zip_files(zipf, files: list[Hubfile], folder: str) -> None:
        hubfile_service = HubfileService()
        for file in files:
            path = hubfile_service.get_path_by_hubfile(file)
            if not os.path.isfile(path):
                logger.warning("File %s is missing on disk and was left out of the archive", file.id)
                continue
            zipf.write(path, arcname=os.path.join(folder, file.name))

    @staticmethod
    def doi_url(doi: str) -> str:
        domain = os.getenv("DOMAIN", "localhost")
        return f"http://{domain}/doi/{doi}"

    def get_uvlhub_doi(self, dataset: DataSet) -> str:
        return self.doi_url(dataset.ds_meta_data.dataset_doi)


class DraftVersionError(Exception):
    """A draft version cannot be created. ``code`` is the HTTP status the route answers with."""

    def __init__(self, message: str, code: int = 409):
        super().__init__(message)
        self.code = code


class DOIConflictError(DraftVersionError):
    """The remote service returned a DOI that another dataset already holds."""

    def __init__(self, doi: str, dataset_ids):
        self.doi = doi
        self.dataset_ids = sorted(set(dataset_ids))
        super().__init__(
            f"The remote service returned DOI {doi}, which already belongs to dataset(s) {self.dataset_ids}. "
            "Nothing was saved locally.",
            409,
        )


class DataSetVersionService(BaseService):
    def __init__(self):
        super().__init__(DataSetVersionRepository())
        self.hubfile_repository = HubfileRepository()

    def ensure_dois_available(self, dataset: DataSet, *dois: Optional[str]) -> None:
        """Refuse DOIs that another dataset already holds, as concept DOI or version DOI.

        A DOI names exactly one dataset. Saving a duplicate would make the DOI, and the
        ``All versions`` link built from the concept DOI, open the wrong dataset.
        """
        dataset_repository = DataSetRepository()
        for doi in dict.fromkeys(doi for doi in dois if doi):
            others = dataset_repository.dataset_ids_using_doi(doi) - {dataset.id}
            if others:
                raise DOIConflictError(doi, others)

    def create_draft(
        self, dataset: DataSet, user, base_version_number: int, changelog: Optional[str] = None
    ) -> DataSetVersion:
        """Create draft v(n+1) from the latest published version vn of ``dataset``.

        The draft gets a copy of the metadata and authors of vn and new file rows that
        point to the same files on disk. ``base_version_number`` is the version the user
        started from: if it is no longer the latest published one, the draft is refused.
        """
        if dataset.user_id != user.id:
            raise DraftVersionError("Only the owner of the dataset can create a new version.", code=403)

        published = self.repository.get_latest_published(dataset.id)
        if published is None:
            raise DraftVersionError("The dataset has no published version to start a new one from.")

        latest = self.repository.get_latest(dataset.id)
        if latest.is_draft():
            raise DraftVersionError(f"The dataset already has a draft: version {latest.version_number}.")
        if base_version_number != published.version_number:
            raise DraftVersionError(
                f"Version {base_version_number} is outdated: the latest published version is "
                f"{published.version_number}."
            )

        session = self.repository.session
        try:
            draft = DataSetVersion(
                data_set_id=dataset.id,
                version_number=published.version_number + 1,
                state=DataSetVersionState.DRAFT,
                ds_meta_data=self._copy_metadata(published.ds_meta_data),
                changelog=changelog,
            )
            session.add(draft)
            session.flush()
            for hubfile in self.hubfile_repository.get_by_version(published.id):
                session.add(self._copy_file(hubfile, draft))
            session.commit()
        except IntegrityError as exc:
            # Someone created the same version number at the same time.
            session.rollback()
            raise DraftVersionError("Another draft was created at the same time. Reload and try again.") from exc
        return draft

    def get_visible(self, dataset: DataSet, user, version_number: int) -> DataSetVersion:
        version = self.repository.get_by_number(dataset.id, version_number)
        is_owner = getattr(user, "is_authenticated", False) and user.id == dataset.user_id
        if version is None or not (version.is_public() or is_owner):
            raise DraftVersionError(f"The dataset has no version {version_number}.", code=404)
        return version

    def get_history(self, dataset: DataSet) -> dict:
        """Build the public major-version history consumed by the history interface.

        Entries are ordered from newest to oldest. Drafts are deliberately excluded,
        including for the owner, because they have neither a publication date nor a
        version DOI and are not part of the published history.
        """
        published = self.repository.get_published(dataset.id)
        latest = published[0] if published else None

        return {
            "dataset_id": dataset.id,
            "concept_doi": dataset.concept_doi,
            "latest_version_number": latest.version_number if latest else None,
            "versions": [
                {
                    "id": version.id,
                    "version_number": version.version_number,
                    "published_at": version.published_at or version.created_at,
                    "version_doi": version.get_doi(),
                    "changelog": version.changelog
                    or ("Initial publication" if version.version_number == 1 else "No change description provided."),
                    "is_latest": version.id == latest.id,
                }
                for version in published
            ],
        }

    def get_navigation(self, dataset: DataSet, version: Optional[DataSetVersion]):
        """Return the adjacent published versions as ``(previous, next)``."""
        if version is None or not version.is_published():
            return None, None

        published = sorted(self.repository.get_published(dataset.id), key=lambda item: item.version_number)
        for index, candidate in enumerate(published):
            if candidate.id == version.id:
                previous = published[index - 1] if index > 0 else None
                next_version = published[index + 1] if index + 1 < len(published) else None
                return previous, next_version
        return None, None

    def mark_published(self, version: DataSetVersion, doi: str, concept_doi: Optional[str] = None) -> None:
        """Mark ``version`` as published with ``doi``. It becomes the latest version of its dataset."""
        version.state = DataSetVersionState.PUBLISHED
        version.version_doi = doi
        version.published_at = datetime.now(timezone.utc)
        version.ds_meta_data.dataset_doi = doi
        if concept_doi and not version.data_set.concept_doi:
            version.data_set.concept_doi = concept_doi
        self.repository.session.commit()

    @staticmethod
    def _copy_metadata(source: DSMetaData) -> DSMetaData:
        """Copy the descriptive metadata. DOIs and deposition belong to the published version."""
        copy = DSMetaData(
            title=source.title,
            description=source.description,
            publication_type=source.publication_type,
            publication_doi=source.publication_doi,
            tags=source.tags,
        )
        if source.ds_metrics is not None:
            copy.ds_metrics = DSMetrics(
                number_of_models=source.ds_metrics.number_of_models,
                number_of_features=source.ds_metrics.number_of_features,
            )
        copy.authors = [
            Author(name=author.name, affiliation=author.affiliation, orcid=author.orcid) for author in source.authors
        ]
        return copy

    @staticmethod
    def _copy_file(source: Hubfile, draft: DataSetVersion) -> Hubfile:
        """New row for the draft that points to the same file on disk (same dataset and name)."""
        copy = Hubfile(
            name=source.name,
            checksum=source.checksum,
            size=source.size,
            file_type=source.file_type,
            data_set_id=source.data_set_id,
            data_set_version_id=draft.id,
            stored_version=source.stored_version,
        )
        if source.eval_meta_data is not None:
            copy.eval_meta_data = EvalFileMetaData(
                split=source.eval_meta_data.split,
                record_count=source.eval_meta_data.record_count,
                detected_fields=source.eval_meta_data.detected_fields,
                validated_at=source.eval_meta_data.validated_at,
            )
        return copy


class DraftFileError(DraftVersionError):
    """A file of a draft cannot be added, replaced or removed. ``errors`` lists every validation error."""

    def __init__(self, message: str, code: int = 409, errors: Optional[list[str]] = None):
        super().__init__(message, code)
        self.errors = errors or []


class DraftFileService(BaseService):
    """Add, replace and remove the files of a draft vN (N >= 2) without touching published versions.

    New content always goes to ``dataset_Y/vN/``. Files the draft copied from a published
    version keep pointing to that version's folder, so they are never overwritten or deleted.
    """

    EXTENSIONS = {".uvl": FileType.UVL, ".jsonl": FileType.JSONL}

    def __init__(self):
        super().__init__(HubfileRepository())
        self.version_repository = DataSetVersionRepository()
        self.hubfile_service = HubfileService()

    def add_file(self, dataset: DataSet, user, version_number: int, upload, split: Optional[str] = None) -> Hubfile:
        draft = self._editable_draft(dataset, user, version_number)
        name, file_type = self._name_and_type(upload)
        if any(file.name == name for file in self.repository.get_by_version(draft.id)):
            raise DraftFileError(f"Version {version_number} already has a file named {name}. Replace it instead.")

        content = upload.read()
        self._validate(content, name, file_type, draft)
        hubfile = Hubfile(
            name=name,
            checksum="",
            size=0,
            file_type=file_type,
            data_set_id=dataset.id,
            data_set_version_id=draft.id,
        )
        return self._store(dataset, draft, hubfile, content, self._split(split))

    def replace_file(self, dataset: DataSet, user, version_number: int, file_id: int, upload) -> Hubfile:
        """New content for a draft file. The file keeps its name, so it must keep its type."""
        draft = self._editable_draft(dataset, user, version_number)
        hubfile = self._draft_file(draft, file_id)
        _name, file_type = self._name_and_type(upload)
        if file_type != hubfile.file_type:
            raise DraftFileError(f"{hubfile.name} can only be replaced by a .{hubfile.file_type.value} file.", 400)

        content = upload.read()
        self._validate(content, hubfile.name, file_type, draft, ignore=hubfile)
        split = hubfile.eval_meta_data.split if hubfile.eval_meta_data else DataSplit.TEST
        return self._store(dataset, draft, hubfile, content, split)

    def remove_file(self, dataset: DataSet, user, version_number: int, file_id: int) -> None:
        draft = self._editable_draft(dataset, user, version_number)
        hubfile = self._draft_file(draft, file_id)
        # Only a file stored in the draft's own folder is deleted from disk; a copied one belongs to vN-1.
        path = (
            self.hubfile_service.get_path_by_hubfile(hubfile)
            if hubfile.stored_version == draft.version_number
            else None
        )

        session = self.repository.session
        HubfileViewRecord.query.filter_by(file_id=hubfile.id).delete()
        HubfileDownloadRecord.query.filter_by(file_id=hubfile.id).delete()
        session.delete(hubfile)
        session.commit()
        if path and os.path.exists(path):
            os.remove(path)

    # ------------------------------------------------------------------ helpers

    def _editable_draft(self, dataset: DataSet, user, version_number: int) -> DataSetVersion:
        if dataset.user_id != user.id:
            raise DraftFileError("Only the owner of the dataset can change its files.", 403)
        version = self.version_repository.get_by_number(dataset.id, version_number)
        if version is None:
            raise DraftFileError(f"The dataset has no version {version_number}.", 404)
        if version.is_published():
            raise DraftFileError(
                f"Version {version_number} is published and its files cannot change. Create a new draft instead."
            )
        if version.version_number == 1:
            raise DraftFileError("The files of version 1 are chosen in the upload form.")
        return version

    def _draft_file(self, draft: DataSetVersion, file_id: int) -> Hubfile:
        hubfile = self.repository.get_by_id(file_id)
        if hubfile is None or hubfile.data_set_version_id != draft.id:
            raise DraftFileError(f"Version {draft.version_number} has no file {file_id}.", 404)
        return hubfile

    def _name_and_type(self, upload) -> tuple[str, FileType]:
        name = secure_filename(upload.filename or "") if upload else ""
        file_type = self.EXTENSIONS.get(os.path.splitext(name)[1].lower())
        if not name or file_type is None:
            raise DraftFileError("Send one .uvl or .jsonl file in the 'file' field.", 400)
        return name, file_type

    @staticmethod
    def _split(value: Optional[str]) -> DataSplit:
        try:
            return DataSplit(value) if value else DataSplit.TEST
        except ValueError:
            options = ", ".join(split.value for split in DataSplit)
            raise DraftFileError(f"split must be one of: {options}.", 400) from None

    def _validate(self, content: bytes, name: str, file_type: FileType, draft, ignore: Optional[Hubfile] = None):
        if not content:
            raise DraftFileError(f"{name}: file is empty", 400)
        if file_type != FileType.JSONL:
            return
        # Record ids must be unique across every JSONL file of the version, as in the upload form.
        seen_ids: dict[str, tuple[str, int]] = {}
        for other in self.repository.get_by_version(draft.id):
            if other is ignore or not other.is_jsonl():
                continue
            path = self.hubfile_service.get_path_by_hubfile(other)
            if os.path.exists(path):
                with open(path, "rb") as file:
                    validate_jsonl(file.read(), other.name, seen_ids)
        errors = validate_jsonl(content, name, seen_ids)
        if errors:
            raise DraftFileError(errors[0], 400, errors)

    def _store(self, dataset: DataSet, draft, hubfile: Hubfile, content: bytes, split: DataSplit) -> Hubfile:
        """Write ``content`` to dataset_Y/vN/<name> and save the row, or leave both as they were."""
        directory = HubfileService.storage_dir(dataset.user_id, dataset.id, draft.version_number)
        os.makedirs(directory, exist_ok=True)
        descriptor, temp_path = tempfile.mkstemp(dir=directory, prefix=".upload-")
        session = self.repository.session
        try:
            with os.fdopen(descriptor, "wb") as file:
                file.write(content)
            hubfile.checksum, hubfile.size = calculate_checksum_and_size(temp_path)
            hubfile.stored_version = draft.version_number
            if hubfile.is_jsonl():
                self._fill_eval_metadata(hubfile, content, split)
            session.add(hubfile)
            session.commit()
            # Same folder, so the rename is atomic. It also overwrites the old content of a draft file.
            os.replace(temp_path, os.path.join(directory, hubfile.name))
        except Exception:
            session.rollback()
            if os.path.exists(temp_path):
                os.remove(temp_path)
            raise
        return hubfile

    @staticmethod
    def _fill_eval_metadata(hubfile: Hubfile, content: bytes, split: DataSplit) -> None:
        records = [json.loads(line) for line in content.decode("utf-8-sig").splitlines() if line.strip()]
        metadata = hubfile.eval_meta_data or EvalFileMetaData()
        metadata.split = split
        metadata.record_count = len(records)
        metadata.set_detected_fields({field for record in records for field in record})
        metadata.validated_at = datetime.now(timezone.utc)
        hubfile.eval_meta_data = metadata


class VersionPublicationError(DraftFileError):
    """A draft cannot be published. ``errors`` lists every validation error."""


class VersionPublicationService(BaseService):
    """Publish draft vN (N >= 2) as a new version of the Zenodo or Fakenodo deposition of vN-1 (#22).

    Nothing changes locally until the remote version is published. The id of the remote draft is
    saved as soon as it exists, so a publication that fails halfway is resumed by publishing again:
    it reuses that remote draft instead of creating another one.
    """

    def __init__(self, remote=None):
        super().__init__(DataSetVersionRepository())
        self.hubfile_repository = HubfileRepository()
        self.version_service = DataSetVersionService()
        self._remote = remote

    def publish(self, dataset: DataSet, user, version_number: int) -> DataSetVersion:
        draft, previous = self._publishable_draft(dataset, user, version_number)
        try:
            doi, concept_doi = self._publish_remote(draft, previous)
        except Exception as exc:
            logger.exception("Publishing version %s of dataset %s failed: %s", version_number, dataset.id, exc)
            raise VersionPublicationError(
                f"Version {version_number} could not be published in Zenodo: {exc}. "
                "It is still a draft, so you can try again.",
                502,
            ) from exc
        # The concept DOI the dataset already holds is the one that counts (see mark_published).
        try:
            self.version_service.ensure_dois_available(dataset, doi, dataset.concept_doi or concept_doi)
        except DOIConflictError as exc:
            logger.error("Publishing version %s of dataset %s: %s", version_number, dataset.id, exc)
            raise VersionPublicationError(str(exc), 409) from exc
        self.version_service.mark_published(draft, doi, concept_doi)
        return draft

    # ------------------------------------------------------------------ helpers

    def _remote_service(self):
        if self._remote is not None:
            return self._remote
        # Imported here, as in upload_dataset, to avoid a circular import at module load.
        from app.features.zenodo.services import ZenodoService

        return ZenodoService()

    def _publishable_draft(self, dataset: DataSet, user, version_number: int):
        """Check the state transition draft -> published and validate the draft."""
        if dataset.user_id != user.id:
            raise VersionPublicationError("Only the owner of the dataset can publish a new version.", 403)
        draft = self.repository.get_by_number(dataset.id, version_number)
        if draft is None:
            raise VersionPublicationError(f"The dataset has no version {version_number}.", 404)
        if version_number == 1:
            raise VersionPublicationError("Version 1 is published when the dataset is uploaded.")
        if draft.is_published():
            raise VersionPublicationError(f"Version {version_number} is already published.")
        previous = self.repository.get_by_number(dataset.id, version_number - 1)
        if previous is None or not previous.is_published():
            raise VersionPublicationError(f"Version {version_number - 1} must be published first.")
        if not previous.ds_meta_data.deposition_id:
            raise VersionPublicationError(
                f"Version {version_number - 1} is not in Zenodo, so a new version of it cannot be published there."
            )

        errors = self._validate(draft, previous)
        if errors:
            raise VersionPublicationError(errors[0], 400, errors)
        return draft, previous

    def _validate(self, draft: DataSetVersion, previous: DataSetVersion) -> list[str]:
        errors = []
        if not (draft.ds_meta_data.title or "").strip():
            errors.append("The version needs a title.")
        if not (draft.ds_meta_data.description or "").strip():
            errors.append("The version needs a description.")
        files = self.hubfile_repository.get_by_version(draft.id)
        if not files:
            errors.append(f"Version {draft.version_number} has no files.")
        for hubfile in files:
            if not os.path.exists(hubfile.get_path()):
                errors.append(f"{hubfile.name}: the file is missing on the server.")
        previous_files = self.hubfile_repository.get_by_version(previous.id)
        if files and {(f.name, f.checksum) for f in files} == {(f.name, f.checksum) for f in previous_files}:
            errors.append(
                f"Version {draft.version_number} has the same files as version {previous.version_number}. "
                "Add, replace or remove a file before publishing."
            )
        return errors

    def _publish_remote(self, draft: DataSetVersion, previous: DataSetVersion) -> tuple[str, Optional[str]]:
        """Create (or resume) the remote draft, sync its metadata and files and publish it."""
        remote = self._remote_service()
        meta = draft.ds_meta_data
        if meta.deposition_id is None:
            meta.deposition_id = remote.new_version(previous.ds_meta_data.deposition_id)
            self.repository.session.commit()
        deposition_id = meta.deposition_id

        deposition = remote.get_deposition(deposition_id)
        if not deposition.get("submitted"):
            remote.update_metadata(deposition_id, self._metadata(remote, draft))
            # A new version starts with the files of the previous one: send exactly the files of the draft.
            for remote_file in deposition.get("files", []):
                remote.delete_file(deposition_id, remote_file["id"])
            for hubfile in self.hubfile_repository.get_by_version(draft.id):
                remote.upload_file(deposition_id, hubfile.get_path(), filename=hubfile.name)
            remote.publish_deposition(deposition_id)
            # Fakenodo answers the publication without the concept DOI: read both DOIs from the deposition.
            deposition = remote.get_deposition(deposition_id)

        if not deposition.get("submitted"):
            raise Exception(f"deposition {deposition_id} was not published")
        doi = deposition.get("doi")
        if not doi:
            raise Exception(f"deposition {deposition_id} was published without a DOI")
        return doi, deposition.get("conceptdoi")

    @staticmethod
    def _metadata(remote, draft: DataSetVersion) -> dict:
        return {
            **remote.deposition_metadata(draft.ds_meta_data),
            "version": f"{draft.version_number}.0",
            "publication_date": date.today().isoformat(),
        }


class AuthorService(BaseService):
    def __init__(self):
        super().__init__(AuthorRepository())


class DSDownloadRecordService(BaseService):
    def __init__(self):
        super().__init__(DSDownloadRecordRepository())

    def record_download(self, user, dataset_id: int, cookie: str) -> None:
        """Record a download once per (user/anonymous, dataset, cookie) tuple."""
        from datetime import datetime, timezone

        user_id = user.id if user.is_authenticated else None
        if self.repository.find_by_user_dataset_cookie(user_id, dataset_id, cookie):
            return
        self.create(
            user_id=user_id,
            dataset_id=dataset_id,
            download_date=datetime.now(timezone.utc),
            download_cookie=cookie,
        )


class DSMetaDataService(BaseService):
    def __init__(self):
        super().__init__(DSMetaDataRepository())

    def update(self, id, **kwargs):
        return self.repository.update(id, **kwargs)

    def filter_by_doi(self, doi: str) -> Optional[DSMetaData]:
        return self.repository.filter_by_doi(doi)


class DSViewRecordService(BaseService):
    def __init__(self):
        super().__init__(DSViewRecordRepository())

    def the_record_exists(self, dataset: DataSet, user_cookie: str):
        return self.repository.the_record_exists(dataset, user_cookie)

    def create_new_record(self, dataset: DataSet, user_cookie: str) -> DSViewRecord:
        return self.repository.create_new_record(dataset, user_cookie)

    def create_cookie(self, dataset: DataSet) -> str:

        user_cookie = request.cookies.get("view_cookie")
        if not user_cookie:
            user_cookie = str(uuid.uuid4())

        existing_record = self.the_record_exists(dataset=dataset, user_cookie=user_cookie)

        if not existing_record:
            self.create_new_record(dataset=dataset, user_cookie=user_cookie)

        return user_cookie


class DOIMappingService(BaseService):
    def __init__(self):
        super().__init__(DOIMappingRepository())

    def get_new_doi(self, old_doi: str) -> str:
        doi_mapping = self.repository.get_new_doi(old_doi)
        if doi_mapping:
            return doi_mapping.dataset_doi_new
        else:
            return None


class ResolvedDOI(NamedTuple):
    dataset: DataSet
    version: DataSetVersion
    is_concept: bool  # True when the DOI names every version (concept DOI), not only this one


class DOIResolutionService(BaseService):
    """Find the version a DOI points to (#23).

    A version DOI points to that exact version. The concept DOI, shared by every version,
    points to the latest published one. A version DOI is looked up first, so a DOI that
    already opened a version keeps opening it.
    """

    def __init__(self):
        super().__init__(DataSetVersionRepository())
        self.dataset_repository = DataSetRepository()

    def resolve(self, doi: str) -> Optional[ResolvedDOI]:
        """Raises ``AmbiguousDOIError`` when ``doi`` belongs to more than one dataset."""
        owners = self.dataset_repository.dataset_ids_using_doi(doi)
        if len(owners) > 1:
            raise AmbiguousDOIError(doi, owners)
        version = self.repository.get_by_doi(doi)
        if version is not None:
            return ResolvedDOI(version.data_set, version, False)
        dataset = self.dataset_repository.get_by_concept_doi(doi)
        latest = dataset.latest_published_version() if dataset else None
        if latest is not None:
            return ResolvedDOI(dataset, latest, True)
        return None


class SizeService:

    def __init__(self):
        pass

    def get_human_readable_size(self, size: int) -> str:
        if size < 1024:
            return f"{size} bytes"
        elif size < 1024**2:
            return f"{round(size / 1024, 2)} KB"
        elif size < 1024**3:
            return f"{round(size / (1024 ** 2), 2)} MB"
        else:
            return f"{round(size / (1024 ** 3), 2)} GB"
