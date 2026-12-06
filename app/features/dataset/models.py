from datetime import datetime
from enum import Enum

from flask import request
from sqlalchemy import Enum as SQLAlchemyEnum
from sqlalchemy import event, select

from app import db


class PublicationType(Enum):
    NONE = "none"
    ANNOTATION_COLLECTION = "annotationcollection"
    BOOK = "book"
    BOOK_SECTION = "section"
    CONFERENCE_PAPER = "conferencepaper"
    DATA_MANAGEMENT_PLAN = "datamanagementplan"
    JOURNAL_ARTICLE = "article"
    PATENT = "patent"
    PREPRINT = "preprint"
    PROJECT_DELIVERABLE = "deliverable"
    PROJECT_MILESTONE = "milestone"
    PROPOSAL = "proposal"
    REPORT = "report"
    SOFTWARE_DOCUMENTATION = "softwaredocumentation"
    TAXONOMIC_TREATMENT = "taxonomictreatment"
    TECHNICAL_NOTE = "technicalnote"
    THESIS = "thesis"
    WORKING_PAPER = "workingpaper"
    OTHER = "other"


class DataSetType(Enum):
    """Kind of dataset stored in the hub. UVL is kept for backwards compatibility."""

    UVL = "uvl"
    EVAL = "eval"


class EvalTaskType(Enum):
    """Task evaluated by an EvalHub dataset."""

    CLASSIFICATION = "classification"
    QUESTION_ANSWERING = "question_answering"
    GENERATION = "generation"
    SUMMARIZATION = "summarization"
    TRANSLATION = "translation"
    MULTIPLE_CHOICE = "multiple_choice"
    OTHER = "other"


class DataSetVersionState(Enum):
    """Lifecycle of a major dataset version."""

    DRAFT = "draft"
    PUBLISHED = "published"


def enum_values(enum_class):
    """Store the enum *values* (``"uvl"``) instead of their names (``"UVL"``)."""
    return [member.value for member in enum_class]


def split_csv(value):
    return [item.strip() for item in value.split(",") if item.strip()] if value else []


class Author(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    affiliation = db.Column(db.String(120))
    orcid = db.Column(db.String(120))
    ds_meta_data_id = db.Column(db.Integer, db.ForeignKey("ds_meta_data.id"))
    fm_meta_data_id = db.Column(db.Integer, db.ForeignKey("fm_meta_data.id"))

    def to_dict(self):
        return {"name": self.name, "affiliation": self.affiliation, "orcid": self.orcid}


class DSMetrics(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    number_of_models = db.Column(db.String(120))
    number_of_features = db.Column(db.String(120))

    def __repr__(self):
        return f"DSMetrics<models={self.number_of_models}, features={self.number_of_features}>"


class DSMetaData(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    deposition_id = db.Column(db.Integer)
    title = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=False)
    publication_type = db.Column(SQLAlchemyEnum(PublicationType), nullable=False)
    publication_doi = db.Column(db.String(120))
    dataset_doi = db.Column(db.String(120))
    tags = db.Column(db.String(120))
    ds_metrics_id = db.Column(db.Integer, db.ForeignKey("ds_metrics.id"))
    ds_metrics = db.relationship("DSMetrics", uselist=False, backref="ds_meta_data", cascade="all, delete")
    authors = db.relationship("Author", backref="ds_meta_data", lazy=True, cascade="all, delete")


class DataSet(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)

    ds_meta_data_id = db.Column(db.Integer, db.ForeignKey("ds_meta_data.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    dataset_type = db.Column(
        SQLAlchemyEnum(DataSetType, native_enum=False, length=10, values_callable=enum_values),
        nullable=False,
        default=DataSetType.UVL,
        server_default=DataSetType.UVL.value,
    )
    concept_doi = db.Column(db.String(120))

    ds_meta_data = db.relationship("DSMetaData", backref=db.backref("data_set", uselist=False))
    feature_models = db.relationship("FeatureModel", backref="data_set", lazy=True, cascade="all, delete")
    hubfiles = db.relationship("Hubfile", backref="data_set", lazy=True, cascade="all, delete", order_by="Hubfile.id")
    eval_meta_data = db.relationship("EvalMetaData", backref="data_set", uselist=False, cascade="all, delete-orphan")

    versions = db.relationship(
        "DataSetVersion",
        backref="data_set",
        lazy=True,
        cascade="all, delete-orphan",
        order_by="DataSetVersion.version_number",
    )

    def name(self):
        return self.ds_meta_data.title

    def is_uvl(self):
        return self.dataset_type == DataSetType.UVL

    def is_eval(self):
        return self.dataset_type == DataSetType.EVAL

    def latest_version(self):
        """Highest version, draft or published."""
        return self.versions[-1] if self.versions else None

    def latest_published_version(self):
        published = [version for version in self.versions if version.is_published()]
        return published[-1] if published else None

    def current_version(self):
        """Version the dataset page shows: the latest published one, or v1 while nothing is published."""
        return self.latest_published_version() or self.latest_version()

    def files(self):
        """Files of the current version. ``hubfiles`` holds the files of every version, drafts included."""
        current = self.current_version()
        if current is None:
            return list(self.hubfiles)
        return [file for file in self.hubfiles if file.data_set_version_id == current.id]

    def delete(self):
        db.session.delete(self)
        db.session.commit()

    def get_cleaned_publication_type(self):
        return self.ds_meta_data.publication_type.name.replace("_", " ").title()

    def get_zenodo_url(self):
        if self.ds_meta_data.dataset_doi and self.ds_meta_data.deposition_id:
            from app.features.zenodo.services import get_zenodo_records_url

            return f"{get_zenodo_records_url()}/{self.ds_meta_data.deposition_id}"
        return None

    def get_files_count(self):
        return len(self.files())

    def get_file_total_size(self):
        return sum(file.size for file in self.files())

    def get_file_total_size_for_human(self):
        from app.features.dataset.services import SizeService

        return SizeService().get_human_readable_size(self.get_file_total_size())

    def get_uvlhub_doi(self):
        from app.features.dataset.services import DataSetService

        return DataSetService().get_uvlhub_doi(self)

    def get_eval_stats(self):
        """Case statistics of an eval dataset; ``None`` for the other types."""
        if not self.is_eval():
            return None
        from app.features.dataset.services import DataSetService

        return DataSetService().get_eval_stats(self)

    def get_concept_uvlhub_doi(self):
        from app.features.dataset.services import DataSetService

        return DataSetService.doi_url(self.concept_doi) if self.concept_doi else None

    def to_dict(self):
        return {
            "title": self.ds_meta_data.title,
            "id": self.id,
            "dataset_type": self.dataset_type.value if self.dataset_type else DataSetType.UVL.value,
            "created_at": self.created_at,
            "created_at_timestamp": int(self.created_at.timestamp()),
            "description": self.ds_meta_data.description,
            "authors": [author.to_dict() for author in self.ds_meta_data.authors],
            "publication_type": self.get_cleaned_publication_type(),
            "publication_doi": self.ds_meta_data.publication_doi,
            "dataset_doi": self.ds_meta_data.dataset_doi,
            "tags": self.ds_meta_data.tags.split(",") if self.ds_meta_data.tags else [],
            "url": self.get_uvlhub_doi(),
            "download": f'{request.host_url.rstrip("/")}/dataset/download/{self.id}',
            "zenodo": self.get_zenodo_url(),
            "files": [file.to_dict() for file in self.files()],
            "files_count": self.get_files_count(),
            "total_size_in_bytes": self.get_file_total_size(),
            "total_size_in_human_format": self.get_file_total_size_for_human(),
            "eval_meta_data": self.eval_meta_data.to_dict() if self.eval_meta_data else None,
            "eval_stats": self.get_eval_stats(),
            "concept_doi": self.concept_doi,
            "versions": [version.to_dict() for version in self.versions],
        }

    def __repr__(self):
        return f"DataSet<{self.id}>"


class EvalMetaData(db.Model):
    """Evaluation metadata of an EvalHub dataset (one row per ``DataSet`` of type ``eval``).

    Records inside the JSONL files follow a fixed schema (``id``, ``input``,
    ``expected_output``), so only descriptive metadata is stored here.
    """

    id = db.Column(db.Integer, primary_key=True)
    data_set_id = db.Column(db.Integer, db.ForeignKey("data_set.id"), nullable=False, unique=True)
    task_type = db.Column(
        SQLAlchemyEnum(EvalTaskType, native_enum=False, length=30, values_callable=enum_values),
        nullable=False,
    )
    languages = db.Column(db.String(120), nullable=False)
    evaluation_metrics = db.Column(db.String(255))
    categories = db.Column(db.String(255))
    license = db.Column(db.String(120))
    source_url = db.Column(db.String(255))

    def get_languages(self):
        return split_csv(self.languages)

    def get_evaluation_metrics(self):
        return split_csv(self.evaluation_metrics)

    def get_categories(self):
        return split_csv(self.categories)

    def to_dict(self):
        return {
            "task_type": self.task_type.value if self.task_type else None,
            "languages": self.get_languages(),
            "evaluation_metrics": self.get_evaluation_metrics(),
            "categories": self.get_categories(),
            "license": self.license,
            "source_url": self.source_url,
        }

    def __repr__(self):
        return f"EvalMetaData<dataset={self.data_set_id}, task={self.task_type}>"


class DataSetVersion(db.Model):
    """A major version of a dataset. Version 1 is created together with the dataset."""

    __tablename__ = "data_set_version"
    __table_args__ = (db.UniqueConstraint("data_set_id", "version_number", name="uq_data_set_version_number"),)

    id = db.Column(db.Integer, primary_key=True)
    data_set_id = db.Column(db.Integer, db.ForeignKey("data_set.id"), nullable=False)
    version_number = db.Column(db.Integer, nullable=False)
    state = db.Column(
        SQLAlchemyEnum(DataSetVersionState, native_enum=False, length=20, values_callable=enum_values),
        nullable=False,
        default=DataSetVersionState.DRAFT,
        server_default=DataSetVersionState.DRAFT.value,
    )
    ds_meta_data_id = db.Column(db.Integer, db.ForeignKey("ds_meta_data.id"), nullable=False)
    changelog = db.Column(db.Text)
    version_doi = db.Column(db.String(120))
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    published_at = db.Column(db.DateTime)

    ds_meta_data = db.relationship("DSMetaData")
    files = db.relationship("Hubfile", backref="data_set_version", lazy=True, order_by="Hubfile.id")

    def is_draft(self):
        return self.state == DataSetVersionState.DRAFT

    def is_published(self):
        return self.state == DataSetVersionState.PUBLISHED

    def get_doi(self):
        return self.version_doi or self.ds_meta_data.dataset_doi

    def is_public(self):
        return self.is_published() or bool(self.get_doi())

    def is_latest_published(self):
        return self.data_set.latest_published_version() is self

    def get_zenodo_url(self):
        if self.get_doi() and self.ds_meta_data.deposition_id:
            from app.features.zenodo.services import get_zenodo_records_url

            return f"{get_zenodo_records_url()}/{self.ds_meta_data.deposition_id}"
        return None

    def get_file_total_size_for_human(self):
        from app.features.dataset.services import SizeService

        return SizeService().get_human_readable_size(sum(file.size for file in self.files))

    def get_uvlhub_doi(self):
        from app.features.dataset.services import DataSetService

        doi = self.get_doi()
        return DataSetService.doi_url(doi) if doi else None

    def to_dict(self):
        return {
            "id": self.id,
            "version_number": self.version_number,
            "state": self.state.value if self.state else None,
            "changelog": self.changelog,
            "version_doi": self.version_doi,
            "created_at": self.created_at,
            "published_at": self.published_at,
            "files_count": len(self.files),
        }

    def to_detail_dict(self):
        meta = self.ds_meta_data
        return {
            **self.to_dict(),
            "dataset_id": self.data_set_id,
            "title": meta.title,
            "description": meta.description,
            "publication_type": meta.publication_type.value if meta.publication_type else None,
            "publication_doi": meta.publication_doi,
            "tags": meta.tags.split(",") if meta.tags else [],
            "authors": [author.to_dict() for author in meta.authors],
            "doi": self.get_doi(),
            "url": self.get_uvlhub_doi(),
            "concept_doi": self.data_set.concept_doi,
            "is_latest": self.is_latest_published(),
            "download": f'{request.host_url.rstrip("/")}/dataset/{self.data_set_id}/versions/'
            f"{self.version_number}/download",
            "files": [file.to_dict() for file in self.files],
        }

    def __repr__(self):
        return f"DataSetVersion<dataset={self.data_set_id}, v{self.version_number}, {self.state}>"


@event.listens_for(DataSet, "after_insert")
def _create_first_version(mapper, connection, target):
    """Every dataset starts with version 1, so code that creates datasets needs no change."""
    ds_meta_data = db.metadata.tables["ds_meta_data"]
    doi = connection.execute(
        select(ds_meta_data.c.dataset_doi).where(ds_meta_data.c.id == target.ds_meta_data_id)
    ).scalar()
    created_at = target.created_at or datetime.utcnow()
    connection.execute(
        DataSetVersion.__table__.insert().values(
            data_set_id=target.id,
            version_number=1,
            state=DataSetVersionState.PUBLISHED if doi else DataSetVersionState.DRAFT,
            ds_meta_data_id=target.ds_meta_data_id,
            version_doi=doi,
            created_at=created_at,
            published_at=created_at if doi else None,
        )
    )


class DSDownloadRecord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    dataset_id = db.Column(db.Integer, db.ForeignKey("data_set.id"))
    download_date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    download_cookie = db.Column(db.String(36), nullable=False)  # Assuming UUID4 strings

    def __repr__(self):
        return (
            f"<Download id={self.id} "
            f"dataset_id={self.dataset_id} "
            f"date={self.download_date} "
            f"cookie={self.download_cookie}>"
        )


class DSViewRecord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    dataset_id = db.Column(db.Integer, db.ForeignKey("data_set.id"))
    view_date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    view_cookie = db.Column(db.String(36), nullable=False)  # Assuming UUID4 strings

    def __repr__(self):
        return f"<View id={self.id} dataset_id={self.dataset_id} date={self.view_date} cookie={self.view_cookie}>"


class DOIMapping(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    dataset_doi_old = db.Column(db.String(120))
    dataset_doi_new = db.Column(db.String(120))
