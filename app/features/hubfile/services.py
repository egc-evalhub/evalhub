import json
import os

from splent_framework.services.BaseService import BaseService

from app.features.auth.models import User
from app.features.dataset.models import DataSet
from app.features.hubfile.models import FileType, Hubfile
from app.features.hubfile.repositories import (
    HubfileDownloadRecordRepository,
    HubfileRepository,
    HubfileViewRecordRepository,
)

PREVIEW_CASES = 5
PREVIEW_MAX_LINE_BYTES = 64 * 1024


class HubfileService(BaseService):
    def __init__(self):
        super().__init__(HubfileRepository())
        self.hubfile_view_record_repository = HubfileViewRecordRepository()
        self.hubfile_download_record_repository = HubfileDownloadRecordRepository()

    def get_owner_user_by_hubfile(self, hubfile: Hubfile) -> User:
        return self.repository.get_owner_user_by_hubfile(hubfile)

    def get_dataset_by_hubfile(self, hubfile: Hubfile) -> DataSet:
        return self.repository.get_dataset_by_hubfile(hubfile)

    def get_path_by_hubfile(self, hubfile: Hubfile) -> str:
        hubfile_user = self.get_owner_user_by_hubfile(hubfile)
        hubfile_dataset = self.get_dataset_by_hubfile(hubfile)
        return os.path.join(self.storage_dir(hubfile_user.id, hubfile_dataset.id, hubfile.stored_version), hubfile.name)

    def is_visible_to(self, hubfile: Hubfile, user) -> bool:
        version = hubfile.data_set_version
        if version is None or version.version_number == 1 or version.is_public():
            return True
        return (
            bool(getattr(user, "is_authenticated", False)) and user.id == self.get_dataset_by_hubfile(hubfile).user_id
        )

    @staticmethod
    def storage_dir(user_id: int, dataset_id: int, stored_version: int | None = None) -> str:
        """Folder of a dataset's files: ``dataset_Y`` for v1 files, ``dataset_Y/vN`` for files added in draft vN."""
        working_dir = os.getenv("WORKING_DIR", "")
        directory = os.path.join(working_dir, "uploads", f"user_{user_id}", f"dataset_{dataset_id}")
        if stored_version is not None:
            directory = os.path.join(directory, f"v{stored_version}")
        return directory

    def total_hubfile_views(self, file_type: FileType | None = None) -> int:
        return self.hubfile_view_record_repository.total_hubfile_views(file_type)

    def total_hubfile_downloads(self, file_type: FileType | None = None) -> int:
        return self.hubfile_download_record_repository.total_hubfile_downloads(file_type)

    def directory_for(self, hubfile: Hubfile) -> str:
        """Absolute filesystem directory holding the hubfile, for send_from_directory."""
        return os.path.dirname(self.get_path_by_hubfile(hubfile))

    def read_text(self, hubfile: Hubfile) -> str | None:
        """Read the hubfile's UVL content. Returns ``None`` if the file is missing."""
        path = self.get_path_by_hubfile(hubfile)
        if not os.path.exists(path):
            return None
        with open(path, "r") as f:
            return f.read()

    def preview_jsonl(self, hubfile: Hubfile, limit: int = PREVIEW_CASES) -> list[dict]:
        """Cases found in the first ``limit`` lines of a JSONL file, without loading the whole file.

        The preview ends early at a line longer than ``PREVIEW_MAX_LINE_BYTES``; lines that
        are not a JSON object are skipped. Returns ``[]`` if the file is missing.
        """
        path = self.get_path_by_hubfile(hubfile)
        if not os.path.exists(path):
            return []
        cases = []
        with open(path, "rb") as file:
            for _ in range(limit):
                line = file.readline(PREVIEW_MAX_LINE_BYTES + 1)
                if not line or len(line) > PREVIEW_MAX_LINE_BYTES:
                    break
                try:
                    record = json.loads(line.decode("utf-8-sig"))
                except ValueError:
                    continue
                if isinstance(record, dict):
                    cases.append(record)
        return cases


class HubfileDownloadRecordService(BaseService):
    def __init__(self):
        super().__init__(HubfileDownloadRecordRepository())

    def record_download(self, user, file_id: int, cookie: str) -> None:
        """Record a download once per (user/anonymous, file, cookie) tuple."""
        from datetime import datetime, timezone

        user_id = user.id if user.is_authenticated else None
        if self.repository.find_by_user_file_cookie(user_id, file_id, cookie):
            return
        self.create(
            user_id=user_id,
            file_id=file_id,
            download_date=datetime.now(timezone.utc),
            download_cookie=cookie,
        )


class HubfileViewRecordService(BaseService):
    def __init__(self):
        super().__init__(HubfileViewRecordRepository())

    def record_view(self, user, file_id: int, cookie: str) -> None:
        """Record a view once per (user/anonymous, file, cookie) tuple."""
        from datetime import datetime, timezone

        user_id = user.id if user.is_authenticated else None
        if self.repository.find_by_user_file_cookie(user_id, file_id, cookie):
            return
        self.create(
            user_id=user_id,
            file_id=file_id,
            view_date=datetime.now(timezone.utc),
            view_cookie=cookie,
        )
