"""Configuration injected before the Fakenodo feature is registered."""

import os
from pathlib import Path

from flask import Flask


def inject_config(app: Flask) -> None:
    """Configure persistent local storage without requiring Zenodo credentials."""
    default_path = Path(app.instance_path) / "fakenodo" / "depositions.json"
    app.config.setdefault("FAKENODO_STORAGE_PATH", os.getenv("FAKENODO_STORAGE_PATH", str(default_path)))
