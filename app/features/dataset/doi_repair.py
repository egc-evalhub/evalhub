"""Find and repair DOIs that more than one dataset holds.

Fakenodo used to keep its id counter in a file that Render deleted on every
deploy, while MariaDB kept the datasets. After a deploy it issued DOIs and
concept DOIs that older datasets already held, so those DOIs, and the
``All versions`` link built from the concept DOI, could open the wrong dataset.

``flask dataset-dois check`` lists the conflicts. ``flask dataset-dois repair``
shows what it would change and ``--apply`` changes it: the dataset that received
a DOI first (the oldest one) keeps it, and every later dataset that holds one of
those DOIs loses all its DOIs and its deposition ids. Those datasets keep their
files and versions and appear as unsynchronized; their owners upload them again
to receive new, unique DOIs.
"""

from collections import defaultdict

import click
from flask.cli import AppGroup

from app import db
from app.features.dataset.models import DataSet

dataset_dois_cli = AppGroup("dataset-dois", help="Find and repair DOIs held by more than one dataset.")


def find_duplicate_dois() -> dict[str, list[int]]:
    """Map every DOI held by more than one dataset to the ids of those datasets, oldest first."""
    owners: dict[str, set[int]] = defaultdict(set)
    for dataset in DataSet.query.all():
        for doi in dataset_dois(dataset):
            owners[doi].add(dataset.id)
    return {doi: sorted(ids) for doi, ids in sorted(owners.items()) if len(ids) > 1}


def dataset_dois(dataset: DataSet) -> set[str]:
    dois = {dataset.concept_doi, dataset.ds_meta_data.dataset_doi}
    for version in dataset.versions:
        dois.update((version.version_doi, version.ds_meta_data.dataset_doi))
    return {doi for doi in dois if doi}


def datasets_to_detach(duplicates: dict[str, list[int]]) -> list[int]:
    """Every dataset that holds a duplicated DOI except the oldest holder of that DOI."""
    return sorted({dataset_id for ids in duplicates.values() for dataset_id in ids[1:]})


def detach_dataset(dataset: DataSet) -> None:
    """Remove every DOI and deposition id of ``dataset`` so it can be published again."""
    dataset.concept_doi = None
    metadata = [dataset.ds_meta_data, *(version.ds_meta_data for version in dataset.versions)]
    for meta in metadata:
        meta.dataset_doi = None
        meta.deposition_id = None
    for version in dataset.versions:
        version.version_doi = None


def _report(duplicates: dict[str, list[int]]) -> None:
    for doi, ids in duplicates.items():
        titles = ", ".join(f"#{dataset_id} {db.session.get(DataSet, dataset_id).name()!r}" for dataset_id in ids)
        click.echo(f"{doi}: {titles}")


@dataset_dois_cli.command("check")
def check_command():
    """List DOIs held by more than one dataset. Exits with status 1 if there are any."""
    duplicates = find_duplicate_dois()
    if not duplicates:
        click.echo("No duplicated DOIs.")
        return
    _report(duplicates)
    raise SystemExit(1)


@dataset_dois_cli.command("repair")
@click.option("--apply", "apply_changes", is_flag=True, help="Write the changes. Without it nothing is saved.")
def repair_command(apply_changes: bool):
    """Keep each duplicated DOI on its oldest dataset and remove the DOIs of the later ones."""
    duplicates = find_duplicate_dois()
    if not duplicates:
        click.echo("No duplicated DOIs.")
        return
    _report(duplicates)
    detached = datasets_to_detach(duplicates)
    for dataset_id in detached:
        dataset = db.session.get(DataSet, dataset_id)
        click.echo(f"Detaching dataset #{dataset.id} {dataset.name()!r}: {sorted(dataset_dois(dataset))}")
        detach_dataset(dataset)
    if not apply_changes:
        db.session.rollback()
        click.echo("Dry run: nothing was saved. Run again with --apply to save these changes.")
        return
    db.session.commit()
    remaining = find_duplicate_dois()
    click.echo(f"Detached {len(detached)} dataset(s). Duplicated DOIs left: {len(remaining)}.")
