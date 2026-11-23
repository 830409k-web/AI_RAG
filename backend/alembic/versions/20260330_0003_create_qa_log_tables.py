"""create qa_logs and qa_log_sources tables

Revision ID: 20260330_0003
Revises: 20260330_0002
Create Date: 2026-03-30

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20260330_0003"
down_revision: Union[str, None] = "20260330_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "qa_logs",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("session_id", sa.String(length=64), nullable=True),
        sa.Column("client_ip", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.String(length=512), nullable=True),
        sa.Column("channel", sa.String(length=32), nullable=False, server_default="web"),
        sa.Column("query", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("hit_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("model", sa.String(length=128), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="ok"),
        sa.Column("error_detail", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('ok', 'no_hits', 'error')",
            name="ck_qa_logs_status",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_qa_logs_created_at", "qa_logs", ["created_at"], unique=False)
    op.create_index("ix_qa_logs_session_id", "qa_logs", ["session_id"], unique=False)
    op.create_index("ix_qa_logs_channel", "qa_logs", ["channel"], unique=False)

    op.create_table(
        "qa_log_sources",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("qa_log_id", sa.BigInteger(), nullable=False),
        sa.Column("document_id", sa.BigInteger(), nullable=True),
        sa.Column("chunk_id", sa.BigInteger(), nullable=True),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("drive_relative_path", sa.Text(), nullable=True),
        sa.Column("rank", sa.Integer(), nullable=False, server_default="1"),
        sa.ForeignKeyConstraint(
            ["qa_log_id"],
            ["qa_logs.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_qa_log_sources_qa_log_id",
        "qa_log_sources",
        ["qa_log_id"],
        unique=False,
    )
    op.create_index(
        "ix_qa_log_sources_document_id",
        "qa_log_sources",
        ["document_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_qa_log_sources_document_id", table_name="qa_log_sources")
    op.drop_index("ix_qa_log_sources_qa_log_id", table_name="qa_log_sources")
    op.drop_table("qa_log_sources")
    op.drop_index("ix_qa_logs_channel", table_name="qa_logs")
    op.drop_index("ix_qa_logs_session_id", table_name="qa_logs")
    op.drop_index("ix_qa_logs_created_at", table_name="qa_logs")
    op.drop_table("qa_logs")
