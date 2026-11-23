from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models.base import Base

if TYPE_CHECKING:
    pass


class QaLog(Base):
    __tablename__ = "qa_logs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    session_id: Mapped[str | None] = mapped_column(String(64))
    client_ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(512))
    channel: Mapped[str] = mapped_column(String(32), nullable=False, default="web")
    query: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    hit_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    model: Mapped[str | None] = mapped_column(String(128))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ok")
    error_detail: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    sources: Mapped[list["QaLogSource"]] = relationship(
        back_populates="qa_log",
        cascade="all, delete-orphan",
        order_by="QaLogSource.rank",
    )

    __table_args__ = (
        Index("ix_qa_logs_created_at", "created_at"),
        Index("ix_qa_logs_session_id", "session_id"),
        Index("ix_qa_logs_channel", "channel"),
    )


class QaLogSource(Base):
    __tablename__ = "qa_log_sources"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    qa_log_id: Mapped[int] = mapped_column(
        ForeignKey("qa_logs.id", ondelete="CASCADE"),
        nullable=False,
    )
    document_id: Mapped[int | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"),
        nullable=True,
    )
    chunk_id: Mapped[int | None] = mapped_column(Integer)
    title: Mapped[str | None] = mapped_column(Text)
    page_number: Mapped[int | None] = mapped_column(Integer)
    score: Mapped[float | None] = mapped_column(Float)
    drive_relative_path: Mapped[str | None] = mapped_column(Text)
    rank: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    qa_log: Mapped[QaLog] = relationship(back_populates="sources")

    __table_args__ = (
        Index("ix_qa_log_sources_qa_log_id", "qa_log_id"),
        Index("ix_qa_log_sources_document_id", "document_id"),
    )
