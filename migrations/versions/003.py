"""Major dataset versions

Revision ID: 003
Revises: 002
Create Date: 2026-12-05 10:00:00.000000

- New table data_set_version: one row per major version of a dataset.
- data_set.concept_doi: DOI shared by every version (filled later by Fakenodo).
- file.data_set_version_id: every file belongs to a version.
- Existing datasets become version 1 (published when they already have a DOI)
  and all their files move to that version.

"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "003"
down_revision = "002"
branch_labels = None
depends_on = None


data_set_table = sa.table(
    "data_set",
    sa.column("id", sa.Integer),
    sa.column("ds_meta_data_id", sa.Integer),
    sa.column("created_at", sa.DateTime),
    sa.column("concept_doi", sa.String),
)
ds_meta_data_table = sa.table(
    "ds_meta_data",
    sa.column("id", sa.Integer),
    sa.column("dataset_doi", sa.String),
)
version_table = sa.table(
    "data_set_version",
    sa.column("id", sa.Integer),
    sa.column("data_set_id", sa.Integer),
    sa.column("version_number", sa.Integer),
    sa.column("state", sa.String),
    sa.column("ds_meta_data_id", sa.Integer),
    sa.column("version_doi", sa.String),
    sa.column("created_at", sa.DateTime),
    sa.column("published_at", sa.DateTime),
)
file_table = sa.table(
    "file",
    sa.column("id", sa.Integer),
    sa.column("data_set_id", sa.Integer),
    sa.column("data_set_version_id", sa.Integer),
)


def _count(table, condition):
    connection = op.get_bind()
    return connection.execute(sa.select(sa.func.count()).select_from(table).where(condition)).scalar()


def upgrade():
    op.create_table(
        "data_set_version",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("data_set_id", sa.Integer(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(length=20), nullable=False, server_default="draft"),
        sa.Column("ds_meta_data_id", sa.Integer(), nullable=False),
        sa.Column("changelog", sa.Text(), nullable=True),
        sa.Column("version_doi", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("published_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["data_set_id"], ["data_set.id"]),
        sa.ForeignKeyConstraint(["ds_meta_data_id"], ["ds_meta_data.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("data_set_id", "version_number", name="uq_data_set_version_number"),
    )

    op.add_column("data_set", sa.Column("concept_doi", sa.String(length=120), nullable=True))

    has_doi = ds_meta_data_table.c.dataset_doi.isnot(None)
    op.execute(
        version_table.insert().from_select(
            ["data_set_id", "version_number", "state", "ds_meta_data_id", "version_doi", "created_at", "published_at"],
            sa.select(
                data_set_table.c.id,
                sa.literal(1),
                sa.case((has_doi, "published"), else_="draft"),
                data_set_table.c.ds_meta_data_id,
                ds_meta_data_table.c.dataset_doi,
                data_set_table.c.created_at,
                sa.case((has_doi, data_set_table.c.created_at)),
            ).select_from(
                data_set_table.join(ds_meta_data_table, ds_meta_data_table.c.id == data_set_table.c.ds_meta_data_id)
            ),
        )
    )

    op.add_column("file", sa.Column("data_set_version_id", sa.Integer(), nullable=True))
    first_version = (
        sa.select(version_table.c.id)
        .where(version_table.c.data_set_id == file_table.c.data_set_id, version_table.c.version_number == 1)
        .scalar_subquery()
    )
    op.execute(file_table.update().values(data_set_version_id=first_version))

    orphans = _count(file_table, file_table.c.data_set_version_id.is_(None))
    if orphans:
        raise RuntimeError(f"Migration 003 aborted: {orphans} file(s) could not be linked to a dataset version.")

    op.alter_column("file", "data_set_version_id", existing_type=sa.Integer(), nullable=False)
    op.create_index("ix_file_data_set_version_id", "file", ["data_set_version_id"])
    op.create_foreign_key(
        "fk_file_data_set_version_id", "file", "data_set_version", ["data_set_version_id"], ["id"]
    )


def downgrade():
    newer_versions = _count(version_table, version_table.c.version_number > 1)
    concept_dois = _count(data_set_table, data_set_table.c.concept_doi.isnot(None))
    if newer_versions or concept_dois:
        raise RuntimeError(
            f"Migration 003 cannot be reverted: {newer_versions} version(s) after v1 and "
            f"{concept_dois} concept DOI(s) would be lost. Back them up and remove them before downgrading."
        )

    op.drop_constraint("fk_file_data_set_version_id", "file", type_="foreignkey")
    op.drop_index("ix_file_data_set_version_id", table_name="file")
    op.drop_column("file", "data_set_version_id")
    op.drop_column("data_set", "concept_doi")
    op.drop_table("data_set_version")