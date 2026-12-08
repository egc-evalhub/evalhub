"""Shared builders for the evaluation datasets used by the explore tests."""

from datetime import datetime

from app import db
from app.features.auth.models import User
from app.features.dataset.models import (
    Author,
    DataSet,
    DataSetType,
    DSMetaData,
    EvalMetaData,
    EvalTaskType,
    PublicationType,
)


def _owner():
    user = User.query.filter_by(email="owner@example.com").first()
    if user is None:
        user = User(email="owner@example.com")
        user.set_password("ownerpass")
        db.session.add(user)
        db.session.flush()
    return user


def make_eval_dataset(
    title,
    task_type=EvalTaskType.CLASSIFICATION,
    languages="en",
    metrics="accuracy",
    categories="reasoning",
    created_at=None,
    dataset_doi="10.1234/eval",
    authors=("Eve Evaluator",),
    tags="",
):
    ds_meta_data = DSMetaData(
        title=title,
        description="an evaluation set",
        publication_type=PublicationType.OTHER,
        dataset_doi=dataset_doi,
        tags=tags,
    )
    db.session.add(ds_meta_data)
    db.session.flush()
    for name in authors:
        db.session.add(Author(name=name, affiliation="Eval Lab", ds_meta_data_id=ds_meta_data.id))
    dataset = DataSet(
        user_id=_owner().id,
        ds_meta_data_id=ds_meta_data.id,
        dataset_type=DataSetType.EVAL,
        created_at=created_at or datetime(2024, 6, 1),
    )
    db.session.add(dataset)
    db.session.flush()
    db.session.add(
        EvalMetaData(
            data_set_id=dataset.id,
            task_type=task_type,
            languages=languages,
            evaluation_metrics=metrics,
            categories=categories,
        )
    )
    db.session.commit()
    return dataset


def seed_eval_corpus():
    """Two published evaluation datasets and one draft that must never surface."""
    make_eval_dataset(
        "Arithmetic Bench",
        task_type=EvalTaskType.QUESTION_ANSWERING,
        languages="en, es",
        metrics="exact_match, F1",
        categories="math, reading comprehension",
        created_at=datetime(2024, 6, 1),
        authors=("Eve Evaluator", "Frank Grader"),
    )
    make_eval_dataset(
        "French Summaries",
        task_type=EvalTaskType.SUMMARIZATION,
        languages="fr,ent",
        metrics="rouge",
        categories="news",
        created_at=datetime(2024, 7, 1),
    )
    make_eval_dataset(
        "Hidden Draft",
        task_type=EvalTaskType.TRANSLATION,
        languages="de",
        metrics="bleu",
        categories="legal",
        dataset_doi=None,
    )
