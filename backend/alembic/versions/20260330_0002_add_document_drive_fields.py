"""add drive category and relative path to documents

Revision ID: 20260330_0002
Revises: 20260330_0001
Create Date: 2026-03-30

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20260330_0002"
down_revision: Union[str, None] = "20260330_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("drive_category", sa.Text(), nullable=True))
    op.add_column("documents", sa.Column("drive_relative_path", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("documents", "drive_relative_path")
    op.drop_column("documents", "drive_category")
