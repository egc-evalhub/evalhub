"""HTTP integration tests for explore via the Flask test client."""

from datetime import datetime

import pytest

from app import db
from app.features.auth.models import User
from app.features.dataset.models import Author, DataSet, DSMetaData, EvalTaskType, PublicationType
from app.features.explore.tests.eval_corpus import make_eval_dataset, seed_eval_corpus
from app.features.featuremodel.models import FeatureModel, FMMetaData

pytestmark = pytest.mark.integration


def _owner():
    user = User.query.filter_by(email="owner@example.com").first()
    if user is None:
        user = User(email="owner@example.com")
        user.set_password("ownerpass")
        db.session.add(user)
        db.session.flush()
    return user


def _make_dataset(title, description, author_name, tags, created_at, publication_type):
    ds_meta_data = DSMetaData(
        title=title,
        description=description,
        publication_type=publication_type,
        dataset_doi="10.1234/default",
        tags=tags,
    )
    db.session.add(ds_meta_data)
    db.session.flush()
    db.session.add(Author(name=author_name, affiliation="Some University", ds_meta_data_id=ds_meta_data.id))
    dataset = DataSet(user_id=_owner().id, ds_meta_data_id=ds_meta_data.id, created_at=created_at)
    fm_meta_data = FMMetaData(
        uvl_filename=f"{title.lower().replace(' ', '_')}.uvl",
        title=title,
        description=description,
        publication_type=publication_type,
        tags=tags,
    )
    db.session.add_all([dataset, fm_meta_data])
    db.session.flush()
    db.session.add(FeatureModel(data_set_id=dataset.id, fm_meta_data_id=fm_meta_data.id))
    db.session.commit()
    return dataset


def _seed_corpus(test_app):
    with test_app.app_context():
        _make_dataset(
            "Smart Home",
            "home automation product line",
            "Alice Doe",
            "iot,home",
            datetime(2024, 1, 1),
            PublicationType.JOURNAL_ARTICLE,
        )
        _make_dataset(
            "Car Configurator",
            "vehicle variability",
            "Bob Roe",
            "automotive",
            datetime(2024, 2, 1),
            PublicationType.BOOK,
        )
        _make_dataset(
            "Home Banking",
            "finance product line",
            "Carol Poe",
            "finance",
            datetime(2024, 3, 1),
            PublicationType.JOURNAL_ARTICLE,
        )


def test_explore_page_renders_the_search_form(test_client):
    response = test_client.get("/explore")
    assert response.status_code == 200
    assert b"<b>Explore</b>" in response.data
    assert b'name="query"' in response.data
    assert b'name="publication_type"' in response.data


def test_search_returns_only_the_matching_datasets(test_app, test_client):
    _seed_corpus(test_app)
    response = test_client.post("/explore", json={"query": "alice"})
    assert response.status_code == 200
    payload = response.get_json()
    assert [dataset["title"] for dataset in payload] == ["Smart Home"]
    assert [author["name"] for author in payload[0]["authors"]] == ["Alice Doe"]
    assert payload[0]["tags"] == ["iot", "home"]


def test_search_with_an_empty_payload_returns_every_dataset_newest_first(test_app, test_client):
    _seed_corpus(test_app)
    response = test_client.post("/explore", json={})
    assert response.status_code == 200
    assert [dataset["title"] for dataset in response.get_json()] == [
        "Home Banking",
        "Car Configurator",
        "Smart Home",
    ]


def test_search_honours_sorting_and_publication_type(test_app, test_client):
    _seed_corpus(test_app)

    oldest = test_client.post("/explore", json={"query": "home", "sorting": "oldest"})
    assert [dataset["title"] for dataset in oldest.get_json()] == ["Smart Home", "Home Banking"]

    books = test_client.post("/explore", json={"query": "", "publication_type": "book"})
    assert [dataset["title"] for dataset in books.get_json()] == ["Car Configurator"]


def test_search_returns_an_empty_list_when_nothing_matches(test_app, test_client):
    _seed_corpus(test_app)
    response = test_client.post("/explore", json={"query": "nothingmatchesthis"})
    assert response.status_code == 200
    assert response.get_json() == []


def test_search_without_a_json_body_behaves_like_an_unfiltered_search(test_app, test_client):
    _seed_corpus(test_app)
    response = test_client.post("/explore")
    assert response.status_code == 200
    assert [dataset["title"] for dataset in response.get_json()] == [
        "Home Banking",
        "Car Configurator",
        "Smart Home",
    ]


def test_explore_page_offers_author_date_and_tag_filters(test_app, test_client):
    _seed_corpus(test_app)
    response = test_client.get("/explore")
    assert response.status_code == 200
    for field in (b'name="author"', b'name="date_from"', b'name="date_to"', b'name="tags"'):
        assert field in response.data
    for tag in (b"automotive", b"finance", b"home", b"iot"):
        assert b'<option value="' + tag + b'">' in response.data


def test_search_filters_by_author(test_app, test_client):
    _seed_corpus(test_app)
    response = test_client.post("/explore", json={"author": "bob"})
    assert [dataset["title"] for dataset in response.get_json()] == ["Car Configurator"]


def test_search_filters_by_date_range(test_app, test_client):
    _seed_corpus(test_app)
    response = test_client.post("/explore", json={"date_from": "2024-02-01", "date_to": "2024-02-01"})
    assert [dataset["title"] for dataset in response.get_json()] == ["Car Configurator"]


def test_search_filters_by_several_tags(test_app, test_client):
    _seed_corpus(test_app)
    response = test_client.post("/explore", json={"tags": ["iot", "finance"]})
    assert [dataset["title"] for dataset in response.get_json()] == ["Home Banking", "Smart Home"]


def test_search_combines_filters(test_app, test_client):
    _seed_corpus(test_app)
    payload = {"query": "home", "author": "carol", "tags": ["finance"], "date_from": "2024-03-01"}
    response = test_client.post("/explore", json=payload)
    assert [dataset["title"] for dataset in response.get_json()] == ["Home Banking"]
    payload["date_from"] = "2024-04-01"
    assert test_client.post("/explore", json=payload).get_json() == []


def _seed_mixed_corpus(test_app):
    _seed_corpus(test_app)
    with test_app.app_context():
        seed_eval_corpus()


def test_search_serializes_eval_datasets(test_app, test_client):
    _seed_mixed_corpus(test_app)
    response = test_client.post("/explore", json={"dataset_type": "eval", "metric": "rouge"})
    assert response.status_code == 200
    [dataset] = response.get_json()
    assert dataset["title"] == "French Summaries"
    assert dataset["dataset_type"] == "eval"
    assert dataset["eval_meta_data"]["task_type"] == "summarization"
    assert dataset["eval_meta_data"]["languages"] == ["fr", "ent"]


@pytest.mark.parametrize(
    "payload",
    [
        {"task": "question_answering"},
        {"language": "es"},
        {"metric": "f1"},
        {"category": "math"},
    ],
)
def test_search_filters_by_each_eval_criterion(test_app, test_client, payload):
    _seed_mixed_corpus(test_app)
    response = test_client.post("/explore", json=payload)
    assert [dataset["title"] for dataset in response.get_json()] == ["Arithmetic Bench"]


def test_search_ignores_eval_filters_for_uvl_datasets(test_app, test_client):
    _seed_mixed_corpus(test_app)
    response = test_client.post("/explore", json={"dataset_type": "uvl", "language": "es"})
    assert [dataset["title"] for dataset in response.get_json()] == ["Home Banking", "Car Configurator", "Smart Home"]


def test_explore_page_offers_dataset_type_and_eval_filters(test_app, test_client):
    _seed_mixed_corpus(test_app)
    response = test_client.get("/explore")
    assert response.status_code == 200
    for field in (b'name="dataset_type"', b'name="task"', b'name="language"', b'name="metric"', b'name="category"'):
        assert field in response.data
    assert b'id="eval-filters"' in response.data
    for value in (b"question_answering", b"es", b"rouge", b"reading comprehension"):
        assert b'<option value="' + value + b'">' in response.data
    # Values of unpublished datasets are not offered.
    assert b'<option value="bleu">' not in response.data


# End-to-end advanced-search workflow over a corpus mixing UVL and JSONL evaluation datasets.


def _set_orcid(author_name, orcid):
    Author.query.filter_by(name=author_name).update({"orcid": orcid})
    db.session.commit()


def _seed_workflow_corpus(test_app):
    _seed_mixed_corpus(test_app)
    with test_app.app_context():
        make_eval_dataset(
            "Home Dialogues",
            task_type=EvalTaskType.GENERATION,
            languages="es",
            metrics="bleu",
            categories="home",
            created_at=datetime(2024, 2, 15),
            authors=("Alice Doe",),
            tags="iot,speech",
        )
        _set_orcid("Alice Doe", "0000-0001-1111-1111")
        _set_orcid("Frank Grader", "0000-0002-2222-2222")


ALL_NEWEST_FIRST = [
    "French Summaries",
    "Arithmetic Bench",
    "Home Banking",
    "Home Dialogues",
    "Car Configurator",
    "Smart Home",
]


def _search(test_client, payload):
    response = test_client.post("/explore", json=payload)
    assert response.status_code == 200
    return [dataset["title"] for dataset in response.get_json()]


def test_search_returns_uvl_and_eval_datasets_together(test_app, test_client):
    _seed_workflow_corpus(test_app)
    payload = test_client.post("/explore", json={}).get_json()
    assert [(dataset["title"], dataset["dataset_type"]) for dataset in payload] == [
        ("French Summaries", "eval"),
        ("Arithmetic Bench", "eval"),
        ("Home Banking", "uvl"),
        ("Home Dialogues", "eval"),
        ("Car Configurator", "uvl"),
        ("Smart Home", "uvl"),
    ]
    assert [dataset["eval_meta_data"] is None for dataset in payload] == [False, False, True, False, True, True]


@pytest.mark.parametrize(
    "author, expected",
    [
        ("alice", ["Home Dialogues", "Smart Home"]),
        ("some university", ["Home Banking", "Car Configurator", "Smart Home"]),
        ("eval lab", ["French Summaries", "Arithmetic Bench", "Home Dialogues"]),
        ("0000-0001-1111-1111", ["Home Dialogues", "Smart Home"]),
        ("2222-2222", ["Arithmetic Bench"]),
        ("9999-9999", []),
    ],
)
def test_search_filters_by_author_name_affiliation_and_orcid(test_app, test_client, author, expected):
    _seed_workflow_corpus(test_app)
    assert _search(test_client, {"author": author}) == expected


@pytest.mark.parametrize(
    "payload, expected",
    [
        ({"date_from": "2024-02-01", "date_to": "2024-03-01"}, ["Home Banking", "Home Dialogues", "Car Configurator"]),
        ({"date_from": "2024-03-01"}, ["French Summaries", "Arithmetic Bench", "Home Banking"]),
        ({"date_to": "2024-02-15"}, ["Home Dialogues", "Car Configurator", "Smart Home"]),
        ({"date_from": "2024-03-01", "date_to": "2024-02-01"}, []),
        ({"date_from": "2024-07-01", "date_to": "9999-12-31"}, ["French Summaries"]),
    ],
)
def test_search_filters_by_complete_and_open_ended_date_ranges(test_app, test_client, payload, expected):
    _seed_workflow_corpus(test_app)
    assert _search(test_client, payload) == expected


def test_search_matches_any_of_several_tags_across_dataset_types(test_app, test_client):
    _seed_workflow_corpus(test_app)
    assert _search(test_client, {"tags": ["speech", "finance"]}) == ["Home Banking", "Home Dialogues"]
    assert _search(test_client, {"tags": ["iot", "automotive"]}) == [
        "Home Dialogues",
        "Car Configurator",
        "Smart Home",
    ]


@pytest.mark.parametrize(
    "payload, expected",
    [
        ({"publication_type": "article"}, ["Home Banking", "Smart Home"]),
        ({"publication_type": "book", "dataset_type": "uvl"}, ["Car Configurator"]),
        ({"publication_type": "other"}, ["French Summaries", "Arithmetic Bench", "Home Dialogues"]),
        ({"publication_type": "article", "tags": ["iot"], "author": "alice"}, ["Smart Home"]),
        ({"query": "smart_home"}, ["Smart Home"]),
    ],
)
def test_search_preserves_the_uvl_filters_next_to_eval_datasets(test_app, test_client, payload, expected):
    _seed_workflow_corpus(test_app)
    assert _search(test_client, payload) == expected


def test_search_combines_every_filter_for_uvl_datasets(test_app, test_client):
    _seed_workflow_corpus(test_app)
    payload = {
        "query": "automation",
        "dataset_type": "uvl",
        "publication_type": "article",
        "author": "0000-0001-1111-1111",
        "date_from": "2024-01-01",
        "date_to": "2024-01-31",
        "tags": ["iot", "finance"],
        # Left over from an evaluation search: ignored for UVL datasets.
        "task": "summarization",
        "language": "fr",
    }
    assert _search(test_client, payload) == ["Smart Home"]
    assert _search(test_client, {**payload, "publication_type": "book"}) == []


def test_search_combines_every_filter_for_eval_datasets(test_app, test_client):
    _seed_workflow_corpus(test_app)
    payload = {
        "query": "home",
        "dataset_type": "eval",
        "publication_type": "other",
        "author": "alice",
        "date_from": "2024-02-01",
        "date_to": "2024-02-29",
        "tags": ["speech"],
        "task": "generation",
        "language": "es",
        "metric": "bleu",
        "category": "home",
    }
    assert _search(test_client, payload) == ["Home Dialogues"]
    assert _search(test_client, {**payload, "metric": "rouge"}) == []


@pytest.mark.parametrize(
    "payload, expected",
    [
        ({"query": "home"}, ["Home Banking", "Home Dialogues", "Smart Home"]),
        ({"query": "home", "dataset_type": "eval"}, ["Home Dialogues"]),
        ({"query": "home", "date_from": "2024-02-01"}, ["Home Banking", "Home Dialogues"]),
        ({"query": "home", "tags": ["iot"]}, ["Home Dialogues", "Smart Home"]),
        ({"query": "home", "author": "carol"}, ["Home Banking"]),
        ({"query": "evaluation", "language": "es"}, ["Arithmetic Bench", "Home Dialogues"]),
        ({"query": "french", "metric": "bleu"}, []),
    ],
)
def test_search_combines_free_text_with_filters(test_app, test_client, payload, expected):
    _seed_workflow_corpus(test_app)
    assert _search(test_client, payload) == expected


@pytest.mark.parametrize(
    "payload, newest_first",
    [
        ({}, ALL_NEWEST_FIRST),
        ({"author": "alice"}, ["Home Dialogues", "Smart Home"]),
        ({"language": "es"}, ["Arithmetic Bench", "Home Dialogues"]),
        ({"query": "home", "tags": ["iot"]}, ["Home Dialogues", "Smart Home"]),
        ({"date_from": "2024-02-01", "date_to": "2024-06-01"}, ALL_NEWEST_FIRST[1:5]),
    ],
)
def test_search_sorts_filtered_results_both_ways(test_app, test_client, payload, newest_first):
    _seed_workflow_corpus(test_app)
    assert _search(test_client, {**payload, "sorting": "newest"}) == newest_first
    assert _search(test_client, {**payload, "sorting": "oldest"}) == newest_first[::-1]


@pytest.mark.parametrize(
    "payload",
    [
        {"date_from": "not-a-date", "date_to": "2024-13-40"},
        {"date_to": "9999-12-31"},
        {"date_from": "0001-01-01"},
        {"publication_type": "spreadsheet", "dataset_type": "spreadsheet", "task": "dancing"},
        {"sorting": "sideways", "unknown_filter": "x"},
        {"query": None, "author": None, "tags": None, "sorting": None},
        {"query": 7},
        {"query": ["home"]},
        {"author": 7},
        {"author": ["alice"]},
        {"tags": 7},
        {"tags": {"iot": True}},
        {"publication_type": ["book"], "dataset_type": 7, "date_from": 7, "date_to": ["2024-01-01"]},
    ],
)
def test_search_ignores_invalid_filter_values(test_app, test_client, payload):
    _seed_workflow_corpus(test_app)
    assert _search(test_client, payload) == ALL_NEWEST_FIRST


@pytest.mark.parametrize("body", [["home"], "home", 7])
def test_search_treats_a_non_object_json_body_as_an_unfiltered_search(test_app, test_client, body):
    _seed_workflow_corpus(test_app)
    assert _search(test_client, body) == ALL_NEWEST_FIRST


@pytest.mark.parametrize(
    "query_string",
    [
        "query=home&author=alice&date_from=2024-01-01&date_to=2024-12-31&tags=iot&tags=speech&sorting=oldest",
        "dataset_type=eval&publication_type=other&task=generation&language=es&metric=bleu&category=home",
        "date_from=not-a-date&sorting=sideways&task=dancing&tags=nope&unknown_filter=x",
        "query=%22%3E%3Cscript%3Ealert(1)%3C%2Fscript%3E",
    ],
)
def test_explore_page_loads_from_a_shared_url(test_app, test_client, query_string):
    _seed_workflow_corpus(test_app)
    response = test_client.get(f"/explore?{query_string}")
    assert response.status_code == 200
    assert b'id="filters"' in response.data
    assert b"<script>alert(1)</script>" not in response.data
    # The options a shared URL refers to are there for the page script to select.
    for value in (b"iot", b"speech", b"generation", b"es", b"bleu", b"home"):
        assert b'<option value="' + value + b'">' in response.data
