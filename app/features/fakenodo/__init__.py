"""Development-only fake of the Zenodo deposition API."""

from flask import Blueprint, Flask

from app.features.fakenodo.repositories import DatabaseStorage, FakenodoRepository

fakenodo_bp = Blueprint("fakenodo", __name__)


def init_feature(app: Flask) -> None:
    """Attach the configured repository to this Flask application.

    With the ``database`` backend the state lives in EvalHub's database, so it
    survives redeployments exactly as long as the datasets whose DOIs it issued.
    The ``json`` backend keeps the file at ``FAKENODO_STORAGE_PATH``.
    """
    backend = app.config.get("FAKENODO_STORAGE_BACKEND", "json")
    if backend == "database":
        from app import db

        storage = DatabaseStorage(lambda: db.engine, legacy_path=app.config.get("FAKENODO_STORAGE_PATH"))
    elif backend == "json":
        storage = app.config["FAKENODO_STORAGE_PATH"]
        if app.config.get("APP_ENV") == "production":
            app.logger.warning(
                "Fakenodo stores its state in %s. If that disk is not persistent, a redeploy restarts the "
                "id counter and duplicates DOIs; use FAKENODO_STORAGE_BACKEND=database.",
                storage,
            )
    else:
        raise RuntimeError(f"Unknown FAKENODO_STORAGE_BACKEND {backend!r}; use 'database' or 'json'")
    app.extensions["fakenodo_repository"] = FakenodoRepository(storage)
