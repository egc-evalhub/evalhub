"""Folder of each file on disk

Revision ID: 004
Revises: 003
Create Date: 2026-12-05 18:00:00.000000

- file.stored_version: number of the version whose folder holds the file on disk.
  NULL means the dataset folder itself (uploads/user_X/dataset_Y/<name>), which is
  where every file uploaded before #21 lives, so existing rows need no update.
  Files added or replaced in a draft vN are stored in uploads/user_X/dataset_Y/vN/.

"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "004"
down_revision = "003"
branch_labels = None
depends_on = None


file_table = sa.table("file", sa.column("stored_version", sa.Integer))


def upgrade():
    op.add_column("file", sa.Column("stored_version", sa.Integer(), nullable=True))


def downgrade():
    connection = op.get_bind()
    moved = connection.execute(
        sa.select(sa.func.count()).select_from(file_table).where(file_table.c.stored_version.isnot(None))
    ).scalar()
    if moved:
        raise RuntimeError(
            f"Migration 004 cannot be reverted: {moved} file(s) are stored in a version folder and "
            "would point to the wrong place. Remove those draft files before downgrading."
        )
    op.drop_column("file", "stored_version")