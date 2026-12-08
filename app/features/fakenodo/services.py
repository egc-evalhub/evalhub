"""Business operations exposed by the Fakenodo API."""

import hashlib
import os
import shutil
import uuid
from pathlib import Path
from threading import RLock

from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from app.features.fakenodo.models import DepositionState
from app.features.fakenodo.repositories import (
    FakenodoRepository,
    FakenodoStorageError,
    PublishedDepositionError,
)


class InvalidDepositionPayloadError(ValueError):
    pass


class InvalidFileUploadError(ValueError):
    pass


class IncompleteDepositionError(ValueError):
    pass


class FakenodoService:
    DOI_PREFIX = "10.5281/zenodo"
    _mutation_lock = RLock()

    def __init__(self, repository: FakenodoRepository, files_path: str | Path | None = None):
        self.repository = repository
        if files_path is None:
            if repository.storage_path is None:
                raise ValueError("files_path is required when the repository has no storage path")
            files_path = repository.storage_path.parent / "files"
        self.files_path = Path(files_path)

    def create_deposition(self, payload: object) -> dict:
        if not isinstance(payload, dict):
            raise InvalidDepositionPayloadError("The request body must be a JSON object")
        metadata = payload.get("metadata", {})
        if not isinstance(metadata, dict):
            raise InvalidDepositionPayloadError("metadata must be a JSON object")
        return self.repository.create(metadata).to_dict()

    def list_depositions(self) -> list[dict]:
        return [deposition.to_dict() for deposition in self.repository.list()]

    def get_deposition(self, deposition_id: int) -> dict:
        return self.repository.get(deposition_id).to_dict()

    def update_deposition(self, deposition_id: int, payload: object) -> dict:
        if not isinstance(payload, dict):
            raise InvalidDepositionPayloadError("The request body must be a JSON object")
        metadata = payload.get("metadata")
        if not isinstance(metadata, dict) or not metadata:
            raise InvalidDepositionPayloadError("metadata must be a non-empty JSON object")
        with self._mutation_lock:
            return self.repository.update_metadata(deposition_id, metadata).to_dict()

    def delete_deposition(self, deposition_id: int) -> None:
        with self._mutation_lock:
            self.repository.delete(deposition_id)
            deposition_directory = self.files_path / str(deposition_id)
            try:
                if deposition_directory.exists():
                    shutil.rmtree(deposition_directory)
            except OSError as exc:
                raise FakenodoStorageError(f"Could not delete files for deposition {deposition_id}: {exc}") from exc

    def delete_file(self, deposition_id: int, file_id: str) -> None:
        """Remove a file from a draft, e.g. one a new version copied from the previous version."""
        with self._mutation_lock:
            removed = self.repository.remove_file(deposition_id, file_id)
            try:
                (self.files_path / str(deposition_id) / removed["filename"]).unlink(missing_ok=True)
            except OSError as exc:
                raise FakenodoStorageError(f"Could not delete file {file_id}: {exc}") from exc

    def upload_file(
        self,
        deposition_id: int,
        upload: FileStorage | None,
        requested_name: str | None = None,
    ) -> dict:
        if upload is None:
            raise InvalidFileUploadError("A multipart file field named 'file' is required")

        filename = secure_filename(requested_name or upload.filename or "")
        if not filename:
            raise InvalidFileUploadError("The uploaded file must have a valid filename")

        with self._mutation_lock:
            deposition = self.repository.get(deposition_id)
            if deposition.state is DepositionState.PUBLISHED:
                raise PublishedDepositionError(f"Deposition {deposition_id} is already published")

            deposition_directory = self.files_path / str(deposition_id)
            existing_names = {stored_file["filename"] for stored_file in deposition.files}
            filename = self._available_filename(filename, existing_names, deposition_directory)
            deposition_directory.mkdir(parents=True, exist_ok=True)

            temporary_path = deposition_directory / f".{uuid.uuid4().hex}.uploading"
            target_path = deposition_directory / filename
            try:
                upload.save(temporary_path)
                file_metadata = self._metadata_for(temporary_path, filename)
                os.replace(temporary_path, target_path)
                self.repository.add_file(deposition_id, file_metadata)
            except OSError as exc:
                temporary_path.unlink(missing_ok=True)
                target_path.unlink(missing_ok=True)
                raise FakenodoStorageError(f"Could not store uploaded file: {exc}") from exc
            except Exception:
                temporary_path.unlink(missing_ok=True)
                target_path.unlink(missing_ok=True)
                raise
            return file_metadata

    def publish_deposition(self, deposition_id: int) -> dict:
        with self._mutation_lock:
            deposition = self.repository.get(deposition_id)
            if deposition.state is DepositionState.PUBLISHED:
                raise PublishedDepositionError(f"Deposition {deposition_id} is already published")
            if not deposition.metadata:
                raise IncompleteDepositionError("The deposition must contain metadata before publication")
            if not deposition.files:
                raise IncompleteDepositionError("The deposition must contain at least one file before publication")

            doi = f"{self.DOI_PREFIX}.{deposition.id}"
            conceptrecid = deposition.conceptrecid
            if deposition.previous_version_id is not None:
                previous = self.repository.get(deposition.previous_version_id)
                conceptrecid = previous.conceptrecid or previous.id
                if self._file_signature(deposition.files) == self._file_signature(previous.files):
                    doi = previous.doi or doi
            if conceptrecid is None:
                conceptrecid = self.repository.reserve_id()
            conceptdoi = f"{self.DOI_PREFIX}.{conceptrecid}"
            published = self.repository.publish(
                deposition.id,
                doi=doi,
                conceptrecid=conceptrecid,
                conceptdoi=conceptdoi,
            )
            return {
                "id": published.id,
                "doi": published.doi,
                "conceptrecid": published.conceptrecid,
            }

    def create_new_version(self, deposition_id: int) -> dict:
        with self._mutation_lock:
            new_version = self.repository.create_version(deposition_id)
            source_directory = self.files_path / str(deposition_id)
            target_directory = self.files_path / str(new_version.id)
            try:
                self.files_path.mkdir(parents=True, exist_ok=True)
                if source_directory.is_dir():
                    shutil.copytree(source_directory, target_directory)
                else:
                    # The depositions persist in the database, but the uploaded bytes live on the
                    # container's disk, which a redeploy empties. Fakenodo never serves those bytes:
                    # the copied file metadata (names, sizes, checksums) is what the new version needs.
                    target_directory.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                if target_directory.exists():
                    shutil.rmtree(target_directory, ignore_errors=True)
                self.repository.delete(new_version.id)
                raise FakenodoStorageError(f"Could not copy files for the new version: {exc}") from exc
            return new_version.to_dict()

    @staticmethod
    def _file_signature(files: list[dict]) -> tuple[tuple[str, str, int], ...]:
        return tuple(sorted((file["filename"], file["checksum"], file["filesize"]) for file in files))

    @staticmethod
    def _available_filename(filename: str, existing_names: set[str], directory: Path) -> str:
        stem = Path(filename).stem
        suffix = Path(filename).suffix
        candidate = filename
        index = 1
        while candidate in existing_names or (directory / candidate).exists():
            candidate = f"{stem} ({index}){suffix}"
            index += 1
        return candidate

    @staticmethod
    def _metadata_for(file_path: Path, filename: str) -> dict:
        checksum = hashlib.md5()
        with file_path.open("rb") as stored_file:
            for chunk in iter(lambda: stored_file.read(1024 * 1024), b""):
                checksum.update(chunk)
        return {
            "id": uuid.uuid4().hex,
            "filename": filename,
            "filesize": file_path.stat().st_size,
            "checksum": f"md5:{checksum.hexdigest()}",
        }
