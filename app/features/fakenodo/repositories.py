"""JSON-backed persistence for Fakenodo depositions."""

import json
import os
from pathlib import Path
from threading import RLock

from app.features.fakenodo.models import Deposition, DepositionState


class DepositionNotFoundError(LookupError):
    pass


class PublishedDepositionError(RuntimeError):
    pass


class DuplicateFilenameError(RuntimeError):
    pass


class InvalidVersionStateError(RuntimeError):
    pass


class FakenodoStorageError(RuntimeError):
    pass


class FakenodoRepository:
    """Persist the subset of Zenodo state required by the current work item."""

    STORAGE_VERSION = 1

    def __init__(self, storage_path: str | Path):
        self.storage_path = Path(storage_path)
        self._lock = RLock()

    def create(self, metadata: dict) -> Deposition:
        with self._lock:
            data = self._load()
            deposition_id = data["next_id"]
            deposition = Deposition.create(deposition_id, metadata)
            data["next_id"] = deposition_id + 1
            data["depositions"][str(deposition_id)] = deposition.to_dict()
            self._save(data)
            return deposition

    def create_version(self, source_id: int) -> Deposition:
        with self._lock:
            data = self._load()
            source = self._get_from_data(data, source_id)
            if source.state is not DepositionState.PUBLISHED:
                raise InvalidVersionStateError(f"Deposition {source_id} must be published before creating a version")

            conceptrecid = source.conceptrecid or source.id
            versions = [
                Deposition.from_dict(raw)
                for raw in data["depositions"].values()
                if (raw.get("conceptrecid") or raw["id"]) == conceptrecid
            ]
            if any(version.version > source.version for version in versions):
                raise InvalidVersionStateError(f"Deposition {source_id} is not the latest version")

            deposition_id = data["next_id"]
            deposition = Deposition.new_version(deposition_id, source)
            data["next_id"] = deposition_id + 1
            data["depositions"][str(deposition_id)] = deposition.to_dict()
            self._save(data)
            return deposition

    def reserve_id(self) -> int:
        with self._lock:
            data = self._load()
            reserved = data["next_id"]
            data["next_id"] = reserved + 1
            self._save(data)
            return reserved

    def list(self) -> list[Deposition]:
        with self._lock:
            data = self._load()
            ids = sorted(data["depositions"], key=int)
            return [Deposition.from_dict(data["depositions"][deposition_id]) for deposition_id in ids]

    def get(self, deposition_id: int) -> Deposition:
        with self._lock:
            data = self._load()
            return self._get_from_data(data, deposition_id)

    def delete(self, deposition_id: int) -> None:
        with self._lock:
            data = self._load()
            deposition = self._get_from_data(data, deposition_id)
            if deposition.state is DepositionState.PUBLISHED:
                raise PublishedDepositionError(f"Deposition {deposition_id} is already published")
            del data["depositions"][str(deposition_id)]
            self._save(data)

    def set_state(self, deposition_id: int, state: DepositionState) -> Deposition:
        """Change state internally for tests and future state transitions."""
        with self._lock:
            data = self._load()
            deposition = self._get_from_data(data, deposition_id).with_state(state)
            data["depositions"][str(deposition_id)] = deposition.to_dict()
            self._save(data)
            return deposition

    def update_metadata(self, deposition_id: int, metadata: dict) -> Deposition:
        with self._lock:
            data = self._load()
            deposition = self._get_from_data(data, deposition_id)
            if deposition.state is DepositionState.PUBLISHED:
                raise PublishedDepositionError(f"Deposition {deposition_id} is already published")
            deposition = deposition.with_metadata(metadata)
            data["depositions"][str(deposition_id)] = deposition.to_dict()
            self._save(data)
            return deposition

    def publish(
        self,
        deposition_id: int,
        doi: str,
        conceptrecid: int,
        conceptdoi: str | None = None,
    ) -> Deposition:
        with self._lock:
            data = self._load()
            deposition = self._get_from_data(data, deposition_id)
            if deposition.state is DepositionState.PUBLISHED:
                raise PublishedDepositionError(f"Deposition {deposition_id} is already published")
            deposition = deposition.published(doi, conceptrecid, conceptdoi or doi)
            data["depositions"][str(deposition_id)] = deposition.to_dict()
            self._save(data)
            return deposition

    def add_file(self, deposition_id: int, file_metadata: dict) -> Deposition:
        with self._lock:
            data = self._load()
            deposition = self._get_from_data(data, deposition_id)
            if deposition.state is DepositionState.PUBLISHED:
                raise PublishedDepositionError(f"Deposition {deposition_id} is already published")
            filename = file_metadata["filename"]
            if any(stored_file["filename"] == filename for stored_file in deposition.files):
                raise DuplicateFilenameError(f"File {filename!r} already exists in deposition {deposition_id}")
            deposition = deposition.with_file(file_metadata)
            data["depositions"][str(deposition_id)] = deposition.to_dict()
            self._save(data)
            return deposition

    def remove_file(self, deposition_id: int, file_id: str) -> dict:
        with self._lock:
            data = self._load()
            deposition = self._get_from_data(data, deposition_id)
            if deposition.state is DepositionState.PUBLISHED:
                raise PublishedDepositionError(f"Deposition {deposition_id} is already published")
            removed = next((stored for stored in deposition.files if stored["id"] == file_id), None)
            if removed is None:
                raise DepositionNotFoundError(f"File {file_id} was not found in deposition {deposition_id}")
            data["depositions"][str(deposition_id)] = deposition.without_file(file_id).to_dict()
            self._save(data)
            return removed

    def _get_from_data(self, data: dict, deposition_id: int) -> Deposition:
        raw = data["depositions"].get(str(deposition_id))
        if raw is None:
            raise DepositionNotFoundError(f"Deposition {deposition_id} was not found")
        return Deposition.from_dict(raw)

    def _empty_storage(self) -> dict:
        return {"version": self.STORAGE_VERSION, "next_id": 1, "depositions": {}}

    def _load(self) -> dict:
        if not self.storage_path.exists():
            return self._empty_storage()
        try:
            with self.storage_path.open(encoding="utf-8") as storage_file:
                data = json.load(storage_file)
        except (OSError, json.JSONDecodeError) as exc:
            raise FakenodoStorageError(f"Could not read Fakenodo storage: {exc}") from exc

        if not isinstance(data, dict) or data.get("version") != self.STORAGE_VERSION:
            raise FakenodoStorageError("Unsupported Fakenodo storage format")
        if not isinstance(data.get("next_id"), int) or not isinstance(data.get("depositions"), dict):
            raise FakenodoStorageError("Invalid Fakenodo storage contents")
        return data

    def _save(self, data: dict) -> None:
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = self.storage_path.with_name(f"{self.storage_path.name}.tmp")
        try:
            with temporary_path.open("w", encoding="utf-8") as storage_file:
                json.dump(data, storage_file, ensure_ascii=False, indent=2, sort_keys=True)
                storage_file.write("\n")
            os.replace(temporary_path, self.storage_path)
        except OSError as exc:
            raise FakenodoStorageError(f"Could not write Fakenodo storage: {exc}") from exc
