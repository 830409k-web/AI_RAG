from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.integrations.gemini.embeddings import GeminiEmbeddingError
from app.integrations.google_drive.google_drive_auth import GoogleDriveAuthError
from app.integrations.google_drive.google_drive_service import GoogleDriveService
from app.services.document_processor import process_documents
from app.services.drive_sync import sync_drive_documents

router = APIRouter(prefix="/drive", tags=["drive"])


@router.get("/files")
def list_drive_files(
    include_unsupported: bool = Query(
        False, description="지원하지 않는 파일도 unsupported_files로 포함"
    ),
    include_non_pdf: bool = Query(
        False, description="(호환) include_unsupported와 동일"
    ),
):
    try:
        drive = GoogleDriveService(interactive=False)
        supported, all_files = drive.scan_from_root()
        payload: dict = {
            "status": "ok",
            "count": len(supported),
            "files": [f.to_dict() for f in supported],
        }
        if include_unsupported or include_non_pdf:
            others = [f.to_dict() for f in all_files if not f.is_supported]
            payload["unsupported_files_count"] = len(others)
            payload["unsupported_files"] = others
            # 하위 호환 키
            payload["other_files_count"] = len(others)
            payload["other_files"] = others
        return payload
    except GoogleDriveAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/sync")
def drive_sync(db: Session = Depends(get_db)):
    try:
        result = sync_drive_documents(db, interactive=False)
        status = "ok" if result.errors == 0 else "degraded"
        return {"status": status, **result.to_dict()}
    except GoogleDriveAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/files/{file_id}/download")
def download_drive_file(file_id: str, file_name: str = Query(..., min_length=1)):
    try:
        drive = GoogleDriveService(interactive=False)
        path, mime = drive.download_file(file_id, file_name)
        return {
            "status": "ok",
            "file_id": file_id,
            "saved_path": path,
            "mime_type": mime,
        }
    except GoogleDriveAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/process")
def drive_process(
    db: Session = Depends(get_db),
    force: bool = Query(False, description="이미 처리된 문서도 다시 추출/임베딩"),
    document_id: int | None = Query(None, description="특정 documents.id만 처리"),
):
    try:
        result = process_documents(db, force=force, document_id=document_id)
        status = "ok" if result.failed == 0 else "degraded"
        return {"status": status, **result.to_dict()}
    except GeminiEmbeddingError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except GoogleDriveAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
