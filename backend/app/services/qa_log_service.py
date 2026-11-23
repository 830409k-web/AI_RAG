from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.models.qa_log import QaLog, QaLogSource
from app.services.rag_search import SearchHit

logger = logging.getLogger(__name__)


def save_qa_log(
    db: Session,
    *,
    query: str,
    answer: str,
    hits: list[SearchHit] | None = None,
    status: str = "ok",
    session_id: str | None = None,
    client_ip: str | None = None,
    user_agent: str | None = None,
    channel: str = "web",
    model: str | None = None,
    latency_ms: int | None = None,
    error_detail: str | None = None,
) -> QaLog | None:
    """Q&A 이력을 저장합니다. 실패해도 예외를 밖으로 올리지 않습니다."""
    try:
        hits = hits or []
        log = QaLog(
            session_id=(session_id or None),
            client_ip=(client_ip or None),
            user_agent=_truncate(user_agent, 512),
            channel=channel or "web",
            query=query,
            answer=answer,
            hit_count=len(hits),
            model=model,
            latency_ms=latency_ms,
            status=status,
            error_detail=error_detail,
        )
        for rank, hit in enumerate(hits, start=1):
            log.sources.append(
                QaLogSource(
                    document_id=hit.document_id,
                    chunk_id=hit.chunk_id,
                    title=hit.title,
                    page_number=hit.page_number,
                    score=float(hit.score),
                    drive_relative_path=hit.drive_relative_path,
                    rank=rank,
                )
            )
        db.add(log)
        db.commit()
        db.refresh(log)
        return log
    except Exception:  # noqa: BLE001
        logger.exception("qa_log 저장 실패")
        try:
            db.rollback()
        except Exception:  # noqa: BLE001
            pass
        return None


def list_qa_logs(db: Session, *, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
    stmt = (
        select(QaLog)
        .options(selectinload(QaLog.sources))
        .order_by(QaLog.created_at.desc())
        .offset(max(0, offset))
        .limit(min(max(1, limit), 200))
    )
    rows = db.scalars(stmt).all()
    return [_to_dict(row) for row in rows]


def _to_dict(log: QaLog) -> dict[str, Any]:
    return {
        "id": log.id,
        "created_at": log.created_at.isoformat() if log.created_at else None,
        "session_id": log.session_id,
        "client_ip": log.client_ip,
        "channel": log.channel,
        "query": log.query,
        "answer": log.answer,
        "hit_count": log.hit_count,
        "model": log.model,
        "latency_ms": log.latency_ms,
        "status": log.status,
        "error_detail": log.error_detail,
        "sources": [
            {
                "rank": s.rank,
                "document_id": s.document_id,
                "chunk_id": s.chunk_id,
                "title": s.title,
                "page_number": s.page_number,
                "score": s.score,
                "drive_relative_path": s.drive_relative_path,
            }
            for s in (log.sources or [])
        ],
    }


def _truncate(value: str | None, max_len: int) -> str | None:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    return text[:max_len]
