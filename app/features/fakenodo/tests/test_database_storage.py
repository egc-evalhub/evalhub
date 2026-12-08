"""Fakenodo state in EvalHub's database survives a redeploy that wipes the container's disk."""

import json
from io import BytesIO

import pytest
from werkzeug.datastructures import FileStorage

from app import db
from app.features.fakenodo.models import FakenodoState
from app.features.fakenodo.repositories import DatabaseStorage, FakenodoRepository, evalhub_id_floor
from app.features.fakenodo.services import FakenodoService

pytestmark = pytest.mark.repository


def _repository(legacy_path=None):
    """A repository as a freshly started container builds it: nothing in memory, nothing on disk."""
    return FakenodoRepository(DatabaseStorage(lambda: db.engine, legacy_path=legacy_path))


def _publish(service, title):
    deposition = service.create_deposition({"metadata": {"title": title}})
    service.upload_file(deposition["id"], FileStorage(BytesIO(title.encode()), filename=f"{title}.jsonl"))
    return service.publish_deposition(deposition["id"])


def test_ids_and_depositions_survive_a_new_repository(test_app, clean_database, tmp_path):
    with test_app.app_context():
        first = _repository().create({"title": "Before the deploy"})

        # A redeploy: new process, empty disk, same database.
        reloaded = _repository(legacy_path=tmp_path / "gone.json")
        second = reloaded.create({"title": "After the deploy"})

        assert second.id == first.id + 1
        assert reloaded.get(first.id).metadata == {"title": "Before the deploy"}
        assert db.session.query(FakenodoState).count() == 1


def test_concept_and_version_dois_are_never_reissued_after_a_redeploy(test_app, clean_database, tmp_path):
    with test_app.app_context():
        before = FakenodoService(_repository(), tmp_path / "files-before")
        old = _publish(before, "old")
        old_version = before.create_new_version(old["id"])
        before.upload_file(old_version["id"], FileStorage(BytesIO(b"v2"), filename="v2.jsonl"))
        old_v2 = before.publish_deposition(old_version["id"])

        after = FakenodoService(_repository(), tmp_path / "files-after")
        new = _publish(after, "new")

        old_dois = {old["doi"], old_v2["doi"], before.get_deposition(old["id"])["conceptdoi"]}
        new_dois = {new["doi"], after.get_deposition(new["id"])["conceptdoi"]}
        assert old_dois.isdisjoint(new_dois)


def test_a_new_version_can_be_created_when_the_files_folder_was_wiped(test_app, clean_database, tmp_path):
    with test_app.app_context():
        published = _publish(FakenodoService(_repository(), tmp_path / "files"), "dataset")

        # Render keeps the database but not the uploaded bytes.
        service = FakenodoService(_repository(), tmp_path / "empty-files")
        version = service.create_new_version(published["id"])

        assert [file["filename"] for file in version["files"]] == ["dataset.jsonl"]
        assert (tmp_path / "empty-files" / str(version["id"])).is_dir()


def test_first_use_starts_above_the_dois_evalhub_already_holds(test_app, clean_database):
    with test_app.app_context():
        db.session.execute(
            db.text(
                "INSERT INTO ds_meta_data (deposition_id, title, description, publication_type, dataset_doi) "
                "VALUES (7, 't', 'd', 'NONE', '10.5281/zenodo.41')"
            )
        )
        db.session.commit()

        assert _repository().create({"title": "Fresh storage"}).id == 42


def test_first_use_imports_the_legacy_json_file(test_app, clean_database, tmp_path):
    legacy = tmp_path / "depositions.json"
    FakenodoRepository(legacy).create({"title": "From the file"})
    with test_app.app_context():
        repository = _repository(legacy_path=legacy)

        assert repository.get(1).metadata == {"title": "From the file"}
        assert repository.create({"title": "Next"}).id == 2
        stored = json.loads(db.session.get(FakenodoState, FakenodoState.SINGLETON_ID).data)
        assert set(stored["depositions"]) == {"1", "2"}


def test_id_floor_ignores_dois_from_other_registries(test_app, clean_database):
    with test_app.app_context():
        db.session.execute(
            db.text(
                "INSERT INTO ds_meta_data (title, description, publication_type, dataset_doi) "
                "VALUES ('t', 'd', 'NONE', '10.1234/dataset4')"
            )
        )
        db.session.commit()
        with db.engine.connect() as connection:
            assert evalhub_id_floor(connection) == 0


def test_the_application_uses_the_database_backend(test_app):
    assert test_app.config["FAKENODO_STORAGE_BACKEND"] == "database"
    assert isinstance(test_app.extensions["fakenodo_repository"].storage, DatabaseStorage)
