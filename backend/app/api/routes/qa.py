import time

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import settings
from app.db.session import get_db
from app.integrations.gemini.chat import GeminiChatError
from app.integrations.gemini.embeddings import GeminiEmbeddingError
from app.services.qa_log_service import list_qa_logs, save_qa_log
from app.services.rag_qa import answer_question

router = APIRouter(prefix="/qa", tags=["qa"])


class QARequest(BaseModel):
    query: str = Field(..., min_length=1, description="질문")
    top_k: int | None = Field(None, ge=1, le=10)
    session_id: str | None = Field(None, max_length=64, description="브라우저 세션 ID")
    channel: str = Field("web", max_length=32)


@router.post("")
def qa(body: QARequest, request: Request, db: Session = Depends(get_db)):
    """웹/그룹웨어용 Q&A. 결과는 qa_logs에 저장됩니다."""
    started = time.perf_counter()
    client_ip = _client_ip(request)
    user_agent = request.headers.get("user-agent")

    try:
        result = answer_question(db, query=body.query, top_k=body.top_k)
        latency_ms = int((time.perf_counter() - started) * 1000)
        if result.mode == "chat":
            status = "ok"
        elif result.hits:
            status = "ok"
        else:
            status = "no_hits"
        save_qa_log(
            db,
            query=result.query,
            answer=result.answer,
            hits=result.hits,
            status=status,
            session_id=body.session_id,
            client_ip=client_ip,
            user_agent=user_agent,
            channel=body.channel or "web",
            model=settings.gemini_chat_model,
            latency_ms=latency_ms,
        )
        return {"status": "ok", **result.to_dict(), "chat_text": result.to_chat_text()}
    except (GeminiChatError, GeminiEmbeddingError) as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        save_qa_log(
            db,
            query=body.query.strip(),
            answer="",
            hits=[],
            status="error",
            session_id=body.session_id,
            client_ip=client_ip,
            user_agent=user_agent,
            channel=body.channel or "web",
            model=settings.gemini_chat_model,
            latency_ms=latency_ms,
            error_detail=str(exc),
        )
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        save_qa_log(
            db,
            query=body.query.strip(),
            answer="",
            hits=[],
            status="error",
            session_id=body.session_id,
            client_ip=client_ip,
            user_agent=user_agent,
            channel=body.channel or "web",
            model=settings.gemini_chat_model,
            latency_ms=latency_ms,
            error_detail=str(exc),
        )
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/logs")
def qa_logs(
    db: Session = Depends(get_db),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """최근 Q&A 이력 조회 (내부 확인용)."""
    items = list_qa_logs(db, limit=limit, offset=offset)
    return {"status": "ok", "count": len(items), "items": items}


def _client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    if request.client and request.client.host:
        return request.client.host[:64]
    return None
