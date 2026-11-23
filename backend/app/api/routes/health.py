from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config import settings
from app.db.health import (
    check_pgvector_extension,
    check_postgresql_connection,
    run_pgvector_smoke_test,
)
from app.db.schema_health import check_rag_schema
from app.db.session import get_db
from app.integrations.gemini.embeddings import GeminiEmbeddingClient, GeminiEmbeddingError
from app.integrations.gemini.keys import gemini_keys_configured_count
from app.integrations.google_drive.google_drive_service import GoogleDriveService

router = APIRouter(tags=["health"])


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/health/db")
def health_db(db: Session = Depends(get_db)):
    try:
        postgres_ok = check_postgresql_connection(db)
        pgvector_installed = check_pgvector_extension(db)
        pgvector_test = None
        pgvector_test_ok = False

        if postgres_ok and pgvector_installed:
            pgvector_test = run_pgvector_smoke_test(db)
            pgvector_test_ok = pgvector_test.get("ok", False)

        return {
            "status": "ok" if postgres_ok and pgvector_installed and pgvector_test_ok else "degraded",
            "postgresql": {
                "connected": postgres_ok,
                "host": settings.postgres_host,
                "database": settings.postgres_db,
            },
            "pgvector": {
                "extension_installed": pgvector_installed,
                "smoke_test_passed": pgvector_test_ok,
                "smoke_test": pgvector_test,
            },
        }
    except Exception as exc:
        return {
            "status": "error",
            "postgresql": {"connected": False},
            "pgvector": {
                "extension_installed": False,
                "smoke_test_passed": False,
            },
            "detail": str(exc),
        }


@router.get("/health/rag-schema")
def health_rag_schema(db: Session = Depends(get_db)):
    try:
        return check_rag_schema(db)
    except Exception as exc:
        return {
            "status": "error",
            "documents_table": False,
            "document_chunks_table": False,
            "embedding_model": settings.embedding_model,
            "embedding_dimension": settings.embedding_dimension,
            "detail": str(exc),
        }


@router.get("/health/drive")
def health_drive():
    return GoogleDriveService(interactive=False).health_check()


@router.get("/health/gemini")
def health_gemini(probe: bool = False):
    key_count = gemini_keys_configured_count()
    if key_count == 0:
        return {
            "status": "degraded",
            "configured": False,
            "api_key_count": 0,
            "model": settings.embedding_model,
            "dimension": settings.embedding_dimension,
            "detail": "구글 AI API 키가 없습니다.",
        }
    if not probe:
        return {
            "status": "ok",
            "configured": True,
            "api_key_count": key_count,
            "model": settings.embedding_model,
            "dimension": settings.embedding_dimension,
            "probed": False,
        }
    try:
        return {**GeminiEmbeddingClient().health_check(), "probed": True}
    except GeminiEmbeddingError as exc:
        return {
            "status": "error",
            "configured": True,
            "model": settings.embedding_model,
            "dimension": settings.embedding_dimension,
            "probed": True,
            "detail": str(exc),
        }
