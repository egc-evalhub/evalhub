import os
import shutil
from datetime import datetime, timedelta, timezone
from io import BytesIO

from dotenv import load_dotenv
from splent_framework.seeders.BaseSeeder import BaseSeeder
from werkzeug.datastructures import FileStorage

from app.features.auth.models import User
from app.features.dataset.models import (
    Author,
    DataSet,
    DataSetType,
    DSMetaData,
    DSMetrics,
    EvalMetaData,
    EvalTaskType,
    PublicationType,
)
from app.features.dataset.services import (
    DataSetVersionService,
    DraftFileService,
    calculate_checksum_and_size,
)
from app.features.featuremodel.models import FeatureModel, FMMetaData
from app.features.hubfile.models import DataSplit, FileType, Hubfile
from app.features.hubfile.services import HubfileService

EVAL_EXAMPLES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "eval_examples")


def _file(name, split=DataSplit.TEST, source=None):
    """A JSONL file of a sample dataset: its name in the hub and the sample it is copied from."""
    return {"name": name, "split": split, "source": source or name}


# Sample EvalHub datasets. All the cases, including the news texts, were written for these samples.
EVAL_DATASETS = [
    {
        "slug": "spanish-geography-history-qa",
        "title": "Spanish Geography and History QA",
        "description": "Short questions in Spanish about the geography and history of Spain, "
        "each with a single reference answer.",
        "tags": "qa,spanish,geography,history",
        "task_type": EvalTaskType.QUESTION_ANSWERING,
        "languages": ["es"],
        "metrics": ["exact_match"],
        "categories": ["geografía", "historia"],
        "authors": [("García, Lucía", "University of Seville"), ("Romero, Pablo", "University of Seville")],
        "files": [_file("geography_history_es.jsonl")],
    },
    {
        "slug": "product-review-sentiment",
        "title": "Product Review Sentiment (Spanish and English)",
        "description": "Product reviews in Spanish and English labelled as positive, negative or neutral, "
        "including ironic and mixed opinions. Split into train and test.",
        "tags": "sentiment,classification,reviews,multilingual",
        "task_type": EvalTaskType.CLASSIFICATION,
        "languages": ["es", "en"],
        "metrics": ["accuracy", "f1"],
        "categories": ["electrónica", "hogar", "libros"],
        "authors": [("Navarro, Inés", "University of Granada")],
        "files": [
            _file("sentiment_reviews_train.jsonl", DataSplit.TRAIN),
            _file("sentiment_reviews_test.jsonl"),
        ],
    },
    {
        "slug": "english-spanish-translation",
        "title": "English to Spanish Translation",
        "description": "Everyday and technical English sentences with a reference translation into Spanish, "
        "from literal phrases to idioms.",
        "tags": "translation,english,spanish",
        "task_type": EvalTaskType.TRANSLATION,
        "languages": ["en", "es"],
        "metrics": ["bleu"],
        "categories": ["everyday", "technical"],
        "authors": [("Ortega, Daniel", "University of Malaga"), ("Smith, Emma", "University of Leeds")],
        "files": [_file("translation_en_es.jsonl")],
        "v2_files": [_file("translation_en_es.jsonl", source="translation_en_es_v2.jsonl")],
        "v2_changelog": "Added eight cases: four everyday and four technical sentences.",
    },
    {
        "slug": "spanish-news-summarization",
        "title": "Spanish Short News Summarization",
        "description": "Short fictional news stories in Spanish about economy, science and sport, "
        "each with a one-sentence reference summary.",
        "tags": "summarization,spanish,news",
        "task_type": EvalTaskType.SUMMARIZATION,
        "languages": ["es"],
        "metrics": ["rouge-l"],
        "categories": ["economía", "ciencia", "deportes"],
        "authors": [("Molina, Carmen", "University of Cadiz")],
        "files": [_file("news_summaries_es.jsonl")],
    },
    {
        "slug": "science-multiple-choice",
        "title": "Science Multiple Choice",
        "description": "Multiple choice questions in English about physics, chemistry and biology, "
        "with four options and one correct answer.",
        "tags": "multiple-choice,science,english",
        "task_type": EvalTaskType.MULTIPLE_CHOICE,
        "languages": ["en"],
        "metrics": ["accuracy"],
        "categories": ["physics", "chemistry", "biology"],
        "authors": [("Brown, Oliver", "University of Leeds"), ("Vega, Marta", "University of Seville")],
        "files": [_file("science_multiple_choice_en.jsonl")],
    },
]


class DataSetSeeder(BaseSeeder):

    priority = 2  # Lower priority

    def run(self):
        # Retrieve users
        user1 = User.query.filter_by(email="user1@example.com").first()
        user2 = User.query.filter_by(email="user2@example.com").first()

        if not user1 or not user2:
            raise Exception("Users not found. Please seed users first.")

        # Create DSMetrics instance
        ds_metrics = DSMetrics(number_of_models="5", number_of_features="50")
        seeded_ds_metrics = self.seed([ds_metrics])[0]

        # Create DSMetaData instances
        ds_meta_data_list = [
            DSMetaData(
                deposition_id=1 + i,
                title=f"Sample dataset {i+1}",
                description=f"Description for dataset {i+1}",
                publication_type=PublicationType.DATA_MANAGEMENT_PLAN,
                publication_doi=f"10.1234/dataset{i+1}",
                dataset_doi=f"10.1234/dataset{i+1}",
                tags="tag1, tag2",
                ds_metrics_id=seeded_ds_metrics.id,
            )
            for i in range(4)
        ]
        seeded_ds_meta_data = self.seed(ds_meta_data_list)

        # Create Author instances and associate with DSMetaData
        authors = [
            Author(
                name=f"Author {i+1}",
                affiliation=f"Affiliation {i+1}",
                orcid=f"0000-0000-0000-000{i}",
                ds_meta_data_id=seeded_ds_meta_data[i % 4].id,
            )
            for i in range(4)
        ]
        self.seed(authors)

        # Create DataSet instances
        datasets = [
            DataSet(
                user_id=user1.id if i % 2 == 0 else user2.id,
                ds_meta_data_id=seeded_ds_meta_data[i].id,
                created_at=datetime.now(timezone.utc),
            )
            for i in range(4)
        ]
        seeded_datasets = self.seed(datasets)

        # Assume there are 12 UVL files, create corresponding FMMetaData and FeatureModel
        fm_meta_data_list = [
            FMMetaData(
                uvl_filename=f"file{i+1}.uvl",
                title=f"Feature Model {i+1}",
                description=f"Description for feature model {i+1}",
                publication_type=PublicationType.SOFTWARE_DOCUMENTATION,
                publication_doi=f"10.1234/fm{i+1}",
                tags="tag1, tag2",
                uvl_version="1.0",
            )
            for i in range(12)
        ]
        seeded_fm_meta_data = self.seed(fm_meta_data_list)

        # Create Author instances and associate with FMMetaData
        fm_authors = [
            Author(
                name=f"Author {i+5}",
                affiliation=f"Affiliation {i+5}",
                orcid=f"0000-0000-0000-000{i+5}",
                fm_meta_data_id=seeded_fm_meta_data[i].id,
            )
            for i in range(12)
        ]
        self.seed(fm_authors)

        feature_models = [
            FeatureModel(data_set_id=seeded_datasets[i // 3].id, fm_meta_data_id=seeded_fm_meta_data[i].id)
            for i in range(12)
        ]
        seeded_feature_models = self.seed(feature_models)

        # Create files, associate them with FeatureModels and copy files
        load_dotenv()
        working_dir = os.getenv("WORKING_DIR", "")
        src_folder = os.path.join(working_dir, "app", "features", "dataset", "uvl_examples")
        for i in range(12):
            file_name = f"file{i+1}.uvl"
            feature_model = seeded_feature_models[i]
            dataset = next(ds for ds in seeded_datasets if ds.id == feature_model.data_set_id)
            user_id = dataset.user_id

            dest_folder = os.path.join(working_dir, "uploads", f"user_{user_id}", f"dataset_{dataset.id}")
            os.makedirs(dest_folder, exist_ok=True)
            shutil.copy(os.path.join(src_folder, file_name), dest_folder)

            file_path = os.path.join(dest_folder, file_name)

            uvl_file = Hubfile(
                name=file_name,
                checksum=f"checksum{i+1}",
                size=os.path.getsize(file_path),
                data_set_id=dataset.id,
                feature_model_id=feature_model.id,
                file_type=FileType.UVL,
            )
            self.seed([uvl_file])


def _seeded_users():
    users = [User.query.filter_by(email=f"user{number}@example.com").first() for number in (1, 2)]
    if not all(users):
        raise Exception("Users not found. Please seed users first.")
    return users


class EvalDataSetSeeder(BaseSeeder):
    """Published EvalHub evaluation datasets built from the JSONL samples in ``eval_examples/``."""

    priority = 3  # After the users and the UVL datasets, whose ids stay the same

    def run(self):
        users = _seeded_users()
        now = datetime.now(timezone.utc)
        for index, sample in enumerate(EVAL_DATASETS):
            owner = users[index % len(users)]
            created_at = now - timedelta(days=len(EVAL_DATASETS) - index)
            dataset = self._seed_dataset(sample, owner, created_at, deposition_id=101 + index)
            if "v2_files" in sample:
                self._publish_second_version(dataset, owner, sample, deposition_id=201 + index)

    def _seed_dataset(self, sample, owner, created_at, deposition_id) -> DataSet:
        doi = f"10.1234/eval-{sample['slug']}"
        # The DOI must be set before the dataset is inserted: that is what makes version 1 published.
        meta = DSMetaData(
            deposition_id=deposition_id,
            title=sample["title"],
            description=sample["description"],
            publication_type=PublicationType.OTHER,
            dataset_doi=f"{doi}.v1",
            tags=sample["tags"],
            authors=[Author(name=name, affiliation=affiliation) for name, affiliation in sample["authors"]],
        )
        self.seed([meta])

        dataset = DataSet(
            user_id=owner.id,
            ds_meta_data_id=meta.id,
            created_at=created_at,
            dataset_type=DataSetType.EVAL,
            concept_doi=doi,
            eval_meta_data=EvalMetaData(
                task_type=sample["task_type"],
                languages=", ".join(sample["languages"]),
                evaluation_metrics=", ".join(sample["metrics"]),
                categories=", ".join(sample["categories"]),
                license="CC-BY-4.0",
            ),
        )
        self.seed([dataset])

        folder = HubfileService.storage_dir(owner.id, dataset.id)
        os.makedirs(folder, exist_ok=True)
        hubfiles = []
        for file in sample["files"]:
            path = os.path.join(folder, file["name"])
            shutil.copy(os.path.join(EVAL_EXAMPLES_DIR, file["source"]), path)
            checksum, size = calculate_checksum_and_size(path)
            hubfile = Hubfile(
                name=file["name"], checksum=checksum, size=size, data_set_id=dataset.id, file_type=FileType.JSONL
            )
            with open(path, "rb") as content:
                DraftFileService._fill_eval_metadata(hubfile, content.read(), file["split"])
            hubfiles.append(hubfile)
        self.seed(hubfiles)
        return dataset

    def _publish_second_version(self, dataset, owner, sample, deposition_id):
        """Version 2 goes through the same services as a real one, without a remote deposition."""
        versions = DataSetVersionService()
        draft = versions.create_draft(dataset, owner, base_version_number=1, changelog=sample["v2_changelog"])
        draft.ds_meta_data.deposition_id = deposition_id
        files = DraftFileService()
        for file in sample["v2_files"]:
            replaced = next(hubfile for hubfile in draft.files if hubfile.name == file["name"])
            with open(os.path.join(EVAL_EXAMPLES_DIR, file["source"]), "rb") as content:
                upload = FileStorage(stream=BytesIO(content.read()), filename=file["name"])
            files.replace_file(dataset, owner, draft.version_number, replaced.id, upload)
        versions.mark_published(draft, f"{dataset.concept_doi}.v{draft.version_number}", dataset.concept_doi)
