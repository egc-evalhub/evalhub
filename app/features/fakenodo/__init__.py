"""Development-only fake of the Zenodo deposition API."""

from flask import Blueprint, Flask

from app.features.fakenodo.repositories import FakenodoRepository

fakenodo_bp = Blueprint("fakenodo", __name__)


def init_feature(app: Flask) -> None:
    """Attach the configured JSON repository to this Flask application."""
    app.extensions["fakenodo_repository"] = FakenodoRepository(app.config["FAKENODO_STORAGE_PATH"])
