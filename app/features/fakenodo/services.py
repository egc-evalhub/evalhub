"""Business operations exposed by the Fakenodo API."""

from app.features.fakenodo.repositories import FakenodoRepository


class InvalidDepositionPayloadError(ValueError):
    pass


class FakenodoService:
    def __init__(self, repository: FakenodoRepository):
        self.repository = repository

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

    def delete_deposition(self, deposition_id: int) -> None:
        self.repository.delete(deposition_id)
