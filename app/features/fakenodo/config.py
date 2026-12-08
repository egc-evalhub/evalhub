"""Configuration injected before the Fakenodo feature is registered."""

import os
from pathlib import Path

from flask import Flask


def inject_config(app: Flask) -> None:
    """Configure storage and require a shared token in production."""
    default_directory = Path(app.instance_path) / "fakenodo"
    default_storage_path = default_directory / "depositions.json"
    default_files_path = default_directory / "files"
    app.config.setdefault(
        "FAKENODO_STORAGE_PATH",
        os.getenv("FAKENODO_STORAGE_PATH", str(default_storage_path)),
    )
    app.config.setdefault(
        "FAKENODO_FILES_PATH",
        os.getenv("FAKENODO_FILES_PATH", str(default_files_path)),
    )
    # The database keeps Fakenodo's depositions and id counter next to the
    # datasets that hold its DOIs. The instance/ folder does not survive a
    # Render deploy, so the JSON file is only the default without a database.
    app.config.setdefault(
        "FAKENODO_STORAGE_BACKEND",
        os.getenv(
            "FAKENODO_STORAGE_BACKEND",
            "database" if app.config.get("SQLALCHEMY_DATABASE_URI") else "json",
        )
        .strip()
        .lower(),
    )
    app.config.setdefault(
        "FAKENODO_REQUIRE_AUTH",
        app.config.get("APP_ENV") == "production" or os.getenv("FLASK_ENV", "development") == "production",
    )
    app.config.setdefault(
        "FAKENODO_ACCESS_TOKEN",
        os.getenv("FAKENODO_ACCESS_TOKEN") or os.getenv("ZENODO_ACCESS_TOKEN"),
    )
