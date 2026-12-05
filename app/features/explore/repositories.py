import re
from datetime import date, datetime, timedelta

import unidecode
from splent_framework.repositories.BaseRepository import BaseRepository
from sqlalchemy import func, or_

from app.features.dataset.models import (
    Author,
    DataSet,
    DataSetType,
    DSMetaData,
    EvalMetaData,
    EvalTaskType,
    PublicationType,
    split_csv,
)
from app.features.featuremodel.models import FeatureModel, FMMetaData


def _parse_date(value):
    """Return a datetime for an ISO date (YYYY-MM-DD), or None when empty or invalid."""
    if not value:
        return None
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d")
    except (AttributeError, ValueError):
        return None


def _normalize_tags(tags):
    """Return a clean list of tags from a list or a comma-separated string."""
    if not tags:
        return []
    if isinstance(tags, str):
        tags = tags.split(",")
    if not isinstance(tags, list):
        return []
    return [tag.strip() for tag in tags if isinstance(tag, str) and tag.strip()]


def _clean_value(value):
    """Return a lowercased filter value, or None when it is empty, ``any`` or not a single value."""
    if not isinstance(value, str):
        return None
    value = value.strip().lower()
    if value in ("", "any") or "," in value:
        return None
    return value


def _parse_enum(enum_class, value):
    """Return the member of ``enum_class`` with the given value, or None when there is none."""
    value = _clean_value(value)
    return next((member for member in enum_class if member.value == value), None)


def _csv_contains(column, value):
    """SQL condition: one element of a comma-separated column equals ``value``, ignoring case and padding."""
    return func.lower(column).regexp_match(f"(^|,)[[:space:]]*{re.escape(value)}[[:space:]]*(,|$)")


def _unique_values(raw_values):
    """Return the sorted values of several comma-separated strings, without case-insensitive duplicates."""
    unique = {}
    for raw in raw_values:
        for value in split_csv(raw):
            unique.setdefault(value.lower(), value)
    return sorted(unique.values(), key=str.lower)


class ExploreRepository(BaseRepository):
    def __init__(self):
        super().__init__(DataSet)

    def available_tags(self):
        """Return the sorted distinct tags of published datasets, for the tag selector."""
        rows = (
            DSMetaData.query.with_entities(DSMetaData.tags)
            .filter(DSMetaData.dataset_doi.isnot(None))
            .filter(DSMetaData.tags.isnot(None))
            .all()
        )
        unique = {}
        for (raw,) in rows:
            for tag in _normalize_tags(raw):
                unique.setdefault(tag.lower(), tag)
        return sorted(unique.values(), key=str.lower)

    def available_eval_values(self):
        """Return the languages, metrics and categories of published evaluation datasets, for the selectors."""
        rows = (
            EvalMetaData.query.with_entities(
                EvalMetaData.languages, EvalMetaData.evaluation_metrics, EvalMetaData.categories
            )
            .join(EvalMetaData.data_set)
            .join(DataSet.ds_meta_data)
            .filter(DataSet.dataset_type == DataSetType.EVAL)
            .filter(DSMetaData.dataset_doi.isnot(None))
            .order_by(DataSet.id)
            .all()
        )
        return {
            "languages": _unique_values(row.languages for row in rows),
            "metrics": _unique_values(row.evaluation_metrics for row in rows),
            "categories": _unique_values(row.categories for row in rows),
        }

    def filter(
        self,
        query="",
        sorting="newest",
        publication_type="any",
        tags=[],
        author="",
        date_from="",
        date_to="",
        dataset_type="any",
        task="",
        language="",
        metric="",
        category="",
        **kwargs,
    ):
        # The values come straight from the request body: anything that is not text is ignored
        query = query if isinstance(query, str) else ""
        author = author.strip() if isinstance(author, str) else ""

        # Normalize and remove unwanted characters
        normalized_query = unidecode.unidecode(query).lower()
        cleaned_query = re.sub(r'[,.":\'()\[\]^;!¡¿?]', "", normalized_query)

        filters = []
        for word in cleaned_query.split():
            filters.append(DSMetaData.title.ilike(f"%{word}%"))
            filters.append(DSMetaData.description.ilike(f"%{word}%"))
            filters.append(Author.name.ilike(f"%{word}%"))
            filters.append(Author.affiliation.ilike(f"%{word}%"))
            filters.append(Author.orcid.ilike(f"%{word}%"))
            filters.append(FMMetaData.uvl_filename.ilike(f"%{word}%"))
            filters.append(FMMetaData.title.ilike(f"%{word}%"))
            filters.append(FMMetaData.description.ilike(f"%{word}%"))
            filters.append(FMMetaData.publication_doi.ilike(f"%{word}%"))
            filters.append(FMMetaData.tags.ilike(f"%{word}%"))
            filters.append(DSMetaData.tags.ilike(f"%{word}%"))
            filters.append(EvalMetaData.languages.ilike(f"%{word}%"))
            filters.append(EvalMetaData.evaluation_metrics.ilike(f"%{word}%"))
            filters.append(EvalMetaData.categories.ilike(f"%{word}%"))

        # Outer joins: UVL datasets have no evaluation metadata and evaluation datasets have no
        # feature models. The joins multiply rows, hence the distinct.
        datasets = (
            self.model.query.join(DataSet.ds_meta_data)
            .outerjoin(DSMetaData.authors)
            .outerjoin(DataSet.feature_models)
            .outerjoin(FeatureModel.fm_meta_data)
            .outerjoin(DataSet.eval_meta_data)
            .filter(DSMetaData.dataset_doi.isnot(None))  # Exclude datasets with empty dataset_doi
            .distinct()
        )

        if filters:
            datasets = datasets.filter(or_(*filters))

        selected_type = _parse_enum(DataSetType, dataset_type)
        if selected_type is not None:
            datasets = datasets.filter(self.model.dataset_type == selected_type)

        # Evaluation filters make no sense for UVL datasets, so they are ignored there
        if selected_type != DataSetType.UVL:
            eval_filters = []
            selected_task = _parse_enum(EvalTaskType, task)
            if selected_task is not None:
                eval_filters.append(EvalMetaData.task_type == selected_task)
            for column, value in (
                (EvalMetaData.languages, language),
                (EvalMetaData.evaluation_metrics, metric),
                (EvalMetaData.categories, category),
            ):
                value = _clean_value(value)
                if value is not None:
                    eval_filters.append(_csv_contains(column, value))

            if eval_filters:
                datasets = datasets.filter(self.model.dataset_type == DataSetType.EVAL, *eval_filters)

        if publication_type != "any":
            matching_type = None
            for member in PublicationType:
                if member.value.lower() == publication_type:
                    matching_type = member
                    break

            if matching_type is not None:
                datasets = datasets.filter(DSMetaData.publication_type == matching_type.name)

        tags = _normalize_tags(tags)
        if tags:
            datasets = datasets.filter(or_(*(DSMetaData.tags.ilike(f"%{tag}%") for tag in tags)))

        if author:
            pattern = f"%{author}%"
            datasets = datasets.filter(
                or_(Author.name.ilike(pattern), Author.affiliation.ilike(pattern), Author.orcid.ilike(pattern))
            )

        start = _parse_date(date_from)
        if start is not None:
            datasets = datasets.filter(self.model.created_at >= start)

        end = _parse_date(date_to)
        # The last representable day has no next day, and as an upper bound it excludes nothing
        if end is not None and end.date() < date.max:
            # The end date is inclusive: keep everything before the next day starts
            datasets = datasets.filter(self.model.created_at < end + timedelta(days=1))

        # Order by created_at
        if sorting == "oldest":
            datasets = datasets.order_by(self.model.created_at.asc())
        else:
            datasets = datasets.order_by(self.model.created_at.desc())

        return datasets.all()
