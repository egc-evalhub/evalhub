"""EvalHub dataset models: dataset type, files linked to datasets and evaluation metadata

Revision ID: 002
Revises: 001
Create Date: 2026-11-30 20:30:00.000000

- data_set.dataset_type: "uvl" (default, existing rows) or "eval".
- file.data_set_id: every file belongs directly to its dataset. Existing rows
  are filled from their feature model before the column becomes NOT NULL.
- file.feature_model_id becomes nullable: JSONL files have no feature model.
- file.file_type: "uvl" (default, existing rows) or "jsonl".
- file.size: INTEGER -> BIGINT, JSONL files can exceed 2 GiB.
- New tables eval_meta_data (1:1 with data_set) and eval_file_meta_data (1:1 with file).

"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None


file_table = sa.table(
    "file",
    sa.column("id", sa.Integer),
    sa.column("data_set_id", sa.Integer),
    sa.column("feature_model_id", sa.Integer),
)
feature_model_table = sa.table(
    "feature_model",
    sa.column("id", sa.Integer),
    sa.column("data_set_id", sa.Integer),
)


def _count_files(condition):
    connection = op.get_bind()
    return connection.execute(sa.select(sa.func.count()).select_from(file_table).where(condition)).scalar()


def upgrade():
    # 1. Dataset type. Existing datasets are UVL.
    op.add_column(
        "data_set",
        sa.Column("dataset_type", sa.String(length=10), nullable=False, server_default="uvl"),
    )

    # 2. New file columns. data_set_id stays nullable until it is filled.
    op.add_column("file", sa.Column("data_set_id", sa.Integer(), nullable=True))
    op.add_column(
        "file",
        sa.Column("file_type", sa.String(length=10), nullable=False, server_default="uvl"),
    )

    # 3. Fill data_set_id of the existing files from their feature model.
    dataset_of_feature_model = (
        sa.select(feature_model_table.c.data_set_id)
        .where(feature_model_table.c.id == file_table.c.feature_model_id)
        .scalar_subquery()
    )
    op.execute(file_table.update().values(data_set_id=dataset_of_feature_model))

    orphans = _count_files(file_table.c.data_set_id.is_(None))
    if orphans:
        raise RuntimeError(
            f"Migration 002 aborted: {orphans} file(s) could not be linked to a dataset through their feature model."
        )

    # 4. Make the link mandatory and add its index and foreign key.
    op.alter_column("file", "data_set_id", existing_type=sa.Integer(), nullable=False)
    op.create_index("ix_file_data_set_id", "file", ["data_set_id"])
    op.create_foreign_key("fk_file_data_set_id", "file", "data_set", ["data_set_id"], ["id"])

    # 5. JSONL files have no feature model.
    op.alter_column("file", "feature_model_id", existing_type=sa.Integer(), nullable=True)

    # 6. Bigger files.
    op.alter_column("file", "size", existing_type=sa.Integer(), type_=sa.BigInteger(), existing_nullable=False)

    # 7. Evaluation metadata tables.
    op.create_table(
        "eval_meta_data",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("data_set_id", sa.Integer(), nullable=False),
        sa.Column("task_type", sa.String(length=30), nullable=False),
        sa.Column("languages", sa.String(length=120), nullable=False),
        sa.Column("evaluation_metrics", sa.String(length=255), nullable=True),
        sa.Column("categories", sa.String(length=255), nullable=True),
        sa.Column("license", sa.String(length=120), nullable=True),
        sa.Column("source_url", sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(["data_set_id"], ["data_set.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("data_set_id"),
    )
    op.create_table(
        "eval_file_meta_data",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("file_id", sa.Integer(), nullable=False),
        sa.Column("split", sa.String(length=20), nullable=False, server_default="test"),
        sa.Column("record_count", sa.Integer(), nullable=True),
        sa.Column("detected_fields", sa.Text(), nullable=True),
        sa.Column("validated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["file_id"], ["file.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("file_id"),
    )


def downgrade():
    without_feature_model = _count_files(file_table.c.feature_model_id.is_(None))
    if without_feature_model:
        raise RuntimeError(
            f"Migration 002 cannot be reverted: {without_feature_model} file(s) have no feature model "
            "(EvalHub JSONL files). Back them up and delete those datasets before downgrading."
        )

    op.drop_table("eval_file_meta_data")
    op.drop_table("eval_meta_data")

    op.alter_column("file", "size", existing_type=sa.BigInteger(), type_=sa.Integer(), existing_nullable=False)
    op.alter_column("file", "feature_model_id", existing_type=sa.Integer(), nullable=False)

    op.drop_constraint("fk_file_data_set_id", "file", type_="foreignkey")
    op.drop_index("ix_file_data_set_id", table_name="file")
    op.drop_column("file", "file_type")
    op.drop_column("file", "data_set_id")

    op.drop_column("data_set", "dataset_type")
