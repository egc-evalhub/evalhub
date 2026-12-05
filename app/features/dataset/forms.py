import os

from flask_wtf import FlaskForm
from wtforms import FieldList, FormField, SelectField, StringField, SubmitField, TextAreaField
from wtforms.validators import URL, DataRequired, Length, Optional, ValidationError

from app.features.dataset.models import DataSetType, EvalTaskType, PublicationType, split_csv
from app.features.hubfile.models import DataSplit


class AuthorForm(FlaskForm):
    name = StringField("Name", validators=[DataRequired()])
    affiliation = StringField("Affiliation")
    orcid = StringField("ORCID")
    gnd = StringField("GND")

    class Meta:
        csrf = False  # disable CSRF because is subform

    def get_author(self):
        return {
            "name": self.name.data,
            "affiliation": self.affiliation.data,
            "orcid": self.orcid.data,
        }


class FeatureModelForm(FlaskForm):
    uvl_filename = StringField("UVL Filename", validators=[DataRequired()])
    title = StringField("Title", validators=[Optional()])
    desc = TextAreaField("Description", validators=[Optional()])
    publication_type = SelectField(
        "Publication type",
        choices=[(pt.value, pt.name.replace("_", " ").title()) for pt in PublicationType],
        validators=[Optional()],
    )
    publication_doi = StringField("Publication DOI", validators=[Optional(), URL()])
    tags = StringField("Tags (separated by commas)")
    version = StringField("UVL Version")
    authors = FieldList(FormField(AuthorForm))

    class Meta:
        csrf = False  # disable CSRF because is subform

    def get_authors(self):
        return [author.get_author() for author in self.authors]

    def get_fmmetadata(self):
        return {
            "uvl_filename": self.uvl_filename.data,
            "title": self.title.data,
            "description": self.desc.data,
            "publication_type": self.publication_type.data,
            "publication_doi": self.publication_doi.data,
            "tags": self.tags.data,
            "uvl_version": self.version.data,
        }


class EvalFileForm(FlaskForm):
    """A JSONL file previously sent to the temporary upload folder."""

    jsonl_filename = StringField("JSONL Filename", validators=[DataRequired()])
    split = SelectField(
        "Split",
        choices=[(split.value, split.name.title()) for split in DataSplit],
        default=DataSplit.TEST.value,
    )

    class Meta:
        csrf = False  # disable CSRF because is subform

    def validate_jsonl_filename(self, field):
        name = field.data
        if os.path.basename(name) != name or not name.lower().endswith(".jsonl"):
            raise ValidationError("Not a valid JSONL filename.")


def _normalize_csv(value):
    """``" en ,es,"`` -> ``"en, es"``; ``None`` when nothing is left."""
    return ", ".join(split_csv(value)) or None


class DataSetForm(FlaskForm):
    dataset_type = SelectField(
        "Dataset type",
        choices=[(DataSetType.UVL.value, "UVL feature models"), (DataSetType.EVAL.value, "LLM evaluation (JSONL)")],
        default=DataSetType.UVL.value,
    )
    title = StringField("Title", validators=[DataRequired()])
    desc = TextAreaField("Description", validators=[DataRequired()])
    publication_type = SelectField(
        "Publication type",
        choices=[(pt.value, pt.name.replace("_", " ").title()) for pt in PublicationType],
        validators=[DataRequired()],
    )
    publication_doi = StringField("Publication DOI", validators=[Optional(), URL()])
    dataset_doi = StringField("Dataset DOI", validators=[Optional(), URL()])
    tags = StringField("Tags (separated by commas)")
    authors = FieldList(FormField(AuthorForm))
    feature_models = FieldList(FormField(FeatureModelForm), min_entries=1)

    # EvalHub datasets only. They are validated when ``dataset_type`` is ``eval``.
    task_type = SelectField(
        "Task",
        choices=[("", "Select a task")] + [(task.value, task.name.replace("_", " ").title()) for task in EvalTaskType],
        default="",
    )
    languages = StringField("Language(s)", validators=[Length(max=120)])
    evaluation_metrics = StringField("Metric(s)", validators=[Length(max=255)])
    categories = StringField("Categories", validators=[Length(max=255)])
    jsonl_files = FieldList(FormField(EvalFileForm))

    submit = SubmitField("Submit")

    def is_eval(self):
        return self.dataset_type.data == DataSetType.EVAL.value

    def validate(self, extra_validators=None):
        # Each dataset type has its own file list: drop the other one so it is not validated.
        unused = self.feature_models if self.is_eval() else self.jsonl_files
        while unused.entries:
            unused.pop_entry()
        valid = super().validate(extra_validators)
        if self.is_eval():
            valid = self._validate_eval_files() and valid
        return valid

    def validate_task_type(self, field):
        if self.is_eval() and not field.data:
            raise ValidationError("Select the task the dataset evaluates.")

    def validate_languages(self, field):
        if self.is_eval() and not split_csv(field.data):
            raise ValidationError("Indicate at least one language.")

    def _validate_eval_files(self):
        names = [entry.jsonl_filename.data for entry in self.jsonl_files]
        if not names:
            error = "Upload at least one JSONL file."
        elif len(set(names)) != len(names):
            error = "Each JSONL file can only be added once."
        else:
            return True
        # ``FieldList.errors`` holds one item per entry; a list-wide message is appended to it.
        self.jsonl_files.errors = list(self.jsonl_files.errors) + [error]
        return False

    def get_eval_metadata(self):
        return {
            "task_type": EvalTaskType(self.task_type.data),
            "languages": _normalize_csv(self.languages.data),
            "evaluation_metrics": _normalize_csv(self.evaluation_metrics.data),
            "categories": _normalize_csv(self.categories.data),
        }

    def get_eval_files(self):
        """``(filename, split)`` of every JSONL file of the form."""
        return [(entry.jsonl_filename.data, DataSplit(entry.split.data)) for entry in self.jsonl_files]

    def get_dsmetadata(self):

        publication_type_converted = self.convert_publication_type(self.publication_type.data)

        return {
            "title": self.title.data,
            "description": self.desc.data,
            "publication_type": publication_type_converted,
            "publication_doi": self.publication_doi.data,
            "dataset_doi": self.dataset_doi.data,
            "tags": self.tags.data,
        }

    def convert_publication_type(self, value):
        for pt in PublicationType:
            if pt.value == value:
                return pt.name
        return "NONE"

    def get_authors(self):
        return [author.get_author() for author in self.authors]
