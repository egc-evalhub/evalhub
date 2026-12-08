import logging
from datetime import datetime, timezone
from typing import Optional

from flask_login import current_user
from splent_framework.repositories.BaseRepository import BaseRepository
from sqlalchemy import desc, or_

from app.features.dataset.models import (
    Author,
    DataSet,
    DataSetType,
    DataSetVersion,
    DataSetVersionState,
    DOIMapping,
    DSDownloadRecord,
    DSMetaData,
    DSViewRecord,
    EvalMetaData,
)

logger = logging.getLogger(__name__)


class AmbiguousDOIError(LookupError):
    """A DOI belongs to more than one dataset, so it cannot be resolved to one of them.

    Picking any of them would send readers to the wrong dataset. Such duplicates come
    from a remote service that issued a DOI twice and must be repaired in the data
    (``flask dataset-dois check``), not hidden by an ordering.
    """

    def __init__(self, doi: str, dataset_ids):
        self.doi = doi
        self.dataset_ids = sorted(set(dataset_ids))
        super().__init__(f"DOI {doi} belongs to several datasets: {self.dataset_ids}")


class AuthorRepository(BaseRepository):
    def __init__(self):
        super().__init__(Author)


class DSDownloadRecordRepository(BaseRepository):
    def __init__(self):
        super().__init__(DSDownloadRecord)

    def total_dataset_downloads(self) -> int:
        return self.model.query.count()

    def find_by_user_dataset_cookie(self, user_id, dataset_id: int, cookie: str):
        return self.model.query.filter_by(user_id=user_id, dataset_id=dataset_id, download_cookie=cookie).first()


class DSMetaDataRepository(BaseRepository):
    def __init__(self):
        super().__init__(DSMetaData)

    def filter_by_doi(self, doi: str) -> Optional[DSMetaData]:
        return self.model.query.filter_by(dataset_doi=doi).first()


class DSViewRecordRepository(BaseRepository):
    def __init__(self):
        super().__init__(DSViewRecord)

    def total_dataset_views(self) -> int:
        return self.model.query.count()

    def the_record_exists(self, dataset: DataSet, user_cookie: str):
        return self.model.query.filter_by(
            user_id=current_user.id if current_user.is_authenticated else None,
            dataset_id=dataset.id,
            view_cookie=user_cookie,
        ).first()

    def create_new_record(self, dataset: DataSet, user_cookie: str) -> DSViewRecord:
        return self.create(
            user_id=current_user.id if current_user.is_authenticated else None,
            dataset_id=dataset.id,
            view_date=datetime.now(timezone.utc),
            view_cookie=user_cookie,
        )


class EvalMetaDataRepository(BaseRepository):
    def __init__(self):
        super().__init__(EvalMetaData)

    def get_by_dataset(self, dataset_id: int) -> Optional[EvalMetaData]:
        return self.model.query.filter_by(data_set_id=dataset_id).first()


class DataSetRepository(BaseRepository):
    def __init__(self):
        super().__init__(DataSet)

    def get_synchronized(self, current_user_id: int) -> DataSet:
        return (
            self.model.query.join(DSMetaData)
            .filter(DataSet.user_id == current_user_id, DSMetaData.dataset_doi.isnot(None))
            .order_by(self.model.created_at.desc())
            .all()
        )

    def get_unsynchronized(self, current_user_id: int) -> DataSet:
        return (
            self.model.query.join(DSMetaData)
            .filter(DataSet.user_id == current_user_id, DSMetaData.dataset_doi.is_(None))
            .order_by(self.model.created_at.desc())
            .all()
        )

    def get_unsynchronized_dataset(self, current_user_id: int, dataset_id: int) -> DataSet:
        return (
            self.model.query.join(DSMetaData)
            .filter(DataSet.user_id == current_user_id, DataSet.id == dataset_id, DSMetaData.dataset_doi.is_(None))
            .first()
        )

    def count_synchronized_datasets(self, dataset_type: Optional[DataSetType] = None):
        query = self.model.query.join(DSMetaData).filter(DSMetaData.dataset_doi.isnot(None))
        if dataset_type is not None:
            query = query.filter(DataSet.dataset_type == dataset_type)
        return query.count()

    def count_unsynchronized_datasets(self):
        return self.model.query.join(DSMetaData).filter(DSMetaData.dataset_doi.is_(None)).count()

    def paginate_for_user(self, user_id: int, page: int, per_page: int):
        return (
            self.model.query.filter(DataSet.user_id == user_id)
            .order_by(DataSet.created_at.desc())
            .paginate(page=page, per_page=per_page, error_out=False)
        )

    def count_for_user(self, user_id: int) -> int:
        return self.model.query.filter(DataSet.user_id == user_id).count()

    def count_by_type(self, dataset_type: DataSetType) -> int:
        return self.model.query.filter(DataSet.dataset_type == dataset_type).count()

    def get_by_concept_doi(self, concept_doi: str) -> Optional[DataSet]:
        datasets = self.model.query.filter_by(concept_doi=concept_doi).order_by(self.model.id).all()
        if len(datasets) > 1:
            raise AmbiguousDOIError(concept_doi, [dataset.id for dataset in datasets])
        return datasets[0] if datasets else None

    def dataset_ids_using_doi(self, doi: str) -> set[int]:
        """Ids of the datasets that hold ``doi`` as concept DOI or as the DOI of any version."""
        session = self.model.query.session
        concept = session.query(DataSet.id).filter(DataSet.concept_doi == doi)
        dataset_metadata = (
            session.query(DataSet.id)
            .join(DSMetaData, DataSet.ds_meta_data_id == DSMetaData.id)
            .filter(DSMetaData.dataset_doi == doi)
        )
        versions = (
            session.query(DataSetVersion.data_set_id)
            .join(DSMetaData, DataSetVersion.ds_meta_data_id == DSMetaData.id)
            .filter(or_(DataSetVersion.version_doi == doi, DSMetaData.dataset_doi == doi))
        )
        return {row[0] for query in (concept, dataset_metadata, versions) for row in query.all()}

    def latest_synchronized(self):
        return (
            self.model.query.join(DSMetaData)
            .filter(DSMetaData.dataset_doi.isnot(None))
            .order_by(desc(self.model.id))
            .limit(5)
            .all()
        )


class DataSetVersionRepository(BaseRepository):
    def __init__(self):
        super().__init__(DataSetVersion)

    def get_by_number(self, dataset_id: int, version_number: int) -> Optional[DataSetVersion]:
        return self.model.query.filter_by(data_set_id=dataset_id, version_number=version_number).first()

    def get_latest(self, dataset_id: int) -> Optional[DataSetVersion]:
        """Highest version of the dataset, draft or published."""
        return self.model.query.filter_by(data_set_id=dataset_id).order_by(desc(self.model.version_number)).first()

    def get_by_doi(self, doi: str) -> Optional[DataSetVersion]:
        """First version of the dataset that holds ``doi``.

        Versions of one dataset legitimately share a DOI (a metadata-only version keeps the
        DOI of the previous one), but two datasets never may.
        """
        versions = (
            self.model.query.join(DSMetaData, DataSetVersion.ds_meta_data_id == DSMetaData.id)
            .filter(or_(DataSetVersion.version_doi == doi, DSMetaData.dataset_doi == doi))
            .order_by(DataSetVersion.version_number, DataSetVersion.id)
            .all()
        )
        dataset_ids = {version.data_set_id for version in versions}
        if len(dataset_ids) > 1:
            raise AmbiguousDOIError(doi, dataset_ids)
        return versions[0] if versions else None

    def get_latest_published(self, dataset_id: int) -> Optional[DataSetVersion]:
        return (
            self.model.query.filter_by(data_set_id=dataset_id, state=DataSetVersionState.PUBLISHED)
            .order_by(desc(self.model.version_number))
            .first()
        )

    def get_published(self, dataset_id: int) -> list[DataSetVersion]:
        """Return every published version, newest first; drafts never belong to public history."""
        return (
            self.model.query.filter_by(data_set_id=dataset_id, state=DataSetVersionState.PUBLISHED)
            .order_by(desc(self.model.version_number))
            .all()
        )


class DOIMappingRepository(BaseRepository):
    def __init__(self):
        super().__init__(DOIMapping)

    def get_new_doi(self, old_doi: str) -> str:
        return self.model.query.filter_by(dataset_doi_old=old_doi).first()
