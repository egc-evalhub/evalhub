import os
from io import BytesIO

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from flask_migrate import downgrade, upgrade
from sqlalchemy import inspect, text
from werkzeug.datastructures import FileStorage

from app import db
from app.features.auth.models import User
from app.features.dataset.models import DataSet
from app.features.dataset.services import (
    DataSetVersionService,
    DOIResolutionService,
    DraftFileService,
    DraftVersionError,
    VersionPublicationService,
)
from app.features.dataset.tests.test_version_publication import FakeRemote

pytestmark = pytest.mark.repository

MIGRATIONS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "migrations")


def _drop_everything():
    db.session.remove()
    with db.engine.connect() as conn:
        conn.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        for table in inspect(conn).get_table_names():
            conn.execute(text(f"DROP TABLE `{table}`"))
        conn.execute(text("SET FOREIGN_KEY_CHECKS=1"))
        conn.commit()


def _sql(statement, **params):
    with db.engine.connect() as conn:
        result = conn.execute(text(statement), params)
        rows = result.fetchall() if result.returns_rows else None
        conn.commit()
        return rows


def _columns(table):
    return {column["name"]: column for column in inspect(db.engine).get_columns(table)}


def _current_revision():
    return _sql("SELECT version_num FROM alembic_version")[0][0]


def _insert_uvlhub_data():
    """Two UVL datasets with three files, inserted with the 001 schema."""
    _sql("INSERT INTO user (id, email, password, created_at) VALUES (1, 'a@example.com', 'x', NOW())")
    for dataset_id in (1, 2):
        _sql(
            "INSERT INTO ds_meta_data (id, title, description, publication_type) "
            "VALUES (:id, 'title', 'description', 'NONE')",
            id=dataset_id,
        )
        _sql(
            "INSERT INTO data_set (id, user_id, ds_meta_data_id, created_at) VALUES (:id, 1, :id, NOW())",
            id=dataset_id,
        )
    for file_id, dataset_id in ((1, 1), (2, 1), (3, 2)):
        _sql("INSERT INTO feature_model (id, data_set_id) VALUES (:id, :ds)", id=file_id, ds=dataset_id)
        _sql(
            "INSERT INTO file (id, name, checksum, size, feature_model_id) VALUES (:id, :name, 'c', 10, :id)",
            id=file_id,
            name=f"file{file_id}.uvl",
        )


@pytest.fixture
def migrated_database(test_app):
    with test_app.app_context():
        _drop_everything()
        try:
            yield
        finally:
            _drop_everything()
            db.metadata.create_all(bind=db.engine)


def test_migration_002_links_existing_uvl_files_to_their_dataset(test_app, migrated_database):
    upgrade(directory=MIGRATIONS_DIR, revision="001")
    _insert_uvlhub_data()

    upgrade(directory=MIGRATIONS_DIR, revision="002")

    files = _sql("SELECT id, data_set_id, file_type FROM file ORDER BY id")
    assert [tuple(row) for row in files] == [(1, 1, "uvl"), (2, 1, "uvl"), (3, 2, "uvl")]
    assert [row[0] for row in _sql("SELECT DISTINCT dataset_type FROM data_set")] == ["uvl"]
    assert _columns("file")["feature_model_id"]["nullable"] is True
    assert _columns("file")["data_set_id"]["nullable"] is False


def test_migrated_schema_matches_the_models(test_app, migrated_database):
    upgrade(directory=MIGRATIONS_DIR)

    with db.engine.connect() as conn:
        context = MigrationContext.configure(conn, opts={"compare_type": True})
        differences = compare_metadata(context, db.metadata)

    assert differences == []


def test_downgrade_refuses_to_drop_jsonl_files(test_app, migrated_database):
    upgrade(directory=MIGRATIONS_DIR, revision="001")
    _insert_uvlhub_data()
    upgrade(directory=MIGRATIONS_DIR, revision="002")
    _sql("UPDATE data_set SET dataset_type = 'eval' WHERE id = 2")
    _sql("INSERT INTO file (name, checksum, size, data_set_id, file_type) VALUES ('test.jsonl', 'c', 10, 2, 'jsonl')")

    with pytest.raises(SystemExit):
        downgrade(directory=MIGRATIONS_DIR, revision="001")

    assert _current_revision() == "002"
    assert "data_set_id" in _columns("file")


def test_downgrade_and_upgrade_again_keep_uvl_data(test_app, migrated_database):
    upgrade(directory=MIGRATIONS_DIR, revision="001")
    _insert_uvlhub_data()
    upgrade(directory=MIGRATIONS_DIR, revision="002")

    downgrade(directory=MIGRATIONS_DIR, revision="001")

    assert _current_revision() == "001"
    assert "data_set_id" not in _columns("file")
    assert _columns("file")["feature_model_id"]["nullable"] is False
    assert _sql("SELECT COUNT(*) FROM file")[0][0] == 3

    upgrade(directory=MIGRATIONS_DIR, revision="002")

    assert _sql("SELECT COUNT(*) FROM file WHERE data_set_id IS NOT NULL")[0][0] == 3


def test_migration_003_turns_existing_datasets_into_version_1(test_app, migrated_database):
    upgrade(directory=MIGRATIONS_DIR, revision="001")
    _insert_uvlhub_data()
    _sql("UPDATE ds_meta_data SET dataset_doi = '10.1234/ds1' WHERE id = 1")
    upgrade(directory=MIGRATIONS_DIR, revision="003")

    versions = _sql(
        "SELECT data_set_id, version_number, state, ds_meta_data_id, version_doi, published_at IS NOT NULL "
        "FROM data_set_version ORDER BY data_set_id"
    )
    assert [tuple(row) for row in versions] == [
        (1, 1, "published", 1, "10.1234/ds1", 1),
        (2, 1, "draft", 2, None, 0),
    ]
    files = _sql(
        "SELECT f.id, v.data_set_id, v.version_number FROM file f "
        "JOIN data_set_version v ON v.id = f.data_set_version_id ORDER BY f.id"
    )
    assert [tuple(row) for row in files] == [(1, 1, 1), (2, 1, 1), (3, 2, 1)]
    assert _columns("file")["data_set_version_id"]["nullable"] is False
    assert _sql("SELECT COUNT(*) FROM data_set WHERE concept_doi IS NOT NULL")[0][0] == 0


def test_downgrade_003_refuses_to_drop_newer_versions(test_app, migrated_database):
    upgrade(directory=MIGRATIONS_DIR, revision="001")
    _insert_uvlhub_data()
    upgrade(directory=MIGRATIONS_DIR, revision="003")
    _sql(
        "INSERT INTO data_set_version (data_set_id, version_number, state, ds_meta_data_id, created_at) "
        "VALUES (1, 2, 'draft', 1, NOW())"
    )

    with pytest.raises(SystemExit):
        downgrade(directory=MIGRATIONS_DIR, revision="002")

    assert _current_revision() == "003"


def test_downgrade_003_and_upgrade_again_keep_the_data(test_app, migrated_database):
    upgrade(directory=MIGRATIONS_DIR, revision="001")
    _insert_uvlhub_data()
    upgrade(directory=MIGRATIONS_DIR, revision="003")

    downgrade(directory=MIGRATIONS_DIR, revision="002")

    assert _current_revision() == "002"
    assert "data_set_version_id" not in _columns("file")
    assert "data_set_version" not in inspect(db.engine).get_table_names()
    assert _sql("SELECT COUNT(*) FROM file")[0][0] == 3

    upgrade(directory=MIGRATIONS_DIR, revision="003")

    assert _sql("SELECT COUNT(*) FROM file WHERE data_set_version_id IS NOT NULL")[0][0] == 3


def test_migration_004_keeps_existing_files_in_the_dataset_folder(test_app, migrated_database):
    upgrade(directory=MIGRATIONS_DIR, revision="001")
    _insert_uvlhub_data()

    upgrade(directory=MIGRATIONS_DIR, revision="004")

    assert _columns("file")["stored_version"]["nullable"] is True
    assert _sql("SELECT COUNT(*) FROM file WHERE stored_version IS NULL")[0][0] == 3


def test_downgrade_004_refuses_to_lose_draft_folders(test_app, migrated_database):
    upgrade(directory=MIGRATIONS_DIR, revision="001")
    _insert_uvlhub_data()
    upgrade(directory=MIGRATIONS_DIR, revision="004")
    _sql("UPDATE file SET stored_version = 2 WHERE id = 1")

    with pytest.raises(SystemExit):
        downgrade(directory=MIGRATIONS_DIR, revision="003")

    assert _current_revision() == "004"


def test_downgrade_004_and_upgrade_again(test_app, migrated_database):
    upgrade(directory=MIGRATIONS_DIR, revision="001")
    _insert_uvlhub_data()
    upgrade(directory=MIGRATIONS_DIR, revision="004")

    downgrade(directory=MIGRATIONS_DIR, revision="003")

    assert _current_revision() == "003"
    assert "stored_version" not in _columns("file")

    upgrade(directory=MIGRATIONS_DIR, revision="004")

    assert _current_revision() == "004"


def test_a_migrated_dataset_goes_through_the_major_version_workflow(test_app, migrated_database, monkeypatch, tmp_path):
    """A dataset uploaded before versioning existed becomes v1 and can get a v2 like any other (#24)."""
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    examples = os.path.join(os.path.dirname(MIGRATIONS_DIR), "app", "features", "dataset", "uvl_examples")
    upgrade(directory=MIGRATIONS_DIR, revision="001")
    _insert_uvlhub_data()
    _sql("UPDATE ds_meta_data SET dataset_doi = '10.1234/ds1', deposition_id = 100 WHERE id = 1")
    folder = tmp_path / "uploads" / "user_1" / "dataset_1"
    folder.mkdir(parents=True)
    for number in (1, 2):
        with open(os.path.join(examples, f"file{number}.uvl"), "rb") as source:
            (folder / f"file{number}.uvl").write_bytes(source.read())
    v1_bytes = (folder / "file1.uvl").read_bytes()

    upgrade(directory=MIGRATIONS_DIR)

    owner = db.session.get(User, 1)
    dataset = db.session.get(DataSet, 1)
    (v1,) = dataset.versions
    assert (v1.version_number, v1.is_published(), v1.get_doi()) == (1, True, "10.1234/ds1")

    DataSetVersionService().create_draft(dataset, owner, base_version_number=1)
    with open(os.path.join(examples, "file3.uvl"), "rb") as source:
        DraftFileService().add_file(dataset, owner, 2, FileStorage(stream=BytesIO(source.read()), filename="new.uvl"))
    v2 = VersionPublicationService(remote=FakeRemote()).publish(dataset, owner, 2)

    assert (v2.version_number, v2.version_doi) == (2, "10.5281/zenodo.101")
    assert sorted(file.name for file in v2.files) == ["file1.uvl", "file2.uvl", "new.uvl"]
    # The migrated dataset had no concept DOI: it gets the one of Zenodo with its first new version.
    assert dataset.concept_doi == "10.5281/zenodo.99"
    resolver = DOIResolutionService()
    assert resolver.resolve("10.1234/ds1").version.version_number == 1
    assert resolver.resolve(dataset.concept_doi).version.version_number == 2
    assert (folder / "file1.uvl").read_bytes() == v1_bytes

    # Dataset 2 was never published, so after the migration its v1 is a draft and no version starts from it.
    with pytest.raises(DraftVersionError, match="no published version"):
        DataSetVersionService().create_draft(db.session.get(DataSet, 2), owner, base_version_number=1)