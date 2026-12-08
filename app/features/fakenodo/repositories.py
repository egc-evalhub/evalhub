"""Persistence for Fakenodo depositions.

The repository keeps the whole Fakenodo state (depositions plus the id counter)
as one JSON document. Where that document lives is a storage backend:

- ``DatabaseStorage`` keeps it in the ``fakenodo_state`` table of EvalHub's own
  database. Deployments use it, because DOIs are built from the id counter and
  must never be handed out twice while the datasets that hold them survive.
- ``JsonFileStorage`` keeps it in a file. Unit tests and a standalone Fakenodo
  use it.
"""

import json
import logging
import os
import re
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Callable, Iterator

from app.features.fakenodo.models import Deposition, DepositionState

logger = logging.getLogger(__name__)

STORAGE_VERSION = 1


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


def empty_storage(next_id: int = 1) -> dict:
    return {"version": STORAGE_VERSION, "next_id": max(int(next_id), 1), "depositions": {}}


def validate_storage(data: object) -> dict:
    if not isinstance(data, dict) or data.get("version") != STORAGE_VERSION:
        raise FakenodoStorageError("Unsupported Fakenodo storage format")
    if not isinstance(data.get("next_id"), int) or not isinstance(data.get("depositions"), dict):
        raise FakenodoStorageError("Invalid Fakenodo storage contents")
    return data


class JsonFileStorage:
    """Store the Fakenodo document in a JSON file, replaced atomically on every write."""

    def __init__(self, path: str | Path):
        self.path = Path(path)

    @contextmanager
    def transaction(self) -> Iterator["_Transaction"]:
        yield _Transaction(self._load, self._save)

    def _load(self) -> dict | None:
        if not self.path.exists():
            return None
        try:
            with self.path.open(encoding="utf-8") as storage_file:
                return validate_storage(json.load(storage_file))
        except (OSError, json.JSONDecodeError) as exc:
            raise FakenodoStorageError(f"Could not read Fakenodo storage: {exc}") from exc

    def _save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = self.path.with_name(f"{self.path.name}.tmp")
        try:
            with temporary_path.open("w", encoding="utf-8") as storage_file:
                json.dump(data, storage_file, ensure_ascii=False, indent=2, sort_keys=True)
                storage_file.write("\n")
            os.replace(temporary_path, self.path)
        except OSError as exc:
            raise FakenodoStorageError(f"Could not write Fakenodo storage: {exc}") from exc


class DatabaseStorage:
    """Store the Fakenodo document in one row of ``fakenodo_state``.

    Every repository operation runs in one database transaction that locks the row
    (``SELECT ... FOR UPDATE``), so two processes cannot hand out the same id.

    The first time the row is created, the id counter starts above every id and DOI
    number that EvalHub's tables already reference (``id_floor``), and a legacy JSON
    file is imported if one exists. A database that already holds datasets published
    through an earlier, lost Fakenodo therefore never receives one of their DOIs again.
    """

    def __init__(
        self,
        engine_factory: Callable,
        legacy_path: str | Path | None = None,
        id_floor: Callable | None = None,
    ):
        self._engine_factory = engine_factory
        self.legacy_path = Path(legacy_path) if legacy_path else None
        self._id_floor = id_floor if id_floor is not None else evalhub_id_floor

    @contextmanager
    def transaction(self) -> Iterator["_Transaction"]:
        from sqlalchemy.exc import SQLAlchemyError

        from app.features.fakenodo.models import FakenodoState

        table = FakenodoState.__table__
        engine = self._engine_factory()
        try:
            with engine.begin() as connection:
                row = connection.execute(
                    table.select().where(table.c.id == FakenodoState.SINGLETON_ID).with_for_update()
                ).first()
                state = {"exists": row is not None}

                def load() -> dict | None:
                    if row is None:
                        return self._initial_document(connection)
                    try:
                        return validate_storage(json.loads(row.data))
                    except json.JSONDecodeError as exc:
                        raise FakenodoStorageError(f"Could not read Fakenodo storage: {exc}") from exc

                def save(data: dict) -> None:
                    values = {
                        "data": json.dumps(data, ensure_ascii=False, sort_keys=True),
                        "updated_at": datetime.now(timezone.utc).replace(tzinfo=None),
                    }
                    if state["exists"]:
                        connection.execute(
                            table.update().where(table.c.id == FakenodoState.SINGLETON_ID).values(**values)
                        )
                    else:
                        connection.execute(table.insert().values(id=FakenodoState.SINGLETON_ID, **values))
                        state["exists"] = True

                yield _Transaction(load, save)
        except SQLAlchemyError as exc:
            raise FakenodoStorageError(f"Could not access Fakenodo storage: {exc}") from exc

    def _initial_document(self, connection) -> dict:
        floor = self._id_floor(connection)
        data = self._legacy_document() or empty_storage()
        data["next_id"] = max(data["next_id"], floor + 1)
        logger.warning("Initializing Fakenodo database storage; ids start at %s", data["next_id"])
        return data

    def _legacy_document(self) -> dict | None:
        if self.legacy_path is None or not self.legacy_path.exists():
            return None
        try:
            data = JsonFileStorage(self.legacy_path)._load()
        except FakenodoStorageError as exc:
            logger.warning("Ignoring unreadable legacy Fakenodo storage %s: %s", self.legacy_path, exc)
            return None
        logger.warning("Importing legacy Fakenodo storage from %s", self.legacy_path)
        return data


_DOI_NUMBER = re.compile(r"zenodo\.(\d+)$")


def evalhub_id_floor(connection) -> int:
    """Highest deposition id or Zenodo DOI number EvalHub's tables reference, or 0."""
    from sqlalchemy import text
    from sqlalchemy.exc import SQLAlchemyError

    queries = (
        "SELECT MAX(deposition_id) FROM ds_meta_data",
        "SELECT dataset_doi FROM ds_meta_data WHERE dataset_doi IS NOT NULL",
        "SELECT concept_doi FROM data_set WHERE concept_doi IS NOT NULL",
        "SELECT version_doi FROM data_set_version WHERE version_doi IS NOT NULL",
    )
    floor = 0
    for query in queries:
        try:
            values = connection.execute(text(query)).scalars().all()
        except SQLAlchemyError as exc:
            logger.info("Skipping Fakenodo id floor query %r: %s", query, exc)
            continue
        for value in values:
            if isinstance(value, int):
                floor = max(floor, value)
            elif isinstance(value, str) and (match := _DOI_NUMBER.search(value)):
                floor = max(floor, int(match.group(1)))
    return floor


class _Transaction:
    def __init__(self, load: Callable[[], dict | None], save: Callable[[dict], None]):
        self._load = load
        self._save = save

    def load(self) -> dict:
        data = self._load()
        return empty_storage() if data is None else data

    def save(self, data: dict) -> None:
        self._save(data)


class FakenodoRepository:
    """Persist the subset of Zenodo state required by the current work item."""

    STORAGE_VERSION = STORAGE_VERSION

    def __init__(self, storage: "str | Path | JsonFileStorage | DatabaseStorage"):
        if isinstance(storage, (str, Path)):
            storage = JsonFileStorage(storage)
        self.storage = storage
        self.storage_path = getattr(storage, "path", None) or getattr(storage, "legacy_path", None)
        self._lock = RLock()

    @contextmanager
    def _read(self) -> Iterator[dict]:
        with self._lock, self.storage.transaction() as transaction:
            yield transaction.load()

    @contextmanager
    def _mutate(self) -> Iterator[dict]:
        """Load the document, let the caller change it, and save it in the same transaction."""
        with self._lock, self.storage.transaction() as transaction:
            data = transaction.load()
            yield data
            transaction.save(data)

    def create(self, metadata: dict) -> Deposition:
        with self._mutate() as data:
            deposition_id = data["next_id"]
            deposition = Deposition.create(deposition_id, metadata)
            data["next_id"] = deposition_id + 1
            data["depositions"][str(deposition_id)] = deposition.to_dict()
            return deposition

    def create_version(self, source_id: int) -> Deposition:
        with self._mutate() as data:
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
            return deposition

    def reserve_id(self) -> int:
        with self._mutate() as data:
            reserved = data["next_id"]
            data["next_id"] = reserved + 1
            return reserved

    def list(self) -> list[Deposition]:
        with self._read() as data:
            ids = sorted(data["depositions"], key=int)
            return [Deposition.from_dict(data["depositions"][deposition_id]) for deposition_id in ids]

    def get(self, deposition_id: int) -> Deposition:
        with self._read() as data:
            return self._get_from_data(data, deposition_id)

    def delete(self, deposition_id: int) -> None:
        with self._mutate() as data:
            deposition = self._get_from_data(data, deposition_id)
            if deposition.state is DepositionState.PUBLISHED:
                raise PublishedDepositionError(f"Deposition {deposition_id} is already published")
            del data["depositions"][str(deposition_id)]

    def set_state(self, deposition_id: int, state: DepositionState) -> Deposition:
        """Change state internally for tests and future state transitions."""
        with self._mutate() as data:
            deposition = self._get_from_data(data, deposition_id).with_state(state)
            data["depositions"][str(deposition_id)] = deposition.to_dict()
            return deposition

    def update_metadata(self, deposition_id: int, metadata: dict) -> Deposition:
        with self._mutate() as data:
            deposition = self._get_from_data(data, deposition_id)
            if deposition.state is DepositionState.PUBLISHED:
                raise PublishedDepositionError(f"Deposition {deposition_id} is already published")
            deposition = deposition.with_metadata(metadata)
            data["depositions"][str(deposition_id)] = deposition.to_dict()
            return deposition

    def publish(
        self,
        deposition_id: int,
        doi: str,
        conceptrecid: int,
        conceptdoi: str | None = None,
    ) -> Deposition:
        with self._mutate() as data:
            deposition = self._get_from_data(data, deposition_id)
            if deposition.state is DepositionState.PUBLISHED:
                raise PublishedDepositionError(f"Deposition {deposition_id} is already published")
            deposition = deposition.published(doi, conceptrecid, conceptdoi or doi)
            data["depositions"][str(deposition_id)] = deposition.to_dict()
            return deposition

    def add_file(self, deposition_id: int, file_metadata: dict) -> Deposition:
        with self._mutate() as data:
            deposition = self._get_from_data(data, deposition_id)
            if deposition.state is DepositionState.PUBLISHED:
                raise PublishedDepositionError(f"Deposition {deposition_id} is already published")
            filename = file_metadata["filename"]
            if any(stored_file["filename"] == filename for stored_file in deposition.files):
                raise DuplicateFilenameError(f"File {filename!r} already exists in deposition {deposition_id}")
            deposition = deposition.with_file(file_metadata)
            data["depositions"][str(deposition_id)] = deposition.to_dict()
            return deposition

    def remove_file(self, deposition_id: int, file_id: str) -> dict:
        with self._mutate() as data:
            deposition = self._get_from_data(data, deposition_id)
            if deposition.state is DepositionState.PUBLISHED:
                raise PublishedDepositionError(f"Deposition {deposition_id} is already published")
            removed = next((stored for stored in deposition.files if stored["id"] == file_id), None)
            if removed is None:
                raise DepositionNotFoundError(f"File {file_id} was not found in deposition {deposition_id}")
            data["depositions"][str(deposition_id)] = deposition.without_file(file_id).to_dict()
            return removed

    def _get_from_data(self, data: dict, deposition_id: int) -> Deposition:
        raw = data["depositions"].get(str(deposition_id))
        if raw is None:
            raise DepositionNotFoundError(f"Deposition {deposition_id} was not found")
        return Deposition.from_dict(raw)
