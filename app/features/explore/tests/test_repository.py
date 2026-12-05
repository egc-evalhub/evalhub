"""Repository-level tests for explore — the dataset search query against the DB."""

from datetime import datetime

import pytest

from app import db
from app.features.auth.models import User
from app.features.dataset.models import Author, DataSet, DSMetaData, EvalTaskType, PublicationType
from app.features.explore.repositories import ExploreRepository
from app.features.explore.tests.eval_corpus import make_eval_dataset, seed_eval_corpus
from app.features.featuremodel.models import FeatureModel, FMMetaData

pytestmark = pytest.mark.repository


def _owner():
    user = User.query.filter_by(email="owner@example.com").first()
    if user is None:
        user = User(email="owner@example.com")
        user.set_password("ownerpass")
        db.session.add(user)
        db.session.flush()
    return user


def _make_dataset(
    title,
    description="a description",
    author_name="Anonymous Author",
    tags="",
    created_at=None,
    publication_type=PublicationType.JOURNAL_ARTICLE,
    dataset_doi="10.1234/default",
    with_feature_model=True,
):
    ds_meta_data = DSMetaData(
        title=title,
        description=description,
        publication_type=publication_type,
        dataset_doi=dataset_doi,
        tags=tags,
    )
    db.session.add(ds_meta_data)
    db.session.flush()
    db.session.add(Author(name=author_name, affiliation="Some University", ds_meta_data_id=ds_meta_data.id))
    dataset = DataSet(
        user_id=_owner().id,
        ds_meta_data_id=ds_meta_data.id,
        created_at=created_at or datetime(2024, 1, 1),
    )
    db.session.add(dataset)
    db.session.flush()
    if with_feature_model:
        fm_meta_data = FMMetaData(
            uvl_filename=f"{title.lower().replace(' ', '_')}.uvl",
            title=title,
            description=description,
            publication_type=publication_type,
            tags=tags,
        )
        db.session.add(fm_meta_data)
        db.session.flush()
        db.session.add(FeatureModel(data_set_id=dataset.id, fm_meta_data_id=fm_meta_data.id))
    db.session.commit()
    return dataset


def _seed_corpus():
    """Three searchable datasets plus a draft the query is expected to drop."""
    _make_dataset(
        title="Smart Home",
        description="home automation product line",
        author_name="Alice Doe",
        tags="iot,home",
        created_at=datetime(2024, 1, 1),
        publication_type=PublicationType.JOURNAL_ARTICLE,
    )
    _make_dataset(
        title="Car Configurator",
        description="vehicle variability",
        author_name="Bob Roe",
        tags="automotive",
        created_at=datetime(2024, 2, 1),
        publication_type=PublicationType.BOOK,
    )
    _make_dataset(
        title="Home Banking",
        description="finance product line",
        author_name="Carol Poe",
        tags="finance",
        created_at=datetime(2024, 3, 1),
        publication_type=PublicationType.JOURNAL_ARTICLE,
    )
    # Never returned: the query requires a non-null dataset_doi.
    _make_dataset(title="Draft Home", dataset_doi=None, created_at=datetime(2024, 4, 1))


def _titles(datasets):
    return [dataset.ds_meta_data.title for dataset in datasets]


def test_blank_query_returns_every_eligible_dataset_newest_first(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        results = ExploreRepository().filter("")
        assert _titles(results) == ["Home Banking", "Car Configurator", "Smart Home"]


def test_whitespace_only_query_behaves_like_a_blank_query(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        assert _titles(ExploreRepository().filter("   ")) == ["Home Banking", "Car Configurator", "Smart Home"]


def test_query_narrows_results_to_matching_datasets(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("banking")) == ["Home Banking"]
        assert _titles(repository.filter("home")) == ["Home Banking", "Smart Home"]
        assert _titles(repository.filter("nothingmatchesthis")) == []


def test_query_matches_author_name_case_insensitively(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("alice")) == ["Smart Home"]
        assert _titles(repository.filter("ALICE")) == ["Smart Home"]


def test_query_matches_tags(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        assert _titles(ExploreRepository().filter("automotive")) == ["Car Configurator"]


def test_query_is_normalized_for_accents_and_punctuation(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("hóme")) == ["Home Banking", "Smart Home"]
        assert _titles(repository.filter("¿home?!")) == ["Home Banking", "Smart Home"]


def test_multiple_words_are_combined_with_or(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        results = ExploreRepository().filter("banking automotive")
        assert _titles(results) == ["Home Banking", "Car Configurator"]


def test_oldest_sorting_reverses_the_result_order(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("home", sorting="oldest")) == ["Smart Home", "Home Banking"]
        assert _titles(repository.filter("home", sorting="newest")) == ["Home Banking", "Smart Home"]


def test_datasets_without_a_doi_are_never_returned(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        seed_eval_corpus()
        assert _titles(ExploreRepository().filter("draft")) == []


def test_datasets_without_feature_models_or_authors_are_returned(test_app, clean_database):
    with test_app.app_context():
        _make_dataset(title="Modelless Home", with_feature_model=False)
        make_eval_dataset("Anonymous Bench", authors=())
        assert _titles(ExploreRepository().filter("")) == ["Anonymous Bench", "Modelless Home"]


def test_publication_type_narrows_the_results(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", publication_type="book")) == ["Car Configurator"]
        assert _titles(repository.filter("", publication_type="article")) == ["Home Banking", "Smart Home"]


def test_unknown_publication_type_is_ignored(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", publication_type="any")) == _titles(
            repository.filter("", publication_type="not-a-publication-type")
        )


def test_tags_narrow_the_results(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", tags=["iot"])) == ["Smart Home"]
        assert _titles(repository.filter("", tags=["automotive", "finance"])) == ["Home Banking", "Car Configurator"]
        assert _titles(repository.filter("", tags=["nonexistent"])) == []


def test_tags_combine_with_the_query(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        # "home" alone matches two datasets; the tag narrows them to one.
        assert _titles(repository.filter("home")) == ["Home Banking", "Smart Home"]
        assert _titles(repository.filter("home", tags=["iot"])) == ["Smart Home"]


def test_author_filter_matches_name_affiliation_case_insensitively(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", author="bob")) == ["Car Configurator"]
        assert _titles(repository.filter("", author="  CAROL ")) == ["Home Banking"]
        assert _titles(repository.filter("", author="some university")) == [
            "Home Banking",
            "Car Configurator",
            "Smart Home",
        ]
        assert _titles(repository.filter("", author="nobody")) == []


def test_blank_author_filter_is_ignored(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", author="   ")) == _titles(repository.filter(""))


def test_date_range_is_inclusive_on_both_ends(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", date_from="2024-02-01")) == ["Home Banking", "Car Configurator"]
        assert _titles(repository.filter("", date_to="2024-02-01")) == ["Car Configurator", "Smart Home"]
        assert _titles(repository.filter("", date_from="2024-02-01", date_to="2024-02-01")) == ["Car Configurator"]
        assert _titles(repository.filter("", date_from="2025-01-01")) == []


def test_invalid_dates_are_ignored(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", date_from="not-a-date", date_to="2024-13-40")) == _titles(
            repository.filter("")
        )


def test_author_date_and_tag_filters_combine(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("home", author="alice", date_to="2024-01-31", tags=["iot"])) == ["Smart Home"]
        assert _titles(repository.filter("home", author="alice", date_from="2024-02-01")) == []


def test_tags_accept_a_comma_separated_string_and_ignore_blanks(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", tags="iot, finance")) == ["Home Banking", "Smart Home"]
        assert _titles(repository.filter("", tags=["", "  "])) == _titles(repository.filter(""))


def test_multiple_tags_match_any_of_them(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        assert _titles(ExploreRepository().filter("", tags=["automotive", "finance"])) == [
            "Home Banking",
            "Car Configurator",
        ]


def test_available_tags_are_unique_sorted_and_only_from_published_datasets(test_app, clean_database):
    with test_app.app_context():
        _seed_corpus()
        _make_dataset(title="Draft", tags="secret", dataset_doi=None)
        _make_dataset(title="Second Home", tags="IoT, Finance")
        assert ExploreRepository().available_tags() == ["automotive", "finance", "home", "iot"]


def _seed_mixed_corpus():
    _seed_corpus()
    seed_eval_corpus()


EVAL_TITLES = ["French Summaries", "Arithmetic Bench"]
UVL_TITLES = ["Home Banking", "Car Configurator", "Smart Home"]


def test_blank_query_mixes_uvl_and_eval_datasets_without_duplicates(test_app, clean_database):
    with test_app.app_context():
        _seed_mixed_corpus()
        # "Arithmetic Bench" has two authors and must still appear once.
        assert _titles(ExploreRepository().filter("")) == EVAL_TITLES + UVL_TITLES


@pytest.mark.parametrize("query", ["arithmetic", "grader", "exact_match", "math"])
def test_query_matches_eval_datasets_by_title_author_and_eval_metadata(test_app, clean_database, query):
    with test_app.app_context():
        _seed_mixed_corpus()
        assert _titles(ExploreRepository().filter(query)) == ["Arithmetic Bench"]


def test_dataset_type_narrows_the_results(test_app, clean_database):
    with test_app.app_context():
        _seed_mixed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", dataset_type="uvl")) == UVL_TITLES
        assert _titles(repository.filter("", dataset_type="eval")) == EVAL_TITLES
        assert _titles(repository.filter("", dataset_type="any")) == EVAL_TITLES + UVL_TITLES
        assert _titles(repository.filter("", dataset_type="spreadsheet")) == EVAL_TITLES + UVL_TITLES


@pytest.mark.parametrize(
    "criteria, expected",
    [
        ({"task": "question_answering"}, ["Arithmetic Bench"]),
        ({"task": "summarization"}, ["French Summaries"]),
        ({"task": "generation"}, []),
        ({"language": "es"}, ["Arithmetic Bench"]),
        ({"language": "EN"}, ["Arithmetic Bench"]),
        ({"language": "ent"}, ["French Summaries"]),
        ({"metric": "f1"}, ["Arithmetic Bench"]),
        ({"metric": "exact"}, []),
        ({"metric": "exact.match"}, []),
        ({"metric": "%"}, []),
        ({"category": "Reading Comprehension"}, ["Arithmetic Bench"]),
        ({"category": "comprehension"}, []),
        ({"category": "news"}, ["French Summaries"]),
        ({"language": "de"}, []),
    ],
)
def test_eval_filters_match_whole_values_of_published_eval_datasets(test_app, clean_database, criteria, expected):
    with test_app.app_context():
        _seed_mixed_corpus()
        assert _titles(ExploreRepository().filter("", **criteria)) == expected


def test_eval_filters_combine_with_each_other_and_with_common_filters(test_app, clean_database):
    with test_app.app_context():
        _seed_mixed_corpus()
        repository = ExploreRepository()
        assert _titles(repository.filter("", language="es", metric="f1", author="frank")) == ["Arithmetic Bench"]
        assert _titles(repository.filter("", language="es", metric="rouge")) == []
        assert _titles(repository.filter("french", dataset_type="eval", task="summarization")) == ["French Summaries"]


@pytest.mark.parametrize(
    "criteria",
    [
        {"task": "any", "language": "any", "metric": "any", "category": "any"},
        {"task": "", "language": "   ", "metric": None, "category": ""},
        {"task": "not-a-task", "language": 7, "metric": ["f1"], "category": "math,news"},
    ],
)
def test_empty_and_invalid_eval_filters_are_ignored(test_app, clean_database, criteria):
    with test_app.app_context():
        _seed_mixed_corpus()
        assert _titles(ExploreRepository().filter("", **criteria)) == EVAL_TITLES + UVL_TITLES


def test_eval_filters_are_ignored_for_uvl_datasets(test_app, clean_database):
    with test_app.app_context():
        _seed_mixed_corpus()
        results = ExploreRepository().filter(
            "",
            dataset_type="uvl",
            task=EvalTaskType.SUMMARIZATION.value,
            language="fr",
            metric="rouge",
            category="news",
        )
        assert _titles(results) == UVL_TITLES


def test_available_eval_values_are_unique_sorted_and_only_from_published_datasets(test_app, clean_database):
    with test_app.app_context():
        _seed_mixed_corpus()
        make_eval_dataset("Extra", languages="EN", metrics=None, categories=None)
        assert ExploreRepository().available_eval_values() == {
            "languages": ["en", "ent", "es", "fr"],
            "metrics": ["exact_match", "F1", "rouge"],
            "categories": ["math", "news", "reading comprehension"],
        }
