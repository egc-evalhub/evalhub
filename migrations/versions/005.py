"""Fakenodo state in the database

Revision ID: 005
Revises: 004
Create Date: 2026-12-08 10:00:00.000000

- New table fakenodo_state: one row with Fakenodo's depositions and id counter.
  It used to live in instance/fakenodo/depositions.json, which Render deletes on
  every deploy while this database keeps the datasets. Fakenodo then restarted
  its counter at 1 and issued DOIs and concept DOIs that older datasets held.
  The row is created on first use, with the counter above every deposition id
  and Zenodo DOI number already stored in ds_meta_data, data_set and
  data_set_version (see app/features/fakenodo/repositories.py).

"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision = "005"
down_revision = "004"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "fakenodo_state",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("data", sa.Text().with_variant(mysql.LONGTEXT(), "mysql"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade():
    op.drop_table("fakenodo_state")
