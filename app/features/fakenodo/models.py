"""Small domain model used by the local Fakenodo implementation."""

from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from enum import Enum


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class DepositionState(str, Enum):
    DRAFT = "draft"
    PUBLISHED = "published"


@dataclass(frozen=True)
class Deposition:
    id: int
    metadata: dict
    state: DepositionState
    submitted: bool
    created: str
    modified: str
    files: list[dict]
    doi: str | None
    conceptrecid: int | None
    conceptdoi: str | None
    version: int
    previous_version_id: int | None

    @classmethod
    def create(cls, deposition_id: int, metadata: dict) -> "Deposition":
        now = utc_now()
        return cls(
            id=deposition_id,
            metadata=deepcopy(metadata),
            state=DepositionState.DRAFT,
            submitted=False,
            created=now,
            modified=now,
            files=[],
            doi=None,
            conceptrecid=None,
            conceptdoi=None,
            version=1,
            previous_version_id=None,
        )

    @classmethod
    def new_version(cls, deposition_id: int, source: "Deposition") -> "Deposition":
        now = utc_now()
        return cls(
            id=deposition_id,
            metadata=deepcopy(source.metadata),
            state=DepositionState.DRAFT,
            submitted=False,
            created=now,
            modified=now,
            files=deepcopy(source.files),
            doi=source.doi,
            conceptrecid=source.conceptrecid,
            conceptdoi=source.conceptdoi,
            version=source.version + 1,
            previous_version_id=source.id,
        )

    @classmethod
    def from_dict(cls, data: dict) -> "Deposition":
        return cls(
            id=int(data["id"]),
            metadata=deepcopy(data.get("metadata", {})),
            state=DepositionState(data["state"]),
            submitted=bool(data.get("submitted", False)),
            created=data["created"],
            modified=data["modified"],
            files=deepcopy(data.get("files", [])),
            doi=data.get("doi"),
            conceptrecid=data.get("conceptrecid"),
            conceptdoi=data.get("conceptdoi"),
            version=int(data.get("version", 1)),
            previous_version_id=data.get("previous_version_id"),
        )

    def with_state(self, state: DepositionState) -> "Deposition":
        return replace(
            self,
            state=state,
            submitted=state is DepositionState.PUBLISHED,
            modified=utc_now(),
        )

    def without_file(self, file_id: str) -> "Deposition":
        return replace(
            self,
            files=[deepcopy(stored_file) for stored_file in self.files if stored_file["id"] != file_id],
            modified=utc_now(),
        )

    def with_file(self, file_metadata: dict) -> "Deposition":
        return replace(
            self,
            files=[*deepcopy(self.files), deepcopy(file_metadata)],
            modified=utc_now(),
        )

    def with_metadata(self, metadata: dict) -> "Deposition":
        return replace(
            self,
            metadata=deepcopy(metadata),
            modified=utc_now(),
        )

    def published(self, doi: str, conceptrecid: int, conceptdoi: str) -> "Deposition":
        return replace(
            self,
            state=DepositionState.PUBLISHED,
            submitted=True,
            modified=utc_now(),
            doi=doi,
            conceptrecid=conceptrecid,
            conceptdoi=conceptdoi,
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "metadata": deepcopy(self.metadata),
            "state": self.state.value,
            "submitted": self.submitted,
            "created": self.created,
            "modified": self.modified,
            "files": deepcopy(self.files),
            "doi": self.doi,
            "conceptrecid": self.conceptrecid,
            "conceptdoi": self.conceptdoi,
            "version": self.version,
            "previous_version_id": self.previous_version_id,
        }
