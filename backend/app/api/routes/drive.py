from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.integrations.google_drive.google_drive_auth import GoogleDriveAuthError
from app.integrations.google_drive.google_drive_service import GoogleDriveService
from app.services.drive_sync import sync_drive_documents
from app.db.session import get_db

router = APIRouter(prefix="/drive", tags=["drive"])


@router.get("/files")
def list_drive_files(
    include_non_pdf: bool = Query(False, description="PDF 외 파일도 other_files로 포함"),
):
    try:
        drive = GoogleDriveService(interactive=False)
        pdfs, all_files = drive.scan_from_root()
        payload: dict = {
            "status": "ok",
            "count": len(pdfs),
            "files": [f.to_dict() for f in pdfs],
        }
        if include_non_pdf:
            others = [f.to_dict() for f in all_files if not f.is_pdf]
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
        path = drive.download_pdf(file_id, file_name)
        return {"status": "ok", "file_id": file_id, "saved_path": path}
    except GoogleDriveAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
