from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.integrations.gemini.embeddings import GeminiEmbeddingError
from app.services.rag_search import search_documents

router = APIRouter(prefix="/search", tags=["search"])


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, description="검색 질문")
    top_k: int = Field(5, ge=1, le=20, description="반환할 최대 청크 수")
    document_id: int | None = Field(None, description="특정 문서로 검색 범위 제한")
    min_score: float | None = Field(
        None,
        ge=0.0,
        le=1.0,
        description="최소 유사도(코사인). 미지정 시 필터 없음",
    )


@router.post("")
def search(body: SearchRequest, db: Session = Depends(get_db)):
    try:
        result = search_documents(
            db,
            query=body.query,
            top_k=body.top_k,
            document_id=body.document_id,
            min_score=body.min_score,
        )
        return {"status": "ok", **result.to_dict()}
    except GeminiEmbeddingError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("")
def search_get(
    db: Session = Depends(get_db),
    q: str = Query(..., min_length=1, description="검색 질문"),
    top_k: int = Query(5, ge=1, le=20),
    document_id: int | None = Query(None),
    min_score: float | None = Query(None, ge=0.0, le=1.0),
):
    try:
        result = search_documents(
            db,
            query=q,
            top_k=top_k,
            document_id=document_id,
            min_score=min_score,
        )
        return {"status": "ok", **result.to_dict()}
    except GeminiEmbeddingError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
