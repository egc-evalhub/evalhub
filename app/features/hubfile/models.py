import json
import os
from datetime import datetime, timezone
from enum import Enum

from flask import request
from sqlalchemy import Enum as SQLAlchemyEnum
from sqlalchemy import event, select

from app import db
from app.features.auth.models import User
from app.features.dataset.models import DataSet, enum_values


class FileType(Enum):
    UVL = "uvl"
    JSONL = "jsonl"

    @classmethod
    def from_filename(cls, filename):
        """Infer the type from the extension; anything that is not ``.jsonl`` is UVL."""
        extension = os.path.splitext(filename or "")[1].lower()
        return cls.JSONL if extension == ".jsonl" else cls.UVL


class DataSplit(Enum):
    TRAIN = "train"
    VALIDATION = "validation"
    TEST = "test"
    OTHER = "other"


class Hubfile(db.Model):
    __tablename__ = "file"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    checksum = db.Column(db.String(120), nullable=False)
    size = db.Column(db.BigInteger, nullable=False)
    data_set_id = db.Column(db.Integer, db.ForeignKey("data_set.id"), nullable=False, index=True)
    data_set_version_id = db.Column(db.Integer, db.ForeignKey("data_set_version.id"), nullable=False, index=True)
    feature_model_id = db.Column(db.Integer, db.ForeignKey("feature_model.id"), nullable=True)
    file_type = db.Column(
        SQLAlchemyEnum(FileType, native_enum=False, length=10, values_callable=enum_values),
        nullable=False,
        server_default=FileType.UVL.value,
    )
    stored_version = db.Column(db.Integer, nullable=True)

    eval_meta_data = db.relationship("EvalFileMetaData", backref="file", uselist=False, cascade="all, delete-orphan")

    def is_uvl(self):
        return self.file_type == FileType.UVL

    def is_jsonl(self):
        return self.file_type == FileType.JSONL

    def get_formatted_size(self):
        from app.features.dataset.services import SizeService

        return SizeService().get_human_readable_size(self.size)

    def get_owner_user(self) -> User:
        from app.features.hubfile.services import HubfileService

        return HubfileService().get_owner_user_by_hubfile(self)

    def get_dataset(self) -> DataSet:
        from app.features.hubfile.services import HubfileService

        return HubfileService().get_dataset_by_hubfile(self)

    def get_path(self) -> str:
        from app.features.hubfile.services import HubfileService

        return HubfileService().get_path_by_hubfile(self)

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "checksum": self.checksum,
            "file_type": self.file_type.value if self.file_type else FileType.from_filename(self.name).value,
            "size_in_bytes": self.size,
            "size_in_human_format": self.get_formatted_size(),
            "url": f'{request.host_url.rstrip("/")}/file/download/{self.id}',
            "eval_meta_data": self.eval_meta_data.to_dict() if self.eval_meta_data else None,
        }

    def __repr__(self):
        return f"File<{self.id}>"


@event.listens_for(Hubfile, "before_insert")
def _fill_hubfile_defaults(mapper, connection, target):
    """Keep the UVL code paths working without passing the new columns.

    Code that only sets ``feature_model_id`` (as UVLHub always did) gets
    ``data_set_id`` from that FeatureModel, ``file_type`` is inferred from
    the file name when it is not given, and ``data_set_version_id`` defaults
    to the latest version of the dataset.
    """
    if target.data_set_id is None and target.feature_model_id is not None:
        feature_model = db.metadata.tables["feature_model"]
        target.data_set_id = connection.execute(
            select(feature_model.c.data_set_id).where(feature_model.c.id == target.feature_model_id)
        ).scalar()
    if target.file_type is None:
        target.file_type = FileType.from_filename(target.name)
    if target.data_set_version_id is None and target.data_set_id is not None:
        version = db.metadata.tables["data_set_version"]
        target.data_set_version_id = connection.execute(
            select(version.c.id)
            .where(version.c.data_set_id == target.data_set_id)
            .order_by(version.c.version_number.desc())
            .limit(1)
        ).scalar()


class EvalFileMetaData(db.Model):
    """Metadata of a JSONL file of an EvalHub dataset (one row per ``Hubfile`` of type ``jsonl``)."""

    __tablename__ = "eval_file_meta_data"
    id = db.Column(db.Integer, primary_key=True)
    file_id = db.Column(db.Integer, db.ForeignKey("file.id"), nullable=False, unique=True)
    split = db.Column(
        SQLAlchemyEnum(DataSplit, native_enum=False, length=20, values_callable=enum_values),
        nullable=False,
        default=DataSplit.TEST,
        server_default=DataSplit.TEST.value,
    )
    record_count = db.Column(db.Integer)
    detected_fields = db.Column(db.Text)
    validated_at = db.Column(db.DateTime)

    def get_detected_fields(self):
        return json.loads(self.detected_fields) if self.detected_fields else []

    def set_detected_fields(self, fields):
        self.detected_fields = json.dumps(sorted(fields)) if fields else None

    def to_dict(self):
        return {
            "split": self.split.value if self.split else None,
            "record_count": self.record_count,
            "detected_fields": self.get_detected_fields(),
            "validated_at": self.validated_at.isoformat() if self.validated_at else None,
        }

    def __repr__(self):
        return f"EvalFileMetaData<file={self.file_id}, split={self.split}>"


class HubfileViewRecord(db.Model):
    __tablename__ = "file_view_record"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    file_id = db.Column(db.Integer, db.ForeignKey("file.id"), nullable=False)
    view_date = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    view_cookie = db.Column(db.String(36))

    def __repr__(self):
        return "<FileViewRecord {}>".format(self.id)


class HubfileDownloadRecord(db.Model):
    __tablename__ = "file_download_record"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    file_id = db.Column(db.Integer, db.ForeignKey("file.id"))
    download_date = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    download_cookie = db.Column(db.String(36), nullable=False)

    def __repr__(self):
        return (
            f"<FileDownload id={self.id} "
            f"file_id={self.file_id} "
            f"date={self.download_date} "
            f"cookie={self.download_cookie}>"
        )
