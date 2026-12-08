import pytest
from flask import Flask

from app.features.fakenodo import fakenodo_bp, init_feature
from app.features.fakenodo import routes as fakenodo_routes  # noqa: F401


@pytest.fixture
def fakenodo_app(tmp_path):
    app = Flask(__name__)
    app.config.update(
        TESTING=True,
        FAKENODO_STORAGE_PATH=str(tmp_path / "depositions.json"),
        FAKENODO_FILES_PATH=str(tmp_path / "files"),
    )
    init_feature(app)
    app.register_blueprint(fakenodo_bp)
    return app


@pytest.fixture
def fakenodo_client(fakenodo_app):
    return fakenodo_app.test_client()


@pytest.fixture
def protected_fakenodo_app(tmp_path):
    app = Flask(__name__)
    app.config.update(
        TESTING=True,
        FAKENODO_STORAGE_PATH=str(tmp_path / "protected-depositions.json"),
        FAKENODO_FILES_PATH=str(tmp_path / "protected-files"),
        FAKENODO_REQUIRE_AUTH=True,
        FAKENODO_ACCESS_TOKEN="preproduction-secret",
    )
    init_feature(app)
    app.register_blueprint(fakenodo_bp)
    return app


@pytest.fixture
def protected_fakenodo_client(protected_fakenodo_app):
    return protected_fakenodo_app.test_client()
