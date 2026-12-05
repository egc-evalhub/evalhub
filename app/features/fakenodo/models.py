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
        )

    def with_state(self, state: DepositionState) -> "Deposition":
        return replace(
            self,
            state=state,
            submitted=state is DepositionState.PUBLISHED,
            modified=utc_now(),
        )

    def with_file(self, file_metadata: dict) -> "Deposition":
        return replace(
            self,
            files=[*deepcopy(self.files), deepcopy(file_metadata)],
            modified=utc_now(),
        )

    def published(self, doi: str, conceptrecid: int) -> "Deposition":
        return replace(
            self,
            state=DepositionState.PUBLISHED,
            submitted=True,
            modified=utc_now(),
            doi=doi,
            conceptrecid=conceptrecid,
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
        }
